#!/usr/bin/env python3
"""Forced-command receiver: validate approved certificate bundles, then reload nginx."""
import base64
import fcntl
import json
import os
import stat
import subprocess
import sys
import tempfile
import ssl
from datetime import datetime, timezone
from pathlib import Path

MOBILE_MANIFEST = Path('/etc/teavpn/mobile-entries.json')
TLS_DIR = Path('/etc/teavpn/tls')


def command(args):
    return subprocess.run(args, capture_output=True, timeout=15, check=True).stdout


def verify_hostname(cert, hostname):
    # OpenSSL exits successfully even when -checkhost reports a mismatch.
    result=command(['openssl','x509','-in',str(cert),'-noout','-checkhost',hostname])
    if result.strip()!=('Hostname '+hostname+' does match certificate').encode():
        raise ValueError('Certificate hostname mismatch')


def _manifest_identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def refresh_mobile_manifest(domains):
    """Refresh dates only; availability flags remain the operator's decision."""
    if 'teavpn.cc' not in domains:
        return 0
    try:
        fd = os.open(MOBILE_MANIFEST, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return 0
    with os.fdopen(fd) as stream:
        info = os.fstat(stream.fileno())
        if info.st_uid != 0 or not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o022:
            raise ValueError('Invalid mobile manifest ownership or permissions')
        config = json.load(stream)
    if (not isinstance(config, dict) or config.get('schema_version') != 1
            or not isinstance(config.get('enabled'), bool) or not isinstance(config.get('entries'), list)):
        raise ValueError('Invalid mobile manifest schema')
    for entry in config['entries']:
        if (not isinstance(entry, dict) or not isinstance(entry.get('server_name'), str)
                or not isinstance(entry.get('enabled'), bool) or not isinstance(entry.get('ready'), bool)):
            raise ValueError('Invalid mobile manifest entry')
    output = command(['openssl', 'x509', '-in', str(TLS_DIR/'teavpn.cc'/'fullchain.pem'), '-noout', '-enddate']).decode('ascii').strip()
    if not output.startswith('notAfter='):
        raise ValueError('Invalid installed certificate expiry')
    expires = datetime.fromtimestamp(ssl.cert_time_to_seconds(output[len('notAfter='):]), timezone.utc).isoformat()
    changed = 0
    for entry in config['entries']:
        if entry['server_name'] == 'teavpn.cc' and entry.get('certificate_expires_at') != expires:
            entry['certificate_expires_at'] = expires
            changed += 1
    if not changed:
        return 0
    fd, temporary = tempfile.mkstemp(dir=MOBILE_MANIFEST.parent, prefix='.mobile-cert-', suffix='.json')
    try:
        # Public profile metadata may intentionally be readable by the API.
        # Preserve its group and access mode; certificate keys remain 0600.
        os.fchown(fd, -1, info.st_gid)
        os.fchmod(fd, stat.S_IMODE(info.st_mode))
        with os.fdopen(fd, 'w') as stream:
            json.dump(config, stream, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        if _manifest_identity(MOBILE_MANIFEST.lstat()) != _manifest_identity(info):
            raise ValueError('Mobile manifest changed during certificate renewal')
        os.replace(temporary, MOBILE_MANIFEST)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return changed


def main():
    os.umask(0o077)
    allowed = set(sys.argv[1].split(','))
    if not allowed <= {'teavpn.cc','vpn-free.org','vpntea.store'}: raise ValueError('Invalid scope')
    raw = sys.stdin.buffer.read(1048577)
    if len(raw)>1048576: raise ValueError('Oversized bundle')
    bundles = json.loads(raw)
    if set(bundles) != allowed: raise ValueError('Invalid domain set')
    lock_fd=os.open('/run/lock/teavpn-tls.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    info=os.fstat(lock_fd)
    if info.st_uid!=0 or not stat.S_ISREG(info.st_mode):
        os.close(lock_fd);raise ValueError('Invalid TLS lock')
    with os.fdopen(lock_fd,'w') as lock, tempfile.TemporaryDirectory() as temp:
        fcntl.flock(lock, fcntl.LOCK_EX)
        staged = []
        for domain, bundle in bundles.items():
            cert=Path(temp)/(domain+'.cert');key=Path(temp)/(domain+'.key')
            cert.write_bytes(base64.b64decode(bundle['fullchain'],validate=True))
            key.write_bytes(base64.b64decode(bundle['privkey'],validate=True))
            verify_hostname(cert,domain)
            verify_hostname(cert,'www.'+domain)
            command(['openssl','x509','-in',str(cert),'-noout','-checkend','86400'])
            a=command(['openssl','x509','-in',str(cert),'-pubkey','-noout'])
            b=command(['openssl','pkey','-in',str(key),'-pubout'])
            if a!=b:raise ValueError('Certificate key mismatch')
            staged.extend([(TLS_DIR/domain/'fullchain.pem',cert.read_bytes()),
                           (TLS_DIR/domain/'privkey.pem',key.read_bytes())])
        for path,_ in staged:path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        previous={p:p.read_bytes() if p.exists() else None for p,_ in staged}
        try:
            for path,data in staged:
                new=path.with_suffix('.renewed');new.write_bytes(data);new.chmod(0o600);os.replace(new,path)
            command(['nginx','-t']);command(['systemctl','reload','nginx'])
        except Exception:
            for path,data in previous.items():
                if data is None:path.unlink(missing_ok=True)
                else:path.write_bytes(data);path.chmod(0o600)
            command(['nginx','-t']);command(['systemctl','reload','nginx']);raise
        status = {'installed':sorted(allowed)}
        try:
            status['mobile_manifest_updated'] = refresh_mobile_manifest(allowed)
        except Exception as error:
            # Certificate delivery has succeeded. Keep a malformed/insecure
            # manifest untouched and expose the failure without undoing renewal.
            status['mobile_manifest_error'] = type(error).__name__
        print(json.dumps(status))
        if '--no-relay' not in sys.argv[2:] and Path('/etc/teavpn/tls-distribution.json').exists():
            command(['systemctl','start','--no-block','teavpn-tls-replicate.service'])


if __name__=='__main__':main()
