"""Exercise immutable API deployment drift gates and recovery without live services."""
import importlib.util
import json
from pathlib import Path
import subprocess
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('checked_api_deployment', ROOT / 'deploy/teavpn/deploy_checked_api_release.py')
deploy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(deploy)
CHECK_API = deploy.check_api
COMMIT = 'a' * 40


def put(root, name, contents):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents)
    return path


def manifest(payload):
    files = {path.relative_to(payload).as_posix(): deploy.digest(path)
             for path in payload.rglob('*') if path.is_file() and path != payload / 'manifest.json'}
    put(payload, 'manifest.json', json.dumps({'schema_version': 1, 'files': files}))


@pytest.fixture
def host(tmp_path, monkeypatch):
    previous = tmp_path / 'releases/previous'
    previous.mkdir(parents=True)
    current = tmp_path / 'current'
    current.symlink_to(previous)
    payload = tmp_path / 'payload'
    payload.mkdir()
    for name in deploy.REQUIRED:
        put(previous, name, '# live source\n')
        put(payload, name, '# reviewed API source\n')
    put(payload, 'api/services/pinned_ru/policy.py', '# reviewed strict module\n')
    put(payload, 'api/services/pinned_ru/seed.json', '{"services": []}\n')
    put(previous, 'api/unpublished_extra.py', '# existing live-only feature\n')
    put(previous, 'api/.env', 'SYNTHETIC_LIVE_ONLY=preserve\n')
    put(previous, 'web/index.html', '<body>unchanged live billing SPA</body>')
    put(previous, 'web/assets/old.js', '// previous immutable asset')
    shared = put(tmp_path, 'shared/download-marker', 'preserve symlink, do not read through it')
    (previous / 'web/downloads').symlink_to(shared.parent, target_is_directory=True)
    config = put(tmp_path, 'environment', 'SYNTHETIC_SETTING=unchanged\n')
    unit = put(tmp_path, 'backend-unit', '# unchanged unit\n')
    manifest(payload)
    runner = Mock(return_value=subprocess.CompletedProcess([], 0, '', ''))
    checker = Mock(return_value={'ready': True, 'auth_checks': 3})
    monkeypatch.setattr(deploy, 'CURRENT', current)
    monkeypatch.setattr(deploy, 'RELEASES', previous.parent)
    monkeypatch.setattr(deploy, 'STATE', tmp_path / 'state')
    monkeypatch.setattr(deploy, 'CONFIGS', (config, unit))
    monkeypatch.setattr(deploy, 'ENVIRONMENT', str(config))
    monkeypatch.setattr(deploy, 'run', runner)
    monkeypatch.setattr(deploy, 'check_api', checker)
    monkeypatch.setattr(deploy, 'schema_paths', lambda base: {'/api/existing': ['get', 'post']})
    return {'previous': previous, 'current': current, 'payload': payload,
            'config': config, 'unit': unit, 'runner': runner, 'checker': checker}


def prepared(host):
    return deploy.prepare(host['payload'], host['previous'], COMMIT)


def test_prepare_preserves_live_extras_web_links_settings_and_current_pointer(host):
    before = deploy.tree(host['previous'])
    metadata = prepared(host)
    target = Path(metadata['target'])
    assert host['current'].resolve() == host['previous']
    assert metadata['status'] == 'candidate_passed'
    for path in ['api/unpublished_extra.py', 'api/.env', 'web/index.html', 'web/assets/old.js', 'web/downloads']:
        assert deploy.tree(target)[path] == before[path]
    assert (target / 'api/services/pinned_ru/policy.py').read_text() == '# reviewed strict module\n'
    assert host['config'].read_text() == 'SYNTHETIC_SETTING=unchanged\n'
    assert host['unit'].read_text() == '# unchanged unit\n'
    assert deploy.state_file(metadata['tag']).stat().st_mode & 0o777 == 0o600
    candidate = next(call.args[0] for call in host['runner'].call_args_list if call.args[0][0] == 'systemd-run')
    assert '--setenv=TEAVPN_BACKGROUND_JOBS=false' in candidate
    assert candidate[candidate.index('--host') + 1] == '127.0.0.1'
    assert candidate[candidate.index('--port') + 1] == '18019'
    assert host['runner'].call_args_list[-1].args[0][1] == 'stop'


