#!/usr/bin/env python3
"""Expose a new immutable signed APK catalog, verifying reused public artifacts.

The signed APK is verified locally by prepare_android_release_catalog.py. This
publisher binds its reviewed digest/certificate, verifies all seven public files,
and never opens a keystore, modifies the previous release or switches the site.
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


def digest(path):
    value = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1048576), b''): value.update(block)
    return value.hexdigest()


def regular(path, checksum, size=None):
    if path.is_symlink() or not path.is_file() or digest(path) != checksum or (size is not None and path.stat().st_size != size):
        raise ValueError('Public artifact differs from the reviewed digest: ' + path.name)


def publish(payload, downloads, certificate):
    plan = json.loads((payload / 'publication-plan.json').read_text())
    previous, catalog = plan['previous'], plan['catalog']
    old_id, new_id = previous['release'], catalog['release']
    if not all(re.fullmatch(r'20[0-9]{6}(?:-[1-9][0-9]*)?', value) for value in (old_id, new_id)) or new_id <= old_id:
        raise ValueError('Expected a new immutable release')
    if catalog['baseUrl'] != f'https://teavpn.cc/downloads/apps/{new_id}/':
        raise ValueError('Noncanonical public download origin')
    if not re.fullmatch('[0-9a-f]{64}', certificate): raise ValueError('Expected certificate fingerprint')
    android = catalog['artifacts']['android']
    if (android.get('certificate_sha256') != certificate or android.get('application_id') != 'app.teavpn.android'
            or android.get('version') != '0.2.8' or android.get('version_code') != 10):
        raise ValueError('Unexpected signed Android release identity')
    keys = {'android', 'windows', 'macIntel', 'macArm', 'linux', 'androidTv', 'webos'}
    if set(catalog['artifacts']) != keys or set(previous['artifacts']) != keys:
        raise ValueError('Unexpected application catalog')
    for key in keys - {'android'}:
        if catalog['artifacts'][key] != previous['artifacts'][key]: raise ValueError('Unrelated application build changed')
    if json.loads((downloads / old_id / 'manifest.json').read_text()) != previous:
        raise ValueError('Published previous catalog changed')
    if json.loads((payload / 'manifest.json').read_text()) != catalog:
        raise ValueError('Payload catalog differs from the publication plan')
    files = [item['file'] for item in catalog['artifacts'].values()]
    if len(set(files)) != len(files) or any(not re.fullmatch('[A-Za-z0-9][A-Za-z0-9._-]{0,150}', name) for name in files):
        raise ValueError('Invalid public artifact filename')
    regular(payload / android['file'], android['sha256'], android['bytes'])
    for key in keys - {'android'}:
        item = catalog['artifacts'][key]; regular(downloads / old_id / item['file'], item['sha256'], item['bytes'])
    sums = (payload / 'SHA256SUMS').read_text().splitlines()
    expected = [f'{item["sha256"]}  {item["file"]}' for item in catalog['artifacts'].values()]
    expected += [f'{digest(payload / "README.txt")}  README.txt']
    if sums != expected: raise ValueError('Checksum list differs from the catalog')
    for name in ('manifest.json', 'README.txt', 'SHA256SUMS'):
        path = payload / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 100000: raise ValueError('Unsafe public metadata')
    target = downloads / new_id
    if target.exists() or target.is_symlink(): raise ValueError('Immutable release already exists')
    stage = downloads / ('.android-stage-' + secrets.token_hex(16))
    stage.mkdir(mode=0o700)
    try:
        for key, item in catalog['artifacts'].items():
            destination = stage / item['file']
            if key == 'android': shutil.copyfile(payload / item['file'], destination); destination.chmod(0o644)
            else:
                source = downloads / old_id / item['file']
                if source.stat().st_mode & 0o444 != 0o444: raise ValueError('Reused download is not public-readable')
                os.link(source, destination)
            regular(destination, item['sha256'], item['bytes'])
        for name in ('manifest.json', 'README.txt', 'SHA256SUMS'):
            shutil.copyfile(payload / name, stage / name); (stage / name).chmod(0o644)
        for path in stage.iterdir():
            with path.open('rb') as stream: os.fsync(stream.fileno())
        stage.chmod(0o755)
        directory = os.open(stage, os.O_RDONLY | os.O_DIRECTORY)
        try: os.fsync(directory)
        finally: os.close(directory)
        if target.exists() or target.is_symlink(): raise ValueError('Immutable target appeared while staging')
        stage.rename(target)
        directory = os.open(downloads, os.O_RDONLY | os.O_DIRECTORY)
        try: os.fsync(directory)
        finally: os.close(directory)
        return {'passed': True, 'release': new_id, 'artifacts_verified': len(keys),
                'android_sha256': android['sha256'], 'certificate_sha256': certificate,
                'previous_release_unchanged': True, 'website_switch_performed': False}
    finally:
        if stage.exists(): shutil.rmtree(stage)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--payload', type=Path, required=True)
    parser.add_argument('--downloads', type=Path, default=Path('/var/www/teavpn-downloads/apps'))
    parser.add_argument('--certificate-sha256', required=True)
    args = parser.parse_args()
    if os.geteuid() != 0: raise SystemExit('Root operator required')
    os.umask(0o077)
    with open('/run/lock/teavpn-app-downloads.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        print(json.dumps(publish(args.payload.resolve(strict=True), args.downloads.resolve(strict=True), args.certificate_sha256)))
