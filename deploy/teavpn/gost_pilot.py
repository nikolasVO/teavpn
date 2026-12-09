#!/usr/bin/env python3
"""Install/probe the unpublished GOST envelope using an existing service identity."""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tarfile
import uuid

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / 'artifacts/gost-bridge/pilot'
DEPLOYER = Path(__file__).with_name('deploy_gost_bridge.py')
IMAGE = 'sha256:c162181ce731da2524f8bd25f1bf8977804fdb3d440035f2dcb629ab03c2b1b7'
SERVICE_HASH = '66b0fbba82204266f873efafb04089095e230d334bd382f02512455008c7ca8c'


def private(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_TRUNC | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(data.encode() if isinstance(data, str) else data)


def ssh(args, command, content=None, timeout=30):
    result = subprocess.run(['ssh', '-i', str(args.key), '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
        '-o', 'ConnectTimeout=8', 'root@' + args.host, shlex.join(command)],
        input=content, capture_output=True, timeout=timeout)
    if result.returncode:
        private(WORK / 'last-ssh-error.json', json.dumps({'stdout': result.stdout.decode(errors='replace'),
            'stderr': result.stderr.decode(errors='replace'), 'returncode': result.returncode}))
        raise RuntimeError('Pinned SSH operation failed; raw private output not exported')
    return result.stdout


def remote(args, command):
    raw = ssh(args, ['python3', '-', command], DEPLOYER.read_bytes())
    return json.loads(raw)


def install(args):
    if (WORK / 'settings.json').exists():
        raise ValueError('Pilot settings already exist; inspect status instead of replacing')
    build = ROOT / 'artifacts/gost-bridge/linux-lts-v2'
    metadata = json.loads((build / 'build.json').read_text())
    if metadata['openssl']['version'] != '3.5.10':
        raise ValueError('The LTS build is required')
    result = json.loads((ROOT / 'artifacts/gost-bridge/integration-lts.json').read_text())
    if result.get('passed') is not True:
        raise ValueError('Native LTS integration must pass before deployment')
    WORK.mkdir(mode=0o700, parents=True, exist_ok=True)
    # The offline lab executable is used only to generate a fresh identity. Its
    # OpenSSL library is never part of the installed runtime or public listener.
    if not ((WORK / 'server.key').is_file() and (WORK / 'server.pem').is_file()):
      result = subprocess.run(['docker', 'run', '--rm', '--platform', 'linux/amd64', '--network', 'none',
        '--user', '0:0', '--entrypoint', '/opt/gost/bin/openssl', '-v', str(WORK) + ':/private', IMAGE,
        'req', '-new', '-x509', '-nodes', '-days', '30', '-subj', '/CN=gost.teavpn.cc',
        '-addext', 'subjectAltName=DNS:gost.teavpn.cc', '-addext', 'basicConstraints=critical,CA:TRUE',
        '-newkey', 'gost2012_256', '-pkeyopt', 'paramset:TCA', '-md_gost12_256',
        '-keyout', '/private/server.key', '-out', '/private/server.pem'], capture_output=True, timeout=30)
      if result.returncode: raise RuntimeError('Offline identity generation failed')
    files = {'tea-gost': (build / 'tea-gost').read_bytes(), 'server.key': (WORK / 'server.key').read_bytes(),
             'server.pem': (WORK / 'server.pem').read_bytes()}
    metadata['executable_sha256'] = hashlib.sha256(files['tea-gost']).hexdigest()
    metadata['identity_sha256'] = {name: hashlib.sha256(files[name]).hexdigest() for name in ('server.key', 'server.pem')}
    files['build.json'] = json.dumps(metadata, indent=2).encode()
    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode='w:gz') as archive:
        for name, body in files.items():
            info = tarfile.TarInfo(name); info.size = len(body); info.mode = 0o600
            archive.addfile(info, io.BytesIO(body))
    raw = payload.getvalue()
    remote_path = '/var/tmp/teavpn-gost-' + uuid.uuid4().hex + '.tar.gz'
    writer = "import os,sys;f=os.fdopen(os.open(sys.argv[1],os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),'wb');f.write(sys.stdin.buffer.read());f.close()"
    ssh(args, ['python3', '-c', writer, remote_path], raw)
    try:
        receipt = json.loads(ssh(args, ['python3', '-', 'install', '--payload', remote_path, '--resume-failed'], DEPLOYER.read_bytes()))
    finally:
        ssh(args, ['python3', '-c', 'import os,sys;os.unlink(sys.argv[1])', remote_path])
    settings = {'host': args.host, 'runtime_sha256': receipt['runtime_sha256'], 'port': receipt['port'],
                'server_name': receipt['server_name'], 'certificate_pem': files['server.pem'].decode()}
    private(WORK / 'settings.json', json.dumps(settings, indent=2))
    private(WORK / 'install.json', json.dumps(receipt, indent=2))
    # No local copy of the server signing key is needed after a successful install.
    (WORK / 'server.key').unlink()
    return receipt


