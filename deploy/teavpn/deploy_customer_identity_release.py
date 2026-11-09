#!/usr/bin/env python3
"""Deploy reviewed customer-identity files onto the exact audited live release.

Keep the router, router-control, fleet and mobile-account deployment helpers
beside this file. The payload contains REQUIRED files and manifest.json:
{"schema": 1, "baseline": {"relative/path": "sha256 or null for NEW"},
 "payload": {"relative/path": "sha256"}}. Both maps must contain REQUIRED
exactly. This changes application code only; database migration is separate.
"""
import argparse
from datetime import datetime, timezone
import fcntl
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
    contained_destination, wait_health, switch)
from deploy_mobile_account_release import check_api

STATE = Path('/var/backups/teavpn/customer-identity-deployments')
NEW = 'api/services/customer_identity.py'
REQUIRED = {NEW, 'api/core/dependencies.py', 'api/routes/auth.py',
            'api/services/mobile_account.py', 'api/telegram_bot.py',
            'api/services/router_provisioning.py'}
PORT = 18009


def state_file(tag):
    if not re.fullmatch(r'3\.1\.0-customer-identity-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{4}', tag):
        raise ValueError('Invalid customer identity deployment tag')
    return STATE / (tag + '.json')


def symlinks(root):
    return {str(path.relative_to(root)): os.readlink(path)
            for path in sorted(root.rglob('*')) if path.is_symlink()}


def validate_payload(payload):
    entries = list(payload.rglob('*'))
    if any(path.is_symlink() or not (path.is_file() or path.is_dir()) for path in entries):
        raise ValueError('Payload contains a symlink or special file')
    names = {str(path.relative_to(payload)) for path in entries if path.is_file()}
    if names != REQUIRED | {'manifest.json'}:
        raise ValueError('Unexpected customer identity payload files')
    manifest_path = payload / 'manifest.json'
    if manifest_path.stat().st_size > 65536:
        raise ValueError('Oversized customer identity manifest')
    manifest = json.loads(manifest_path.read_text())
    if (not isinstance(manifest, dict) or set(manifest) != {'schema', 'baseline', 'payload'}
            or type(manifest['schema']) is not int or manifest['schema'] != 1):
        raise ValueError('Unsupported customer identity manifest')
    for key in ('baseline', 'payload'):
        values = manifest[key]
        if not isinstance(values, dict) or set(values) != REQUIRED:
            raise ValueError('Manifest must specify every reviewed file exactly')
        for name, digest in values.items():
            if key == 'baseline' and name == NEW:
                if digest is not None:
                    raise ValueError('New identity helper must be absent in baseline')
            elif not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
                raise ValueError('Invalid SHA256 digest in manifest')
    inputs = {name: sha(payload / name) for name in REQUIRED}
    if inputs != manifest['payload']:
        raise ValueError('Payload content differs from reviewed manifest')
    return manifest['baseline'], inputs


def verify_baseline(previous, baseline):
    for name, digest in baseline.items():
        path = contained_destination(previous, name)
        if digest is None:
            if path.exists():
                raise RuntimeError('Identity helper already exists; audit a new baseline')
        elif not path.is_file() or sha(path) != digest:
            raise RuntimeError('Live file differs from audited baseline: ' + name)


def verify_state(metadata):
    for filename, digest in metadata['configs'].items():
        if sha(Path(filename)) != digest:
            raise RuntimeError('Live configuration changed after preparation')
    target = Path(metadata['target'])
    current_files = tree_hashes(target)
    if current_files != metadata['staged_files'] or symlinks(target) != metadata['original_symlinks']:
        raise RuntimeError('Customer identity candidate changed after checks')
    unchanged(metadata['original_files'], current_files, allowed=REQUIRED)
    if {name: current_files.get(name) for name in REQUIRED} != metadata['payload_files']:
        raise RuntimeError('Candidate differs from reviewed payload')
    return target


def verify_previous(metadata):
    previous = Path(metadata['previous'])
    if (tree_hashes(previous) != metadata['original_files']
            or symlinks(previous) != metadata['original_symlinks']):
        raise RuntimeError('Previous release changed after preparation')
    return previous


