#!/usr/bin/env python3
"""Deploy reviewed workspace APIs and sidecar pages onto the actual live release.

Primary-server root operator only. No SPA, nginx, unit, environment, node-service
or router-firmware replacement. Keep the existing deployment helpers beside it.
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
from deploy_mobile_account_release import merge_dependencies, check_api as check_mobile_api
from deploy_fleet_release import check_admin_routes
from deploy_checked_api_release import RETIRED_HISTORY_FILES

STATE = Path('/var/backups/teavpn/workspace-deployments')
PORT = 18009
PATCHED = {'api/routes/__init__.py', 'api/server.py'}
ROUTERS = ('infrastructure', 'router_devices', 'router_fleet',
           'router_provisioning', 'router_control', 'mobile_account')
API_FILES = {'api/node_health.py', 'api/scheduler.py', 'api/core/dependencies.py',
             'api/services/subscriptions.py', 'api/routes/admin.py'} | {
    'api/routes/' + name + '.py' for name in ROUTERS} | {
    'api/services/' + name + '.py' for name in
    ('mobile_account', 'node_registry', 'router_control', 'router_devices',
     'router_fleet', 'router_provisioning')}
WEB_FIXED = {'web/admin/routers/index.html', 'web/router/activate/index.html',
             'web/router/activate/build-manifest.json', 'web/router-tools/station-package.json'}
WEB_PATTERNS = (r'web/admin/routers/assets/router-fleet-[A-Za-z0-9_-]{8}\.css',
                r'web/admin/routers/assets/router-fleet-[A-Za-z0-9_-]{8}\.js',
                r'web/router/activate/assets/activation-[A-Za-z0-9_-]{8}\.css',
                r'web/router/activate/assets/activation-[A-Za-z0-9_-]{8}\.js',
                r'web/mobile-auth/bridge-[0-9a-f]{16}\.js',
                r'web/router-tools/fleet-navigation-[0-9a-f]{16}\.js',
                r'web/router-tools/teavpn-station-[0-9a-f]{16}\.zip')


def state_file(tag):
    if not re.fullmatch(r'3\.1\.0-workspace-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{4}', tag):
        raise ValueError('Invalid workspace deployment tag')
    return STATE / (tag + '.json')


def validate_payload(payload):
    payload = Path(payload)
    if payload.is_symlink() or any(p.is_symlink() or not (p.is_file() or p.is_dir()) for p in payload.rglob('*')):
        raise ValueError('Payload symlinks and special files are forbidden')
    inputs = tree_hashes(payload)
    dynamic = set()
    for pattern in WEB_PATTERNS:
        found = {name for name in inputs if re.fullmatch(pattern, name)}
        if len(found) != 1:
            raise ValueError('Expected exactly one reviewed sidecar asset per role')
        dynamic |= found
    if inputs.keys() != API_FILES | WEB_FIXED | dynamic:
        raise ValueError('Unexpected workspace payload; only reviewed APIs and 11 sidecar files are accepted')
    for name in dynamic:
        if '/bridge-' in name or '/fleet-navigation-' in name:
            if Path(name).stem.rsplit('-', 1)[1] != inputs[name][:16]:
                raise ValueError('Sidecar fingerprint does not match its content')
    manifest = json.loads((payload / 'web/router-tools/station-package.json').read_text())
    digest, filename = manifest.get('sha256', ''), manifest.get('filename', '')
    if (not re.fullmatch(r'[0-9a-f]{64}', digest) or filename != 'teavpn-station-' + digest[:16] + '.zip'
            or manifest.get('url') != '/router-tools/' + filename):
        raise ValueError('Invalid station download manifest')
    archive = payload / 'web/router-tools' / filename
    if not archive.is_file() or sha(archive) != digest or archive.stat().st_size != manifest.get('size') or archive.stat().st_size > 2_000_000:
        raise ValueError('Station archive does not match its manifest')
    return inputs


def patch_routes(value):
    if 'xray_domains_router' in value or 'dns_router' in value:
        raise ValueError('History routes require checked API retirement, not an additive workspace overlay')
    anchor = 'api_router = APIRouter(prefix="/api")'
    if value.count(anchor) != 1:
        raise ValueError('Unexpected main API router declaration')
    for name in ROUTERS:
        alias = name + '_router'
        imported = 'from .' + name + ' import router as ' + alias + '\n'
        included = 'api_router.include_router(' + alias + ')\n'
        if alias in value:
            if value.count(imported) != 1 or value.count(included) != 1 or value.count(alias) != 2:
                raise ValueError('Unexpected existing router registration: ' + name)
        else:
            value = value.replace(anchor, imported + '\n' + anchor, 1) + '\n' + included
    return value


def patch_startup(value):
    # Existing router/mobile index functions and unrelated jobs stay byte-identical.
    for name in ('ensure_router_indexes', 'ensure_router_provisioning_indexes',
                 'ensure_router_control_indexes', 'ensure_mobile_account_indexes'):
        if value.count('await ' + name + '(db)') != 1:
            raise ValueError('Expected existing index registration: ' + name)
    addition = "    await db.failover_samples.create_index('purge_at', expireAfterSeconds=0)"
    if 'failover_samples' in value:
        if value.count(addition) != 1 or value.count('failover_samples') != 1:
            raise ValueError('Unexpected failover sample index')
        return value
    anchor = '    await ensure_mobile_account_indexes(db)'
    return value.replace(anchor, anchor + '\n' + addition, 1)


def schema_paths(base):
    status, body, _ = request(base, '/openapi.json')
    paths = json.loads(body).get('paths') if status == 200 else None
    if not isinstance(paths, dict) or not paths:
        raise RuntimeError('API schema is unavailable')
    return {path: sorted(method for method in methods if method in
            {'get', 'post', 'put', 'patch', 'delete', 'head', 'options', 'trace'})
            for path, methods in paths.items()}


def check_api(base, original_paths=(), schema=True):
    count = check_mobile_api(base)
    probes = [('/api/infrastructure/status', 'GET', None),
              ('/api/infrastructure/probe-reports', 'POST', {'node_id': 'probe', 'generation': 'probe',
               'outbound_tag': 'probe', 'sequence': 1, 'internet_ok': True, 'tunnel_ok': True})]
    probes += [(path, method, body) for path, method, body in (
        ('/api/admin/routers/provisioning/catalog', 'GET', None),
        ('/api/admin/routers/provisioning/accounts', 'POST', {}),
        ('/api/admin/routers/provisioning/accounts/probe', 'GET', None),
        ('/api/admin/routers/provisioning/manual-profiles', 'GET', None),
        ('/api/admin/routers/provisioning/manual-profiles/probe/devices', 'GET', None),
        ('/api/admin/routers/provisioning/manual-approve', 'POST', {}),
        ('/api/admin/routers/provisioning/manual-profiles/probe/devices/probe', 'DELETE', None))]
    for path, method, body in probes:
        if request(base, path, method, body)[0] != 401:
            raise RuntimeError('Authentication regression: ' + path)
        count += 1
    if schema:
        required = set(original_paths) | {'/api/infrastructure/status',
            '/api/infrastructure/probe-reports', '/api/mobile/v1/account', '/api/router/v1/account/routers'}
        actual = schema_paths(base)
        if not required <= actual.keys() or (isinstance(original_paths, dict) and any(
                not set(methods) <= set(actual[path]) for path, methods in original_paths.items())):
            raise RuntimeError('An existing or required API route disappeared')
        count += 1
    return count


def verify_state(metadata):
    for filename, digest in metadata['configs'].items():
        path = Path(filename)
        if (sha(path) if path.exists() else None) != digest:
            raise RuntimeError('Live configuration changed after preparation')
    target = Path(metadata['target'])
    if tree_hashes(target) != metadata['staged_files']:
        raise RuntimeError('Workspace candidate changed after checks')
    unchanged(metadata['original_files'], tree_hashes(target), allowed=PATCHED | set(metadata['payload_files']))
    return target


def prepare(payload, expected):
    previous = CURRENT.resolve(strict=True)
    if any((previous / name).exists() or (previous / name).is_symlink() for name in RETIRED_HISTORY_FILES):
        raise ValueError('Use checked API manifest v2 to retire legacy history sources before workspace deployment')
    if previous != Path(expected).resolve(strict=True):
        raise RuntimeError('Active release changed before preparation')
    payload = Path(payload)
    inputs = validate_payload(payload)
    with socket.socket() as check:
        check.bind(('127.0.0.1', PORT))
    tag = '3.1.0-workspace-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(2)
    target = RELEASES / tag
    configs = {str(p): sha(p) if p.exists() else None for p in (*PRESERVE_CONFIGS, Path(ENVIRONMENT))}
    original, paths = tree_hashes(previous), schema_paths('http://127.0.0.1:8001')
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
    bridge = next(name for name in inputs if name.startswith('web/mobile-auth/'))
    if '/' + bridge.removeprefix('web/') not in (target / 'web/index.html').read_text():
        raise RuntimeError('Existing SPA does not reference the reviewed native bridge')
    run([PYTHON, '-m', 'compileall', '-q', str(target / 'api')],
        env={**os.environ, 'PYTHONPYCACHEPREFIX': '/tmp/teavpn-workspace-compile'})
    metadata = {'tag': tag, 'previous': str(previous), 'target': str(target), 'configs': configs,
        'original_files': original, 'original_paths': paths, 'payload_files': inputs,
        'staged_files': tree_hashes(target), 'status': 'preparing'}
    verify_state(metadata)
    write_json(state_file(tag), metadata)
    unit = 'teavpn-workspace-candidate-' + tag.rsplit('-', 1)[1]
    run(['systemd-run', '--unit=' + unit, '--property=User=teavpn-api', '--property=Group=teavpn-api',
         '--property=WorkingDirectory=' + str(target / 'api'), '--property=EnvironmentFile=' + ENVIRONMENT,
         '--property=PrivateTmp=true', '--setenv=TEAVPN_BACKGROUND_JOBS=false', '--setenv=PYTHONDONTWRITEBYTECODE=1',
         PYTHON, '-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', str(PORT), '--no-access-log'])
    try:
        metadata['security_checks'] = check_api('http://127.0.0.1:' + str(PORT), paths)
        verify_state(metadata)
        if validate_payload(payload) != inputs or CURRENT.resolve(strict=True) != previous or tree_hashes(previous) != original:
            raise RuntimeError('Source payload or current release changed during preparation')
        metadata['status'] = 'candidate_passed'
        write_json(state_file(tag), metadata)
    finally:
        subprocess.run(['systemctl', 'stop', unit], capture_output=True, timeout=30)
    print(json.dumps({'tag': tag, 'candidate_passed': True, 'security_checks': metadata['security_checks']}))


def restore_previous(metadata):
    try:
        switch(Path(metadata['previous']))
        run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        wait_health('http://127.0.0.1:8001')
    except Exception:
        metadata['status'] = 'rollback_unconfirmed'
        write_json(state_file(metadata['tag']), metadata)
        raise RuntimeError('Workspace deployment rollback is NOT confirmed') from None
    metadata['status'] = 'rolled_back'
    write_json(state_file(metadata['tag']), metadata)


def activate(tag):
    metadata = json.loads(state_file(tag).read_text())
    if metadata['status'] != 'candidate_passed' or CURRENT.resolve(strict=True) != Path(metadata['previous']):
        raise RuntimeError('Candidate or active release changed')
    unchanged(metadata['original_files'], tree_hashes(Path(metadata['previous'])), allowed=set())
    target = verify_state(metadata)
    try:
        switch(target)
        run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        check_api('http://127.0.0.1:8001', metadata['original_paths'])
        check_api(PUBLIC, schema=False)
        check_admin_routes(target)
        for relative in {'web/index.html'} | {name for name in metadata['payload_files'] if name.startswith('web/')}:
            url = '/' if relative == 'web/index.html' else '/' + relative.removeprefix('web/')
            if url.endswith('/index.html'):
                url = url.removesuffix('index.html')
            status, body, _ = request(PUBLIC, url)
            if status != 200 or hashlib.sha256(body).hexdigest() != sha(target / relative):
                raise RuntimeError('Published sidecar or preserved SPA failed: ' + url)
        verify_state(metadata)
        metadata.update(status='active', activated_at=datetime.now(timezone.utc).isoformat())
        write_json(state_file(tag), metadata)
    except Exception:
        restore_previous(metadata)
        raise RuntimeError('Workspace deployment failed; previous release restored') from None
    print(json.dumps({'tag': tag, 'active': True, 'existing_assets_preserved': True, 'live_configuration_unchanged': True}))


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
    with open('/run/lock/teavpn-fleet-deploy.lock', 'a') as lock, open('/run/lock/teavpn-router-deploy.lock', 'a') as legacy:
        fcntl.flock(lock, fcntl.LOCK_EX)
        fcntl.flock(legacy, fcntl.LOCK_EX)
        if args.action == 'prepare':
            prepare(args.payload, args.expected_current)
        elif args.action == 'activate':
            activate(args.tag)
        else:
            rollback(args.tag)


if __name__ == '__main__':
    main()
