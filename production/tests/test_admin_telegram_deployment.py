"""The admin release cannot replace the existing SPA or inject arbitrary files."""
import hashlib
import importlib.util
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'deploy/teavpn'))
SPEC = importlib.util.spec_from_file_location('admin_deployment', ROOT / 'deploy/teavpn/deploy_admin_telegram_release.py')
deploy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(deploy)


@pytest.fixture
def payload(tmp_path):
    def put(name, text):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return name
    for name in deploy.API:
        put(name, '# synthetic API fixture\n')
    assets = []
    for extension in ('js', 'css'):
        value = '// synthetic ' + extension
        digest = hashlib.sha256(value.encode()).hexdigest()[:16]
        assets.append(put('web/admin/telegram/assets/admin-telegram-' + digest + '.' + extension, value))
    navigation = '// synthetic navigation'
    name = 'web/admin/telegram/admin-telegram-navigation-' + hashlib.sha256(navigation.encode()).hexdigest()[:16] + '.js'
    put(name, navigation)
    put(deploy.INDEX, '<body>' + ''.join('/' + p.removeprefix('web/') for p in assets) + '</body>')
    return tmp_path, name


def test_payload_is_exact_and_fingerprinted(payload):
    root, name = payload
    inputs, navigation = deploy.validate_payload(root)
    assert len(inputs) == 7 and navigation == name


@pytest.mark.parametrize('name', ['web/index.html', 'api/routes/auth.py', 'web/admin/telegram/other.js', '../unexpected'])
def test_extra_spa_auth_or_arbitrary_source_is_rejected(payload, name):
    root, _ = payload
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('unexpected')
    if name.startswith('..'):
        # A symlink cannot smuggle content from outside the payload.
        (root / 'web/admin/telegram/leak').symlink_to(path)
    with pytest.raises(ValueError):
        deploy.validate_payload(root)


def test_asset_mutation_is_rejected(payload):
    root, name = payload
    (root / name).write_text('changed after fingerprint')
    with pytest.raises(ValueError):
        deploy.validate_payload(root)


def test_page_cannot_reference_unreviewed_assets(payload):
    root, _ = payload
    (root / deploy.INDEX).write_text('<script src="other.js"></script>')
    with pytest.raises(ValueError):
        deploy.validate_payload(root)


def test_navigation_only_adds_one_tag_preserving_existing_spa(payload):
    _, name = payload
    original = '<body><script src="/assets/existing-app.js"></script><main>existing paid admin UI</main></body>'
    patched = deploy.patch_navigation(original, name)
    assert patched.replace(patched[patched.index('<script defer'):patched.index('</body>')], '') == original
    assert deploy.patch_navigation(patched, name) == patched
    assert patched.count(deploy.MARKER) == 1


@pytest.mark.parametrize('document', ['<body>missing closing body', '<body data-teavpn-admin-telegram-navigation></body>', '</body></body>'])
def test_ambiguous_spa_insertion_fails_closed(payload, document):
    _, name = payload
    with pytest.raises(ValueError):
        deploy.patch_navigation(document, name)


def test_pending_admin_canary_never_sends_or_approves_messages(monkeypatch):
    request = {'request_id': 'mra_' + 'a' * 24, 'device_code': 'mdd_' + 'b' * 43,
        'purpose': 'admin', 'auth_flow': 'bot'}
    request['verification_url'] = deploy.base.PUBLIC + '/api/mobile/v1/auth/telegram/open/' + request['request_id']
    calls = []
    def call(address, path, method, body):
        calls.append((path, body))
        value = request if path.endswith('/start') else {'status': 'pending'}
        return 200, deploy.base.json.dumps(value).encode(), {'Cache-Control': 'no-store'}
    monkeypatch.setattr(deploy, 'ORIGINAL_CHECK_API', lambda address: 34)
    monkeypatch.setattr(deploy.base, 'request', call)
    assert deploy.check_api('http://127.0.0.1:1') == 36
    assert len(calls) == 2 and calls[0][1]['purpose'] == 'admin'
    assert all('webhook' not in path and 'confirm' not in path for path, _ in calls)
