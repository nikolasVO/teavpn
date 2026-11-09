"""Production deployment boundaries: stale baselines, unrelated code, legacy SPA."""
import importlib
import json
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'deploy/teavpn'))
deploy = importlib.import_module('deploy_account_web_release')


@pytest.fixture
def release(tmp_path, monkeypatch):
    previous, payload = tmp_path / 'previous', tmp_path / 'payload'
    def put(root, name, value):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)
        return path
    put(previous, 'api/routes/__init__.py', 'from .auth import router as auth_router\n# existing routes\n')
    put(previous, 'api/server.py', 'async def startup():\n    await ensure_mobile_account_indexes(db)\n    await existing_jobs()\n')
    put(previous, 'web/index.html', 'old SPA')
    nginx = put(tmp_path, 'nginx', '\n'.join([
        'location = /admin { add_header Cache-Control "no-cache" always; try_files /index.html =404; }',
        'location = /admin/ { add_header Cache-Control "no-cache" always; try_files /index.html =404; }',
        'location = /admin/routers { try_files /admin/routers/index.html =404; }',
        'location /api { proxy_pass http://127.0.0.1:8001; }',
        '    location / { add_header Cache-Control "no-cache" always; try_files $uri $uri/ /index.html; }']))
    monkeypatch.setattr(deploy, 'NGINX', nginx)
    for name in deploy.NEW:
        put(payload, name, '# reviewed implementation\n')
    for name, patch in [('api/routes/__init__.py', deploy.patch_routes), ('api/server.py', deploy.patch_startup)]:
        put(payload, name, patch((previous / name).read_text()))
    put(payload, 'web/index.html', 'new SPA')
    put(payload, 'web/static/app.js', deploy.MARKER.decode())
    def manifest():
        files = deploy.tree_hashes(payload)
        files.pop('manifest.json', None)
        put(payload, 'manifest.json', json.dumps({'schema': 1, 'nginx': deploy.sha(nginx),
            'payload': files, 'baseline': {name: None if name in deploy.NEW else deploy.sha(previous / name)
                                         for name in deploy.API | {'web/index.html'}}}))
    manifest()
    return previous, payload, nginx, put, manifest


def test_audited_payload_accepts_only_the_surgical_registration(release):
    previous, payload, _, put, manifest = release
    assert 'web/index.html' in deploy.validate_payload(payload, previous)
    put(payload, 'api/server.py', (payload / 'api/server.py').read_text().replace('existing_jobs()', 'other_jobs()'))
    manifest()
    with pytest.raises(ValueError, match='unrelated change'):
        deploy.validate_payload(payload, previous)


def test_stale_live_code_or_nginx_cannot_be_overwritten(release):
    previous, payload, nginx, put, _ = release
    before = nginx.read_text()
    nginx.write_text('changed configuration')
    with pytest.raises(ValueError, match='baseline'):
        deploy.validate_payload(payload, previous)
    nginx.write_text(before)
    put(previous, 'api/server.py', '# later release')
    with pytest.raises(ValueError, match='Live file differs'):
        deploy.validate_payload(payload, previous)


@pytest.mark.parametrize('name', ['web/admin/routers/index.html', 'web/.env', 'web/private.js.map', 'web/ACCESS.txt', 'api/services/billing.py'])
def test_payload_cannot_publish_private_files_or_replace_protected_features(release, name):
    previous, payload, _, put, manifest = release
    put(payload, name, 'unexpected')
    manifest()
    with pytest.raises(ValueError, match='Unexpected public file'):
        deploy.validate_payload(payload, previous)


def test_legacy_assets_and_symlinks_are_protected(release):
    previous, payload, _, put, manifest = release
    put(previous, 'web/assets/app.js', 'admin bundle')
    put(payload, 'web/assets/app.js', 'replaced admin bundle')
    manifest()
    with pytest.raises(ValueError, match='legacy asset'):
        deploy.validate_payload(payload, previous)
    (payload / 'web/assets/app.js').unlink()
    (payload / 'web/assets/app.js').symlink_to(previous / 'web/assets/app.js')
    with pytest.raises(ValueError, match='payload entry'):
        deploy.validate_payload(payload, previous)


def test_nginx_retains_api_static_admin_and_old_payment_callbacks(release):
    _, _, nginx, _, _ = release
    result = deploy.patch_nginx(nginx.read_text())
    assert 'location /api { proxy_pass http://127.0.0.1:8001; }' in result
    assert 'location = /admin/routers { try_files /admin/routers/index.html =404; }' in result
    assert 'location /admin/' in result and 'try_files $uri $uri/ /legacy/index.html' in result
    assert '^/payment/(callback|success)' in result
    assert result.endswith('try_files $uri $uri/ /index.html; }')
    with pytest.raises(ValueError):
        deploy.patch_nginx(result)


def test_preserved_admin_entry_remains_readable_under_private_operator_umask(release):
    previous, _, _, _, _ = release
    mask = os.umask(0o077)
    try:
        deploy.preserve_legacy(previous)
    finally:
        os.umask(mask)
    directory = previous / 'web/legacy'
    assert directory.stat().st_mode & 0o777 == 0o755
    assert (directory / 'index.html').stat().st_mode & 0o777 == 0o644
    assert (directory / 'index.html').read_bytes() == (previous / 'web/index.html').read_bytes()
