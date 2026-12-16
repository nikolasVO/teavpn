#!/usr/bin/env python3
"""Publish a hash-checked API overlay while preserving the actual live release.

Run as root on either application host. The payload is manifest.json plus api/;
manifest format: {"schema_version": 1, "files": {"api/server.py": "<sha256>", ...}}.
Complete router and infrastructure admin sidecars may accompany the API tree.
No database restore, environment rewrite, public DNS change or VPN restart occurs.
"""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
from html.parser import HTMLParser
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shutil
import socket
import stat
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

CURRENT = Path('/opt/teavpn/current')
RELEASES = Path('/opt/teavpn/releases')
STATE = Path('/var/backups/teavpn/checked-api-deployments')
PYTHON = '/opt/teavpn/venv-3.1.0/bin/python'
ENVIRONMENT = '/var/www/vpntea/.env'
CONFIGS = (Path(ENVIRONMENT), Path('/etc/systemd/system/vpntea-backend.service'),
           Path('/etc/nginx/sites-enabled/vpntea'), Path('/etc/teavpn/mobile-entries.json'))
PORT = 18019
BASE = 'http://127.0.0.1:8001'
METHODS = {'get', 'post', 'put', 'patch', 'delete', 'head', 'options', 'trace'}
JSON_FILES = {'api/services/client_template.json', 'api/services/pinned_ru/seed.json'}
WEB_INDEX = 'web/admin/routers/index.html'
WEB_ASSET = re.compile(r'web/admin/routers/assets/router-fleet-[A-Z0-9]{8}\.(?:js|css)')
WEB_NAV = re.compile(r'web/admin/infrastructure/infrastructure-navigation-([a-f0-9]{16})\.js')
SIDECARS = {
    'office': ('web/admin/office/index.html', re.compile(
        r'web/admin/office/assets/office-[a-f0-9]{16}\.(?:js|css)')),
    'routers': (WEB_INDEX, WEB_ASSET),
    'infrastructure': ('web/admin/infrastructure/index.html', re.compile(
        r'web/admin/infrastructure/assets/infrastructure-[A-Z0-9]{8}\.(?:js|css)')),
}
WEB_DIRS = {'web', 'web/admin'} | {
    'web/admin/' + name + suffix for name in SIDECARS for suffix in ('', '/assets')}


# Only obsolete Python history collectors may be removed from a cloned release.
# User records, logs, backups and the previous rollback release are outside this scope.
RETIRED_HISTORY_FILES = frozenset({
    'api/dns_monitor.py', 'api/routes/dns.py', 'api/routes/xray_domains.py',
    'api/services/dns_sniffer.py', 'api/services/domain_monitor.py',
    'api/services/privacy.py', 'api/services/rkn_service.py', 'api/services/xray_log_parser.py',
})
RETIRED_HISTORY_ROUTES = {
    "/api/admin/risk-zones": [
        "get"
    ],
    "/api/admin/rkn/add-blocked": [
        "post"
    ],
    "/api/admin/rkn/check-domain": [
        "post"
    ],
    "/api/admin/rkn/domains": [
        "get"
    ],
    "/api/admin/rkn/domains/{domain}": [
        "delete"
    ],
    "/api/admin/rkn/import": [
        "post"
    ],
    "/api/admin/rkn/import-list": [
        "post"
    ],
    "/api/admin/rkn/import-real": [
        "post"
    ],
    "/api/admin/rkn/sources": [
        "get"
    ],
    "/api/admin/rkn/stats": [
        "get"
    ],
    "/api/admin/stats/top-sites": [
        "get"
    ],
    "/api/admin/users/{user_id}/dns": [
        "get"
    ],
    "/api/admin/users/{user_id}/risk-analysis": [
        "get"
    ],
    "/api/admin/users/{user_id}/stats": [
        "get"
    ],
    "/api/admin/vpn/blocked-attempts": [
        "get"
    ],
    "/api/admin/vpn/logs": [
        "get"
    ],
    "/api/admin/xray/activity-stats": [
        "get"
    ],
    "/api/admin/xray/clients/{client_id}/activity": [
        "get"
    ],
    "/api/admin/xray/domains/client/{uid}": [
        "get"
    ],
    "/api/admin/xray/domains/clients": [
        "get"
    ],
    "/api/admin/xray/domains/collect": [
        "post"
    ],
    "/api/admin/xray/domains/summary": [
        "get"
    ],
    "/api/admin/xray/domains/top": [
        "get"
    ],
    "/api/admin/xray/domains/violations": [
        "get"
    ],
    "/api/admin/xray/parse-logs": [
        "post"
    ],
    "/api/admin/xray/rkn-violations": [
        "get"
    ],
    "/api/dns/check/{domain}": [
        "get"
    ],
    "/api/dns/import-blocklist": [
        "post"
    ],
    "/api/dns/log": [
        "post"
    ],
    "/api/dns/log-batch": [
        "post"
    ],
    "/api/dns/top-blocked": [
        "get"
    ],
    "/api/dns/user-stats/{user_id}": [
        "get"
    ]
}


