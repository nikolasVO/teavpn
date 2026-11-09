#!/usr/bin/env python3
"""Deploy the wizard account API onto the actual current owner-control release.

No SPA, nginx, unit, environment or router firmware replacement. New issuance is
explicit and owner authenticated. The previous release remains a rollback bank.
Keep the three earlier router deployment helpers beside this operator file.
"""
import argparse
import ast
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
from deploy_router_control_release import check_api as check_owner_api
from deploy_fleet_release import check_admin_routes, check_api as check_fleet_api

STATE = Path('/var/backups/teavpn/router-provisioning-deployments')
PATCHED = {'api/routes/__init__.py', 'api/server.py'}
REQUIRED = {'api/routes/router_provisioning.py', 'api/services/router_provisioning.py', 'api/services/router_devices.py'}
EXISTING_ACCOUNT_FILES = {'api/routes/router_provisioning.py', 'api/services/router_provisioning.py'}
PRESERVED_ACCOUNT_FILES = ('api/services/router_devices.py', 'api/services/mobile_account.py', 'api/routes/mobile_account.py')
PORT = 18007
DEVICE_FUNCTIONS = {'router_access', 'account_clients', 'approve_pairing', 'entitlement'}
DEVICE_HELPERS = {'operator_router_access'}
MANUAL_FUNCTIONS = {'entitlement', 'poll_pairing', 'authenticate_device'}
MANUAL_HELPERS = {'manual_profile_eligible', 'device_principal_active', 'operator_manual_access', 'device_access'}


