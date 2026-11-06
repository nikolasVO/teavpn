#!/usr/bin/env python3
"""Add Telegram administrator sign-in using the existing rollback-safe releaser.

Only the native-account API and four fingerprinted admin-login sidecar files
are deployed. The current SPA, other APIs, configuration and billing survive.
Keep the mobile/router/fleet deployment helpers beside this file.
"""
import hashlib
from pathlib import Path
import re

import deploy_mobile_account_release as base

API = frozenset(base.REQUIRED)
INDEX = 'web/admin/telegram/index.html'
PATTERNS = (
    r'web/admin/telegram/assets/admin-telegram-([0-9a-f]{16})\.js',
    r'web/admin/telegram/assets/admin-telegram-([0-9a-f]{16})\.css',
    r'web/admin/telegram/admin-telegram-navigation-([0-9a-f]{16})\.js',
)
MARKER = 'data-teavpn-admin-telegram-navigation'
ORIGINAL_CHECK_API = base.check_api
ORIGINAL_CHECK_ADMIN = base.check_admin_routes


def validate_payload(payload):
    payload = Path(payload)
    if payload.is_symlink() or any(p.is_symlink() or not (p.is_file() or p.is_dir()) for p in payload.rglob('*')):
        raise ValueError('Only regular reviewed source files are accepted')
    inputs = base.tree_hashes(payload)
    assets = set()
    for pattern in PATTERNS:
        matches = [(name, re.fullmatch(pattern, name)) for name in inputs]
        matches = [(name, match) for name, match in matches if match]
        if len(matches) != 1:
            raise ValueError('Exactly one fingerprinted administrator asset per role is required')
        name, match = matches[0]
        if match[1] != inputs[name][:16]:
            raise ValueError('Administrator asset fingerprint differs from its content')
        assets.add(name)
    if inputs.keys() != API | assets | {INDEX}:
        raise ValueError('Unexpected administrator release payload')
    html = (payload / INDEX).read_text()
    for name in assets:
        if '/assets/' in name and '/' + name.removeprefix('web/') not in html:
            raise ValueError('Administrator page references a different asset')
    navigation = next(name for name in assets if '/admin-telegram-navigation-' in name)
    return inputs, navigation


def patch_navigation(value, relative):
    if not re.fullmatch(PATTERNS[2], relative):
        raise ValueError('Invalid administrator navigation asset')
    tag = '<script defer src="/' + relative.removeprefix('web/') + '" ' + MARKER + '></script>'
    existing = r'<script defer src="/admin/telegram/admin-telegram-navigation-[0-9a-f]{16}\.js" ' + MARKER + r'></script>'
    if MARKER in value:
        if len(re.findall(existing, value)) != 1:
            raise ValueError('Unexpected existing administrator navigation')
        return re.sub(existing, lambda _: tag, value)
    if value.count('</body>') != 1:
        raise ValueError('Expected one preserved SPA body')
    return value.replace('</body>', tag + '\n</body>', 1)


def check_api(address):
    count = ORIGINAL_CHECK_API(address)
    verifier = base.secrets.token_urlsafe(32)
    challenge = base.base64.urlsafe_b64encode(base.hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    status, raw, headers = base.request(address, '/api/mobile/v1/auth/telegram/start', 'POST', {
        'platform': 'web', 'purpose': 'admin', 'device_name': 'Admin deployment readiness probe',
        'installation_id': 'ffffffff-ffff-4fff-bfff-fffffffffff0', 'code_challenge': challenge})
    value = base.json.loads(raw)
    if (status != 200 or headers.get('Cache-Control') != 'no-store' or value.get('purpose') != 'admin'
            or value.get('auth_flow') != 'bot'
            or value.get('verification_url') != base.PUBLIC + '/api/mobile/v1/auth/telegram/open/' + value.get('request_id', '')):
        raise RuntimeError('Administrator Telegram handoff is unavailable')
    status, raw, headers = base.request(address, '/api/mobile/v1/auth/telegram/poll', 'POST', {
        'request_id': value['request_id'], 'device_code': value['device_code'], 'code_verifier': verifier})
    if status != 200 or base.json.loads(raw).get('status') != 'pending' or headers.get('Cache-Control') != 'no-store':
        raise RuntimeError('Unapproved administrator request did not remain pending')
    return count + 2


def check_admin_routes(target):
    ORIGINAL_CHECK_ADMIN(target)
    sidecar = Path(target) / 'web/admin/telegram'
    for path in sidecar.rglob('*'):
        if not path.is_file():
            continue
        relative = str(path.relative_to(Path(target) / 'web'))
        url = '/' + relative
        if relative == 'admin/telegram/index.html':
            url = '/admin/telegram/'
        status, body, _ = base.request(base.PUBLIC, url)
        if status != 200 or hashlib.sha256(body).hexdigest() != base.sha(path):
            raise RuntimeError('Administrator sidecar failed: ' + url)


def configure():
    # Each CLI runs in its own process. Reuse the reviewed locking, dependency
    # AST merge, candidate freeze, configuration guards and rollback machinery.
    base.validate_payload = validate_payload
    base.patch_navigation = patch_navigation
    base.check_api = check_api
    base.check_admin_routes = check_admin_routes


if __name__ == '__main__':
    configure()
    base.main()