def retirement_manifest(previous, original_paths):
    """Plan source-only retirement; pin each old file hash or its absence."""
    previous = Path(previous)
    removals = {}
    for name in sorted(RETIRED_HISTORY_FILES):
        path = destination(previous, name)
        if path.exists() and not path.is_file():
            raise ValueError('Retired source must be a regular file: ' + name)
        removals[name] = digest(path) if path.exists() else None
    retired = {path: methods for path, methods in original_paths.items()
               if path in RETIRED_HISTORY_ROUTES and sorted(methods) == RETIRED_HISTORY_ROUTES[path]}
    return {'remove': removals, 'retire_routes': retired}


def validate_retirement(removals, routes, files):
    if not isinstance(removals, dict) or set(removals) != RETIRED_HISTORY_FILES:
        raise ValueError('Retirement must enumerate exactly the obsolete source allowlist')
    if set(removals) & set(files) or any(value is not None and
            (not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{64}', value))
            for value in removals.values()):
        raise ValueError('Invalid source retirement hashes or conflicting payload')
    if not isinstance(routes, dict) or any(path not in RETIRED_HISTORY_ROUTES or
            methods != RETIRED_HISTORY_ROUTES[path] for path, methods in routes.items()):
        raise ValueError('Only exact obsolete history API methods may retire')


def verify_retirement_inputs(previous, removals, routes, original_paths):
    for name, expected in removals.items():
        path = destination(Path(previous), name)
        if expected is None:
            if path.exists():
                raise RuntimeError('Source appeared after retirement plan: ' + name)
        elif not path.is_file() or digest(path) != expected:
            raise RuntimeError('Retired source differs from reviewed hash: ' + name)
    if any(original_paths.get(path) != methods for path, methods in routes.items()):
        raise RuntimeError('Retired API methods changed after planning')


def web_asset(name):
    return WEB_NAV.fullmatch(name) or any(pattern.fullmatch(name) for _, pattern in SIDECARS.values())


def web_path(name):
    return WEB_NAV.fullmatch(name) or any(name == index or pattern.fullmatch(name) for index, pattern in SIDECARS.values())
REQUIRED = {'api/server.py', 'api/routes/__init__.py', 'api/core/config.py',
            'api/core/dependencies.py', 'api/services/subscriptions.py'}
TAG = re.compile(r'3\.1\.0-checked-api-\d{8}T\d{6}Z-[0-9a-f]{8}')


def digest(path):
    value = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1048576), b''):
            value.update(chunk)
    return value.hexdigest()


def strict_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('Duplicate JSON key')
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=pairs)


def tree(root):
    """Hash files without following directory symlinks; retain opaque live links."""
    result = {}
    for directory, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [name for name in dirs if name != '__pycache__']
        for name in dirs + files:
            path = Path(directory) / name
            if path.suffix == '.pyc':
                continue
            relative = path.relative_to(root).as_posix()
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode):
                result[relative] = {'link': os.readlink(path)}
            elif stat.S_ISREG(info.st_mode):
                result[relative] = {'sha256': digest(path), 'mode': stat.S_IMODE(info.st_mode)}
            elif not stat.S_ISDIR(info.st_mode):
                raise ValueError('Special file in release: ' + relative)
    return result


