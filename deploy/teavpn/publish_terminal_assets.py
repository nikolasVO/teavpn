#!/usr/bin/env python3
"""Atomically publish the canonical customer SPA without touching nginx or API.

Run on each web host with a reviewed build, SHA-256 manifest and explicit live
release. Existing immutable assets remain available to in-flight browser tabs.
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
import stat
import subprocess
import tempfile

CURRENT = Path('/var/www/teavpn-terminal/current')
RELEASES = CURRENT.parent / 'releases'
STATE = Path('/var/backups/teavpn/terminal-assets')
MARKER = b'teavpn-runtime:api:same-origin:v1'
EXTENSIONS = {'.html', '.js', '.css', '.json', '.png', '.svg', '.jpg', '.jpeg', '.webp', '.ico', '.gif', '.txt', '.xml', '.woff', '.woff2', '.avif', '.pdf', '.mp4'}
RESERVED = {'admin', 'legacy', 'api', 'router', 'router-tools', 'mobile-auth', 'downloads', 'private', 'secrets', 'credentials', 'artifacts'}


def sha(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1048576), b''): result.update(chunk)
    return result.hexdigest()


def tree(root):
    result = {}
    for directory, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            path = Path(directory) / name
            info = path.lstat()
            relative = path.relative_to(root).as_posix()
            if stat.S_ISLNK(info.st_mode): result[relative] = {'link': os.readlink(path)}
            elif stat.S_ISREG(info.st_mode): result[relative] = {'sha256': sha(path), 'mode': stat.S_IMODE(info.st_mode)}
            elif not stat.S_ISDIR(info.st_mode): raise ValueError('Special file in public tree')
    return result


def validate(build, manifest):
    if build.is_symlink() or not build.is_dir(): raise ValueError('Real build directory required')
    actual = tree(build)
    if (not isinstance(manifest, dict) or set(manifest) != {'schema', 'files'}
            or manifest['schema'] != 1 or not isinstance(manifest['files'], dict)
            or actual.keys() != manifest['files'].keys() or 'index.html' not in actual
            or len(actual) > 3000): raise ValueError('Build differs from manifest')
    marker = False
    for name, value in actual.items():
        path = Path(name)
        if (not re.fullmatch(r'[A-Za-z0-9_./-]+', name) or path.is_absolute() or '..' in path.parts
                or any(part.startswith('.') or part.lower() in RESERVED for part in path.parts)
                or 'ACCESS' in path.name.upper() or path.suffix not in EXTENSIONS
                or 'link' in value or value['sha256'] != manifest['files'][name]
                or (build / name).stat().st_size > 50000000): raise ValueError('Unsafe public build entry')
        if path.suffix == '.js' and MARKER in (build / name).read_bytes(): marker = True
    if not marker: raise ValueError('Production same-origin API marker required')
    return actual


def switch(target):
    descriptor, name = tempfile.mkstemp(prefix='.terminal-link-', dir=CURRENT.parent)
    os.close(descriptor)
    os.unlink(name)
    try:
        os.symlink(target, name)
        os.replace(name, CURRENT)
        directory = os.open(CURRENT.parent, os.O_RDONLY | os.O_DIRECTORY)
        try: os.fsync(directory)
        finally: os.close(directory)
    finally:
        if os.path.lexists(name): os.unlink(name)


def checks(target):
    cases = {route: 'index.html' for route in ('/', '/apps', '/login', '/dashboard')}
    for url in re.findall(r'(?:src|href)="(/static/[^"?]+)"', (target / 'index.html').read_text()):
        cases[url] = url.lstrip('/')
    if len(cases) < 6: raise RuntimeError('Missing generated entrypoint assets')
    for route, relative in cases.items():
        response = subprocess.run(['curl', '--disable', '--silent', '--show-error', '--fail', '--proxy', '',
            '--noproxy', '*', '--max-time', '20', '--max-filesize', '5000000', '--resolve',
            'teavpn.cc:443:127.0.0.1', 'https://teavpn.cc' + route], capture_output=True, timeout=25, check=True)
        if hashlib.sha256(response.stdout).hexdigest() != sha(target / relative):
            raise RuntimeError('Served customer website differs: ' + route)
    return len(cases)


def publish(build, manifest, expected):
    if not CURRENT.is_symlink(): raise ValueError('Expected existing terminal release pointer')
    previous = CURRENT.resolve(strict=True)
    if previous != expected.resolve(strict=True): raise ValueError('Active terminal release changed')
    inputs = validate(build, manifest)
    original = tree(previous)
    for name, value in inputs.items():
        if name.startswith(('static/', 'assets/')) and name in original and original[name] != value:
            # Modes may vary; immutable content may not.
            if original[name].get('sha256') != value['sha256']: raise ValueError('Immutable asset collision')
    tag = 'site-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(6)
    target = RELEASES / tag
    shutil.copytree(previous, target, symlinks=True)
    target.chmod(0o755)
    try:
        for name in inputs:
            destination = target / name
            for part in (destination, *destination.parents):
                if part == target: break
                if part.is_symlink(): raise ValueError('Public destination symlink')
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(build / name, destination)
            destination.chmod(0o644)
            with destination.open('rb') as stream: os.fsync(stream.fileno())
            parent = destination.parent
            while parent != target:
                parent.chmod(0o755); parent = parent.parent
        staged = tree(target)
        if any(staged.get(name) != value for name, value in original.items() if name not in inputs):
            raise ValueError('Unrelated public file changed')
        if CURRENT.resolve() != previous or tree(previous) != original: raise ValueError('Baseline changed while staging')
        STATE.mkdir(parents=True, mode=0o700, exist_ok=True)
        if STATE.is_symlink() or STATE.stat().st_mode & 0o077: raise ValueError('Private receipt directory required')
        receipt = STATE / (tag + '.json')
        metadata = {'tag': tag, 'previous': str(previous), 'target': str(target), 'files': manifest['files'], 'status': 'staged'}
        def record():
            descriptor, temporary = tempfile.mkstemp(prefix='.receipt-', dir=STATE)
            try:
                with os.fdopen(descriptor, 'w') as stream:
                    os.fchmod(stream.fileno(), 0o600)
                    json.dump(metadata, stream, indent=2); stream.write('\n'); stream.flush(); os.fsync(stream.fileno())
                os.replace(temporary, receipt)
            finally:
                if os.path.exists(temporary): os.unlink(temporary)
        record()
        try:
            switch(target)
            metadata['checks'] = checks(target)
            metadata['status'] = 'active'
        except BaseException:
            try:
                if CURRENT.resolve() == target and tree(previous) == original:
                    switch(previous)
                if CURRENT.resolve() != previous or tree(previous) != original:
                    raise RuntimeError('Previous website changed during rollback')
                metadata['rollback_checks'] = checks(previous)
                metadata['status'] = 'rolled_back'
            except BaseException:
                metadata['status'] = 'rollback_unconfirmed'
                raise RuntimeError('Customer website rollback is NOT confirmed') from None
            raise
        finally: record()
        return {key: metadata[key] for key in ('tag', 'previous', 'target', 'status', 'checks')}
    except BaseException:
        # Keep a published generation or recorded rollback for operator review.
        if CURRENT.resolve() != target and not (STATE / (tag + '.json')).exists(): shutil.rmtree(target)
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--expected-current', type=Path, required=True)
    args = parser.parse_args()
    if os.geteuid() != 0: raise SystemExit('Root operator required')
    os.umask(0o077)
    with open('/run/lock/teavpn-fleet-deploy.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        print(json.dumps(publish(args.build.resolve(strict=True), json.loads(args.manifest.read_text()), args.expected_current)))
