#!/usr/bin/env python3
"""Assemble a credential-free, device-pinned first-migration client kit offline."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import bootstrap_runtime_ota as baseline
import local_runtime_installer as installer

SOURCE = Path(__file__).resolve().parent


def prepare(output, target, public_key, native_bundle=None):
    output = Path(output).absolute()
    if output.exists() or any(path.is_symlink() for path in (output, *output.parents)):
        raise ValueError('FRESH_OUTPUT_DIRECTORY_REQUIRED')
    output.mkdir(parents=True, mode=0o700)
    baseline.private_write(output / 'target.json', (json.dumps(target, sort_keys=True) + '\n').encode())
    installer.load_target(output)
    plan = baseline.prepare(output, Path(public_key), 'stable-2026', native_bundle)
    (output / 'READ-ME.txt').unlink()  # The platform launcher has the end-user instructions.
    for filename, origin in (('installer.py', 'local_runtime_installer.py'),
                             ('legacy_runtime_migration.py', 'legacy_runtime_migration.py'),
                             ('router_bootstrap_session.py', 'router_bootstrap_session.py')):
        source = SOURCE / origin
        raw = installer.regular(source, 2 * 1024 * 1024)
        compile(raw, filename, 'exec')
        baseline.private_write(output / filename, raw)
    records = []
    for source in sorted(output.iterdir()):
        raw = installer.regular(source, 2 * 1024 * 1024)
        records.append({'path': source.name, 'size': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()})
    baseline.private_write(output / 'bundle-public.json', (json.dumps({'format': 1, 'files': records}, sort_keys=True) + '\n').encode())
    installer.verify_public_inventory(output)
    return {'files': len(records), 'runtime_files': len(plan['files']), 'contains_credentials': False,
            'firmware_flashed': False, 'network_layout_changed': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--public-key', type=Path, required=True)
    parser.add_argument('--native-bundle', type=Path)
    parser.add_argument('--device-id', required=True)
    parser.add_argument('--router-id', required=True)
    parser.add_argument('--serial', required=True)
    parser.add_argument('--fingerprint', required=True)
    parser.add_argument('--host', action='append', required=True)
    args = parser.parse_args(argv)
    target = {'format': 1, 'device_id': args.device_id, 'router_id': args.router_id, 'serial': args.serial,
        'ssh_fingerprint': args.fingerprint, 'hosts': args.host,
        'board_name': 'xiaomi,mi-router-ax3000t', 'openwrt': '25.12.6'}
    print(json.dumps(prepare(args.output, target, args.public_key, args.native_bundle), sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