@pytest.mark.parametrize('attack', ['tamper', 'extra', 'symlink_file', 'symlink_directory', 'private_directory', 'private_json', 'traversal', 'duplicate_manifest'])
def test_unsafe_or_unreviewed_payload_is_rejected(host, attack):
    payload = host['payload']
    if attack == 'tamper':
        (payload / 'api/server.py').write_text('# altered after manifest\n')
    elif attack == 'extra':
        put(payload, 'api/unlisted.py', '# hidden addition\n')
    elif attack == 'symlink_file':
        (payload / 'api/server.py').unlink()
        (payload / 'api/server.py').symlink_to(host['config'])
    elif attack == 'symlink_directory':
        (payload / 'api/alias').symlink_to(host['previous'] / 'api', target_is_directory=True)
    elif attack == 'private_directory':
        (payload / 'api/private').mkdir()
    elif attack == 'private_json':
        put(payload, 'api/credentials.json', '{"synthetic": true}')
        manifest(payload)
    elif attack == 'traversal':
        body = json.loads((payload / 'manifest.json').read_text())
        body['files']['api/../environment.py'] = '0' * 64
        (payload / 'manifest.json').write_text(json.dumps(body))
    else:
        (payload / 'manifest.json').write_text('{"schema_version":1,"files":{},"files":{}}')
    with pytest.raises(ValueError):
        deploy.validate_payload(payload)


def test_existing_destination_symlink_cannot_overwrite_configuration(host):
    path = host['previous'] / 'api/server.py'
    path.unlink()
    path.symlink_to(host['config'])
    with pytest.raises(ValueError, match='symlink'):
        prepared(host)
    assert host['config'].read_text() == 'SYNTHETIC_SETTING=unchanged\n'
    assert host['current'].resolve() == host['previous']


def test_activation_switches_only_after_checks_and_records_commit(host):
    metadata = prepared(host)
    deploy.activate(metadata['tag'])
    assert host['current'].resolve() == Path(metadata['target'])
    state = deploy.read_state(metadata['tag'])
    assert state['status'] == 'active'
    assert state['commit'] == COMMIT
    assert ['systemctl', 'restart', 'vpntea-backend'] in [call.args[0] for call in host['runner'].call_args_list]


@pytest.mark.parametrize('drift', ['payload', 'candidate', 'previous', 'configuration', 'current'])
def test_activation_refuses_every_unchecked_generation_change(host, drift):
    metadata = prepared(host)
    if drift == 'payload':
        (host['payload'] / 'api/server.py').write_text('# changed payload\n')
    elif drift == 'candidate':
        put(Path(metadata['target']), 'api/added-after-check.py', '# unreviewed\n')
    elif drift == 'previous':
        put(host['previous'], 'api/live-change.py', '# current changed\n')
    elif drift == 'configuration':
        host['config'].write_text('SYNTHETIC_SETTING=changed\n')
    else:
        other = host['previous'].parent / 'other'
        other.mkdir()
        deploy.switch(other)
    before = host['current'].resolve()
    host['runner'].reset_mock()
    with pytest.raises((ValueError, RuntimeError)):
        deploy.activate(metadata['tag'])
    assert host['current'].resolve() == before
    host['runner'].assert_not_called()


def test_failed_activation_restores_previous_and_rechecks_it(host):
    metadata = prepared(host)
    host['checker'].side_effect = [RuntimeError('new API unhealthy'), {'ready': True}]
    with pytest.raises(RuntimeError, match='previous release restored'):
        deploy.activate(metadata['tag'])
    assert host['current'].resolve() == host['previous']
    assert deploy.read_state(metadata['tag'])['status'] == 'rolled_back'
    assert host['checker'].call_count == 3  # candidate, failed activation, recovered API


def test_unconfirmed_rollback_is_recorded_and_can_be_retried(host):
    metadata = prepared(host)
    deploy.activate(metadata['tag'])
    host['checker'].side_effect = RuntimeError('temporary readiness failure')
    with pytest.raises(RuntimeError, match='NOT confirmed'):
        deploy.rollback(metadata['tag'])
    assert host['current'].resolve() == host['previous']
    assert deploy.read_state(metadata['tag'])['status'] == 'rollback_unconfirmed'
    host['checker'].side_effect = None
    deploy.rollback(metadata['tag'])
    assert deploy.read_state(metadata['tag'])['status'] == 'rolled_back'


def test_rollback_refuses_to_overwrite_another_release(host):
    metadata = prepared(host)
    deploy.activate(metadata['tag'])
    other = host['previous'].parent / 'another-release'
    other.mkdir()
    deploy.switch(other)
    with pytest.raises(RuntimeError, match='different active release'):
        deploy.rollback(metadata['tag'])
    assert host['current'].resolve() == other


def test_failed_candidate_is_stopped_and_never_marked_activatable(host):
    host['checker'].side_effect = RuntimeError('candidate missed an auth gate')
    with pytest.raises(RuntimeError, match='auth gate'):
        prepared(host)
    state = json.loads(next(deploy.STATE.glob('*.json')).read_text())
    assert state['status'] == 'candidate_failed'
    assert host['runner'].call_args_list[-1].args[0][1] == 'stop'
    assert host['current'].resolve() == host['previous']
    with pytest.raises(RuntimeError, match='Candidate'):
        deploy.activate(state['tag'])


