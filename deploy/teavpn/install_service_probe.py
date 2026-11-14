#!/usr/bin/python3
"""CAS file installer for the isolated monitor. Never starts/enables any unit.

Root receives a private JSON request on stdin. Capture first; apply must carry
that exact capture plus reviewed bytes. Existing SSH keys are retained verbatim.
"""
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

LIB=Path('/usr/local/lib/teavpn/service_probe')
ROOT_UID=0
BACKUPS=Path('/var/backups/teavpn/service-probes')
AUTHORIZED=Path('/root/.ssh/authorized_keys')
EGRESS={str(LIB/name):0o644 for name in ('__init__.py','guard.py','egress.py')}
EGRESS.update({'/usr/local/sbin/teavpn-service-probe-connect':0o755,
               '/etc/teavpn/service-probe-egress.json':0o600,str(AUTHORIZED):0o600})
WORKER={str(LIB/name):0o644 for name in ('__init__.py','guard.py','profiles.py','egress.py',
    'broker.py','proxy.py','renderer.py','namespace.py','worker.py','daemon.py','diagnose.py')}
WORKER.update({'/etc/teavpn/service-probes/worker.json':0o600,
    '/etc/teavpn/service-probes/egresses.json':0o600,
    '/etc/teavpn/service-probes/ssh/known_hosts':0o600,
    '/etc/teavpn/service-probe-profiles.json':0o644,
    '/etc/systemd/system/teavpn-service-probe-worker.service':0o644})
GUARDS=('/usr/local/etc/xray/config.json','/etc/teavpn/relay-role.json',
    '/etc/teavpn/pinned-ru-gateway.json','/etc/teavpn/pinned-ru-runtime.json',
    '/etc/systemd/system/xray.service','/etc/systemd/system/teavpn-pinned-ru-gateway.service')


def metadata(path):
    path=Path(path)
    try:info=path.lstat()
    except FileNotFoundError:return None
    if not stat.S_ISREG(info.st_mode):raise ValueError('unexpected_nonregular_target')
    return {'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'size':info.st_size,
        'mode':stat.S_IMODE(info.st_mode),'uid':info.st_uid,'gid':info.st_gid}


def baseline():
    services={}
    for name in ('xray','teavpn-pinned-ru-gateway','vpntea-backend'):
        result=subprocess.run(['systemctl','show',name,'-p','MainPID','-p','ActiveState',
            '-p','ExecMainStartTimestampMonotonic'],capture_output=True,text=True,timeout=10,check=True)
        services[name]=sorted(result.stdout.splitlines())
    return {'files':{path:metadata(path) for path in GUARDS},'services':services}


def capture(role):
    allowed=EGRESS if role=='egress' else WORKER
    return {'role':role,'files':{path:metadata(path) for path in sorted(allowed)},'legacy':baseline()}


def fsync_directory(path):
    descriptor=os.open(path,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(descriptor)
    finally:os.close(descriptor)


def trusted_directory(path,created):
    path=Path(path)
    if not path.exists():
        trusted_directory(path.parent,created)
        mode=0o700 if str(path).startswith('/etc/teavpn/service-probes') else 0o755
        path.mkdir(mode=mode)
        path.chmod(mode)  # Explicit intended mode, independent of root umask077.
        created.append(path)
    info=path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=ROOT_UID or info.st_mode&0o022:
        raise ValueError('unsafe_target_parent')


def atomic_bytes(path,data,mode):
    path=Path(path)
    descriptor,temporary=tempfile.mkstemp(prefix='.probe-',dir=path.parent)
    try:
        with os.fdopen(descriptor,'wb') as stream:
            os.fchmod(stream.fileno(),mode);stream.write(data);stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,path);fsync_directory(path.parent)
    finally:
        if os.path.exists(temporary):os.unlink(temporary)


def validate_authorized_key(old,new):
    # The operator key and every existing line must survive byte-for-byte.
    pattern=(r'from="193\.106\.175\.36",restrict,no-agent-forwarding,no-port-forwarding,no-pty,'
        r'command="/usr/local/sbin/teavpn-service-probe-connect" ssh-ed25519 [A-Za-z0-9+/=]+ teavpn-monitor-[a-z0-9-]+')
    if new==old and any(re.fullmatch(pattern,line) for line in old.decode('ascii').splitlines()):
        return
    if not new.startswith(old) or (old and not old.endswith(b'\n')):
        raise ValueError('existing_authorized_keys_must_be_preserved')
    added=new[len(old):].decode('ascii').splitlines()
    if len(added)!=1 or not re.fullmatch(pattern,added[0]):
        raise ValueError('dedicated_forced_source_restricted_key_required')


