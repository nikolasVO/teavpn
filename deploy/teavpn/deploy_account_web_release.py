#!/usr/bin/env python3
"""Stage the shared customer website and Google API, retaining the live admin SPA.

Run on the primary with the existing router/fleet/mobile deployment helpers.
The manifest binds the audited API, index and nginx baselines to the payload.
prepare runs a private candidate; activate checks public routes with rollback.
"""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import urllib.error
import urllib.request

from deploy_router_release import (CURRENT, RELEASES, PYTHON, ENVIRONMENT, PUBLIC,
    run, sha, write_json, tree_hashes, unchanged, contained_destination, request, wait_health, switch)
from deploy_mobile_account_release import check_api
from deploy_customer_identity_release import symlinks
from deploy_terminal_site import ALLOWED, MARKER

API = {'api/routes/google_auth.py', 'api/services/google_auth.py', 'api/routes/__init__.py', 'api/server.py'}
NEW = {'api/routes/google_auth.py', 'api/services/google_auth.py'}
NGINX = Path('/etc/nginx/sites-enabled/vpntea')
STATE = Path('/var/backups/teavpn/account-web-deployments')
PORT = 18010


def patch_routes(value):
    anchor = 'from .auth import router as auth_router\n'
    if value.count(anchor) != 1 or 'google_auth_router' in value:
        raise ValueError('Unexpected live auth registration')
    return value.replace(anchor, anchor + 'from .google_auth import router as google_auth_router\n', 1) + '\napi_router.include_router(google_auth_router)\n'


def patch_startup(value):
    anchor = '    await ensure_mobile_account_indexes(db)'
    if value.count(anchor) != 1 or 'ensure_google_auth_indexes' in value:
        raise ValueError('Unexpected live auth startup')
    return value.replace(anchor, anchor + '\n    from services.google_auth import ensure_indexes as ensure_google_auth_indexes\n    await ensure_google_auth_indexes(db)', 1)


def patch_nginx(value):
    for route in ('/admin', '/admin/'):
        old = 'location = ' + route + ' { add_header Cache-Control "no-cache" always; try_files /index.html =404; }'
        if value.count(old) != 1:
            raise ValueError('Unexpected admin SPA routing')
        value = value.replace(old, old.replace('/index.html', '/legacy/index.html'), 1)
    anchor = '    location / { add_header Cache-Control "no-cache" always; try_files $uri $uri/ /index.html; }'
    if value.count(anchor) != 1 or '/legacy/' in value.replace('/legacy/index.html', ''):
        raise ValueError('Unexpected SPA fallback')
    addition = ('    location /admin/ { add_header Cache-Control "no-cache" always; try_files $uri $uri/ /legacy/index.html; }\n'
        '    location ~ ^/(club|cards|stats|invitations|referral|join|gift|gifts|privacy)(/|$) { add_header Cache-Control "no-cache" always; try_files /legacy/index.html =404; }\n'
        '    location ~ ^/payment/(callback|success)(/|$) { add_header Cache-Control "no-cache" always; try_files /legacy/index.html =404; }\n'
        '    location = /index.html { add_header Cache-Control "no-cache" always; }\n')
    return value.replace(anchor, addition + anchor, 1)


def state_file(tag):
    if not re.fullmatch(r'3\.1\.0-account-web-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{4}', tag):
        raise ValueError('Invalid deployment tag')
    return STATE / (tag + '.json')


def validate_payload(payload, previous):
    if any(p.is_symlink() or not (p.is_file() or p.is_dir()) for p in payload.rglob('*')):
        raise ValueError('Unexpected payload entry')
    manifest = json.loads((payload / 'manifest.json').read_text())
    inputs = tree_hashes(payload)
    inputs.pop('manifest.json')
    if manifest.get('schema') != 1 or manifest.get('payload') != inputs:
        raise ValueError('Payload differs from reviewed manifest')
    if set(manifest['baseline']) != API | {'web/index.html'} or manifest['nginx'] != sha(NGINX):
        raise ValueError('Audited baseline differs')
    for name, digest in manifest['baseline'].items():
        path = contained_destination(previous, name)
        if (digest is None and (name not in NEW or path.exists())) or (digest is not None and (not path.is_file() or sha(path) != digest)):
            raise ValueError('Live file differs: ' + name)
    if not API <= inputs.keys() or 'web/index.html' not in inputs:
        raise ValueError('Missing application entry')
    marker = False
    for name in inputs:
        if name in API:
            continue
        path = Path(name)
        if (not name.startswith('web/') or any(p.startswith('.') for p in path.parts)
                or path.suffix not in ALLOWED or 'ACCESS' in path.name.upper()
                or name.startswith(('web/admin/', 'web/legacy/', 'web/router/', 'web/router-tools/', 'web/mobile-auth/'))):
            raise ValueError('Unexpected public file: ' + name)
        if name.startswith('web/assets/') and (previous / name).exists() and sha(previous / name) != inputs[name]:
            raise ValueError('Refusing to replace legacy asset')
        marker = marker or path.suffix == '.js' and MARKER in (payload / name).read_bytes()
    if not marker:
        raise ValueError('Missing production same-origin marker')
    if (payload / 'api/routes/__init__.py').read_text() != patch_routes((previous / 'api/routes/__init__.py').read_text()):
        raise ValueError('Registration contains an unrelated change')
    if (payload / 'api/server.py').read_text() != patch_startup((previous / 'api/server.py').read_text()):
        raise ValueError('Startup contains an unrelated change')
    return inputs