def merge_device_patch(old, reviewed, manual_profile=False):
    """Copy only the selected, separately reviewed entitlement branch.

    Local source can contain unrelated, unpublished owner controls. Those are
    never promoted by this release; the actual active server is the base.
    Manual-profile mode changes only exchange/auth/entitlement and adds four
    verifiers. Its existing account issuance and paid access stay untouched.
    """
    before, after = ast.parse(old), ast.parse(reviewed)
    old_functions = {node.name: node for node in before.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    new_functions = {node.name: node for node in after.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    if not manual_profile and MANUAL_HELPERS & new_functions.keys():
        raise ValueError('Manual profile changes require the explicit --manual-profile merge')
    functions = MANUAL_FUNCTIONS if manual_profile else DEVICE_FUNCTIONS
    helpers = MANUAL_HELPERS if manual_profile else DEVICE_HELPERS
    if not functions <= old_functions.keys() or not (functions | helpers) <= new_functions.keys():
        raise ValueError('Expected reviewed per-function entitlement patch')
    source = reviewed.splitlines(keepends=True)
    replacements = []
    for name in functions:
        node, replacement = old_functions[name], new_functions[name]
        if node.decorator_list or replacement.decorator_list:
            raise ValueError('Unexpected entitlement function decorators')
        replacements.append((node.lineno - 1, node.end_lineno, ''.join(source[replacement.lineno - 1:replacement.end_lineno])))
    additions = []
    for name in sorted(helpers, key=lambda key: new_functions[key].lineno):
        helper = new_functions[name]
        helper_text = ''.join(source[helper.lineno - 1:helper.end_lineno])
        if helper.decorator_list:
            raise ValueError('Unexpected operator verifier decorators')
        if name in old_functions:
            existing = old_functions[name]
            replacements.append((existing.lineno - 1, existing.end_lineno, helper_text))
        else:
            additions.append(helper_text)
    if additions:
        anchor = old_functions['router_access'].end_lineno
        replacements.append((anchor, anchor, '\n\n' + '\n\n'.join(additions)))
    lines = old.splitlines(keepends=True)
    for start, end, value in sorted(replacements, key=lambda row: row[0], reverse=True):
        lines[start:end] = [value]
    merged = ''.join(lines)
    verify_device_patch(old, merged, manual_profile)
    return merged


def verify_device_patch(old, new, manual_profile=False):
    """Preserve paid-order and recently deployed owner-control implementations."""
    before, after = ast.parse(old), ast.parse(new)
    old_functions = {node.name: node for node in before.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    new_functions = {node.name: node for node in after.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    helpers = MANUAL_HELPERS if manual_profile else DEVICE_HELPERS
    functions = (MANUAL_FUNCTIONS if manual_profile else DEVICE_FUNCTIONS) | helpers
    if not old_functions.keys() <= new_functions.keys() or not new_functions.keys() - old_functions.keys() <= helpers:
        raise ValueError('Unexpected router device function addition/removal')
    for name, node in old_functions.items():
        if name not in functions and ast.dump(node) != ast.dump(new_functions[name]):
            raise ValueError('Unrelated router device function changed: ' + name)
    def surrounding(tree):
        return [ast.dump(node) for node in tree.body if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    if surrounding(before) != surrounding(after):
        raise ValueError('Router device imports/constants or module code changed')
    for name in ('paid_client', 'router_test_grant', 'revoke_device', 'authenticate_device'):
        if name not in old_functions or name not in new_functions:
            raise ValueError('Expected existing protected router implementation: ' + name)
    if 'operator_router_access' not in new_functions:
        raise ValueError('Explicit operator entitlement implementation is required')
    if manual_profile and not MANUAL_HELPERS <= new_functions.keys():
        raise ValueError('Explicit manual-profile verifiers are required')


def patch_routes(value):
    imported = 'from .router_provisioning import router as router_provisioning_router\n'
    included = 'api_router.include_router(router_provisioning_router)\n'
    if 'router_provisioning_router' in value:
        if value.count(imported) == value.count(included) == 1 and value.count('router_provisioning_router') == 2:
            return value
        raise ValueError('Unexpected existing provisioning registration')
    name = 'router_control' if 'router_control_router' in value else 'router_fleet'
    anchor = 'from .' + name + ' import router as ' + name + '_router\n'
    if value.count(anchor) != 1 or value.count('api_router.include_router(' + name + '_router)') != 1:
        raise ValueError('Expected the audited current fleet registration')
    return value.replace(anchor, anchor + imported, 1) + '\n' + included


def patch_startup(value):
    addition = ('    from services.router_provisioning import ensure_indexes as ensure_router_provisioning_indexes\n'
                '    await ensure_router_provisioning_indexes(db)')
    if 'ensure_router_provisioning_indexes' in value:
        if value.count(addition) == 1 and value.count('ensure_router_provisioning_indexes') == 2:
            return value
        raise ValueError('Unexpected existing provisioning startup')
    anchor = re.search(r'    await (ensure_router_control_indexes|ensure_(?:router_)?fleet_indexes)\(db\)', value)
    if not anchor:
        raise ValueError('Expected the audited current fleet startup')
    if 'ensure_router_control_indexes' in value:
        anchor = re.search(r'    await ensure_router_control_indexes\(db\)', value)
    return value[:anchor.end()] + '\n' + addition + value[anchor.end():]


def state_file(tag):
    if not re.fullmatch(r'3\.1\.0-router-provisioning-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{4}', tag):
        raise ValueError('Invalid router provisioning deployment tag')
    return STATE / (tag + '.json')


def validate_payload(payload, existing_account_only=False):
    if any(path.is_symlink() for path in payload.rglob('*')):
        raise ValueError('Payload symlinks are forbidden')
    inputs = tree_hashes(payload)
    required = EXISTING_ACCOUNT_FILES if existing_account_only else REQUIRED
    if inputs.keys() != required:
        raise ValueError('Only the selected reviewed provisioning API files are accepted')
    return inputs


def check_api(base, owner_control=False, manual_profile=False, existing_account_only=False):
    count = check_owner_api(base) if owner_control else check_fleet_api(base)
    probes = [
        ('/api/admin/routers/provisioning/catalog', 'GET', None),
        ('/api/admin/routers/provisioning/accounts', 'POST', {}),
        ('/api/admin/routers/provisioning/accounts/00000000-0000-0000-0000-000000000000', 'GET', None),
    ]
    if manual_profile:
        probes += [('/api/admin/routers/provisioning/manual-profiles', 'GET', None),
                   ('/api/admin/routers/provisioning/manual-profiles/00000000-0000-0000-0000-000000000000/devices', 'GET', None),
                   ('/api/admin/routers/provisioning/manual-approve', 'POST', {}),
                   ('/api/admin/routers/provisioning/manual-profiles/00000000-0000-0000-0000-000000000000/devices/00000000-0000-0000-0000-000000000000', 'DELETE', None)]
    if existing_account_only:
        probes += [('/api/admin/routers/provisioning/existing-account/lookup', 'POST', {}),
                   ('/api/admin/routers/provisioning/existing-account/approve', 'POST', {})]
    for path, method, body in probes:
        status, _, headers = request(base, path, method, body)
        if status != 401 or headers.get('Cache-Control', '').lower() != 'no-store':
            raise RuntimeError('Provisioning authentication regression: ' + path)
        count += 1
    return count


def verify_state(metadata):
    for filename, digest in metadata['configs'].items():
        if sha(Path(filename)) != digest:
            raise RuntimeError('Live configuration changed after preparation')
    target = Path(metadata['target'])
    if tree_hashes(target) != metadata['staged_files']:
        raise RuntimeError('Provisioning candidate changed after checks')
    allowed = set(metadata['payload_files']) | (set() if metadata.get('existing_account_only') else PATCHED)
    unchanged(metadata['original_files'], tree_hashes(target), allowed=allowed)
    for relative, digest in metadata.get('preserved_account_files', {}).items():
        if sha(target / relative) != digest:
            raise RuntimeError('Existing router or mobile account code changed: ' + relative)
    return target


def prepare(payload, expected, expected_devices_sha256, manual_profile=False, existing_account_only=False):
    if existing_account_only and manual_profile:
        raise ValueError('Existing-account-only and manual-profile modes cannot be combined')
    previous = CURRENT.resolve(strict=True)
    if previous != Path(expected).resolve(strict=True):
        raise RuntimeError('Active release changed before preparation')
    if (not re.fullmatch(r'[a-f0-9]{64}', expected_devices_sha256)
            or sha(previous / 'api/services/router_devices.py') != expected_devices_sha256):
        raise RuntimeError('Audited live owner-router source changed')
    payload = Path(payload).resolve(strict=True)
    inputs = validate_payload(payload, existing_account_only)
    merged_devices = None
    preserved_account_files = {}
    if existing_account_only:
        routes = (previous / 'api/routes/__init__.py').read_text()
        startup = (previous / 'api/server.py').read_text()
        if patch_routes(routes) != routes or patch_startup(startup) != startup:
            raise RuntimeError('Existing-account overlay requires current provisioning registration and startup')
        for relative in PRESERVED_ACCOUNT_FILES:
            if not (previous / relative).is_file():
                raise RuntimeError('Expected existing router and mobile account code: ' + relative)
            preserved_account_files[relative] = sha(previous / relative)
        old_provisioning_routes = (previous / 'api/routes/router_provisioning.py').read_text()
        manual_profile = '@router.get("/manual-profiles")' in old_provisioning_routes and '@router.post("/manual-approve")' in old_provisioning_routes
    else:
        merged_devices = merge_device_patch((previous / 'api/services/router_devices.py').read_text(),
                                           (payload / 'api/services/router_devices.py').read_text(), manual_profile)
    with socket.socket() as check:
        check.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        check.bind(('127.0.0.1', PORT))
    tag = '3.1.0-router-provisioning-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(2)
    target = RELEASES / tag
    configs = {str(path): sha(path) for path in (*PRESERVE_CONFIGS, Path(ENVIRONMENT)) if path.exists()}
    original = tree_hashes(previous)
    if original.get('api/services/router_devices.py') != expected_devices_sha256:
        raise RuntimeError('Audited router source changed while preparing the merge')
    shutil.copytree(previous, target, symlinks=True, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    patched_files = set() if existing_account_only else PATCHED
    for relative in {*inputs, *patched_files}:
        contained_destination(target, relative)
    for relative in inputs:
        destination = contained_destination(target, relative)
        destination.parent.mkdir(parents=True, exist_ok=True)
        parent = destination.parent
        while parent != target:
            parent.chmod(0o755); parent = parent.parent
        if relative == 'api/services/router_devices.py':
            destination.write_text(merged_devices)
        else:
            shutil.copyfile(payload / relative, destination)
        destination.chmod(0o644)
    if not existing_account_only:
        for relative, patch in (('api/routes/__init__.py', patch_routes), ('api/server.py', patch_startup)):
            path = target / relative; path.write_text(patch(path.read_text())); path.chmod(0o644)
    run([PYTHON, '-m', 'compileall', '-q', str(target / 'api')],
        env={**os.environ, 'PYTHONPYCACHEPREFIX': '/tmp/teavpn-router-provisioning-compile'})
    unchanged(original, tree_hashes(target), allowed=patched_files | set(inputs))
    metadata = {'tag': tag, 'previous': str(previous), 'target': str(target), 'configs': configs,
                'original_files': original, 'payload_files': inputs, 'staged_files': tree_hashes(target), 'status': 'preparing',
                'owner_control_present': 'router_control_router' in (previous / 'api/routes/__init__.py').read_text(),
                'manual_profile': manual_profile, 'existing_account_only': existing_account_only,
                'preserved_account_files': preserved_account_files}
    write_json(state_file(tag), metadata)
    verify_state(metadata)
    unit = 'teavpn-router-provisioning-candidate-' + tag.rsplit('-', 1)[1]
    run(['systemd-run', '--unit=' + unit, '--property=User=teavpn-api', '--property=Group=teavpn-api',
         '--property=WorkingDirectory=' + str(target / 'api'), '--property=EnvironmentFile=' + ENVIRONMENT,
         '--property=PrivateTmp=true', '--setenv=TEAVPN_BACKGROUND_JOBS=false', '--setenv=PYTHONDONTWRITEBYTECODE=1',
         PYTHON, '-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', str(PORT), '--no-access-log'])
    try:
        metadata['security_checks'] = check_api('http://127.0.0.1:' + str(PORT), metadata['owner_control_present'], manual_profile, existing_account_only)
        metadata['status'] = 'candidate_passed'; write_json(state_file(tag), metadata)
    finally:
        subprocess.run(['systemctl', 'stop', unit], capture_output=True, timeout=30)
    print(json.dumps({'tag': tag, 'candidate_passed': True, 'security_checks': metadata['security_checks'],
                      'frontend_preserved': True, 'live_configuration_unchanged': True}))


def restore_previous(metadata):
    try:
        switch(Path(metadata['previous'])); run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        previous_check = check_owner_api if metadata.get('owner_control_present') else check_fleet_api
        previous_check('http://127.0.0.1:8001')
    except Exception:
        metadata['status'] = 'rollback_unconfirmed'; write_json(state_file(metadata['tag']), metadata)
        raise RuntimeError('Provisioning rollback is NOT confirmed') from None
    metadata['status'] = 'rolled_back'; write_json(state_file(metadata['tag']), metadata)


def activate(tag):
    file = state_file(tag); metadata = json.loads(file.read_text())
    if metadata['status'] != 'candidate_passed' or CURRENT.resolve(strict=True) != Path(metadata['previous']):
        raise RuntimeError('Candidate or active release changed')
    if tree_hashes(Path(metadata['previous'])) != metadata['original_files']:
        raise RuntimeError('Previous release files changed after preparation')
    target = verify_state(metadata)
    try:
        switch(target); run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        check_api('http://127.0.0.1:8001', metadata['owner_control_present'], metadata.get('manual_profile', False), metadata.get('existing_account_only', False))
        check_api(PUBLIC, metadata['owner_control_present'], metadata.get('manual_profile', False), metadata.get('existing_account_only', False))
        check_admin_routes(target); verify_state(metadata)
        for url, relative in (('/', 'web/index.html'), ('/admin/routers/', 'web/admin/routers/index.html')):
            status, body, _ = request(PUBLIC, url)
            if status != 200 or hashlib.sha256(body).hexdigest() != sha(target / relative):
                raise RuntimeError('Existing frontend changed during API deployment')
        metadata.update(status='active', activated_at=datetime.now(timezone.utc).isoformat()); write_json(file, metadata)
    except Exception:
        restore_previous(metadata)
        raise RuntimeError('Provisioning deployment failed; previous release restored') from None
    print(json.dumps({'tag': tag, 'active': True, 'provisioning_api_healthy': True, 'frontend_preserved': True,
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
    command.add_argument('--expected-router-devices-sha256', required=True)
    modes = command.add_mutually_exclusive_group()
    modes.add_argument('--manual-profile', action='store_true', help='Include the separately reviewed operator manual-profile authentication branch')
    modes.add_argument('--existing-account-only', action='store_true', help='Overlay only the two provisioning modules; preserve router/mobile account code and existing registration')
    for action in ('activate', 'rollback'): sub.add_parser(action).add_argument('tag')
    args = parser.parse_args()
    if os.geteuid() != 0: raise SystemExit('Run as root on the primary')
    os.umask(0o077)
    with open('/run/lock/teavpn-fleet-deploy.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.action == 'prepare': prepare(args.payload, args.expected_current, args.expected_router_devices_sha256, args.manual_profile, args.existing_account_only)
        elif args.action == 'activate': activate(args.tag)
        else: rollback(args.tag)


if __name__ == '__main__': main()
