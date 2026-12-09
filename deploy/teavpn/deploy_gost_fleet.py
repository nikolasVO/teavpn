#!/usr/bin/env python3
"""Promote GOST on an existing TLS ingress, preserving the Xray listeners."""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import ssl
import subprocess
import tarfile
import tempfile
import time

BASE=Path('/usr/local/lib/teavpn-gost-production')
PRIVATE=Path('/etc/teavpn/gost-production')
FRONT=Path('/etc/teavpn/ingress-front.cfg')
UNIT=Path('/etc/systemd/system/teavpn-gost-production.service')
ROTATE=Path('/etc/systemd/system/teavpn-gost-rotate.service')
TIMER=Path('/etc/systemd/system/teavpn-gost-rotate.timer')
XRAY=Path('/usr/local/etc/xray/config.json')
COMMIT='938b2b47eb2a7c2d12fd0f23aa14b560249883ca'


def run(args, timeout=30):
    p=subprocess.run(list(map(str,args)),capture_output=True,timeout=timeout)
    if p.returncode:raise RuntimeError('GOST command failed: '+Path(str(args[0])).name)
    return p.stdout


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic(path, content, mode=0o600):
    fd,temp=tempfile.mkstemp(dir=path.parent,prefix='.gost-')
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(content.encode() if isinstance(content,str) else content);stream.flush();os.fsync(stream.fileno())
        os.chmod(temp,mode);os.replace(temp,path)
    finally:Path(temp).unlink(missing_ok=True)


def receipt():return json.loads((PRIVATE/'receipt.json').read_text())


def front_config(source):
    if 'gost_transport' in source:raise ValueError('GOST ingress already configured')
    anchor='    use_backend mobile_https if own_tls\n'
    if source.count(anchor)!=1 or source.count('frontend public_vpn\n')!=1:raise ValueError('Expected existing mobile multiplexer')
    return source.replace(anchor,'    acl gost_tls req.ssl_sni -i gost.teavpn.cc\n    use_backend gost_transport if gost_tls\n'+anchor,1)+'''backend gost_transport
    server gost 127.0.0.1:24443 maxconn 512
'''


def expiry(path):
    value=ssl._ssl._test_decode_cert(str(path))
    return datetime.fromtimestamp(ssl.cert_time_to_seconds(value['notAfter']),timezone.utc)


def service(target):
    return f'''[Unit]
Description=TeaVPN production GOST envelope
After=network-online.target teavpn-ingress-front.service
Wants=network-online.target
[Service]
Type=simple
DynamicUser=true
LoadCredential=server.pem:{PRIVATE}/server.pem
LoadCredential=server.key:{PRIVATE}/server.key
ExecStart={target}/tea-gost server 127.0.0.1 24443 127.0.0.1 443 gost.teavpn.cc - ${{CREDENTIALS_DIRECTORY}}/server.pem ${{CREDENTIALS_DIRECTORY}}/server.key - 0 512 900
ExecReload=/bin/kill -USR1 $MAINPID
Restart=on-failure
RestartSec=2
TimeoutStopSec=15
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
CapabilityBoundingSet=
LockPersonality=true
MemoryMax=512M
TasksMax=600
LimitNOFILE=4096
[Install]
WantedBy=multi-user.target
'''


