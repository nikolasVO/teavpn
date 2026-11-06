#!/usr/bin/env python3
"""Stage native account APIs and an additive Telegram bridge on the primary.

The current SPA, router APIs, billing code and configuration are preserved.
Keep the three existing router deployment helpers beside this file.
"""
import argparse
import ast
import base64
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
import urllib.parse
import urllib.request

from deploy_router_release import (CURRENT, RELEASES, PYTHON, ENVIRONMENT, PUBLIC,
    PRESERVE_CONFIGS, run, sha, write_json, tree_hashes, unchanged,
    contained_destination, request, wait_health, switch)
from deploy_router_control_release import check_api as check_owner_api
from deploy_fleet_release import check_admin_routes

STATE = Path('/var/backups/teavpn/mobile-account-deployments')
PATCHED = {'api/routes/__init__.py', 'api/server.py', 'web/index.html'}
REQUIRED = {'api/routes/mobile_account.py', 'api/services/mobile_account.py', 'api/core/dependencies.py'}
BRIDGE = re.compile(r'web/mobile-auth/bridge-([0-9a-f]{16})\.js')
PORT = 18007


def merge_dependencies(original, reviewed):
    """Change only session validation; preserve every other live dependency."""
    def function(value):
        nodes = [node for node in ast.parse(value).body
                 if isinstance(node, ast.AsyncFunctionDef) and node.name == 'get_current_user']
        if len(nodes) != 1 or nodes[0].decorator_list:
            raise ValueError('Expected one undecorated current-user dependency')
        return nodes[0]
    old, new = function(original), function(reviewed)
    lines = original.splitlines(keepends=True)
    replacement = reviewed.splitlines(keepends=True)[new.lineno - 1:new.end_lineno]
    merged = ''.join(lines[:old.lineno - 1] + replacement + lines[old.end_lineno:])
    before, after = ast.parse(original), ast.parse(merged)
    for module in (before, after):
        module.body = [node for node in module.body if not (
            isinstance(node, ast.AsyncFunctionDef) and node.name == 'get_current_user')]
    if ast.dump(before) != ast.dump(after) or ast.dump(function(merged)) != ast.dump(new):
        raise ValueError('Native session patch changes unrelated dependencies')
    return merged


def patch_routes(value):
    imported = 'from .mobile_account import router as mobile_account_router\n'
    included = 'api_router.include_router(mobile_account_router)\n'
    if 'mobile_account_router' in value:
        if value.count(imported) == value.count(included) == 1 and value.count('mobile_account_router') == 2:
            return value
        raise ValueError('Unexpected native account registration')
    anchor = 'from .router_control import router as router_control_router\n'
    if value.count(anchor) != 1 or value.count('api_router.include_router(router_control_router)') != 1:
        raise ValueError('Expected audited owner router registration')
    return value.replace(anchor, anchor + imported, 1) + '\n' + included


def patch_startup(value):
    addition = ('    from services.mobile_account import ensure_indexes as ensure_mobile_account_indexes\n'
                '    await ensure_mobile_account_indexes(db)')
    if 'ensure_mobile_account_indexes' in value:
        if value.count(addition) == 1 and value.count('ensure_mobile_account_indexes') == 2:
            return value
        raise ValueError('Unexpected native account startup')
    anchor = '    await ensure_router_control_indexes(db)'
    if value.count(anchor) != 1:
        raise ValueError('Expected audited owner router startup')
    return value.replace(anchor, anchor + '\n' + addition, 1)


def patch_navigation(value, relative):
    match = BRIDGE.fullmatch(relative)
    if not match:
        raise ValueError('Invalid native bridge asset path')
    tag = '<script defer src="/' + relative.removeprefix('web/') + '" data-teavpn-mobile-auth></script>'
    existing = r'<script defer src="/mobile-auth/bridge-[0-9a-f]{16}\.js" data-teavpn-mobile-auth></script>'
    if 'data-teavpn-mobile-auth' in value:
        if len(re.findall(existing, value)) != 1:
            raise ValueError('Unexpected existing native bridge insertion')
        return re.sub(existing, lambda _: tag, value)
    if value.count('</body>') != 1:
        raise ValueError('Expected a single existing SPA body')
    return value.replace('</body>', tag + '\n</body>', 1)


