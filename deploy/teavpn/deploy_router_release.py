#!/usr/bin/env python3
"""Add router API and a sidecar page to the CURRENT release, preserving live extras.

Run on the primary server as root. prepare probes a non-public candidate;
activate atomically switches it with rollback. No environment/unit/nginx rewrite.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

CURRENT = Path('/opt/teavpn/current')
RELEASES = Path('/opt/teavpn/releases')
STATE = Path('/var/backups/teavpn/router-deployments')
PYTHON = '/opt/teavpn/venv-3.1.0/bin/python'
ENVIRONMENT = '/var/www/vpntea/.env'
PRESERVE_CONFIGS = (Path('/etc/systemd/system/vpntea-backend.service'), Path('/etc/nginx/sites-enabled/vpntea'))
PUBLIC = 'https://vpntea.store'
PATCHED = {'api/server.py', 'api/routes/__init__.py'}


def run(args, **kwargs):
    return subprocess.run(args, check=True, capture_output=True, text=True, **kwargs)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_suffix('.new')
    temporary.write_text(json.dumps(value, indent=2) + '\n')
    temporary.chmod(0o600)
    os.replace(temporary, path)


def patch_routes(text, existing=False):
    name = 'router_devices_router'
    if name in text:
        if (existing and text.count(name) == 2
                and text.count('from .router_devices import router as router_devices_router\n') == 1
                and text.count('api_router.include_router(router_devices_router)\n') == 1):
            return text
        raise ValueError('Router API is already registered; review rather than patch twice')
    if existing:
        raise ValueError('Expected the audited existing router registration')
    anchor = 'api_router = APIRouter(prefix="/api")'
    if text.count(anchor) != 1:
        raise ValueError('Unexpected live route registration; refusing broad replacement')
    return text.replace(anchor, 'from .router_devices import router as router_devices_router\n\n' + anchor, 1) + '\napi_router.include_router(router_devices_router)\n'


def patch_startup(text, existing=False):
    if 'ensure_router_indexes' in text:
        expected = ('    from services.router_devices import ensure_indexes as ensure_router_indexes\n'
                    '    await ensure_router_indexes(db)')
        if existing and text.count('ensure_router_indexes') == 2 and text.count(expected) == 1:
            return text
        raise ValueError('Router indexes are already registered')
    if existing:
        raise ValueError('Expected the audited existing router index registration')
    anchor = "    await db.command('ping')"
    if text.count(anchor) != 1:
        raise ValueError('Unexpected live startup; refusing broad replacement')
    return text.replace(anchor, anchor + '\n    from services.router_devices import ensure_indexes as ensure_router_indexes\n    await ensure_router_indexes(db)', 1)


def tree_hashes(root):
    return {str(path.relative_to(root)): sha(path) for path in sorted(root.rglob('*'))
            if path.is_file() and not path.is_symlink() and '__pycache__' not in path.parts and path.suffix != '.pyc'}


def unchanged(old, new, allowed=PATCHED):
    for relative, digest in old.items():
        if relative not in allowed and new.get(relative) != digest:
            raise RuntimeError('Existing release file changed: ' + relative)


def contained_destination(root, relative):
    root = Path(root).resolve(strict=True)
    path = root / relative
    if Path(relative).is_absolute() or '..' in Path(relative).parts:
        raise ValueError('Destination must stay inside the candidate')
    for entry in (path, *path.parents):
        if entry == root:
            break
        if entry.is_symlink():
            raise ValueError('Refusing a symlink in a candidate destination: ' + relative)
    if root not in path.resolve().parents:
        raise ValueError('Destination escapes candidate release')
    return path


def request(base, path, method='GET', body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={'Content-Type': 'application/json', 'Accept': 'application/json'})
    try:
        response = urllib.request.urlopen(req, timeout=15)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        # HTTPMessage preserves case-insensitive lookup; dict() would lose it
        # when Uvicorn emits lower-case cache-control on the wire.
        return response.status, response.read(2_000_000), response.headers


def wait_health(base):
    for _ in range(30):
        try:
            status, body, _ = request(base, '/api/health')
            if status == 200 and json.loads(body).get('database') == 'connected':
                return
        except (OSError, ValueError):
            pass
        time.sleep(1)
    raise RuntimeError('API readiness failed: ' + base)


def check_api(base):
    wait_health(base)
    checks = [('/api/router/v1/state', 'GET', None),
              ('/api/router/v1/config?country=NL', 'GET', None),
              ('/api/router/v1/account/clients', 'GET', None),
              ('/api/router/v1/account/devices', 'GET', None),
              ('/api/router/v1/device', 'DELETE', None),
              ('/api/router/v1/pair/approve', 'POST', {'user_code': '0000-0000'}),
              ('/api/admin/xray/domains/summary', 'GET', None)]
    for path, method, body in checks:
        status, _, headers = request(base, path, method, body)
        if status != 401:
            raise RuntimeError('Authentication regression: ' + path + ' status ' + str(status))
        if '/router/v1/' in path and headers.get('Cache-Control', '').lower() != 'no-store':
            raise RuntimeError('Private router endpoint lacks no-store: ' + path)
    return len(checks)


def switch(target):
    temporary = CURRENT.with_name('current-router-next')
    temporary.unlink(missing_ok=True)
    temporary.symlink_to(target)
    os.replace(temporary, CURRENT)


def state_file(tag):
    if not re.fullmatch(r'3\.1\.0-router-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{4}', tag):
        raise ValueError('Invalid router deployment tag')
    return STATE / (tag + '.json')


def prepare(payload, expected, update_router=False):
    previous = CURRENT.resolve(strict=True)
    if previous != Path(expected).resolve(strict=True):
        raise RuntimeError('Active release changed; audit the current release first')
    payload = Path(payload).resolve(strict=True)
    required = ['api/routes/router_devices.py', 'api/services/router_devices.py', 'web/router/activate/index.html', 'operators/router_test_access.py']
    if not all((payload / name).is_file() for name in required):
        raise ValueError('Incomplete router payload')
    allowed_prefixes = ('api/routes/router_devices.py', 'api/services/router_devices.py', 'web/router/activate/', 'operators/router_test_access.py')
    inputs = tree_hashes(payload)
    if any(not any(p.startswith(prefix) if prefix.endswith('/') else p == prefix for prefix in allowed_prefixes) for p in inputs):
        raise ValueError('Payload contains files outside the router change')
    if any(path.is_symlink() for path in payload.rglob('*')):
        raise ValueError('Payload symlinks are not accepted')
    tag = '3.1.0-router-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(2)
    target = RELEASES / tag
    configs = {str(p): sha(p) for p in PRESERVE_CONFIGS}
    original = tree_hashes(previous)
    shutil.copytree(previous, target, symlinks=True, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for relative in {*inputs, *PATCHED}:
        contained_destination(target, relative)
    for relative in inputs:
        destination = contained_destination(target, relative)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not relative.startswith('operators/'):
            directory = destination.parent
            while directory != target:
                directory.chmod(0o755)
                directory = directory.parent
        shutil.copyfile(payload / relative, destination)
        destination.chmod(0o600 if relative.startswith('operators/') else 0o644)
    for relative, patch in [('api/routes/__init__.py', patch_routes), ('api/server.py', patch_startup)]:
        path = contained_destination(target, relative)
        path.write_text(patch(path.read_text(), existing=update_router))
        path.chmod(0o644)
    (target / 'operators').chmod(0o700)
    run([PYTHON, '-m', 'compileall', '-q', str(target / 'api')], env={**os.environ, 'PYTHONPYCACHEPREFIX': '/tmp/teavpn-router-compile'})
    unchanged(original, tree_hashes(target), allowed=PATCHED | set(inputs))
    unit = 'teavpn-router-candidate-' + tag.rsplit('-', 1)[1]
    metadata = {'tag': tag, 'previous': str(previous), 'target': str(target), 'configs': configs,
                'original_files': original, 'payload_files': inputs, 'staged_files': tree_hashes(target), 'status': 'preparing'}
    write_json(state_file(tag), metadata)
    run(['systemd-run', '--unit=' + unit, '--property=User=teavpn-api', '--property=Group=teavpn-api',
         '--property=WorkingDirectory=' + str(target / 'api'), '--property=EnvironmentFile=' + ENVIRONMENT,
         '--property=PrivateTmp=true', '--setenv=TEAVPN_BACKGROUND_JOBS=false', '--setenv=PYTHONDONTWRITEBYTECODE=1',
         PYTHON, '-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', '18001', '--no-access-log'])
    try:
        metadata['candidate_security_checks'] = check_api('http://127.0.0.1:18001')
        metadata['status'] = 'candidate_passed'
        write_json(state_file(tag), metadata)
    finally:
        subprocess.run(['systemctl', 'stop', unit], capture_output=True)
    print(json.dumps({'tag': tag, 'candidate_passed': True, 'security_checks': metadata['candidate_security_checks'],
                      'previous_release_preserved': True, 'live_config_unchanged': True}))


def verify_state(metadata):
    for name, digest in metadata['configs'].items():
        if sha(Path(name)) != digest:
            raise RuntimeError('Live systemd/nginx configuration changed; re-audit before activation')
    target = Path(metadata['target'])
    if tree_hashes(target) != metadata['staged_files']:
        raise RuntimeError('Staged release changed after its candidate checks')
    unchanged(metadata['original_files'], tree_hashes(target), allowed=PATCHED | set(metadata['payload_files']))
    for relative, digest in metadata['payload_files'].items():
        if sha(target / relative) != digest:
            raise RuntimeError('Staged payload changed: ' + relative)
    return target


def activate(tag):
    file = state_file(tag)
    metadata = json.loads(file.read_text())
    if metadata['status'] != 'candidate_passed':
        raise RuntimeError('Candidate has not passed its checks')
    if CURRENT.resolve(strict=True) != Path(metadata['previous']):
        raise RuntimeError('Active release changed after candidate preparation')
    target = verify_state(metadata)
    try:
        switch(target)
        run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        check_api('http://127.0.0.1:8001')
        check_api(PUBLIC)
        status, html, _ = request(PUBLIC, '/router/activate/')
        if status != 200 or b'/router/activate/assets/activation-' not in html:
            raise RuntimeError('Activation page was not served')
        for asset in (target / 'web/router/activate/assets').iterdir():
            if asset.is_file():
                status, body, _ = request(PUBLIC, '/router/activate/assets/' + asset.name)
                if status != 200 or hashlib.sha256(body).hexdigest() != sha(asset):
                    raise RuntimeError('Activation asset was not served correctly')
        verify_state(metadata)
        metadata['status'] = 'active'
        metadata['activated_at'] = datetime.now(timezone.utc).isoformat()
        write_json(file, metadata)
        print(json.dumps({'tag': tag, 'active': True, 'public_api_healthy': True, 'activation_page_live': True,
                          'old_site_preserved': True, 'rollback_record': str(file)}))
    except Exception:
        switch(Path(metadata['previous']))
        run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        wait_health('http://127.0.0.1:8001')
        metadata['status'] = 'rolled_back'
        write_json(file, metadata)
        raise RuntimeError('Router deployment failed; previous release restored') from None


def rollback(tag):
    file = state_file(tag)
    metadata = json.loads(file.read_text())
    if CURRENT.resolve(strict=True) != Path(metadata['target']):
        raise RuntimeError('Refusing to replace a different active release')
    switch(Path(metadata['previous']))
    run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
    wait_health('http://127.0.0.1:8001')
    metadata['status'] = 'rolled_back'
    write_json(file, metadata)
    print(json.dumps({'rolled_back': True, 'tag': tag}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    command = sub.add_parser('prepare')
    command.add_argument('--payload', required=True)
    command.add_argument('--expected-current', required=True)
    command.add_argument('--update-router', action='store_true', help='Require and preserve the exact previously installed router registration')
    for action in ('activate', 'rollback'):
        command = sub.add_parser(action)
        command.add_argument('tag')
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit('This operator deployment tool requires root on the primary server')
    os.umask(0o077)
    with open('/run/lock/teavpn-router-deploy.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.action == 'prepare':
            prepare(args.payload, args.expected_current, args.update_router)
        elif args.action == 'activate':
            activate(args.tag)
        else:
            rollback(args.tag)


if __name__ == '__main__':
    main()