def prepare(payload, expected):
    previous = CURRENT.resolve(strict=True)
    if previous != Path(expected).resolve(strict=True):
        raise RuntimeError('Active release changed before preparation')
    payload = Path(payload).resolve(strict=True)
    baseline, inputs = validate_payload(payload)
    verify_baseline(previous, baseline)
    with socket.socket() as check:
        check.bind(('127.0.0.1', PORT))
    tag = '3.1.0-customer-identity-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(2)
    target = RELEASES / tag
    configs = {str(path): sha(path) for path in (*PRESERVE_CONFIGS, Path(ENVIRONMENT)) if path.exists()}
    original, original_symlinks = tree_hashes(previous), symlinks(previous)
    shutil.copytree(previous, target, symlinks=True, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for name in sorted(inputs):
        destination = contained_destination(target, name)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(payload / name, destination)
        destination.chmod(0o644)
    run([PYTHON, '-m', 'compileall', '-q', str(target / 'api')],
        env={**os.environ, 'PYTHONPYCACHEPREFIX': '/tmp/teavpn-customer-identity-compile'})
    metadata = {'tag': tag, 'previous': str(previous), 'target': str(target), 'configs': configs,
                'original_files': original, 'original_symlinks': original_symlinks,
                'baseline_files': baseline, 'payload_files': inputs,
                'staged_files': tree_hashes(target), 'status': 'preparing'}
    verify_state(metadata)
    verify_previous(metadata)
    write_json(state_file(tag), metadata)
    unit = 'teavpn-customer-identity-candidate-' + tag.rsplit('-', 1)[1]
    try:
        run(['systemd-run', '--unit=' + unit, '--property=User=teavpn-api', '--property=Group=teavpn-api',
             '--property=WorkingDirectory=' + str(target / 'api'), '--property=EnvironmentFile=' + ENVIRONMENT,
             '--property=PrivateTmp=true', '--setenv=TEAVPN_BACKGROUND_JOBS=false', '--setenv=PYTHONDONTWRITEBYTECODE=1',
             PYTHON, '-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', str(PORT), '--no-access-log'])
        metadata['security_checks'] = check_api('http://127.0.0.1:' + str(PORT))
        verify_state(metadata)
        metadata['status'] = 'candidate_passed'
        write_json(state_file(tag), metadata)
    finally:
        subprocess.run(['systemctl', 'stop', unit], capture_output=True, timeout=30)
    print(json.dumps({'tag': tag, 'candidate_passed': True, 'security_checks': metadata['security_checks'],
                      'existing_assets_preserved': True, 'live_configuration_unchanged': True}))


def restore_previous(metadata):
    try:
        previous = verify_previous(metadata)
        switch(previous)
        run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        wait_health('http://127.0.0.1:8001')
    except Exception:
        metadata['status'] = 'rollback_unconfirmed'
        write_json(state_file(metadata['tag']), metadata)
        raise RuntimeError('Customer identity deployment rollback is NOT confirmed') from None
    metadata['status'] = 'rolled_back'
    write_json(state_file(metadata['tag']), metadata)


def activate(tag):
    file = state_file(tag)
    metadata = json.loads(file.read_text())
    if metadata['status'] != 'candidate_passed' or CURRENT.resolve(strict=True) != Path(metadata['previous']):
        raise RuntimeError('Candidate or active release changed')
    verify_previous(metadata)
    target = verify_state(metadata)
    try:
        switch(target)
        run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        metadata['local_security_checks'] = check_api('http://127.0.0.1:8001')
        metadata['public_security_checks'] = check_api(PUBLIC)
        verify_state(metadata)
        metadata.update(status='active', activated_at=datetime.now(timezone.utc).isoformat())
        write_json(file, metadata)
    except Exception:
        restore_previous(metadata)
        raise RuntimeError('Customer identity deployment failed; previous release restored') from None
    print(json.dumps({'tag': tag, 'active': True, 'public_api_healthy': True,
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