def validate_payload(payload):
    payload = Path(payload)
    if payload.is_symlink() or not payload.is_dir():
        raise ValueError('Payload must be a real directory')
    for directory, dirs, _ in os.walk(payload, followlinks=False):
        for name in dirs:
            path = (Path(directory) / name).relative_to(payload)
            if ((path.parts[0] != 'api' and path.as_posix() not in WEB_DIRS) or any(part.startswith('.') or part.lower() in
                    {'private', 'secrets', 'artifacts', 'credentials', '__pycache__'} for part in path.parts)):
                raise ValueError('Unexpected payload directory')
    actual = tree(payload)
    if 'manifest.json' not in actual or any('link' in value for value in actual.values()):
        raise ValueError('Payload manifest required; symlinks forbidden')
    manifest_path = payload / 'manifest.json'
    if manifest_path.stat().st_size > 1000000:
        raise ValueError('Payload manifest too large')
    manifest = strict_json(manifest_path.read_text())
    if (not isinstance(manifest, dict) or type(manifest.get('schema_version')) is not int
            or manifest['schema_version'] not in (1, 2)
            or set(manifest) != ({'schema_version', 'files'} if manifest['schema_version'] == 1 else
                                {'schema_version', 'files', 'remove', 'retire_routes'})
            or not isinstance(manifest['files'], dict) or not REQUIRED <= manifest['files'].keys()
            or len(manifest['files']) > 1000):
        raise ValueError('Incomplete API manifest')
    files = manifest['files']
    if manifest['schema_version'] == 2:
        validate_retirement(manifest['remove'], manifest['retire_routes'], files)
    if actual.keys() != files.keys() | {'manifest.json'}:
        raise ValueError('Payload files differ from manifest')
    web_files = {name for name in files if name.startswith('web/')}
    remaining_web = set(web_files)
    for sidecar, (index, pattern) in SIDECARS.items():
        selected = {name for name in web_files if name.startswith('web/admin/' + sidecar + '/')}
        if not selected:
            continue
        remaining_web -= selected
        navigation = {name for name in selected if WEB_NAV.fullmatch(name)}
        if len(navigation) > 1 or any(digest(payload / name)[:16] != WEB_NAV.fullmatch(name).group(1) for name in navigation):
            raise ValueError('Invalid infrastructure navigation asset')
        assets = selected - {index} - navigation
        if (index not in selected or len(assets) != 2
                or any(not pattern.fullmatch(name) for name in assets)
                or {PurePosixPath(name).suffix for name in assets} != {'.js', '.css'}):
            raise ValueError(sidecar + ' sidecar requires exactly its index, one JS and one CSS asset')
        if (payload / index).stat().st_size > 4000000:
            raise ValueError('Sidecar index too large')

        class References(HTMLParser):
            def __init__(self):
                super().__init__()
                self.urls = []

            def handle_starttag(self, tag, attrs):
                self.urls.extend(value for name, value in attrs if name in {'src', 'href'})

        references = References()
        references.feed((payload / index).read_text())
        expected_urls = {'/' + name.removeprefix('web/') for name in assets}
        if len(references.urls) != 2 or set(references.urls) != expected_urls:
            raise ValueError(sidecar + ' sidecar index must reference exactly its reviewed JS and CSS')
    if remaining_web:
        raise ValueError('Unreviewed web content outside complete sidecars')
    for name, expected in files.items():
        path = PurePosixPath(name)
        allowed_api = bool(path.parts) and path.parts[0] == 'api' and (path.suffix == '.py' or name in JSON_FILES)
        allowed_web = web_path(name)
        if (not isinstance(expected, str) or not re.fullmatch(r'[0-9a-f]{64}', expected)
                or path.is_absolute() or path.as_posix() != name or '..' in path.parts
                or len(path.parts) < 2 or not (allowed_api or allowed_web)
                or any(part.startswith('.') or part.lower() in {'private', 'secrets', 'artifacts', 'credentials'}
                       for part in path.parts)
                or not re.fullmatch(r'[A-Za-z0-9_./-]+', name)
                or actual[name]['sha256'] != expected
                or (payload / name).stat().st_size > 4000000):
            raise ValueError('Unsafe or mismatched payload path: ' + name)
    result = {'files': files, 'manifest_sha256': digest(manifest_path)}
    if manifest['schema_version'] == 2:
        result.update(remove=manifest['remove'], retire_routes=manifest['retire_routes'])
    return result