@pytest.mark.parametrize('regression', ['method_removed', 'mobile_auth_open', 'router_cacheable'])
def test_live_checks_detect_removed_methods_and_auth_cache_regressions(host, monkeypatch, regression):
    monkeypatch.setattr(deploy, 'wait_health', lambda base: None)
    monkeypatch.setattr(deploy, 'schema_paths', lambda base: {'/api/existing': ['get'] if regression == 'method_removed' else ['get', 'post']})

    def response(base, path):
        status = 200 if regression == 'mobile_auth_open' and path == '/api/mobile/v1/account' else 401
        headers = {} if regression == 'router_cacheable' and path == '/api/router/v1/state' else {'Cache-Control': 'no-store'}
        return status, b'{}', headers

    monkeypatch.setattr(deploy, 'request', response)
    with pytest.raises(RuntimeError, match='disappeared|Authentication'):
        CHECK_API('http://127.0.0.1:18019', {'/api/existing': ['get', 'post']})


def add_sidecar(payload):
    put(payload, 'web/admin/routers/assets/router-fleet-AB123456.js', '// reviewed fleet UI\n')
    put(payload, 'web/admin/routers/assets/router-fleet-CD123456.css', 'body { color: green }\n')
    put(payload, 'web/admin/routers/index.html', '<!doctype html><link rel="stylesheet" '
        'href="/admin/routers/assets/router-fleet-CD123456.css"><script '
        'src="/admin/routers/assets/router-fleet-AB123456.js"></script><div id="root"></div>')
    manifest(payload)


def test_complete_sidecar_publishes_while_preserving_existing_spa_and_old_assets(host):
    add_sidecar(host['payload'])
    put(host['previous'], 'web/admin/routers/index.html', '<body>previous fleet UI</body>')
    old_asset = put(host['previous'], 'web/admin/routers/assets/router-fleet-OLD12345.js', '// existing asset\n')
    old_hash = deploy.digest(old_asset)
    metadata = prepared(host)
    deploy.activate(metadata['tag'])
    target = host['current'].resolve()
    assert (target / deploy.WEB_INDEX).read_bytes() == (host['payload'] / deploy.WEB_INDEX).read_bytes()
    assert deploy.digest(target / 'web/admin/routers/assets/router-fleet-OLD12345.js') == old_hash
    assert (target / 'web/index.html').read_text() == '<body>unchanged live billing SPA</body>'
    assert (target / 'web/assets/old.js').read_text() == '// previous immutable asset'
    assert (target / 'web/downloads').is_symlink()


@pytest.mark.parametrize('attack', ['missing_asset', 'wrong_reference', 'extra_web_path', 'second_js'])
def test_optional_sidecar_cannot_publish_partial_or_unreviewed_web_content(host, attack):
    payload = host['payload']
    add_sidecar(payload)
    if attack == 'missing_asset':
        (payload / 'web/admin/routers/assets/router-fleet-AB123456.js').unlink()
    elif attack == 'wrong_reference':
        index = payload / deploy.WEB_INDEX
        index.write_text(index.read_text().replace('AB123456.js', 'UNLISTED.js'))
    elif attack == 'extra_web_path':
        put(payload, 'web/index.html', '<body>unreviewed main SPA overwrite</body>')
    else:
        put(payload, 'web/admin/routers/assets/router-fleet-EF123456.js', '// second JS\n')
    manifest(payload)
    with pytest.raises(ValueError, match='sidecar'):
        deploy.validate_payload(payload)


def test_sidecar_cannot_replace_existing_immutable_asset_with_different_bytes(host):
    add_sidecar(host['payload'])
    original = put(host['previous'], 'web/admin/routers/assets/router-fleet-AB123456.js', '// older different bytes\n')
    with pytest.raises(ValueError, match='named router asset'):
        prepared(host)
    assert original.read_text() == '// older different bytes\n'
    assert host['current'].resolve() == host['previous']