def install(payload,resume_failed=False):
    if (PRIVATE.exists() or UNIT.exists()) and not resume_failed:raise ValueError('Existing production deployment requires explicit inspection')
    if (PRIVATE/'receipt.json').exists():raise ValueError('Production receipt already exists')
    with tarfile.open(payload,'r:gz') as archive:
        members=archive.getmembers()
        if (len(members)!=3 or {m.name for m in members}!={'tea-gost','tea-gost-cert','build.json'} or
                any(not m.isfile() or not 0<m.size<32*1024*1024 for m in members)):raise ValueError('Invalid runtime payload')
        files={m.name:archive.extractfile(m).read() for m in members}
    metadata=json.loads(files['build.json'])
    if (metadata.get('target')!='linux' or metadata.get('provider_builtin') is not True or
        metadata.get('openssl',{}).get('commit')!=COMMIT or metadata.get('openssl',{}).get('version')!='3.5.10' or
        any(metadata.get('executables_sha256',{}).get(name)!=hashlib.sha256(files[name]).hexdigest() for name in ('tea-gost','tea-gost-cert'))):raise ValueError('Pinned runtime hashes required')
    for name in ('tea-gost','tea-gost-cert'):
        if files[name][:6]!=b'\x7fELF\x02\x01' or files[name][18:20]!=b'\x3e\x00':raise ValueError('Linux amd64 runtime required')
    before=FRONT.read_text();new=front_config(before);xray_sha=sha(XRAY)
    run(['systemctl','is-active','--quiet','xray','teavpn-ingress-front'])
    runtime=hashlib.sha256(payload.read_bytes()).hexdigest();target=BASE/('production-'+runtime)
    expected_units={service(target),service(Path('/opt/teavpn/gost-bridge')/('production-'+runtime))}
    if PRIVATE.exists() and ((PRIVATE/'front-before.cfg').read_text()!=before or (UNIT.exists() and UNIT.read_text() not in expected_units)):
        raise ValueError('Recovery requires the exact unactivated deployment and original ingress')
    BASE.mkdir(mode=0o755,parents=True,exist_ok=True);BASE.chmod(0o755)
    target.mkdir(mode=0o755,exist_ok=resume_failed);target.chmod(0o755)
    if resume_failed and any((target/name).exists() and (target/name).read_bytes()!=body for name,body in files.items()):
        raise ValueError('Recovery runtime changed')
    for name,body in files.items():atomic(target/name,body,0o755 if name!='build.json' else 0o644)
    PRIVATE.mkdir(mode=0o700,parents=True,exist_ok=resume_failed);PRIVATE.chmod(0o700)
    atomic(PRIVATE/'front-before.cfg',before)
    changed=False
    try:
        if not (PRIVATE/'ca.pem').exists():run([target/'tea-gost-cert','ca',PRIVATE/'ca.pem',PRIVATE/'ca.key'])
        if not (PRIVATE/'server.pem').exists():run([target/'tea-gost-cert','server',PRIVATE/'server.pem',PRIVATE/'server.key',PRIVATE/'ca.pem',PRIVATE/'ca.key'])
        candidate=PRIVATE/'front-candidate.cfg';atomic(candidate,new,0o644)
        run(['/usr/sbin/haproxy','-c','-q','-f',candidate])
        atomic(UNIT,service(target),0o644)
        script=PRIVATE/'deploy.py';atomic(script,Path(__file__).read_bytes())
        atomic(ROTATE,f'''[Unit]
Description=Rotate TeaVPN GOST leaf certificate against its stable local CA
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 {script} rotate
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
''',0o644)
        atomic(TIMER,'''[Unit]
Description=Check TeaVPN GOST leaf daily
[Timer]
OnCalendar=daily
RandomizedDelaySec=1h
Persistent=true
[Install]
WantedBy=timers.target
''',0o644)
        run(['systemctl','daemon-reload']);run(['systemctl','start',UNIT.name]);time.sleep(.5)
        run(['systemctl','is-active','--quiet',UNIT.name])
        if FRONT.read_text()!=before:raise RuntimeError('Ingress changed during preparation')
        atomic(FRONT,new,0o644);changed=True
        run(['systemctl','reload','teavpn-ingress-front'])
        run(['curl','-fsS','--max-time','10','--resolve','teavpn.cc:443:127.0.0.1','https://teavpn.cc/api/teavpn-mobile/health'])
        run(['systemctl','is-active','--quiet','xray',UNIT.name,'teavpn-ingress-front'])
        if sha(XRAY)!=xray_sha:raise RuntimeError('Xray configuration changed during deployment')
        info={'schema_version':1,'role':'production','host_port':443,'local_port':24443,'capacity':512,
            'runtime_sha256':runtime,'target':str(target),'front_before_sha256':hashlib.sha256(before.encode()).hexdigest(),
            'front_sha256':hashlib.sha256(new.encode()).hexdigest(),'xray_sha256':xray_sha,
            'server_name':'gost.teavpn.cc','server_certificate_pem':(PRIVATE/'ca.pem').read_text(),
            'certificate_expires_at':expiry(PRIVATE/'ca.pem').isoformat(),'leaf_expires_at':expiry(PRIVATE/'server.pem').isoformat(),
            'installed_at':datetime.now(timezone.utc).isoformat(),'boot_enabled':True,'rotation_enabled':True}
        atomic(PRIVATE/'receipt.json',json.dumps(info,indent=2))
        run(['systemctl','enable',UNIT.name,TIMER.name]);run(['systemctl','start',TIMER.name])
        return info
    except Exception:
        if changed:atomic(FRONT,before,0o644);run(['systemctl','reload','teavpn-ingress-front'])
        subprocess.run(['systemctl','stop',UNIT.name],capture_output=True)
        raise