def config_hashes():
    result = {}
    paths = set(CONFIGS) | {Path('/etc/nginx/nginx.conf')}
    paths.update(Path('/etc/nginx/sites-enabled').glob('*'))
    paths.update(Path('/etc/systemd/system/vpntea-backend.service.d').glob('*.conf'))
    for path in sorted(paths):
        if path.is_symlink():
            result[str(path)] = {'link': os.readlink(path), 'sha256': digest(path),
                                 'mode': stat.S_IMODE(path.stat().st_mode)}
        elif path.exists():
            if not path.is_file():
                raise ValueError('Configuration is not a regular file')
            result[str(path)] = {'sha256': digest(path), 'mode': stat.S_IMODE(path.stat().st_mode)}
        else:
            result[str(path)] = None
    return result


def destination(target, relative):
    path = target / relative
    for item in (path, *path.parents):
        if item == target:
            break
        if item.is_symlink():
            raise ValueError('Overlay destination contains a symlink: ' + relative)
    if target.resolve() not in path.resolve().parents:
        raise ValueError('Overlay escapes release')
    return path


def run(args, **kwargs):
    return subprocess.run(args, check=True, capture_output=True, text=True, **kwargs)


def request(base, path):
    req = urllib.request.Request(base + path, headers={'Accept': 'application/json'})
    try:
        response = urllib.request.urlopen(req, timeout=5)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        body = response.read(4000001)
        if len(body) > 4000000:
            raise RuntimeError('HTTP response too large')
        return response.status, body, response.headers


def schema_paths(base):
    status, raw, _ = request(base, '/openapi.json')
    paths = strict_json(raw).get('paths') if status == 200 else None
    if not isinstance(paths, dict) or not paths:
        raise RuntimeError('API schema unavailable')
    return {path: sorted(set(value) & METHODS) for path, value in paths.items()}


def wait_health(base):
    for _ in range(30):
        try:
            status, raw, _ = request(base, '/api/health')
            ready, body, _ = request(base, '/api/ready')
            if (status == 200 and strict_json(raw).get('database') == 'connected'
                    and ready == 200 and strict_json(body).get('ok') is True):
                return
        except (OSError, ValueError):
            pass
        time.sleep(1)
    raise RuntimeError('API health/readiness did not pass')


def check_api(base, original_paths, retired_paths=None):
    retired_paths = retired_paths or {}
    if any(path not in RETIRED_HISTORY_ROUTES or methods != RETIRED_HISTORY_ROUTES[path]
           or original_paths.get(path) != methods for path, methods in retired_paths.items()):
        raise ValueError('Invalid API retirement scope')
    wait_health(base)
    actual = schema_paths(base)
    if any(path in actual for path in retired_paths):
        raise RuntimeError('Retired history route is still registered')
    original_paths = {path: methods for path, methods in original_paths.items() if path not in retired_paths}
    if any(path not in actual or not set(methods) <= set(actual[path])
           for path, methods in original_paths.items()):
        raise RuntimeError('Existing API path or method disappeared')
    for path, no_store in (('/api/mobile/v1/account', True),
                           ('/api/router/v1/state', True), ('/api/admin/stats', False)):
        status, _, headers = request(base, path)
        if status != 401 or (no_store and headers.get('Cache-Control', '').lower() != 'no-store'):
            raise RuntimeError('Authentication protection failed: ' + path)
    return {'health': True, 'ready': True, 'existing_paths': len(original_paths), 'auth_checks': 3}


def state_file(tag):
    if not TAG.fullmatch(tag):
        raise ValueError('Invalid deployment tag')
    return STATE / (tag + '.json')


def write_state(metadata):
    STATE.mkdir(parents=True, mode=0o700, exist_ok=True)
    info = STATE.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError('Private owned deployment state directory required')
    descriptor, name = tempfile.mkstemp(prefix='.state-', dir=STATE)
    try:
        with os.fdopen(descriptor, 'w') as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump(metadata, stream, sort_keys=True, indent=2)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, state_file(metadata['tag']))
        directory = os.open(STATE, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        Path(name).unlink(missing_ok=True)


def read_state(tag):
    directory = STATE.lstat()
    if not stat.S_ISDIR(directory.st_mode) or directory.st_uid != os.geteuid() or directory.st_mode & 0o077:
        raise ValueError('Private owned deployment state directory required')
    descriptor = os.open(state_file(tag), os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor) as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_mode & 0o077 or info.st_size > 4000000):
            raise ValueError('Private owned deployment state required')
        result = strict_json(stream.read())
    if result['tag'] != tag or Path(result['target']) != RELEASES / tag:
        raise ValueError('Deployment state target mismatch')
    return result