def google_checks(base):
    status, body, headers = request(base, '/api/auth/providers')
    if status != 200 or json.loads(body) != {'telegram': {'enabled': True}, 'google': {'enabled': False}} or headers.get('Cache-Control') != 'no-store':
        raise RuntimeError('Provider availability differs from reviewed configuration')
    status, _, headers = request(base, '/api/auth/google/link')
    if status != 401 or headers.get('Cache-Control') != 'no-store':
        raise RuntimeError('Google link lacks session protection')
    for origin, expected in [('https://vpn-free.org', 503), ('https://vpntea.store', 503), ('https://untrusted.invalid', 403)]:
        req = urllib.request.Request(base + '/api/auth/google/start', data=json.dumps({'code_challenge': 'A' * 43}).encode(),
            headers={'Content-Type': 'application/json', 'Origin': origin})
        try:
            response = urllib.request.urlopen(req, timeout=15)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            if response.status != expected or response.headers.get('Cache-Control') != 'no-store':
                raise RuntimeError('Google configuration or origin protection failed')
    return 5


def verify(meta):
    if CURRENT.resolve() != Path(meta['previous']):
        raise RuntimeError('Active release changed')
    for name, digest in meta['configs'].items():
        if sha(Path(name)) != digest:
            raise RuntimeError('Live configuration changed')
    for location, hashes, links in [('previous', 'original', 'symlinks'), ('target', 'staged', 'symlinks')]:
        if tree_hashes(Path(meta[location])) != meta[hashes] or symlinks(Path(meta[location])) != meta[links]:
            raise RuntimeError('Reviewed release changed')


def preserve_legacy(target):
    legacy = contained_destination(target, 'web/legacy/index.html')
    if legacy.exists():
        raise RuntimeError('Legacy SPA already exists; re-audit baseline')
    legacy.parent.mkdir(mode=0o755)
    # The operator runs under umask 077; nginx must still traverse this public directory.
    legacy.parent.chmod(0o755)
    shutil.copyfile(target / 'web/index.html', legacy)
    legacy.chmod(0o644)