def apply(request):
    role=request['role'];allowed=EGRESS if role=='egress' else WORKER
    if role not in ('egress','worker') or not re.fullmatch(r'[a-z0-9-]{8,80}',request['nonce']):
        raise ValueError('invalid_install_identity')
    if set(request['files'])!=set(allowed):raise ValueError('exact_file_bundle_required')
    expected=request['expected']
    if capture(role)!=expected:raise ValueError('install_compare_and_swap_failed')
    data={path:base64.b64decode(row['data_b64'],validate=True) for path,row in request['files'].items()}
    if any(len(body)>1_000_000 for body in data.values()):raise ValueError('payload_size_limit')
    for path,body in data.items():
        if path.endswith('.py') or path.endswith('teavpn-service-probe-connect'):compile(body,path,'exec')
        elif path.endswith('.json'):json.loads(body)
    if role=='egress':validate_authorized_key(AUTHORIZED.read_bytes() if AUTHORIZED.exists() else b'',data[str(AUTHORIZED)])
    previous={path:Path(path).read_bytes() if expected['files'][path] else None for path in allowed}
    backup=BACKUPS/request['nonce']/role
    created=[];written=[]
    trusted_directory(backup.parent,created)
    backup.mkdir(mode=0o700)  # An existing nonce is never silently reused.
    atomic_bytes(backup/'before.json',json.dumps(expected,sort_keys=True).encode(),0o600)
    for index,path in enumerate(sorted(allowed)):
        if previous[path] is not None:atomic_bytes(backup/str(index),previous[path],0o600)
    try:
        for path in sorted(allowed):
            trusted_directory(Path(path).parent,created)
            written.append(path)  # Includes replace-success/fsync-failure windows.
            atomic_bytes(path,data[path],allowed[path])
        after=capture(role)
        if after['legacy']!=expected['legacy']:raise ValueError('legacy_runtime_changed')
        for path,row in after['files'].items():
            if row['sha256']!=hashlib.sha256(data[path]).hexdigest() or row['mode']!=allowed[path] or row['uid']!=ROOT_UID:
                raise ValueError('installed_metadata_mismatch')
        atomic_bytes(backup/'installed.json',json.dumps(after,sort_keys=True).encode(),0o600)
        return {'installed':True,'role':role,'file_count':len(allowed),'legacy_unchanged':True,
            'unit_started':False,'files':after['files'],'backup':str(backup)}
    except BaseException:
        failures=[]
        for path in reversed(written):
            try:
                current=metadata(path)
                before=expected['files'][path]
                if current not in (before,None) and current['sha256']!=hashlib.sha256(data[path]).hexdigest():
                    raise ValueError('rollback_compare_and_swap_failed')
                if previous[path] is None:
                    Path(path).unlink(missing_ok=True);fsync_directory(Path(path).parent)
                else:
                    atomic_bytes(path,previous[path],before['mode']);os.chown(path,before['uid'],before['gid'])
            except BaseException:failures.append(path)
        if failures:raise RuntimeError('partial_rollback_requires_review') from None
        raise
    finally:
        for path in reversed(created):
            try:path.rmdir()
            except OSError:pass


def main():
    os.umask(0o077)
    if os.geteuid()!=0:raise ValueError('root_installer_required')
    request=json.load(sys.stdin)
    if request.get('action') not in ('capture','apply') or request.get('role') not in ('egress','worker'):
        raise ValueError('invalid_install_action')
    descriptors=[]
    try:
        for name in ('teavpn-controller.lock','teavpn-node.lock','teavpn-service-probe-install.lock'):
            descriptor=os.open('/run/lock/'+name,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
            descriptors.append(descriptor);fcntl.flock(descriptor,fcntl.LOCK_EX|fcntl.LOCK_NB)
        result=capture(request['role']) if request['action']=='capture' else apply(request)
        print(json.dumps(result),flush=True)
    finally:
        for descriptor in reversed(descriptors):os.close(descriptor)


if __name__=='__main__':main()