def current_release():
    if not CURRENT.is_symlink():
        raise ValueError('Current must be the existing release symlink')
    result = CURRENT.resolve(strict=True)
    if result.parent != RELEASES.resolve(strict=True) or not result.is_dir():
        raise ValueError('Current target must be an immutable release directory')
    return result


def verify(metadata, *, payload=True):
    if config_hashes() != metadata['configs']:
        raise RuntimeError('Live configuration changed after preparation')
    if tree(Path(metadata['previous'])) != metadata['original_files']:
        raise RuntimeError('Previous release changed after preparation')
    if tree(Path(metadata['target'])) != metadata['staged_files']:
        raise RuntimeError('Candidate changed after checks')
    if payload and validate_payload(Path(metadata['payload'])) != metadata['payload_receipt']:
        raise RuntimeError('Source payload changed after preparation')


def switch(target):
    temporary = CURRENT.with_name('current.checked-api-next')
    if temporary.exists() or temporary.is_symlink():
        raise RuntimeError('Another API switch is pending')
    try:
        temporary.symlink_to(target)
        os.replace(temporary, CURRENT)
    finally:
        temporary.unlink(missing_ok=True)


def prepare(payload, expected, commit):
    if not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise ValueError('A full Git commit SHA is required')
    expected = Path(expected)
    if not expected.is_absolute():
        raise ValueError('Expected current release must be absolute')
    previous = current_release()
    if previous != expected.resolve(strict=True):
        raise RuntimeError('Active release changed before preparation')
    payload = Path(payload).absolute()
    receipt = validate_payload(payload)
    with socket.socket() as check:
        check.bind(('127.0.0.1', PORT))
    original, configs = tree(previous), config_hashes()
    paths = schema_paths(BASE)
    verify_retirement_inputs(previous, receipt.get('remove', {}), receipt.get('retire_routes', {}), paths)
    tag = '3.1.0-checked-api-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(4)
    target = RELEASES / tag
    shutil.copytree(previous, target, symlinks=True, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for relative in receipt['files']:
        path = destination(target, relative)
        if (web_asset(relative) and path.exists()
                and digest(path) != receipt['files'][relative]):
            raise ValueError('An existing named router asset cannot be overwritten')
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(payload / relative, path)
        path.chmod(0o644)
        parent = path.parent
        while parent != target:
            parent.chmod(0o755)
            parent = parent.parent
    for relative in receipt.get('remove', {}):
        # Only the cloned, not-yet-active release is changed; rollback is preserved.
        destination(target, relative).unlink(missing_ok=True)
    staged = tree(target)
    if any(name in staged for name in receipt.get('remove', {})):
        raise RuntimeError('Retired history source remains in candidate')
    if any(staged.get(name) != value for name, value in original.items()
           if name not in receipt['files'] and name not in receipt.get('remove', {})):
        raise RuntimeError('Unrelated release content changed')
    for relative, expected_digest in receipt['files'].items():
        if staged[relative]['sha256'] != expected_digest:
            raise RuntimeError('Staged API file differs from payload')
    run([PYTHON, '-m', 'compileall', '-q', str(target / 'api')], timeout=60,
        env={**os.environ, 'PYTHONPYCACHEPREFIX': '/tmp/teavpn-checked-api-compile'})
    metadata = {'tag': tag, 'commit': commit, 'previous': str(previous), 'target': str(target),
                'payload': str(payload), 'payload_receipt': receipt, 'configs': configs,
                'original_files': original, 'original_paths': paths, 'staged_files': staged,
                'status': 'preparing'}
    verify(metadata)
    write_state(metadata)
    unit = 'teavpn-checked-api-candidate-' + tag.rsplit('-', 1)[1]
    try:
        run(['systemd-run', '--unit=' + unit, '--property=User=teavpn-api', '--property=Group=teavpn-api',
             '--property=WorkingDirectory=' + str(target / 'api'), '--property=EnvironmentFile=' + ENVIRONMENT,
             '--property=PrivateTmp=true', '--setenv=TEAVPN_BACKGROUND_JOBS=false',
             '--setenv=PYTHONDONTWRITEBYTECODE=1', PYTHON, '-m', 'uvicorn', 'server:app',
             '--host', '127.0.0.1', '--port', str(PORT), '--no-access-log'], timeout=30)
        metadata['checks'] = check_api('http://127.0.0.1:' + str(PORT), paths, receipt.get('retire_routes', {}))
        verify(metadata)
        if current_release() != previous:
            raise RuntimeError('Active release changed during preparation')
    except Exception:
        metadata['status'] = 'candidate_failed'
        write_state(metadata)
        raise
    finally:
        try:
            run(['systemctl', 'stop', unit], timeout=30)
        except Exception:
            metadata['status'] = 'candidate_failed'
            write_state(metadata)
            raise RuntimeError('Candidate unit stop was not confirmed') from None
    metadata['status'] = 'candidate_passed'
    write_state(metadata)
    print(json.dumps({'tag': tag, 'commit': commit, 'candidate_passed': True, 'checks': metadata['checks']}))
    return metadata


def restore(metadata):
    try:
        if current_release() not in (Path(metadata['previous']), Path(metadata['target'])):
            raise RuntimeError('A different release became active; refusing rollback overwrite')
        if tree(Path(metadata['previous'])) != metadata['original_files']:
            raise RuntimeError('Previous release changed; refusing unverified rollback')
        switch(Path(metadata['previous']))
        run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        check_api(BASE, metadata['original_paths'])
    except Exception:
        metadata['status'] = 'rollback_unconfirmed'
        write_state(metadata)
        raise RuntimeError('Previous release rollback is NOT confirmed') from None
    metadata['status'] = 'rolled_back'
    write_state(metadata)


def activate(tag):
    metadata = read_state(tag)
    if metadata['status'] != 'candidate_passed' or current_release() != Path(metadata['previous']):
        raise RuntimeError('Candidate or active release changed')
    verify(metadata)
    try:
        switch(Path(metadata['target']))
        run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        metadata['active_checks'] = check_api(BASE, metadata['original_paths'],
                                             metadata['payload_receipt'].get('retire_routes', {}))
        verify(metadata)
        if current_release() != Path(metadata['target']):
            raise RuntimeError('Active release changed during activation')
        metadata.update(status='active', activated_at=datetime.now(timezone.utc).isoformat())
        write_state(metadata)
    except Exception:
        restore(metadata)
        raise RuntimeError('API activation failed; previous release restored') from None
    print(json.dumps({'tag': tag, 'commit': metadata['commit'], 'active': True, 'checks': metadata['active_checks']}))


def rollback(tag):
    metadata = read_state(tag)
    current = current_release()
    retry = metadata['status'] == 'rollback_unconfirmed' and current == Path(metadata['previous'])
    if current != Path(metadata['target']) and not retry:
        raise RuntimeError('Refusing to replace a different active release')
    restore(metadata)
    print(json.dumps({'tag': tag, 'rolled_back': True}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    command = commands.add_parser('prepare')
    command.add_argument('--payload', required=True)
    command.add_argument('--expected-current', required=True)
    command.add_argument('--commit', required=True)
    for action in ('activate', 'rollback'):
        commands.add_parser(action).add_argument('tag')
    args = parser.parse_args()
    if os.geteuid() != 0 or os.uname().sysname != 'Linux':
        raise SystemExit('Run as root on a Linux application host')
    os.umask(0o077)
    with open('/run/lock/teavpn-fleet-deploy.lock', 'a') as shared, open('/run/lock/teavpn-router-deploy.lock', 'a') as legacy:
        fcntl.flock(shared, fcntl.LOCK_EX)
        fcntl.flock(legacy, fcntl.LOCK_EX)
        if args.action == 'prepare':
            prepare(args.payload, args.expected_current, args.commit)
        elif args.action == 'activate':
            activate(args.tag)
        else:
            rollback(args.tag)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        # Private server logs may contain configuration details. CLI diagnostics
        # only expose the controlled error, never subprocess stdout/stderr.
        raise SystemExit(str(error) if isinstance(error, (ValueError, RuntimeError)) else type(error).__name__) from None