def state_file(tag):
    if not re.fullmatch(r'3\.1\.0-mobile-account-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{4}', tag):
        raise ValueError('Invalid native account deployment tag')
    return STATE / (tag + '.json')


def validate_payload(payload):
    if any(path.is_symlink() for path in payload.rglob('*')):
        raise ValueError('Payload symlinks are forbidden')
    inputs = tree_hashes(payload)
    assets = [name for name in inputs if BRIDGE.fullmatch(name)]
    if len(assets) != 1 or inputs.keys() != REQUIRED | set(assets):
        raise ValueError('Unexpected native account payload')
    if BRIDGE.fullmatch(assets[0]).group(1) != inputs[assets[0]][:16]:
        raise ValueError('Bridge asset does not match its content fingerprint')
    return inputs, assets[0]


def check_api(base):
    count = check_owner_api(base)
    for path, method, body in (
        ('/api/mobile/v1/account', 'GET', None),
        ('/api/mobile/v1/vpn/config', 'POST', {}),
        ('/api/mobile/v1/devices/probe', 'DELETE', None),
        ('/api/mobile/v1/devices/heartbeat', 'POST', {}),
    ):
        status, _, headers = request(base, path, method, body)
        if status != 401 or headers.get('Cache-Control', '').lower() != 'no-store':
            raise RuntimeError('Native account authentication regression: ' + path)
        count += 1
    for path, method, body, expected in (
        ('/api/mobile/v1/auth/telegram/webhook', 'POST', {}, 403),
        ('/api/mobile/v1/auth/email', 'POST', {}, 422),
        ('/api/mobile/v1/auth/telegram/start', 'POST', {}, 422),
        ('/api/mobile/v1/auth/telegram/poll', 'POST', {}, 422),
        ('/api/mobile/v1/auth/telegram/confirm', 'POST', {}, 422),
        ('/api/mobile/v1/auth/telegram/request/probe', 'GET', None, 404),
        ('/api/mobile/v1/auth/telegram/open/probe', 'GET', None, 404),
    ):
        status, _, headers = request(base, path, method, body)
        if status != expected or headers.get('Cache-Control', '').lower() != 'no-store':
            raise RuntimeError('Native authentication validation regression: ' + path)
        count += 1
    return count + check_telegram_handoff(base)


def check_telegram_handoff(base):
    """Exercise a pending login only; never send a Telegram message or approve it."""
    verifier = secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    status, body, headers = request(base, '/api/mobile/v1/auth/telegram/start', 'POST', {
        'platform': 'android', 'device_name': 'Deployment readiness probe',
        'installation_id': 'ffffffff-ffff-4fff-bfff-ffffffffffff', 'code_challenge': challenge})
    if status != 200 or headers.get('Cache-Control', '').lower() != 'no-store':
        raise RuntimeError('Configured Telegram login is unavailable')
    value = json.loads(body)
    identifier = value.get('request_id', '')
    credential = value.get('device_code', '')
    flow = value.get('auth_flow')
    expected = PUBLIC + '/api/mobile/v1/auth/telegram/open/' + identifier
    if (not re.fullmatch(r'mra_[A-Za-z0-9_-]{24}', identifier)
            or not re.fullmatch(r'mdd_[A-Za-z0-9_-]{43}', credential)
            or value.get('verification_url') != expected or flow not in {'bot', 'webapp'}
            or not re.fullmatch(r'[A-F0-9]{4}-[A-F0-9]{4}', value.get('user_code', ''))):
        raise RuntimeError('Telegram handoff contract changed')
    status, body, headers = request(base, '/api/mobile/v1/auth/telegram/poll', 'POST', {
        'request_id': identifier, 'device_code': credential, 'code_verifier': verifier})
    if status != 200 or json.loads(body).get('status') != 'pending' or headers.get('Cache-Control', '').lower() != 'no-store':
        raise RuntimeError('Unapproved Telegram login did not remain pending')

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        response = opener.open(base + '/api/mobile/v1/auth/telegram/open/' + identifier, timeout=15)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        destination = urllib.parse.urlsplit(response.headers.get('Location', ''))
        parameter = 'start' if flow == 'bot' else 'startapp'
        if (response.status != 302 or response.headers.get('Cache-Control', '').lower() != 'no-store'
                or destination.scheme != 'https' or destination.netloc != 't.me'
                or not re.fullmatch(r'/[A-Za-z0-9_]{5,32}', destination.path)
                or destination.fragment or urllib.parse.parse_qs(destination.query) != {parameter: ['mobile_' + identifier]}):
            raise RuntimeError('Telegram redirect is not the verified public bot handoff')
    return 3


