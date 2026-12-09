#!/usr/bin/env python3
"""Stage/activate the fleet sidecar while preserving the existing production SPA.

Root operator tool, run on the primary. No firmware is written by this tool.
The previous release and systemd/nginx configuration are preserved for rollback.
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
import time
import urllib.error
import urllib.request

from deploy_router_release import (CURRENT, RELEASES, PYTHON, ENVIRONMENT, PUBLIC,
    PRESERVE_CONFIGS, run, sha, write_json, tree_hashes, unchanged,
    contained_destination, request, wait_health, check_api as check_existing_api, switch)

STATE = Path('/var/backups/teavpn/fleet-deployments')
PATCHED = {'api/routes/__init__.py', 'api/server.py', 'web/index.html', 'web/legacy/index.html'}
PREFIXES = ('api/routes/router_fleet.py', 'api/services/router_fleet.py', 'api/services/router_support.py', 'api/services/router_installation.py',
            'api/services/router_ota.py',
            'web/admin/routers/', 'web/router-tools/')
PORT = 18003
PUBLIC = 'https://teavpn.cc'
NGINX = Path('/etc/nginx/sites-enabled/teavpn-ha')
PRESERVE_CONFIGS = tuple(dict.fromkeys((*PRESERVE_CONFIGS, NGINX)))
ROUTING = '''    # TeaVPN fleet: exact SPA routes avoid directory redirects on the origin port.
    location = /admin { add_header Cache-Control "no-cache" always; try_files /index.html =404; }
    location = /admin/ { add_header Cache-Control "no-cache" always; try_files /index.html =404; }
    location = /admin/routers { add_header Cache-Control "no-cache" always; try_files /admin/routers/index.html =404; }
'''


def patch_nginx(text):
    # The current HA vhosts already serve the separate legacy admin SPA.
    # Accept only the audited exact bodies, preserving the entire nginx file.
    ha_routes = {'/admin': '/legacy/index.html', '/admin/': '/legacy/index.html', '/admin/routers': '/admin/routers/index.html'}
    ha_matches = []
    for route, entry in ha_routes.items():
        blocks = re.findall(r'location\s*=\s*' + re.escape(route) + r'\s*\{([^{}]*)\}', text)
        expected = 'root /opt/teavpn/current/web; try_files ' + entry + ' =404;'
        ha_matches.append(bool(blocks) and all(' '.join(block.split()) == expected for block in blocks))
    if all(ha_matches):
        return text
    if '# TeaVPN fleet:' in text:
        if text.count(ROUTING) != 1:
            raise ValueError('Unexpected existing fleet routing')
        return text
    for route in ('/admin', '/admin/', '/admin/routers'):
        if re.search(r'location\s*=\s*' + re.escape(route) + r'\s*\{', text):
            raise ValueError('Review existing exact admin routing')
    anchor = '    root /opt/teavpn/current/web;\n    index index.html;\n'
    if text.count(anchor) != 1 or text.count('listen 127.0.0.1:8443 ssl;') != 1:
        raise ValueError('Unexpected origin vhost; refusing broad nginx replacement')
    return text.replace(anchor, anchor + ROUTING, 1)


def replace_config(path, value):
    info = path.stat()
    descriptor, name = tempfile.mkstemp(prefix='.' + path.name + '.fleet-', dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, 'w') as stream:
            os.fchmod(stream.fileno(), info.st_mode & 0o777)
            os.fchown(stream.fileno(), info.st_uid, info.st_gid)
            stream.write(value); stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def install_routes(metadata):
    key = str(NGINX)
    path = NGINX.resolve(strict=True)
    original = path.read_text()
    if sha(path) != metadata['configs'].get(key):
        raise RuntimeError('Nginx changed before the bounded routing patch')
    patched = patch_nginx(original)
    if patched == original:
        return False
    backup = state_file(metadata['tag']).with_suffix('.nginx-before')
    backup.write_text(original); backup.chmod(0o600)
    receipt = {'path': str(path), 'backup': str(backup), 'before_sha256': sha(path),
               'after_sha256': hashlib.sha256(patched.encode()).hexdigest(), 'restored': False}
    metadata['routing'] = receipt
    write_json(state_file(metadata['tag']), metadata)
    replace_config(path, patched)
    try:
        run(['nginx', '-t']); run(['systemctl', 'reload', 'nginx'], timeout=30)
    except Exception:
        replace_config(path, original)
        run(['nginx', '-t']); run(['systemctl', 'reload', 'nginx'], timeout=30)
        receipt['restored'] = True
        write_json(state_file(metadata['tag']), metadata)
        raise
    metadata['configs'][key] = sha(path)
    write_json(state_file(metadata['tag']), metadata)
    return True


def restore_routes(metadata):
    receipt = metadata.get('routing')
    if not receipt or receipt.get('restored'):
        return
    path, backup = Path(receipt['path']), Path(receipt['backup'])
    current = sha(path)
    if current not in (receipt['before_sha256'], receipt['after_sha256']) or sha(backup) != receipt['before_sha256']:
        raise RuntimeError('Routing changed; automatic restoration is not safe')
    if current == receipt['after_sha256']:
        replace_config(path, backup.read_text())
    run(['nginx', '-t']); run(['systemctl', 'reload', 'nginx'], timeout=30)
    metadata['configs'][str(NGINX)] = sha(path)
    receipt['restored'] = True


def check_admin_routes(target):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    admin_entry = 'web/legacy/index.html' if (target / 'web/legacy/index.html').is_file() else 'web/index.html'
    for url, relative in (('/admin', admin_entry), ('/admin/', admin_entry),
                          ('/admin/routers', 'web/admin/routers/index.html')):
        matched = False
        # A successful reload returns before old nginx workers have drained.
        # Require the original URL itself to serve the file; never follow the
        # old directory redirect to an internal origin port.
        for attempt in range(10):
            try:
                req = urllib.request.Request(PUBLIC + url, headers={'Cache-Control': 'no-cache'})
                with opener.open(req, timeout=10) as response:
                    matched = response.status == 200 and hashlib.sha256(response.read(2_000_000)).hexdigest() == sha(target / relative)
            except (OSError, urllib.error.URLError):
                matched = False
            if matched:
                break
            time.sleep(0.5)
        if not matched:
            raise RuntimeError('Admin entry route failed: ' + url)


def patch_routes(text):
    imported = 'from .router_fleet import router as router_fleet_router\n'
    included = 'api_router.include_router(router_fleet_router)\n'
    if 'router_fleet_router' in text:
        if text.count(imported) == text.count(included) == 1 and text.count('router_fleet_router') == 2:
            return text
        raise ValueError('Unexpected existing fleet route registration')
    anchor = 'from .router_devices import router as router_devices_router\n'
    if text.count(anchor) != 1 or text.count('api_router.include_router(router_devices_router)') != 1:
        raise ValueError('Expected the audited router API registration')
    return text.replace(anchor, anchor + imported, 1) + '\n' + included


def patch_startup(text):
    addition = ('    from services.router_fleet import ensure_indexes as ensure_fleet_indexes\n'
                '    await ensure_fleet_indexes(db)')
    if 'ensure_fleet_indexes' in text:
        if text.count(addition) == 1 and text.count('ensure_fleet_indexes') == 2:
            return text
        raise ValueError('Unexpected existing fleet startup')
    anchor = '    await ensure_router_indexes(db)'
    if text.count(anchor) != 1:
        raise ValueError('Expected the audited router startup')
    return text.replace(anchor, anchor + '\n' + addition, 1)


def patch_navigation(text, filename):
    if not re.fullmatch(r'fleet-navigation-[0-9a-f]{16}\.js', filename):
        raise ValueError('Unexpected navigation filename')
    tag = '<script defer src="/router-tools/' + filename + '" data-teavpn-fleet-navigation></script>'
    existing = r'<script defer src="/router-tools/fleet-navigation-[0-9a-f]{16}\.js" data-teavpn-fleet-navigation></script>'
    if 'data-teavpn-fleet-navigation' in text:
        if len(re.findall(existing, text)) != 1:
            raise ValueError('Unexpected existing fleet navigation bootstrap')
        return re.sub(existing, lambda _: tag, text)
    if text.count('</body>') != 1:
        raise ValueError('Expected one existing SPA body')
    return text.replace('</body>', tag + '\n</body>', 1)


def state_file(tag):
    if not re.fullmatch(r'3\.1\.0-fleet-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{4}', tag):
        raise ValueError('Invalid deployment tag')
    return STATE / (tag + '.json')


def check_api(base):
    count = check_existing_api(base)
    for path, method, body in (
        ('/api/admin/routers', 'GET', None), ('/api/admin/routers/stations', 'GET', None),
        ('/api/admin/routers/jobs', 'GET', None), ('/api/admin/routers/audit', 'GET', None),
        ('/api/admin/routers/enrollments', 'POST', {'kind': 'station', 'name': 'Probe', 'platform': 'macos'}),
        ('/api/router/fleet/v1/agent/heartbeat', 'POST', {}),
        ('/api/router/fleet/v1/agent/jobs/claim', 'POST', {}),
        ('/api/router/fleet/v1/agent/revoke', 'POST', {}),
        ('/api/router/fleet/v1/agent/support/claim', 'POST', {}),
        ('/api/admin/routers/probe/support', 'POST', {'reason': 'Security probe', 'idempotency_key': '11111111-2222-4333-8444-555555555555'}),
    ):
        status, _, headers = request(base, path, method, body)
        if status != 401 or headers.get('Cache-Control', '').lower() != 'no-store':
            raise RuntimeError('Fleet authentication regression: ' + path)
        count += 1
    return count


def validate_payload(payload):
    inputs = tree_hashes(payload)
    required = ('api/routes/router_fleet.py', 'api/services/router_fleet.py', 'api/services/router_support.py', 'api/services/router_installation.py',
                'web/admin/routers/index.html', 'web/router-tools/station-package.json')
    if not all(name in inputs for name in required):
        raise ValueError('Incomplete fleet payload')
    if any(path.is_symlink() for path in payload.rglob('*')):
        raise ValueError('Payload symlinks are forbidden')
    for name in inputs:
        if not any(name.startswith(p) if p.endswith('/') else name == p for p in PREFIXES):
            raise ValueError('Unexpected fleet payload path: ' + name)
    manifest = json.loads((payload / 'web/router-tools/station-package.json').read_text())
    filename, digest = manifest.get('filename', ''), manifest.get('sha256', '')
    if (not re.fullmatch(r'teavpn-station-[0-9a-f]{16}\.zip', filename)
            or not re.fullmatch(r'[0-9a-f]{64}', digest)
            or filename != 'teavpn-station-' + digest[:16] + '.zip'
            or manifest.get('url') != '/router-tools/' + filename):
        raise ValueError('Invalid station download manifest')
    archive = payload / 'web/router-tools' / filename
    if sha(archive) != digest or archive.stat().st_size != manifest.get('size') or archive.stat().st_size > 2_000_000:
        raise ValueError('Station download does not match its digest')
    navigation = [name for name in inputs if re.fullmatch(r'web/router-tools/fleet-navigation-[0-9a-f]{16}\.js', name)]
    if len(navigation) != 1 or Path(navigation[0]).stem != 'fleet-navigation-' + inputs[navigation[0]][:16]:
        raise ValueError('One content-addressed navigation bridge is required')
    return inputs, Path(navigation[0]).name


def prepare(payload, expected):
    previous = CURRENT.resolve(strict=True)
    if previous != Path(expected).resolve(strict=True):
        raise RuntimeError('Active release changed before preparation')
    # Validate routing before switching the API, including on migrated hosts.
    if not NGINX.is_file():
        raise RuntimeError('Expected the current teavpn-ha nginx site')
    patch_nginx(NGINX.read_text())
    payload = Path(payload).resolve(strict=True)
    inputs, navigation = validate_payload(payload)
    with socket.socket() as check:
        check.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        check.bind(('127.0.0.1', PORT))
    tag = '3.1.0-fleet-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(2)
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
        shutil.copyfile(payload / relative, destination)
        destination.chmod(0o644)
    for relative, patch in (('api/routes/__init__.py', patch_routes), ('api/server.py', patch_startup)):
        path = target / relative
        path.write_text(patch(path.read_text())); path.chmod(0o644)
    index = target / ('web/legacy/index.html' if (target / 'web/legacy/index.html').is_file() else 'web/index.html')
    index.write_text(patch_navigation(index.read_text(), navigation)); index.chmod(0o644)
    run([PYTHON, '-m', 'compileall', '-q', str(target / 'api')],
        env={**os.environ, 'PYTHONPYCACHEPREFIX': '/tmp/teavpn-fleet-compile'})
    unchanged(original, tree_hashes(target), allowed=PATCHED | set(inputs))
    unit = 'teavpn-fleet-candidate-' + tag.rsplit('-', 1)[1]
    metadata = {'tag': tag, 'previous': str(previous), 'target': str(target), 'configs': configs,
                'original_files': original, 'payload_files': inputs, 'staged_files': tree_hashes(target), 'status': 'preparing'}
    write_json(state_file(tag), metadata)
    run(['systemd-run', '--unit=' + unit, '--property=User=teavpn-api', '--property=Group=teavpn-api',
         '--property=WorkingDirectory=' + str(target / 'api'), '--property=EnvironmentFile=' + ENVIRONMENT,
         '--property=PrivateTmp=true', '--setenv=TEAVPN_BACKGROUND_JOBS=false', '--setenv=PYTHONDONTWRITEBYTECODE=1',
         PYTHON, '-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', str(PORT), '--no-access-log'])
    try:
        metadata['security_checks'] = check_api('http://127.0.0.1:' + str(PORT))
        metadata['status'] = 'candidate_passed'
        write_json(state_file(tag), metadata)
    finally:
        subprocess.run(['systemctl', 'stop', unit], capture_output=True)
    print(json.dumps({'tag': tag, 'candidate_passed': True, 'security_checks': metadata['security_checks'],
                      'old_site_preserved': True, 'live_configuration_unchanged': True}))


def verify_state(metadata):
    for filename, digest in metadata['configs'].items():
        if sha(Path(filename)) != digest:
            raise RuntimeError('Live systemd/nginx changed after preparation')
    target = Path(metadata['target'])
    if tree_hashes(target) != metadata['staged_files']:
        raise RuntimeError('Staged files changed after candidate checks')
    unchanged(metadata['original_files'], tree_hashes(target), allowed=PATCHED | set(metadata['payload_files']))
    return target


def check_web(target):
    # HA serves the public site from its own release pointer. The API release's
    # legacy/index.html is the admin SPA; its unused index is not the homepage.
    admin_entry = 'web/legacy/index.html' if (target / 'web/legacy/index.html').is_file() else 'web/index.html'
    names = ['web/admin/routers/index.html', admin_entry]
    names += [str(path.relative_to(target)) for path in (target / 'web/admin/routers/assets').iterdir() if path.is_file()]
    manifest = json.loads((target / 'web/router-tools/station-package.json').read_text())
    names += ['web/router-tools/station-package.json', 'web/router-tools/' + manifest['filename']]
    names += [str(path.relative_to(target)) for path in (target / 'web/router-tools').glob('fleet-navigation-*.js')]
    for relative in names:
        url = '/admin/routers/' if relative == 'web/admin/routers/index.html' else '/' if relative == 'web/index.html' else '/' + relative.removeprefix('web/')
        status, body, _ = request(PUBLIC, url)
        if status != 200 or hashlib.sha256(body).hexdigest() != sha(target / relative):
            raise RuntimeError('Fleet asset not served correctly: ' + url)


def activate(tag):
    file = state_file(tag); metadata = json.loads(file.read_text())
    if metadata['status'] != 'candidate_passed' or CURRENT.resolve(strict=True) != Path(metadata['previous']):
        raise RuntimeError('Candidate or current release changed')
    unchanged(metadata['original_files'], tree_hashes(Path(metadata['previous'])), allowed=set())
    target = verify_state(metadata)
    try:
        switch(target); run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        install_routes(metadata)
        check_api('http://127.0.0.1:8001'); check_api(PUBLIC); check_web(target); check_admin_routes(target); verify_state(metadata)
        metadata.update(status='active', activated_at=datetime.now(timezone.utc).isoformat())
        write_json(file, metadata)
    except Exception as error:
        metadata['activation_error'] = {'type': type(error).__name__, 'message': str(error)[:1000]}
        write_json(file, metadata)
        try:
            restore_previous(metadata)
        except Exception:
            raise RuntimeError('Fleet deployment failed; rollback is NOT confirmed') from None
        raise RuntimeError('Fleet deployment failed; previous release restored') from None
    print(json.dumps({'tag': tag, 'active': True, 'public_api_healthy': True,
                      'fleet_page_live': True, 'station_package_live': True, 'old_site_preserved': True}))


def rollback(tag):
    file = state_file(tag); metadata = json.loads(file.read_text())
    current = CURRENT.resolve(strict=True)
    retry = metadata['status'] == 'rollback_unconfirmed' and current == Path(metadata['previous'])
    if current != Path(metadata['target']) and not retry:
        raise RuntimeError('Refusing to replace a different active release')
    restore_previous(metadata)
    print(json.dumps({'rolled_back': True, 'tag': tag}))


def restore_previous(metadata):
    failed = False
    try:
        restore_routes(metadata)
    except Exception:
        failed = True
    # Routing recovery and API recovery are independent. A failed nginx reload
    # must never prevent switching the API back to the previous release.
    try:
        switch(Path(metadata['previous'])); run(['systemctl', 'restart', 'vpntea-backend'], timeout=60)
        wait_health('http://127.0.0.1:8001')
    except Exception:
        failed = True
    metadata['status'] = 'rollback_unconfirmed' if failed else 'rolled_back'
    write_json(state_file(metadata['tag']), metadata)
    if failed:
        raise RuntimeError('Previous release recovery is not fully confirmed')


def repair_routes(tag):
    file = state_file(tag); metadata = json.loads(file.read_text())
    if metadata['status'] != 'active' or CURRENT.resolve(strict=True) != Path(metadata['target']):
        raise RuntimeError('Only the active fleet release can repair its routes')
    target = verify_state(metadata)
    changed = install_routes(metadata)
    try:
        check_admin_routes(target); check_web(target); check_api(PUBLIC); verify_state(metadata)
    except Exception:
        if changed:
            restore_routes(metadata); write_json(file, metadata)
        raise
    write_json(file, metadata)
    print(json.dumps({'tag': tag, 'admin_routes_healthy': True, 'exact_routes_added': 3,
                      'other_nginx_routes_preserved': True}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    command = sub.add_parser('prepare'); command.add_argument('--payload', required=True); command.add_argument('--expected-current', required=True)
    for action in ('activate', 'rollback', 'repair-routes'):
        sub.add_parser(action).add_argument('tag')
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit('Run as root on the primary server')
    os.umask(0o077)
    with open('/run/lock/teavpn-fleet-deploy.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.action == 'prepare': prepare(args.payload, args.expected_current)
        elif args.action == 'activate': activate(args.tag)
        elif args.action == 'repair-routes': repair_routes(args.tag)
        else: rollback(args.tag)


if __name__ == '__main__':
    main()
