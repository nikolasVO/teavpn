#!/usr/bin/env python3
"""Deploy owner router control APIs without replacing any frontend or config.

Root-only two-phase operator tool; no router firmware or paid access is written.
Keep deploy_router_release.py and deploy_fleet_release.py beside this file.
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

from deploy_router_release import (CURRENT, RELEASES, PYTHON, ENVIRONMENT, PUBLIC,
    PRESERVE_CONFIGS, run, sha, write_json, tree_hashes, unchanged,
    contained_destination, request, wait_health, switch)
from deploy_fleet_release import check_api as check_fleet_api, check_admin_routes

STATE = Path('/var/backups/teavpn/router-control-deployments')
PATCHED = {'api/routes/__init__.py', 'api/server.py'}
REQUIRED = {'api/routes/router_control.py', 'api/services/router_control.py', 'api/services/router_fleet.py',
            'api/services/router_devices.py'}
ALLOWED = REQUIRED | {'api/routes/router_fleet.py', 'api/routes/router_devices.py', 'api/services/router_devices.py'}
PORT = 18005


def patch_routes(value):
    imported = 'from .router_control import router as router_control_router\n'
    included = 'api_router.include_router(router_control_router)\n'
    if 'router_control_router' in value:
        if value.count(imported) == value.count(included) == 1 and value.count('router_control_router') == 2:
            return value
        raise ValueError('Unexpected existing owner router registration')
    anchor = 'from .router_fleet import router as router_fleet_router\n'
    if value.count(anchor) != 1 or value.count('api_router.include_router(router_fleet_router)') != 1:
        raise ValueError('Expected audited fleet route registration')
    return value.replace(anchor, anchor + imported, 1) + '\n' + included


def patch_startup(value):
    addition = ('    from services.router_control import ensure_indexes as ensure_router_control_indexes\n'
                '    await ensure_router_control_indexes(db)')
    if 'ensure_router_control_indexes' in value:
        if value.count(addition) == 1 and value.count('ensure_router_control_indexes') == 2:
            return value
        raise ValueError('Unexpected owner router startup')
    anchor = re.search(r'    await (ensure_(?:router_)?fleet_indexes)\(db\)', value)
    if not anchor or len(re.findall(r'    await ensure_(?:router_)?fleet_indexes\(db\)', value)) != 1:
        raise ValueError('Expected audited fleet startup')
    return value[:anchor.end()] + '\n' + addition + value[anchor.end():]


def state_file(tag):
    if not re.fullmatch(r'3\.1\.0-router-control-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{4}', tag):
        raise ValueError('Invalid owner router deployment tag')
    return STATE / (tag + '.json')


def validate_payload(payload):
    if any(path.is_symlink() for path in payload.rglob('*')):
        raise ValueError('Payload symlinks are forbidden')
    inputs = tree_hashes(payload)
    if not REQUIRED <= inputs.keys() or not inputs.keys() <= ALLOWED:
        raise ValueError('Unexpected owner router API payload')
    return inputs


def check_api(base):
    count = check_fleet_api(base)
    for path, method, body in (
        ('/api/router/v1/account/routers', 'GET', None),
        ('/api/router/v1/account/routers/probe', 'GET', None),
        ('/api/router/v1/account/routers/probe/commands', 'POST', {}),
        ('/api/router/v1/account/routers/probe/commands/probe', 'GET', None),
        ('/api/router/v1/management/link', 'POST', {}),
    ):
        status, _, headers = request(base, path, method, body)
        if status != 401 or headers.get('Cache-Control', '').lower() != 'no-store':
            raise RuntimeError('Owner router authentication regression: ' + path)
        count += 1
    return count


def verify_state(metadata):
    for filename, digest in metadata['configs'].items():
        if sha(Path(filename)) != digest:
            raise RuntimeError('Live configuration changed after preparation')
    target = Path(metadata['target'])
    if tree_hashes(target) != metadata['staged_files']:
        raise RuntimeError('Owner router candidate changed after checks')
    unchanged(metadata['original_files'], tree_hashes(target), allowed=PATCHED | set(metadata['payload_files']))
    return target


def prepare(payload, expected):
    previous = CURRENT.resolve(strict=True)
    if previous != Path(expected).resolve(strict=True):
        raise RuntimeError('Active release changed before preparation')
    payload = Path(payload).resolve(strict=True)
    inputs = validate_payload(payload)
    with socket.socket() as check:
        check.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        check.bind(('127.0.0.1', PORT))
    tag = '3.1.0-router-control-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(2)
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
            parent.chmod(0o755); parent = parent.parent
        shutil.copyfile(payload / relative, destination); destination.chmod(0o644)
    for relative, patch in (('api/routes/__init__.py', patch_routes), ('api/server.py', patch_startup)):
        path = target / relative; path.write_text(patch(path.read_text())); path.chmod(0o644)
    run([PYTHON, '-m', 'compileall', '-q', str(target / 'api')],
        env={**os.environ, 'PYTHONPYCACHEPREFIX': '/tmp/teavpn-router-control-compile'})
    unchanged(original, tree_hashes(target), allowed=PATCHED | set(inputs))
    metadata = {'tag': tag, 'previous': str(previous), 'target': str(target), 'configs': configs,
                'original_files': original, 'payload_files': inputs, 'staged_files': tree_hashes(target), 'status': 'preparing'}
    write_json(state_file(tag), metadata)
    unit = 'teavpn-router-control-candidate-' + tag.rsplit('-', 1)[1]
    run(['systemd-run', '--unit=' + unit, '--property=User=teavpn-api', '--property=Group=teavpn-api',
         '--property=WorkingDirectory=' + str(target / 'api'), '--property=EnvironmentFile=' + ENVIRONMENT,
         '--property=PrivateTmp=true', '--setenv=TEAVPN_BACKGROUND_JOBS=false', '--setenv=PYTHONDONTWRITEBYTECODE=1',
         PYTHON, '-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', str(PORT), '--no-access-log'])
    try:
        metadata['security_checks'] = check_api('http://127.0.0.1:' + str(PORT))
        metadata['status'] = 'candidate_passed'; write_json(state_file(tag), metadata)
    finally:
        subprocess.run(['systemctl', 'stop', unit], capture_output=True, timeout=30)
    print(json.dumps({'tag': tag, 'candidate_passed': True, 'security_checks': metadata['security_checks'],
                      'frontend_preserved': True, 'live_configuration_unchanged': True}))


def restore_previous(metadata):
    try:
        switch(Path(metadata['previous'])); run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        wait_health('http://127.0.0.1:8001')
    except Exception:
        metadata['status'] = 'rollback_unconfirmed'; write_json(state_file(metadata['tag']), metadata)
        raise RuntimeError('Owner router deployment rollback is NOT confirmed') from None
    metadata['status'] = 'rolled_back'; write_json(state_file(metadata['tag']), metadata)


def activate(tag):
    file = state_file(tag); metadata = json.loads(file.read_text())
    if metadata['status'] != 'candidate_passed' or CURRENT.resolve(strict=True) != Path(metadata['previous']):
        raise RuntimeError('Candidate or active release changed')
    unchanged(metadata['original_files'], tree_hashes(Path(metadata['previous'])), allowed=set())
    target = verify_state(metadata)
    try:
        switch(target); run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        check_api('http://127.0.0.1:8001'); check_api(PUBLIC); check_admin_routes(target); verify_state(metadata)
        for url, relative in (('/', 'web/index.html'), ('/admin/routers/', 'web/admin/routers/index.html')):
            status, body, _ = request(PUBLIC, url)
            if status != 200 or hashlib.sha256(body).hexdigest() != sha(target / relative):
                raise RuntimeError('Existing frontend changed during API deployment')
        metadata.update(status='active', activated_at=datetime.now(timezone.utc).isoformat()); write_json(file, metadata)
    except Exception:
        restore_previous(metadata)
        raise RuntimeError('Owner router deployment failed; previous release restored') from None
    print(json.dumps({'tag': tag, 'active': True, 'owner_api_healthy': True, 'frontend_preserved': True,
                      'live_configuration_unchanged': True}))


def rollback(tag):
    metadata = json.loads(state_file(tag).read_text()); current = CURRENT.resolve(strict=True)
    retry = metadata['status'] == 'rollback_unconfirmed' and current == Path(metadata['previous'])
    if current != Path(metadata['target']) and not retry:
        raise RuntimeError('Refusing to replace a different active release')
    restore_previous(metadata); print(json.dumps({'tag': tag, 'rolled_back': True}))


def main():
    parser = argparse.ArgumentParser(description=__doc__); sub = parser.add_subparsers(dest='action', required=True)
    command = sub.add_parser('prepare'); command.add_argument('--payload', required=True); command.add_argument('--expected-current', required=True)
    for action in ('activate', 'rollback'): sub.add_parser(action).add_argument('tag')
    args = parser.parse_args()
    if os.geteuid() != 0: raise SystemExit('Run as root on the primary')
    os.umask(0o077)
    # Coordinate with both prior release tools; none may change CURRENT at once.
    with open('/run/lock/teavpn-fleet-deploy.lock', 'a') as lock, \
            open('/run/lock/teavpn-router-deploy.lock', 'a') as legacy_lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        fcntl.flock(legacy_lock, fcntl.LOCK_EX)
        if args.action == 'prepare': prepare(args.payload, args.expected_current)
        elif args.action == 'activate': activate(args.tag)
        else: rollback(args.tag)


if __name__ == '__main__': main()
