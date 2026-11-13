#!/usr/bin/env python3
"""Prepare and activate only the router application OTA API on the primary.

Copies the current release and replaces exactly three reviewed API modules.
Existing routes, web assets, environment, units and nginx configuration are
preserved. This tool neither publishes an update nor sends one to a router.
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
import tempfile

from deploy_router_release import (
    CURRENT, RELEASES, PYTHON, ENVIRONMENT, PUBLIC, PRESERVE_CONFIGS,
    run, sha, tree_hashes, unchanged, contained_destination, request, wait_health,
    check_api as check_existing_api,
)

STATE = Path('/var/backups/teavpn/router-ota-deployments')
PORT = 18007
PAYLOAD_FILES = frozenset({
    'api/services/router_ota.py',
    'api/services/router_fleet.py',
    'api/routes/router_fleet.py',
})
ARTIFACT_ROOT = Path('/var/lib/teavpn-ota/releases')
KEY_ROOT = Path('/etc/teavpn/ota-keys')


def sync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError('Deployment state must not be a symlink')
    descriptor, name = tempfile.mkstemp(prefix='.' + path.name + '-', dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, 'w') as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump(value, stream, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        sync_directory(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


def state_file(tag):
    if not re.fullmatch(r'3\.1\.0-router-ota-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{4}', tag):
        raise ValueError('Invalid router OTA deployment tag')
    return STATE / (tag + '.json')


def tree_links(root):
    return {str(path.relative_to(root)): os.readlink(path)
            for path in sorted(Path(root).rglob('*')) if path.is_symlink()}


def validate_payload(payload):
    payload = Path(payload)
    if payload.is_symlink() or any(path.is_symlink() for path in payload.rglob('*')):
        raise ValueError('OTA API payload symlinks are forbidden')
    inputs = tree_hashes(payload)
    if set(inputs) != PAYLOAD_FILES:
        raise ValueError('OTA API payload must contain exactly the three reviewed modules')
    return inputs


def validate_registration(previous):
    # The existing router_fleet router and its ensure_indexes hook are reused.
    # An older or customized registration requires a separate review.
    routes = (previous / 'api/routes/__init__.py').read_text()
    startup = (previous / 'api/server.py').read_text()
    expected = (
        ('from .router_fleet import router as router_fleet_router\n', routes),
        ('api_router.include_router(router_fleet_router)\n', routes),
        ('from services.router_fleet import ensure_indexes as ensure_fleet_indexes\n', startup),
        ('await ensure_fleet_indexes(db)', startup),
    )
    if any(content.count(anchor) != 1 for anchor, content in expected):
        raise ValueError('Expected the audited existing fleet registration and index hook')


def validate_web_payload(payload):
    """Only the isolated fleet page and content-named assets may be added."""
    payload = Path(payload)
    if payload.is_symlink() or any(path.is_symlink() for path in payload.rglob('*')):
        raise ValueError('Fleet web payload symlinks are forbidden')
    inputs = tree_hashes(payload)
    index = 'web/admin/routers/index.html'
    pattern = r'web/admin/routers/assets/router-fleet-[A-Za-z0-9_-]+\.(?:js|css|png|svg|woff|woff2)'
    if (not 3 <= len(inputs) <= 32 or index not in inputs
            or any(name != index and not re.fullmatch(pattern, name) for name in inputs)):
        raise ValueError('Web payload must contain only the isolated fleet page and named assets')
    if any((payload / name).stat().st_size > 2_000_000 for name in inputs):
        raise ValueError('Fleet web payload file is too large')
    html = (payload / index).read_text()
    links = re.findall(r'(?:src|href)="([^"]+)"', html)
    if (not links or any(not link.startswith('/admin/routers/assets/') for link in links)
            or any('web' + link not in inputs for link in links)
            or not any(link.endswith('.js') for link in links)
            or not any(link.endswith('.css') for link in links)):
        raise ValueError('Fleet entry must reference its own complete hashed assets')
    return inputs


def check_web(target, inputs):
    for relative, digest in inputs.items():
        if not relative.startswith('web/admin/routers/'):
            continue
        paths = ('/admin/routers', '/admin/routers/') if relative.endswith('/index.html') else ('/' + relative.removeprefix('web/'),)
        for path in paths:
            status, body, _ = request(PUBLIC, path)
            if status != 200 or hashlib.sha256(body).hexdigest() != digest:
                raise RuntimeError('Fleet web payload not served correctly: ' + path)


def check_api(base):
    count = check_existing_api(base)
    probes = (
        ('/api/admin/routers', 'GET', None),
        ('/api/router/fleet/v1/agent/heartbeat', 'POST', {}),
        ('/api/router/fleet/v1/agent/jobs/claim', 'POST', {}),
        ('/api/admin/routers/ota/releases', 'GET', None),
        ('/api/admin/routers/ota/campaigns', 'GET', None),
        ('/api/router/fleet/v1/agent/ota/offer', 'GET', None),
        ('/api/router/fleet/v1/agent/ota/report', 'POST', {}),
        ('/api/router/fleet/v1/agent/ota/releases/probe-release/manifest', 'GET', None),
        ('/api/router/fleet/v1/agent/ota/releases/probe-release/files/0', 'GET', None),
    )
    for path, method, body in probes:
        status, _, headers = request(base, path, method, body)
        if status != 401 or headers.get('Cache-Control', '').lower() != 'no-store':
            raise RuntimeError('OTA/fleet authentication regression: ' + path)
        count += 1
    return count


def prepare(payload, expected, web_payload=None):
    previous = CURRENT.resolve(strict=True)
    if previous != Path(expected).resolve(strict=True):
        raise RuntimeError('Active release changed before preparation')
    validate_registration(previous)
    payload = Path(payload).absolute()
    inputs = validate_payload(payload)
    sources = {name: payload / name for name in inputs}
    if web_payload is not None:
        web_payload = Path(web_payload).absolute()
        web_inputs = validate_web_payload(web_payload)
        for name, digest in web_inputs.items():
            existing = previous / name
            if '/assets/' in name and existing.exists() and sha(existing) != digest:
                raise ValueError('An existing named fleet asset cannot be overwritten')
            sources[name] = web_payload / name
        inputs.update(web_inputs)
    with socket.socket() as check:
        check.bind(('127.0.0.1', PORT))
    tag = '3.1.0-router-ota-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(2)
    target = RELEASES / tag
    configs = {str(path): sha(path) for path in (*PRESERVE_CONFIGS, Path(ENVIRONMENT)) if path.exists()}
    original = tree_hashes(previous)
    links = tree_links(previous)
    shutil.copytree(previous, target, symlinks=True, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for relative in inputs:
        destination = contained_destination(target, relative)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(sources[relative], destination)
        destination.chmod(0o644)
        parent = destination.parent
        while parent != target:
            parent.chmod(0o755)
            parent = parent.parent
    unchanged(original, tree_hashes(target), allowed=set(inputs))
    if tree_links(target) != links:
        raise RuntimeError('Existing release symlinks changed')
    run([PYTHON, '-m', 'compileall', '-q', str(target / 'api')],
        env={**os.environ, 'PYTHONPYCACHEPREFIX': '/tmp/teavpn-router-ota-compile'})
    unit = 'teavpn-router-ota-candidate-' + tag.rsplit('-', 1)[1]
    metadata = {
        'tag': tag, 'previous': str(previous), 'target': str(target), 'configs': configs,
        'original_files': original, 'original_links': links, 'payload_files': inputs,
        'staged_files': tree_hashes(target), 'staged_links': tree_links(target), 'status': 'preparing',
    }
    write_json(state_file(tag), metadata)
    try:
        run(['systemd-run', '--unit=' + unit, '--property=User=teavpn-api', '--property=Group=teavpn-api',
             '--property=WorkingDirectory=' + str(target / 'api'), '--property=EnvironmentFile=' + ENVIRONMENT,
             '--property=PrivateTmp=true', '--setenv=TEAVPN_BACKGROUND_JOBS=false',
             '--setenv=PYTHONDONTWRITEBYTECODE=1', PYTHON, '-m', 'uvicorn', 'server:app',
             '--host', '127.0.0.1', '--port', str(PORT), '--no-access-log'])
        metadata['security_checks'] = check_api('http://127.0.0.1:' + str(PORT))
        verify_state(metadata)
        metadata['status'] = 'candidate_passed'
        write_json(state_file(tag), metadata)
    finally:
        subprocess.run(['systemctl', 'stop', unit], capture_output=True, timeout=30)
    print(json.dumps({'tag': tag, 'candidate_passed': True, 'security_checks': metadata['security_checks'],
                      'current_preserved': True, 'live_configuration_unchanged': True}))


def verify_state(metadata):
    for filename, digest in metadata['configs'].items():
        if sha(Path(filename)) != digest:
            raise RuntimeError('Live environment/systemd/nginx changed after preparation')
    target = Path(metadata['target'])
    if tree_hashes(target) != metadata['staged_files'] or tree_links(target) != metadata['staged_links']:
        raise RuntimeError('Staged files or symlinks changed after candidate checks')
    unchanged(metadata['original_files'], tree_hashes(target), allowed=set(metadata['payload_files']))
    if tree_links(target) != metadata['original_links']:
        raise RuntimeError('Original release symlinks changed')
    for relative, digest in metadata['payload_files'].items():
        if sha(target / relative) != digest:
            raise RuntimeError('Staged OTA payload changed: ' + relative)
    return target


def switch(target):
    descriptor, name = tempfile.mkstemp(prefix='.current-router-ota-', dir=CURRENT.parent)
    os.close(descriptor)
    temporary = Path(name)
    try:
        temporary.unlink()
        temporary.symlink_to(target)
        os.replace(temporary, CURRENT)
        sync_directory(CURRENT.parent)
    finally:
        temporary.unlink(missing_ok=True)


def restore_previous(metadata):
    try:
        switch(Path(metadata['previous']))
        run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        wait_health('http://127.0.0.1:8001')
    except Exception:
        metadata['status'] = 'rollback_unconfirmed'
        write_json(state_file(metadata['tag']), metadata)
        raise RuntimeError('OTA API previous release recovery is not confirmed') from None
    metadata['status'] = 'rolled_back'
    write_json(state_file(metadata['tag']), metadata)


def activate(tag):
    metadata = json.loads(state_file(tag).read_text())
    if metadata['status'] != 'candidate_passed' or CURRENT.resolve(strict=True) != Path(metadata['previous']):
        raise RuntimeError('Candidate or active release changed')
    previous = Path(metadata['previous'])
    if tree_hashes(previous) != metadata['original_files'] or tree_links(previous) != metadata['original_links']:
        raise RuntimeError('Previous release changed after candidate preparation')
    target = verify_state(metadata)
    metadata['status'] = 'activating'
    write_json(state_file(tag), metadata)
    try:
        switch(target)
        run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        check_api('http://127.0.0.1:8001')
        check_api(PUBLIC)
        check_web(target, metadata['payload_files'])
        verify_state(metadata)
        metadata.update(status='active', activated_at=datetime.now(timezone.utc).isoformat())
        write_json(state_file(tag), metadata)
    except Exception:
        try:
            restore_previous(metadata)
        except Exception:
            raise RuntimeError('OTA API deployment failed; rollback is NOT confirmed') from None
        raise RuntimeError('OTA API deployment failed; previous release restored') from None
    print(json.dumps({'tag': tag, 'active': True, 'public_api_healthy': True,
                      'old_site_preserved': True, 'router_jobs_created': False}))


def rollback(tag):
    metadata = json.loads(state_file(tag).read_text())
    current = CURRENT.resolve(strict=True)
    retry = metadata['status'] in ('activating', 'rollback_unconfirmed') and current == Path(metadata['previous'])
    if current != Path(metadata['target']) and not retry:
        raise RuntimeError('Refusing to replace a different active release')
    restore_previous(metadata)
    print(json.dumps({'tag': tag, 'rolled_back': True}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    command = commands.add_parser('prepare')
    command.add_argument('--payload', required=True)
    command.add_argument('--expected-current', required=True)
    command.add_argument('--web-payload', help='Optional isolated fleet sidecar payload root; existing assets are retained')
    for action in ('activate', 'rollback'):
        commands.add_parser(action).add_argument('tag')
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit('Run as root on the primary server')
    os.umask(0o077)
    # Shared with the original router API deployer to exclude overlapping copies.
    with open('/run/lock/teavpn-router-deploy.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.action == 'prepare':
            prepare(args.payload, args.expected_current, args.web_payload)
        elif args.action == 'activate':
            activate(args.tag)
        else:
            rollback(args.tag)


if __name__ == '__main__':
    main()
