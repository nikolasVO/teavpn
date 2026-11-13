#!/usr/bin/env python3
"""Install a dedicated policy signer on an API host without enrolling users.

The supplied key is never printed. This prepares a systemd drop-in; an explicit
subsequent checked API deployment starts the service with that environment.
Existing signing identities cannot be replaced by this command.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import tempfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


def install(source, key_id, expected_public_sha256):
    if os.geteuid() != 0 or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', key_id):
        raise ValueError('Root and an explicit key id required')
    descriptor = os.open(source, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size > 16384:
            raise ValueError('A private regular key file is required')
        raw = stream.read()
    key = serialization.load_pem_private_key(raw, password=None)
    if not isinstance(key, rsa.RSAPrivateKey) or key.key_size < 3072:
        raise ValueError('RSA >=3072 policy signing key required')
    public = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    fingerprint = hashlib.sha256(public).hexdigest()
    if fingerprint != expected_public_sha256:
        raise ValueError('Signer does not match the reviewed client trust anchor')
    account = pwd.getpwnam('teavpn-api')
    folder = Path('/etc/teavpn/policy-signing')
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError('Unsafe signing directory')
    os.chown(folder, account.pw_uid, account.pw_gid); folder.chmod(0o700)
    target = folder/(key_id+'.pem')
    if target.exists() or target.is_symlink():
        if target.is_symlink() or target.read_bytes() != raw:
            raise ValueError('Existing signing identity must not be overwritten')
    else:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            os.fchown(stream.fileno(), account.pw_uid, account.pw_gid)
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    if target.stat().st_uid != account.pw_uid or stat.S_IMODE(target.stat().st_mode) != 0o600:
        raise ValueError('Signer ownership or permissions mismatch')
    directory = Path('/etc/systemd/system/vpntea-backend.service.d')
    directory.mkdir(mode=0o755, exist_ok=True)
    drop_in = directory/'pinned-ru-signer.conf'
    content = ('[Service]\nEnvironment=TEAVPN_PINNED_RU_SIGNING_KEY_FILE='+str(target)+
               '\nEnvironment=TEAVPN_PINNED_RU_KEY_ID='+key_id+'\n').encode()
    if drop_in.exists() and drop_in.read_bytes() != content:
        raise ValueError('Review the existing policy signing environment before replacing it')
    fd, temporary = tempfile.mkstemp(dir=directory, prefix='.pinned-ru-')
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content); stream.flush(); os.fsync(stream.fileno()); os.fchmod(stream.fileno(), 0o644)
        os.replace(temporary, drop_in)
    finally:
        Path(temporary).unlink(missing_ok=True)
    subprocess.run(['systemctl', 'daemon-reload'], check=True, capture_output=True, timeout=15)
    return {'prepared': True, 'key_id': key_id, 'public_sha256': fingerprint,
            'service_restarted': False, 'accounts_enrolled': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--key-file', type=Path, required=True)
    parser.add_argument('--key-id', required=True)
    parser.add_argument('--public-sha256', required=True)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(install(args.key_file, args.key_id, args.public_sha256)))
    except Exception as error:
        print(json.dumps({'prepared': False, 'error': type(error).__name__}))
        raise SystemExit(1)