def rotate():
    info=receipt()
    if (expiry(PRIVATE/'server.pem')-datetime.now(timezone.utc)).total_seconds()>30*86400:return {'rotated':False,'reason':'not_due'}
    cert,key=PRIVATE/'server-next.pem',PRIVATE/'server-next.key'
    cert.unlink(missing_ok=True);key.unlink(missing_ok=True)
    run([Path(info['target'])/'tea-gost-cert','server',cert,key,PRIVATE/'ca.pem',PRIVATE/'ca.key'])
    old_cert=(PRIVATE/'server.pem').read_bytes();old_key=(PRIVATE/'server.key').read_bytes()
    try:
        atomic(PRIVATE/'server.pem',cert.read_bytes());atomic(PRIVATE/'server.key',key.read_bytes())
        run(['systemctl','restart',UNIT.name]);run(['systemctl','is-active','--quiet',UNIT.name])
        info['leaf_expires_at']=expiry(PRIVATE/'server.pem').isoformat();atomic(PRIVATE/'receipt.json',json.dumps(info,indent=2))
    except Exception:
        atomic(PRIVATE/'server.pem',old_cert);atomic(PRIVATE/'server.key',old_key);run(['systemctl','restart',UNIT.name]);raise
    finally:cert.unlink(missing_ok=True);key.unlink(missing_ok=True)
    return {'rotated':True,'leaf_expires_at':info['leaf_expires_at']}


def status():
    info=receipt()
    return {**info,'active':subprocess.run(['systemctl','is-active','--quiet',UNIT.name]).returncode==0,
        'xray_unchanged':sha(XRAY)==info['xray_sha256'],'front_unchanged':sha(FRONT)==info['front_sha256']}


def rollback():
    info=receipt()
    if sha(FRONT)!=info['front_sha256']:raise RuntimeError('Ingress changed; refusing to overwrite newer configuration')
    before=(PRIVATE/'front-before.cfg').read_bytes()
    if hashlib.sha256(before).hexdigest()!=info['front_before_sha256']:raise RuntimeError('Rollback snapshot changed')
    atomic(FRONT,before,0o644);run(['systemctl','reload','teavpn-ingress-front'])
    run(['systemctl','disable','--now',UNIT.name,TIMER.name])
    return {'rolled_back':True,'xray_unchanged':sha(XRAY)==info['xray_sha256']}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=['install','status','rotate','rollback']);parser.add_argument('--payload',type=Path);parser.add_argument('--resume-failed',action='store_true');args=parser.parse_args()
    if os.geteuid()!=0:raise SystemExit('Root operator required')
    os.umask(0o077)
    with open('/run/lock/teavpn-gost-production.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        result=install(args.payload,args.resume_failed) if args.command=='install' else globals()[args.command]()
        print(json.dumps(result,indent=2))


if __name__=='__main__':main()