def prepare(payload, expected):
    previous = CURRENT.resolve(strict=True)
    if previous != Path(expected).resolve(strict=True):
        raise RuntimeError('Active release changed before preparation')
    payload = Path(payload).resolve(strict=True)
    inputs = validate_payload(payload, previous)
    with socket.socket() as check:
        check.bind(('127.0.0.1', PORT))
    tag = '3.1.0-account-web-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(2)
    target = RELEASES / tag
    old_nginx = NGINX.read_text()
    new_nginx = patch_nginx(old_nginx)
    original = tree_hashes(previous)
    shutil.copytree(previous, target, symlinks=True, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    preserve_legacy(target)
    for name in inputs:
        dest = contained_destination(target, name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        directory = dest.parent
        while directory != target:
            directory.chmod(0o755)
            directory = directory.parent
        shutil.copyfile(payload / name, dest)
        dest.chmod(0o644)
    unchanged(original, tree_hashes(target), allowed=set(inputs))
    run([PYTHON, '-m', 'compileall', '-q', str(target / 'api')], env={**os.environ, 'PYTHONPYCACHEPREFIX': '/tmp/teavpn-account-web-compile'})
    meta = {'tag': tag, 'previous': str(previous), 'target': str(target), 'original': original,
        'staged': tree_hashes(target), 'symlinks': symlinks(previous), 'payload': inputs,
        'configs': {str(p): sha(p) for p in (NGINX, Path(ENVIRONMENT), Path('/etc/systemd/system/vpntea-backend.service'))},
        'nginx_before': old_nginx, 'nginx_after': new_nginx, 'status': 'preparing'}
    verify(meta)
    write_json(state_file(tag), meta)
    unit = 'teavpn-account-web-candidate-' + tag.rsplit('-', 1)[1]
    try:
        run(['systemd-run', '--unit=' + unit, '--property=User=teavpn-api', '--property=Group=teavpn-api',
            '--property=WorkingDirectory=' + str(target / 'api'), '--property=EnvironmentFile=' + ENVIRONMENT,
            '--property=PrivateTmp=true', '--setenv=TEAVPN_BACKGROUND_JOBS=false', '--setenv=PYTHONDONTWRITEBYTECODE=1',
            PYTHON, '-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', str(PORT), '--no-access-log'])
        base = 'http://127.0.0.1:' + str(PORT)
        meta['checks'] = check_api(base) + google_checks(base)
        verify(meta)
        meta['status'] = 'candidate_passed'
        write_json(state_file(tag), meta)
    finally:
        subprocess.run(['systemctl', 'stop', unit], capture_output=True, timeout=30)
    print(json.dumps({'tag': tag, 'candidate_passed': True, 'checks': meta['checks']}))


def write_nginx(value):
    destination = NGINX.resolve(strict=True)
    temporary = destination.with_suffix('.account-web-next')
    temporary.write_text(value)
    temporary.chmod(0o644)
    os.replace(temporary, destination)


def web_checks(meta):
    target = Path(meta['target'])
    cases = {route: 'web/index.html' for route in ('/', '/login', '/tg', '/dashboard', '/dashboard/settings')}
    cases.update({route: 'web/legacy/index.html' for route in ('/admin', '/admin/', '/admin/login', '/admin/users', '/club', '/payment/callback')})
    cases.update({'/admin/routers': 'web/admin/routers/index.html', '/router/activate/': 'web/router/activate/index.html'})
    html = (target / 'web/index.html').read_text()
    for asset in re.findall(r'(?:src|href)="(/static/[^"?]+)"', html):
        cases[asset] = 'web' + asset
    for route, relative in cases.items():
        status, body, _ = request(PUBLIC, route)
        if status != 200 or hashlib.sha256(body).hexdigest() != sha(target / relative):
            raise RuntimeError('Public page mismatch: ' + route)
    return len(cases)


def restore(meta):
    try:
        if tree_hashes(Path(meta['previous'])) != meta['original']:
            raise RuntimeError('Rollback release changed')
        write_nginx(meta['nginx_before'])
        switch(Path(meta['previous']))
        run(['nginx', '-t'])
        run(['systemctl', 'reload', 'nginx'], timeout=30)
        run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        wait_health('http://127.0.0.1:8001')
        meta['status'] = 'rolled_back'
    except Exception:
        meta['status'] = 'rollback_unconfirmed'
        raise RuntimeError('Account web rollback NOT confirmed') from None
    finally:
        write_json(state_file(meta['tag']), meta)


def activate(tag):
    meta = json.loads(state_file(tag).read_text())
    if meta['status'] != 'candidate_passed':
        raise RuntimeError('Candidate has not passed')
    verify(meta)
    try:
        switch(Path(meta['target']))
        write_nginx(meta['nginx_after'])
        run(['nginx', '-t'])
        run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        wait_health('http://127.0.0.1:8001')
        run(['systemctl', 'reload', 'nginx'], timeout=30)
        meta['public_checks'] = check_api(PUBLIC) + google_checks(PUBLIC) + web_checks(meta)
        meta.update(status='active', activated_at=datetime.now(timezone.utc).isoformat())
        write_json(state_file(tag), meta)
    except Exception as error:
        meta['failure_type'] = type(error).__name__
        if isinstance(error, RuntimeError):
            meta['failure'] = str(error)
        restore(meta)
        print(json.dumps({'failure_type': meta['failure_type'], 'failure': meta.get('failure', 'See private deployment diagnostics')}))
        raise RuntimeError('Activation failed; previous website and API restored') from None
    print(json.dumps({'tag': tag, 'active': True, 'public_checks': meta['public_checks'], 'admin_preserved': True}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    prepare_cmd = sub.add_parser('prepare')
    prepare_cmd.add_argument('--payload', required=True)
    prepare_cmd.add_argument('--expected-current', required=True)
    for action in ('activate', 'rollback'):
        sub.add_parser(action).add_argument('tag')
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit('Run as root on primary')
    os.umask(0o077)
    with open('/run/lock/teavpn-fleet-deploy.lock', 'a') as lock, open('/run/lock/teavpn-router-deploy.lock', 'a') as other:
        fcntl.flock(lock, fcntl.LOCK_EX)
        fcntl.flock(other, fcntl.LOCK_EX)
        if args.action == 'prepare':
            prepare(args.payload, args.expected_current)
        elif args.action == 'activate':
            activate(args.tag)
        else:
            meta = json.loads(state_file(args.tag).read_text())
            if CURRENT.resolve() != Path(meta['target']):
                raise RuntimeError('Refusing to roll back another release')
            restore(meta)
            print(json.dumps({'tag': args.tag, 'rolled_back': True}))


if __name__ == '__main__':
    main()
