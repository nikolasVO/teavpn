#!/usr/bin/env python3
"""Update the existing shared website with PKCE Google login for native apps.

Uses the account-web helper's audited activation/rollback. The nginx content,
legacy admin entry, router pages and unrelated API modules remain unchanged.
"""
import argparse
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess

import deploy_account_web_release as base

API = {'api/routes/__init__.py', 'api/routes/google_auth.py', 'api/services/google_auth.py', 'api/services/native_google_auth.py'}
NEW = 'api/services/native_google_auth.py'
PORT = 18012
original_checks = base.check_api


def patch_routes(value):
    anchor = 'from .google_auth import router as google_auth_router\n'
    if value.count(anchor) != 1 or 'native_google_auth_router' in value:
        raise ValueError('Unexpected Google route registration')
    return value.replace(anchor, anchor + 'from .google_auth import native_router as native_google_auth_router\n') + '\napi_router.include_router(native_google_auth_router)\n'


def native_checks(url):
    for path, method, body, expected in [
        ('/api/mobile/v1/auth/providers', 'GET', None, 200),
        ('/api/mobile/v1/auth/google/request/probe', 'GET', None, 404),
        ('/api/mobile/v1/auth/google/start', 'POST', {'installation_id': 'ffffffff-ffff-4fff-bfff-ffffffffffff', 'code_challenge': 'A'*43, 'platform': 'ios'}, 503),
        ('/api/mobile/v1/auth/google/confirm', 'POST', {'request_id': 'mga_'+'A'*24, 'credential': 'x'*64, 'user_code': 'AAAA-BBBB', 'consent': True}, 403),
    ]:
        status, data, headers = base.request(url, path, method, body)
        if status != expected or headers.get('Cache-Control') != 'no-store':
            raise RuntimeError('Native Google endpoint failed: ' + path)
        if path.endswith('/providers') and json.loads(data)['google']['enabled'] is not False:
            raise RuntimeError('Unexpected Google provider configuration')
    return 4


def validate(payload, previous):
    if any(p.is_symlink() or not (p.is_file() or p.is_dir()) for p in payload.rglob('*')):
        raise ValueError('Payload contains non-regular entries')
    manifest = json.loads((payload/'manifest.json').read_text())
    inputs = base.tree_hashes(payload); inputs.pop('manifest.json')
    if manifest.get('schema') != 1 or inputs != manifest.get('payload') or set(manifest['baseline']) != API:
        raise ValueError('Payload differs from reviewed manifest')
    for name, digest in manifest['baseline'].items():
        path = base.contained_destination(previous, name)
        if digest is None:
            if name != NEW or path.exists(): raise ValueError('Expected absent native Google helper')
        elif not path.is_file() or base.sha(path) != digest:
            raise ValueError('Live code changed: ' + name)
    if not API <= inputs.keys() or 'web/index.html' not in inputs:
        raise ValueError('Incomplete native login release')
    if (payload/'api/routes/__init__.py').read_text() != patch_routes((previous/'api/routes/__init__.py').read_text()):
        raise ValueError('Unrelated route change')
    marker = False
    for name in inputs:
        if name in API: continue
        path = Path(name)
        if (not name.startswith('web/') or any(p.startswith('.') for p in path.parts)
                or path.suffix not in base.ALLOWED or 'ACCESS' in path.name.upper()
                or name.startswith(('web/admin/', 'web/legacy/', 'web/router/', 'web/router-tools/', 'web/mobile-auth/'))):
            raise ValueError('Unexpected public file: ' + name)
        if name.startswith('web/assets/') and (previous/name).exists() and base.sha(previous/name) != inputs[name]:
            raise ValueError('Cannot replace legacy asset')
        marker = marker or path.suffix == '.js' and base.MARKER in (payload/name).read_bytes()
    if not marker: raise ValueError('Not a same-origin production build')
    return inputs


def prepare(payload, expected):
    previous = base.CURRENT.resolve(strict=True)
    if previous != Path(expected).resolve(strict=True): raise RuntimeError('Active release changed')
    payload = Path(payload).resolve(strict=True); inputs = validate(payload, previous)
    with socket.socket() as check: check.bind(('127.0.0.1', PORT))
    tag = '3.1.0-account-web-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(2)
    target = base.RELEASES/tag; original = base.tree_hashes(previous)
    shutil.copytree(previous, target, symlinks=True, ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    for name in inputs:
        dest = base.contained_destination(target, name); dest.parent.mkdir(parents=True,exist_ok=True)
        directory = dest.parent
        while directory != target: directory.chmod(0o755); directory = directory.parent
        shutil.copyfile(payload/name, dest); dest.chmod(0o644)
    base.unchanged(original, base.tree_hashes(target), allowed=set(inputs))
    config = base.NGINX.read_text()
    meta = {'tag':tag,'previous':str(previous),'target':str(target),'original':original,'staged':base.tree_hashes(target),
        'symlinks':base.symlinks(previous),'payload':inputs,'nginx_before':config,'nginx_after':config,'status':'preparing',
        'configs':{str(p):base.sha(p) for p in (base.NGINX,Path(base.ENVIRONMENT),Path('/etc/systemd/system/vpntea-backend.service'))}}
    base.verify(meta); base.write_json(base.state_file(tag),meta)
    unit = 'teavpn-native-google-candidate-'+tag.rsplit('-',1)[1]
    try:
        base.run(['systemd-run','--unit='+unit,'--property=User=teavpn-api','--property=Group=teavpn-api',
            '--property=WorkingDirectory='+str(target/'api'),'--property=EnvironmentFile='+base.ENVIRONMENT,
            '--property=PrivateTmp=true','--setenv=TEAVPN_BACKGROUND_JOBS=false','--setenv=PYTHONDONTWRITEBYTECODE=1',
            base.PYTHON,'-m','uvicorn','server:app','--host','127.0.0.1','--port',str(PORT),'--no-access-log'])
        url='http://127.0.0.1:'+str(PORT)
        meta['checks']=original_checks(url)+base.google_checks(url)+native_checks(url)
        base.verify(meta);meta['status']='candidate_passed';base.write_json(base.state_file(tag),meta)
    finally: subprocess.run(['systemctl','stop',unit],capture_output=True,timeout=30)
    print(json.dumps({'tag':tag,'candidate_passed':True,'checks':meta['checks']}))


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='action',required=True)
    cmd=sub.add_parser('prepare');cmd.add_argument('--payload',required=True);cmd.add_argument('--expected-current',required=True)
    for action in ('activate','rollback'): sub.add_parser(action).add_argument('tag')
    args=parser.parse_args()
    if os.geteuid()!=0: raise SystemExit('Run as root on primary')
    os.umask(0o077)
    with open('/run/lock/teavpn-fleet-deploy.lock','a') as lock,open('/run/lock/teavpn-router-deploy.lock','a') as other:
        fcntl.flock(lock,fcntl.LOCK_EX);fcntl.flock(other,fcntl.LOCK_EX)
        if args.action=='prepare': prepare(args.payload,args.expected_current)
        elif args.action=='activate':
            base.check_api=lambda url:original_checks(url)+native_checks(url)
            base.activate(args.tag)
        else:
            meta=json.loads(base.state_file(args.tag).read_text())
            if base.CURRENT.resolve()!=Path(meta['target']):raise RuntimeError('Refusing to replace a different active release')
            base.restore(meta)


if __name__=='__main__':main()
