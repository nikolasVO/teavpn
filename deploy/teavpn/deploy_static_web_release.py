#!/usr/bin/env python3
"""Publish only the primary's customer website with an atomic release switch.

The running API, nginx configuration, admin SPA, account data and downloads
are preserved. A failed public check restores the previous release pointer.
Run on the primary as root, with an explicitly expected current release.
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
import subprocess
import urllib.request

CURRENT = Path('/opt/teavpn/current')
RELEASES = Path('/opt/teavpn/releases')
STATE = Path('/var/backups/teavpn/static-web-deployments')
ALLOWED = {'.html', '.js', '.css', '.json', '.png', '.svg', '.jpg', '.jpeg', '.webp', '.ico', '.gif', '.mp4', '.txt', '.xml', '.pdf', '.woff', '.woff2', '.avif'}
RESERVED = {'admin', 'legacy', 'router', 'router-tools', 'mobile-auth', 'downloads'}
MARKER = b'teavpn-runtime:api:same-origin:v1'


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1048576), b''): h.update(chunk)
    return h.hexdigest()


def tree(root):
    result = {}
    for path in root.rglob('*'):
        relative = path.relative_to(root)
        if '__pycache__' in relative.parts or path.suffix == '.pyc': continue
        if path.is_symlink(): result[str(relative)] = 'link:' + os.readlink(path)
        elif path.is_file(): result[str(relative)] = sha(path)
    return result


def validate(build, previous):
    if not (build / 'index.html').is_file(): raise ValueError('Missing index')
    inputs = {}
    marker = False
    for path in build.rglob('*'):
        relative = path.relative_to(build)
        if path.is_symlink(): raise ValueError('Symlink in public build')
        if path.is_dir(): continue
        if not path.is_file() or path.suffix not in ALLOWED: raise ValueError('Unexpected public file')
        if any(p.startswith('.') for p in relative.parts) or 'ACCESS' in path.name.upper() or relative.parts[0] in RESERVED:
            raise ValueError('Reserved or private public path')
        existing = previous / 'web' / relative
        if relative.parts[0] == 'assets' and existing.exists() and sha(existing) != sha(path):
            raise ValueError('Cannot replace legacy asset')
        inputs['web/' + relative.as_posix()] = sha(path)
        if path.suffix == '.js' and MARKER in path.read_bytes(): marker = True
    if not marker: raise ValueError('Not a confirmed production API build')
    return inputs


def switch(target):
    temporary = CURRENT.with_name('current.static-next')
    if temporary.exists() or temporary.is_symlink(): raise RuntimeError('Another switch is pending')
    temporary.symlink_to(target)
    os.replace(temporary, CURRENT)


def checks(target):
    routes = {route: 'index.html' for route in ['/', '/apps', '/apps#macos', '/login', '/app-login/test', '/dashboard', '/tg']}
    routes.update({'/admin/': 'legacy/index.html', '/admin/routers': 'admin/routers/index.html',
                   '/router/activate/': 'router/activate/index.html'})
    for asset in re.findall(r'(?:src|href)="(/static/[^"?]+)"', (target / 'web/index.html').read_text()):
        routes[asset] = asset.lstrip('/')
    for route, relative in routes.items():
        with urllib.request.urlopen('https://vpntea.store' + route, timeout=30) as response:
            if response.status != 200 or hashlib.sha256(response.read()).hexdigest() != sha(target / 'web' / relative):
                raise RuntimeError('Public page mismatch: ' + route)
    with urllib.request.urlopen('https://vpntea.store/api/mobile/v1/auth/providers', timeout=30) as response:
        providers = json.load(response)
        if response.status != 200 or 'google' not in providers or 'telegram' not in providers:
            raise RuntimeError('Mobile provider discovery failed')
    subprocess.run(['systemctl', 'is-active', '--quiet', 'vpntea-backend', 'nginx', 'xray'], check=True)
    return len(routes) + 2


def publish(build, expected):
    previous = CURRENT.resolve(strict=True)
    if previous != expected.resolve(strict=True): raise RuntimeError('Active release changed')
    inputs = validate(build, previous)
    original = tree(previous)
    tag = '3.1.0-site-apps-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(2)
    target = RELEASES / tag
    shutil.copytree(previous, target, symlinks=True, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for name in inputs:
        destination = target / name
        if destination.is_symlink() or target.resolve() not in destination.resolve().parents:
            raise RuntimeError('Unsafe public destination')
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(build / name.removeprefix('web/'), destination)
        destination.chmod(0o644)
        directory = destination.parent
        while directory != target:
            directory.chmod(0o755); directory = directory.parent
    staged = tree(target)
    if any(original.get(k) != staged.get(k) for k in original.keys() | staged.keys() if k not in inputs):
        raise RuntimeError('Unrelated release file changed')
    if tree(previous) != original or CURRENT.resolve() != previous: raise RuntimeError('Baseline changed while staging')
    meta = {'tag': tag, 'previous': str(previous), 'target': str(target), 'files': inputs, 'status': 'staged'}
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    receipt = STATE / (tag + '.json')
    receipt.write_text(json.dumps(meta, indent=2) + '\n')
    try:
        switch(target)
        meta['public_checks'] = checks(target)
        meta['status'] = 'active'
    except Exception:
        if CURRENT.resolve() == target:
            switch(previous)
            meta['status'] = 'rolled_back'
        else:
            meta['status'] = 'rollback_needs_review'
        raise
    finally:
        receipt.write_text(json.dumps(meta, indent=2) + '\n')
    print(json.dumps({key: meta[key] for key in ['tag', 'previous', 'target', 'status', 'public_checks']}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, required=True)
    parser.add_argument('--expected-current', type=Path, required=True)
    args = parser.parse_args()
    if os.geteuid() != 0: raise SystemExit('Run on the primary as root')
    os.umask(0o077)
    with open('/run/lock/teavpn-fleet-deploy.lock', 'a') as lock, open('/run/lock/teavpn-router-deploy.lock', 'a') as other:
        fcntl.flock(lock, fcntl.LOCK_EX); fcntl.flock(other, fcntl.LOCK_EX)
        publish(args.build.resolve(strict=True), args.expected_current)
