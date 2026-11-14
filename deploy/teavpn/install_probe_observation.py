#!/usr/bin/env python3
"""Install a bounded, uncached owned IP observation endpoint in canonical nginx.

Static SSI substitutes nginx's socket address; no forwarded header, API proxy,
arbitrary destination or user credential participates in the response.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess

URL = '/api/pinned-ru/egress-observation'
ZONE = Path('/etc/nginx/conf.d/teavpn-probe-observation.conf')
SNIPPET = Path('/etc/nginx/snippets/teavpn-probe-observation.conf')
TEMPLATE = Path('/var/lib/teavpn-probe-observation/observation.json')
ZONE_TEXT = 'limit_req_zone $binary_remote_addr zone=teavpn_probe_observation:1m rate=30r/m;\n'
BODY = '{"exit_ip":"<!--# echo var="remote_addr" encoding="none" -->","source":"teavpn-controlled-endpoint"}\n'


def snippet(template=TEMPLATE):
    return f'''location = {URL} {{
    limit_req zone=teavpn_probe_observation burst=5 nodelay;
    limit_req_status 429;
    alias {template};
    default_type application/json;
    ssi on;
    ssi_types application/json;
    etag off;
    if_modified_since off;
    expires off;
    add_header Cache-Control "no-store" always;
    add_header X-Content-Type-Options "nosniff" always;
    access_log off;
}}
'''


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def patch_config(source):
    if str(SNIPPET) in source or URL in source:
        raise ValueError('Observation endpoint already has an owner')
    pattern = r'(?m)^([ \t]*server_name[ \t]+teavpn\.cc[ \t]*;[ \t]*\n)'
    if len(re.findall(pattern, source)) != 1:
        raise ValueError('Expected one exact canonical virtual host')
    return re.sub(pattern, lambda found: found[1] + '    include ' + str(SNIPPET) + ';\n', source)


def atomic(path, body, mode):
    pending = path.with_name(path.name + '.probe-next-' + secrets.token_hex(6))
    descriptor = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    try:
        os.fchmod(descriptor, mode)
        with os.fdopen(descriptor, 'w') as stream:
            stream.write(body); stream.flush(); os.fsync(stream.fileno())
        os.replace(pending, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try: os.fsync(directory)
        finally: os.close(directory)
    finally:
        pending.unlink(missing_ok=True)


def command(*args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise RuntimeError('Nginx observation deployment command failed: ' + args[0])
    return result


def install(config, expected):
    config = config.resolve(strict=True)
    if digest(config) != expected or config.stat().st_uid != 0:
        raise ValueError('Canonical nginx baseline changed')
    before = config.read_text(); after = patch_config(before)
    payload = {ZONE: ZONE_TEXT, SNIPPET: snippet(), TEMPLATE: BODY}
    if any(path.exists() or path.is_symlink() for path in payload):
        raise ValueError('Refusing to replace an existing endpoint file')
    if '--without-http_ssi_module' in command('nginx', '-V').stderr:
        raise ValueError('Nginx static SSI module is required')
    command('nginx', '-t')
    backup = Path('/var/backups/teavpn/probe-observation') / secrets.token_hex(12)
    backup.mkdir(parents=True, mode=0o700); backup.chmod(0o700)
    atomic(backup / 'nginx.before', before, 0o600)
    expected_after = hashlib.sha256(after.encode()).hexdigest()
    owned = {}; created_directories = []
    try:
        for path, body in payload.items():
            if not path.parent.exists():
                path.parent.mkdir(parents=True, mode=0o755); path.parent.chmod(0o755)
                created_directories.append(path.parent)
            if path.exists() or path.is_symlink(): raise ValueError('Endpoint path changed before creation')
            owned[path] = hashlib.sha256(body.encode()).hexdigest(); atomic(path, body, 0o644)
        if digest(config) != expected: raise ValueError('Canonical nginx changed while staging')
        atomic(config, after, 0o644)
        command('nginx', '-t'); command('systemctl', 'reload', 'nginx')
        report = {'passed': True, 'config': str(config), 'before': expected, 'after': expected_after,
                  'owned': {str(path): value for path, value in owned.items()}, 'backup': str(backup),
                  'url': 'https://teavpn.cc' + URL}
        atomic(backup / 'receipt.json', json.dumps(report, indent=2) + '\n', 0o600)
        return report
    except Exception:
        # Inspect all ownership before restoring or removing anything.
        if digest(config) not in (expected, expected_after) or any(path.is_symlink() or
                (path.exists() and digest(path) != value) for path, value in owned.items()):
            raise RuntimeError('Observation rollback ownership changed; operator review required')
        if digest(config) == expected_after: atomic(config, before, 0o644)
        for path in owned: path.unlink(missing_ok=True)
        for path in reversed(created_directories): path.rmdir()
        command('nginx', '-t'); command('systemctl', 'reload', 'nginx')
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=Path('/etc/nginx/sites-enabled/teavpn-ha'))
    parser.add_argument('--expected-sha256', required=True)
    args = parser.parse_args()
    if os.geteuid() != 0: raise SystemExit('Root operator required')
    if not re.fullmatch('[0-9a-f]{64}', args.expected_sha256): raise SystemExit('Expected canonical config SHA256')
    os.umask(0o077)
    with open('/run/lock/teavpn-fleet-deploy.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        print(json.dumps(install(args.config, args.expected_sha256)))