def verify_state(metadata):
    for filename, digest in metadata['configs'].items():
        if sha(Path(filename)) != digest:
            raise RuntimeError('Live configuration changed after preparation')
    target = Path(metadata['target'])
    if tree_hashes(target) != metadata['staged_files']:
        raise RuntimeError('Native account candidate changed after checks')
    unchanged(metadata['original_files'], tree_hashes(target), allowed=PATCHED | set(metadata['payload_files']))
    return target


def prepare(payload, expected):
    previous = CURRENT.resolve(strict=True)
    if previous != Path(expected).resolve(strict=True):
        raise RuntimeError('Active release changed before preparation')
    payload = Path(payload).resolve(strict=True)
    inputs, bridge = validate_payload(payload)
    with socket.socket() as check:
        check.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        check.bind(('127.0.0.1', PORT))
    tag = '3.1.0-mobile-account-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(2)
    target = RELEASES / tag
    configs = {str(path): sha(path) for path in (*PRESERVE_CONFIGS, Path(ENVIRONMENT)) if path.exists()}
    original = tree_hashes(previous)
    shutil.copytree(previous, target, symlinks=True, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for relative in {*inputs, *PATCHED}:
        contained_destination(target, relative)
    for relative in inputs:
        destination = contained_destination(target, relative)
        destination.parent.mkdir(parents=True, exist_ok=True)
        parent = destination.parent
        while parent != target:
            parent.chmod(0o755)
            parent = parent.parent
        if relative == 'api/core/dependencies.py':
            destination.write_text(merge_dependencies(destination.read_text(), (payload / relative).read_text()))
        else:
            shutil.copyfile(payload / relative, destination)
        destination.chmod(0o644)
    for relative, patch in (('api/routes/__init__.py', patch_routes), ('api/server.py', patch_startup)):
        path = target / relative
        path.write_text(patch(path.read_text()))
        path.chmod(0o644)
    index = target / 'web/index.html'
    index.write_text(patch_navigation(index.read_text(), bridge))
    index.chmod(0o644)
    run([PYTHON, '-m', 'compileall', '-q', str(target / 'api')],
        env={**os.environ, 'PYTHONPYCACHEPREFIX': '/tmp/teavpn-mobile-account-compile'})
    unchanged(original, tree_hashes(target), allowed=PATCHED | set(inputs))
    metadata = {'tag': tag, 'previous': str(previous), 'target': str(target), 'configs': configs,
                'original_files': original, 'payload_files': inputs, 'bridge': bridge,
                'staged_files': tree_hashes(target), 'status': 'preparing'}
    write_json(state_file(tag), metadata)
    unit = 'teavpn-mobile-account-candidate-' + tag.rsplit('-', 1)[1]
    run(['systemd-run', '--unit=' + unit, '--property=User=teavpn-api', '--property=Group=teavpn-api',
         '--property=WorkingDirectory=' + str(target / 'api'), '--property=EnvironmentFile=' + ENVIRONMENT,
         '--property=PrivateTmp=true', '--setenv=TEAVPN_BACKGROUND_JOBS=false', '--setenv=PYTHONDONTWRITEBYTECODE=1',
         PYTHON, '-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', str(PORT), '--no-access-log'])
    try:
        metadata['security_checks'] = check_api('http://127.0.0.1:' + str(PORT))
        metadata['status'] = 'candidate_passed'
        write_json(state_file(tag), metadata)
    finally:
        subprocess.run(['systemctl', 'stop', unit], capture_output=True, timeout=30)
    print(json.dumps({'tag': tag, 'candidate_passed': True, 'security_checks': metadata['security_checks'],
                      'existing_assets_preserved': True, 'live_configuration_unchanged': True}))


def restore_previous(metadata):
    try:
        switch(Path(metadata['previous']))
        run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        wait_health('http://127.0.0.1:8001')
    except Exception:
        metadata['status'] = 'rollback_unconfirmed'
        write_json(state_file(metadata['tag']), metadata)
        raise RuntimeError('Native account deployment rollback is NOT confirmed') from None
    metadata['status'] = 'rolled_back'
    write_json(state_file(metadata['tag']), metadata)


def activate(tag):
    file = state_file(tag)
    metadata = json.loads(file.read_text())
    if metadata['status'] != 'candidate_passed' or CURRENT.resolve(strict=True) != Path(metadata['previous']):
        raise RuntimeError('Candidate or active release changed')
    unchanged(metadata['original_files'], tree_hashes(Path(metadata['previous'])), allowed=set())
    target = verify_state(metadata)
    try:
        switch(target)
        run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        check_api('http://127.0.0.1:8001')
        check_api(PUBLIC)
        check_admin_routes(target)
        verify_state(metadata)
        for url, relative in (('/', 'web/index.html'), ('/admin/routers/', 'web/admin/routers/index.html'),
                              ('/' + metadata['bridge'].removeprefix('web/'), metadata['bridge'])):
            status, body, _ = request(PUBLIC, url)
            if status != 200 or hashlib.sha256(body).hexdigest() != sha(target / relative):
                raise RuntimeError('Native bridge or existing frontend route failed')
        metadata.update(status='active', activated_at=datetime.now(timezone.utc).isoformat())
        write_json(file, metadata)
    except Exception:
        restore_previous(metadata)
        raise RuntimeError('Native account deployment failed; previous release restored') from None
    print(json.dumps({'tag': tag, 'active': True, 'mobile_api_healthy': True,
                      'existing_assets_preserved': True, 'live_configuration_unchanged': True}))


def rollback(tag):
    metadata = json.loads(state_file(tag).read_text())
    current = CURRENT.resolve(strict=True)
    retry = metadata['status'] == 'rollback_unconfirmed' and current == Path(metadata['previous'])
    if current != Path(metadata['target']) and not retry:
        raise RuntimeError('Refusing to replace a different active release')
    restore_previous(metadata)
    print(json.dumps({'tag': tag, 'rolled_back': True}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    command = sub.add_parser('prepare')
    command.add_argument('--payload', required=True)
    command.add_argument('--expected-current', required=True)
    for action in ('activate', 'rollback'):
        sub.add_parser(action).add_argument('tag')
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit('Run as root on the primary')
    os.umask(0o077)
    with open('/run/lock/teavpn-fleet-deploy.lock', 'a') as lock, \
            open('/run/lock/teavpn-router-deploy.lock', 'a') as legacy_lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        fcntl.flock(legacy_lock, fcntl.LOCK_EX)
        if args.action == 'prepare':
            prepare(args.payload, args.expected_current)
        elif args.action == 'activate':
            activate(args.tag)
        else:
            rollback(args.tag)


if __name__ == '__main__':
    main()