def probe(args):
    settings = json.loads((WORK / 'settings.json').read_text())
    if settings['host'] != args.host: raise ValueError('Pilot host differs from pinned settings')
    code = '''import hashlib,json
from pathlib import Path
c=json.loads(Path('/usr/local/etc/xray/config.json').read_text())
i=next(i for i in c['inbounds'] if i.get('port')==443 and i.get('protocol')=='vless')
u=next((x for x in i['settings']['clients'] if hashlib.sha256(x['id'].encode()).hexdigest()==HASH),None)
if u is None:raise SystemExit(2)
p=json.loads(Path('/etc/teavpn/xray-public.json').read_text())
r=i['streamSettings']['realitySettings']
print(json.dumps({'id':u['id'],'encryption':'none','flow':u.get('flow',''),'public_key':p['PUBLIC_KEY'],
 'short_id':p['SHORT_ID'],'server_name':r['serverNames'][0]}))
'''.replace('HASH', repr(SERVICE_HASH))
    credentials = json.loads(ssh(args, ['python3', '-c', code]))
    private(WORK / 'probe-private.json', json.dumps({**settings, 'identity': credentials}))
    if args.source_host:
        result = remote_probe(args)
    else:
      result = subprocess.run(['docker', 'run', '--rm', '--platform', 'linux/amd64', '--read-only',
        '--user', str(os.getuid()) + ':' + str(os.getgid()),
        '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--pids-limit', '128', '--memory', '256m',
        '--cpus', '2', '--tmpfs', '/tmp:rw,noexec,nosuid,size=16m,mode=1777', '--entrypoint', 'python3',
        '-v', str(ROOT / 'shared/network/gost-bridge') + ':/src:ro',
        '-v', str(ROOT / 'artifacts/gost-bridge/linux-lts-v2') + ':/bridge:ro',
        '-v', str(WORK / 'probe-private.json') + ':/private.json:ro', IMAGE, '/src/public_probe.py'],
        capture_output=True, timeout=180)
    try:
        report = json.loads(result.stdout)
    except ValueError:
        raise RuntimeError('Public probe returned no valid report; no private logs exported') from None
    finally:
        (WORK / 'probe-private.json').unlink(missing_ok=True)
    report['checked_at'] = datetime.now(timezone.utc).isoformat()
    report['production'] = remote(args, 'status')
    report['passed'] = (report.get('passed') is True and result.returncode == 0
        and report['production']['existing_xray_unchanged'] and report['production']['existing_services_unchanged'])
    previous = WORK / 'public-probe.json'
    if previous.exists():
        private(WORK / 'reports' / ('previous-' + hashlib.sha256(previous.read_bytes()).hexdigest()[:16] + '.json'), previous.read_bytes())
    private(WORK / 'reports' / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json'), json.dumps(report, indent=2))
    private(WORK / 'public-probe.json', json.dumps(report, indent=2))
    return report


def remote_probe(args):
    source = copy.copy(args); source.host = args.source_host
    directory = '/var/tmp/teavpn-gost-probe-' + uuid.uuid4().hex
    ssh(source, ['python3', '-c', 'import os,sys;os.mkdir(sys.argv[1],0o700)', directory])
    files = {'probe.py': ROOT / 'shared/network/gost-bridge/public_probe.py',
             'profile.json': WORK / 'probe-private.json',
             'tea-gost': ROOT / 'artifacts/gost-bridge/linux-lts-v2/tea-gost'}
    try:
        for name, local in files.items():
            writer = "import os,sys;f=os.fdopen(os.open(sys.argv[1],os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o700),'wb');f.write(sys.stdin.buffer.read());f.close()"
            ssh(source, ['python3', '-c', writer, directory + '/' + name], local.read_bytes(), timeout=60)
        launcher = '''import os,sys,subprocess,signal,resource
from pathlib import Path
p=Path(sys.argv[1])
for path in [p,*p.iterdir()]:os.chown(path,65534,65534)
env={'PATH':'/usr/bin:/bin','TEA_GOST_PROBE_XRAY':'/usr/local/bin/xray','TEA_GOST_PROBE_BRIDGE':str(p/'tea-gost'),
 'TEA_GOST_PROBE_INPUT':str(p/'profile.json'),'TEA_GOST_PROBE_VANTAGE':'DE2 production node directly to KG1 public address; SSH only controls the test process.'}
def isolate():
 resource.setrlimit(resource.RLIMIT_NOFILE,(128,128));resource.setrlimit(resource.RLIMIT_CPU,(120,120))
 os.setgroups([]);os.setgid(65534);os.setuid(65534)
child=subprocess.Popen(['/usr/bin/python3',str(p/'probe.py')],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
 env=env,preexec_fn=isolate,start_new_session=True)
try:
 out=child.communicate(timeout=150)[0]
 if len(out)>65536:raise ValueError('Probe report too large')
 sys.stdout.buffer.write(out)
finally:
 try:os.killpg(child.pid,signal.SIGKILL)
 except ProcessLookupError:pass
 child.wait()
'''
        output = ssh(source, ['python3', '-c', launcher, directory], timeout=170)
        report = json.loads(output)
        return subprocess.CompletedProcess([], 0 if report.get('passed') else 1, output)
    finally:
        ssh(source, ['python3', '-c', 'import shutil,sys;shutil.rmtree(sys.argv[1])', directory])


def update_runtime(args):
    settings = json.loads((WORK / 'settings.json').read_text())
    if settings['host'] != args.host: raise ValueError('Pilot host differs from pinned settings')
    build = ROOT / 'artifacts/gost-bridge/linux-lts-v2'
    metadata = json.loads((build / 'build.json').read_text())
    binary = (build / 'tea-gost').read_bytes()
    metadata['executable_sha256'] = hashlib.sha256(binary).hexdigest()
    payload = io.BytesIO()
    with tarfile.open(fileobj=payload, mode='w:gz') as archive:
        for name, body in {'tea-gost': binary, 'build.json': json.dumps(metadata).encode()}.items():
            info = tarfile.TarInfo(name); info.size = len(body); info.mode = 0o600
            archive.addfile(info, io.BytesIO(body))
    remote_path = '/var/tmp/teavpn-gost-' + uuid.uuid4().hex + '.tar.gz'
    writer = "import os,sys;f=os.fdopen(os.open(sys.argv[1],os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),'wb');f.write(sys.stdin.buffer.read());f.close()"
    ssh(args, ['python3', '-c', writer, remote_path], payload.getvalue(), timeout=60)
    try:
        result = json.loads(ssh(args, ['python3', '-', 'update-runtime', '--payload', remote_path,
            '--expected-runtime', settings['runtime_sha256']], DEPLOYER.read_bytes()))
    finally:
        ssh(args, ['python3', '-c', 'import os,sys;os.unlink(sys.argv[1])', remote_path])
    settings['runtime_sha256'] = result['runtime_sha256']
    private(WORK / 'settings.json', json.dumps(settings, indent=2))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('install', 'probe', 'status', 'stop', 'open-port', 'update-runtime'))
    parser.add_argument('--host', default='195.38.165.81')
    parser.add_argument('--key', type=Path, default=Path.home() / '.ssh/id_ed25519')
    parser.add_argument('--source-host', help='Optional independent production node for the public data-plane probe')
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9.-]{1,253}', args.host): parser.error('Invalid host')
    if args.source_host and not re.fullmatch(r'[A-Za-z0-9.-]{1,253}', args.source_host): parser.error('Invalid source host')
    os.umask(0o077)
    try:
        if args.command == 'install': result = install(args)
        elif args.command == 'probe': result = probe(args)
        elif args.command == 'update-runtime': result = update_runtime(args)
        else: result = remote(args, args.command)
        print(json.dumps(result, indent=2))
        return 0 if result.get('passed', True) else 1
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyError) as exc:
        print(json.dumps({'error': str(exc) if isinstance(exc, (ValueError, RuntimeError)) else type(exc).__name__}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
