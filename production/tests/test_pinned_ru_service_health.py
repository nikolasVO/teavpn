"""The trusted overlay cannot change transport, node health or signed policy."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'deploy/teavpn'), str(ROOT/'production/api/services')]
import pinned_ru_service_health as health
from test_pinned_ru_policy import base, manifest, OWNER


def snapshot(revision=1, now=200, **changes):
    row = {'service_id': 'ozon-ru', 'egress_id': 'a', 'exit_ip': '8.8.8.8',
           'status': 'CONFIRMED_SERVICE_DENY', 'checked_at': now, 'deny_until': now+1800}
    row.update(changes)
    return {'schema_version': 1, 'revision': revision, 'generated_at': now, 'pairs': [row]}


@pytest.mark.parametrize('change', [{'revision': 0}, {'revision': True}, {'generated_at': 0},
    {'generated_at': float('nan')}, {'unexpected': 'field'}])
def test_snapshot_contract_rejects_stale_or_ambiguous_publication(change):
    with pytest.raises(ValueError): health.validate({**snapshot(), **change}, 200)


@pytest.mark.parametrize('change', [{'exit_ip': '127.0.0.1'}, {'status': 'FRESH_AVAILABLE'},
    {'deny_until': float('inf')}, {'service_id': '../ozon'}, {'checked_at': 2010}])
def test_untrusted_pair_fields_are_rejected(change):
    with pytest.raises(ValueError): health.validate(snapshot(**change), 200)


def test_overlay_is_exact_ip_service_scoped_preserves_manual_ban_and_node_state():
    source = manifest()
    source['egresses'][0]['services'] = {'wildberries-ru': {'status': 'ADMIN_DENY', 'source': 'operator', 'exit_ip': '8.8.8.8'}}
    source['egresses'][1]['services'] = {'ozon-ru': {'status': 'ADMIN_DENY', 'source': 'operator', 'exit_ip': '8.8.4.4'}}
    original = deepcopy(source)
    changed = health.overlay(source, snapshot(), 200)
    assert source == original
    assert changed['egresses'][0]['services']['ozon-ru']['source'] == health.SOURCE
    assert changed['egresses'][0]['services']['wildberries-ru'] == source['egresses'][0]['services']['wildberries-ru']
    assert changed['egresses'][1] == source['egresses'][1]
    assert {k: v for k, v in changed.items() if k != 'egresses'} == {k: v for k, v in source.items() if k != 'egresses'}
    for before, after in zip(source['egresses'], changed['egresses']):
        assert {k: v for k, v in before.items() if k != 'services'} == {k: v for k, v in after.items() if k != 'services'}
    for mismatch in [snapshot(exit_ip='1.1.1.1'), snapshot(service_id='auto-example'), snapshot(egress_id='missing')]:
        assert health.overlay(source, mismatch, 200) == source
    assert health.overlay(changed, snapshot(deny_until=199), 200) == source
    manual = snapshot(egress_id='b', exit_ip='8.8.4.4')
    assert health.overlay(source, manual, 200) == source


def test_apply_only_restarts_own_unit_after_actual_config_change_and_fences_revision(tmp_path, monkeypatch):
    descriptor = tmp_path/'descriptor.json'; descriptor.write_text('{}')
    settings = {'directory': str(tmp_path), 'manifest': str(tmp_path/'manifest.json'),
                'base_config': str(tmp_path/'base.json'), 'binary': '/reviewed/core', 'binary_sha256': 'a'*64}
    stored = {str(descriptor): settings, settings['manifest']: manifest(), settings['base_config']: base(),
              '/etc/teavpn/clients.json': [{'uuid': OWNER}]}
    real_compile = health.compile_gateway
    monkeypatch.setattr(health, 'compile_gateway', lambda source, role, owners, **kw:
        real_compile(source, role, owners, now=200))
    config, _ = health.compile_gateway(stored[settings['base_config']], stored[settings['manifest']], {OWNER})
    application = str(tmp_path/'application.json')
    stored[application] = {'generation': hashlib.sha256(health.canonical_bytes(config)).hexdigest()}
    (tmp_path/'application.json').touch()
    monkeypatch.setattr(health, 'private_directory', lambda p: Path(p))
    monkeypatch.setattr(health, 'private_json', lambda p: deepcopy(stored[str(p)]))
    def write(path, value): stored[str(path)] = deepcopy(value); Path(path).touch()
    monkeypatch.setattr(health, 'atomic_json', write)
    monkeypatch.setattr(health, 'stop', lambda _: 201)
    monkeypatch.setattr(health, '_proof', lambda _: {'ready': True, 'generation': stored[application]['generation']})
    import node_control
    monkeypatch.setattr(node_control, 'active', lambda clients: clients)
    starts = []
    def restart():
        starts.append(True)
        core, _ = health.compile_gateway(stored[settings['base_config']], stored[settings['manifest']], {OWNER}, now=200)
        stored[application]['generation'] = hashlib.sha256(health.canonical_bytes(core)).hexdigest()
    # UNKNOWN yields exactly the already running core; metadata never resets it.
    noop = snapshot(status='UNKNOWN', deny_until=0)
    assert not health.apply(noop, descriptor=descriptor, restart=restart, now=200)['changed']
    assert not starts
    denied = snapshot(2)
    assert health.apply(denied, descriptor=descriptor, restart=restart, now=200)['changed']
    assert starts == [True]
    assert not health.apply(denied, descriptor=descriptor, restart=restart, now=200)['changed']
    assert starts == [True]
    with pytest.raises(ValueError, match='Conflicting'):
        health.apply(snapshot(2, service_id='wildberries-ru'), descriptor=descriptor, restart=restart, now=200)
    with pytest.raises(ValueError, match='Stale'):
        health.apply(snapshot(1), descriptor=descriptor, restart=restart, now=200)


def test_export_reads_one_digest_bound_document_and_expiry_never_reuses_revision():
    import mongomock
    db = mongomock.MongoClient().isolated
    pairs = snapshot()['pairs']
    db.pinned_ru_monitor_state.insert_one({'_id': 'routing_revision', 'revision': 5, 'pairs': pairs,
        'sha256': hashlib.sha256(health.canonical_bytes(pairs)).hexdigest()})
    before = health.export_from_mongo(db, now=200)
    after = health.export_from_mongo(db, now=3000)
    assert before['revision'] == after['revision'] and before['pairs'] == after['pairs']
    assert health.overlay(manifest(), after, 3000)['egresses'][0].get('services') == {}
    db.pinned_ru_monitor_state.update_one({'_id': 'routing_revision'}, {'$set': {'pairs': []}})
    with pytest.raises(ValueError, match='digest'):
        health.export_from_mongo(db, now=3000)


def test_foreground_gateway_reclaims_same_config_core_outside_its_unit_cgroup(tmp_path, monkeypatch):
    import pinned_ru_gateway as gateway
    import pinned_ru.compiler as compiler
    import node_control
    config = {'routing': {'rules': []}}
    generation = hashlib.sha256(health.canonical_bytes(config)).hexdigest()
    binary, digest = '/reviewed/xray', 'a'*64
    settings = {'directory': str(tmp_path), 'manifest': str(tmp_path/'manifest.json'),
                'base_config': str(tmp_path/'base.json'), 'binary': binary, 'binary_sha256': digest}
    command = [binary, 'run', '-config', str(tmp_path/('config-'+generation+'.json'))]
    (tmp_path/'application.json').touch(); (tmp_path/'process.json').touch()
    cgroup = tmp_path/'fixture-cgroup'; cgroup.write_bytes(b'0::/controller.service\n')
    def path(*parts):
        joined = str(Path(*parts))
        if joined == '/proc/123/cgroup': return cgroup
        if joined == '/etc/teavpn/mongo-operator.json': return tmp_path/'absent-credentials'
        return Path(*parts)
    def read(source):
        name = Path(source).name
        if name == 'manifest.json': return {'policy': {}, 'profiles': [], 'egresses': []}
        if name == 'base.json': return {}
        if name == 'application.json': return {'generation': generation, 'binary': binary, 'binary_sha256': digest}
        if name == 'process.json': return {'pid': 123, 'started': '1', 'command': command}
        raise AssertionError(source)
    monkeypatch.setattr(gateway, 'Path', path)
    monkeypatch.setattr(gateway, 'private_json', read)
    monkeypatch.setattr(gateway, 'private_directory', lambda p: Path(p))
    monkeypatch.setattr(gateway, 'atomic_json', lambda *args: None)
    monkeypatch.setattr(gateway, 'process_identity', lambda _: {'pid': 123, 'started': '1', 'command': [p.encode() for p in command]})
    monkeypatch.setattr(gateway, 'OWNED_CGROUP', b'0::/own-gateway.service\n')
    monkeypatch.setattr(compiler, 'compile_gateway', lambda *args: (config, {}))
    monkeypatch.setattr(node_control, 'active', lambda clients: clients)
    starts = []
    monkeypatch.setattr(gateway, 'apply', lambda *args: starts.append(True) or {})
    assert gateway.reconcile([], settings)['changed'] is True and starts == [True]
    cgroup.write_bytes(gateway.OWNED_CGROUP)
    assert gateway.reconcile([], settings)['changed'] is False and starts == [True]