@pytest.mark.parametrize('with_router', [False, True])
def test_infrastructure_sidecar_is_complete_independent_and_preserves_customer_site(host, with_router):
    payload = host['payload']
    if with_router:
        add_sidecar(payload)
    prefix = 'web/admin/infrastructure/'
    put(payload, prefix + 'assets/infrastructure-ABC12345.js', '// monitoring admin UI')
    put(payload, prefix + 'assets/infrastructure-DEF12345.css', 'body {}')
    put(payload, prefix + 'index.html', '<script src="/admin/infrastructure/assets/infrastructure-ABC12345.js"></script>'
        '<link href="/admin/infrastructure/assets/infrastructure-DEF12345.css" rel="stylesheet">')
    manifest(payload)
    meta = prepared(host)
    target = Path(meta['target'])
    assert (target / (prefix + 'index.html')).read_bytes() == (payload / (prefix + 'index.html')).read_bytes()
    assert (target / 'web/index.html').read_bytes() == (host['previous'] / 'web/index.html').read_bytes()
    # Mixing another sidecar's reviewed assets still cannot satisfy its HTML contract.
    index = payload / (prefix + 'index.html')
    index.write_text(index.read_text().replace('/admin/infrastructure/assets/', '/admin/routers/assets/'))
    manifest(payload)
    with pytest.raises(ValueError, match='sidecar index'):
        deploy.validate_payload(payload)


def retirement_payload(host, monkeypatch):
    previous, payload = host['previous'], host['payload']
    old_paths = {'/api/existing': ['get', 'post'], '/api/dns/log': ['post']}
    put(previous, 'api/services/domain_monitor.py', '# obsolete collector\n')
    plan = deploy.retirement_manifest(previous, old_paths)
    body = json.loads((payload / 'manifest.json').read_text())
    body.update(schema_version=2, **plan)
    (payload / 'manifest.json').write_text(json.dumps(body))
    monkeypatch.setattr(deploy, 'schema_paths', lambda base: old_paths)
    return body


def test_retirement_only_changes_clone_and_preserves_rollback_and_user_files(host, monkeypatch):
    body = retirement_payload(host, monkeypatch)
    before = deploy.tree(host['previous'])
    metadata = prepared(host)
    target = Path(metadata['target'])
    assert deploy.tree(host['previous']) == before
    assert host['current'].resolve() == host['previous']
    assert all(not (target / name).exists() for name in deploy.RETIRED_HISTORY_FILES)
    assert (target / 'api/.env').read_bytes() == (host['previous'] / 'api/.env').read_bytes()
    assert metadata['payload_receipt']['remove'] == body['remove']
    assert host['checker'].call_args.args[2] == {'/api/dns/log': ['post']}
    deploy.activate(metadata['tag'])
    deploy.restore(deploy.read_state(metadata['tag']))
    assert host['current'].resolve() == host['previous']
    assert host['checker'].call_args.args == (deploy.BASE, metadata['original_paths'])


@pytest.mark.parametrize('attack', ['unrelated_file', 'wrong_hash', 'appeared_file', 'route_scope', 'symlink'])
def test_retirement_refuses_unreviewed_paths_hash_drift_routes_and_links(host, monkeypatch, attack):
    body = retirement_payload(host, monkeypatch)
    manifest_file = host['payload'] / 'manifest.json'
    if attack == 'unrelated_file':
        body['remove']['api/core/config.py'] = deploy.digest(host['previous'] / 'api/core/config.py')
    elif attack == 'route_scope':
        body['retire_routes']['/api/existing'] = ['get', 'post']
    elif attack == 'wrong_hash':
        put(host['previous'], 'api/services/domain_monitor.py', '# changed after planning\n')
    elif attack == 'appeared_file':
        put(host['previous'], 'api/dns_monitor.py', '# appeared after planning\n')
    else:
        path = host['previous'] / 'api/services/domain_monitor.py'
        path.unlink(); path.symlink_to(host['config'])
    manifest_file.write_text(json.dumps(body))
    with pytest.raises((ValueError, RuntimeError)):
        prepared(host)
    assert host['current'].resolve() == host['previous']
    assert host['config'].read_text() == 'SYNTHETIC_SETTING=unchanged\n'


def test_retired_route_requires_exact_manifest_and_actual_absence(host, monkeypatch):
    monkeypatch.setattr(deploy, 'wait_health', lambda base: None)
    original = {'/api/existing': ['get'], '/api/dns/log': ['post']}
    monkeypatch.setattr(deploy, 'schema_paths', lambda base: {'/api/existing': ['get']})
    monkeypatch.setattr(deploy, 'request', lambda *args: (401, b'{}', {'Cache-Control': 'no-store'}))
    assert CHECK_API('http://synthetic', original, {'/api/dns/log': ['post']})['existing_paths'] == 1
    with pytest.raises(RuntimeError, match='disappeared'):
        CHECK_API('http://synthetic', original)
    with pytest.raises(ValueError, match='scope'):
        CHECK_API('http://synthetic', original, {'/api/existing': ['get']})
    monkeypatch.setattr(deploy, 'schema_paths', lambda base: original)
    with pytest.raises(RuntimeError, match='still registered'):
        CHECK_API('http://synthetic', original, {'/api/dns/log': ['post']})
