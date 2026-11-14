"""A strict-only identity is never synthesized as a legacy transport user."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import uuid

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'deploy/teavpn'), str(ROOT/'production/api/services')]
import node_control as node
import xray_control as controller


@pytest.fixture
def files(tmp_path, monkeypatch):
    monkeypatch.setattr(node, 'MANIFEST', tmp_path/'clients.json')
    monkeypatch.setattr(node, 'RELAY_ROLE', tmp_path/'absent-role.json')
    monkeypatch.setattr(node, 'STRICT_OWNER_FLOOR', tmp_path/'strict-owner-floor.json')
    monkeypatch.setattr(node, 'STRICT_FLOOR_UID', os.getuid())
    return tmp_path


def client(index, **changes):
    return {'uuid': str(uuid.uuid5(uuid.NAMESPACE_DNS, 'teavpn-isolation-fixture-'+str(index))),
            'status': 'active', **changes}


def base():
    return {'inbounds': [{'tag': 'legacy-tls', 'protocol': 'vless', 'settings': {'clients': []}},
        {'tag': 'legacy-reality', 'protocol': 'vless', 'settings': {'clients': []},
         'streamSettings': {'security': 'reality'}}],
        'outbounds': [{'tag': 'direct', 'protocol': 'freedom'}], 'routing': {'rules': []}}


def test_all_225_unmarked_legacy_users_unchanged_strict_raw_uuid_absent(files):
    original = [client(i) for i in range(225)]
    strict = client(999, pinned_ru_enrolled=True, status='provisioning')
    previous = deepcopy(original)
    expected = node.candidate(base(), original)
    actual = node.candidate(base(), original+[strict])
    assert actual == expected and original == previous
    for inbound in actual['inbounds']:
        assert len(inbound['settings']['clients']) == 225
        assert strict['uuid'] not in {row['id'] for row in inbound['settings']['clients']}
    assert not node.STRICT_OWNER_FLOOR.exists()  # pure compile creates no state


def test_strict_markers_survive_old_projection_false_and_retirement(files):
    strict = client(1, pinned_ru_enrolled=True)
    node.MANIFEST.write_text(json.dumps([strict]))
    recovered = node.strict_markers([client(1)], persist=True)
    assert recovered[0]['pinned_ru_enrolled'] is True
    assert node.STRICT_OWNER_FLOOR.stat().st_mode & 0o777 == 0o600
    node.MANIFEST.write_text('[]')
    assert node.strict_markers([], persist=True) == []
    assert node.legacy_clients([client(1, pinned_ru_enrolled=False)]) == []
    assert node.legacy_clients([client(2)]) == [client(2)]


@pytest.mark.parametrize('marker', [1, 'true', None, [], {}])
def test_nonboolean_marker_does_not_become_a_legacy_user(files, marker):
    with pytest.raises(ValueError, match='boolean'):
        node.candidate(base(), [client(1, pinned_ru_enrolled=marker)])


def test_corrupt_or_permissive_floor_blocks_sync_instead_of_resetting(files):
    node.STRICT_OWNER_FLOOR.write_text('{broken'); node.STRICT_OWNER_FLOOR.chmod(0o600)
    with pytest.raises(ValueError): node.strict_markers([client(1)], persist=True)
    node.STRICT_OWNER_FLOOR.write_text('{"schema_version":1,"owners":[]}')
    node.STRICT_OWNER_FLOOR.chmod(0o644)
    with pytest.raises(ValueError, match='Private'):
        node.strict_markers([client(1)], persist=True)


def test_optional_transport_bindings_receive_only_legacy_owner_set(files, monkeypatch):
    owners = []
    bindings = ModuleType('infra_bindings')
    bindings.apply_bindings = lambda config, manifest, eligible: owners.append(eligible) or config
    bindings.read_manifest = lambda: {}
    monkeypatch.setitem(sys.modules, 'infra_bindings', bindings)
    legacy, strict = client(1), client(2, pinned_ru_enrolled=True)
    node.candidate(base(), [legacy, strict], bindings={})
    assert owners == [{legacy['uuid']}]


def test_hysteria_direct_sync_has_no_strict_raw_password(files, monkeypatch):
    import yaml
    target = files/'hysteria.yaml'
    target.write_text(yaml.safe_dump({'auth': {'type': 'userpass', 'userpass': {}}}))
    real_path = Path
    monkeypatch.setattr(node, 'Path', lambda value: target if str(value)=='/etc/hysteria/config.yaml'
        else files/'backups' if str(value)=='/var/backups/teavpn/hysteria' else real_path(value))
    monkeypatch.setattr(node.time, 'sleep', lambda _: None)
    monkeypatch.setattr(node.subprocess, 'run', lambda *args, **kw: SimpleNamespace(returncode=0))
    legacy, strict = client(1), client(2, pinned_ru_enrolled=True)
    node.sync_hysteria([legacy, strict])
    users = yaml.safe_load(target.read_text())['auth']['userpass']
    assert users == {legacy['uuid'][:8]: legacy['uuid']}
    assert strict['uuid'] not in target.read_text()


def test_sync_keeps_full_strict_manifest_runtime_but_excludes_hy2_and_awg(files, monkeypatch):
    settings = files/'config.json'; settings.write_text(json.dumps(base()))
    monkeypatch.setattr(node, 'CONFIG', settings)
    monkeypatch.setattr(node, 'recover_routing_update', lambda: None)
    monkeypatch.setattr(node, 'candidate', lambda current, clients: current)
    real_path = Path
    descriptor = files/'descriptor.json'; descriptor.write_text('{}')
    peers = files/'awg.json'; peers.write_text('[]')
    monkeypatch.setattr(node, 'Path', lambda value: descriptor if str(value)=='/etc/teavpn/pinned-ru-runtime.json'
        else peers if str(value)=='/etc/teavpn/infra-awg-peers.json' else real_path(value))
    strict_seen, hy_seen, awg_seen = [], [], []
    strict_module = ModuleType('pinned_ru_gateway')
    strict_module.sync = lambda clients: strict_seen.append(deepcopy(clients)) or {'ready': True}
    awg_module = ModuleType('infra_awg_control')
    awg_module.sync_entitlements = lambda clients: awg_seen.append(deepcopy(clients))
    monkeypatch.setitem(sys.modules, 'pinned_ru_gateway', strict_module)
    monkeypatch.setitem(sys.modules, 'infra_awg_control', awg_module)
    monkeypatch.setattr(node, 'sync_hysteria', lambda clients: hy_seen.append(deepcopy(clients)))
    legacy, strict = client(1), client(2, pinned_ru_enrolled=True)
    response = node.sync([legacy, strict])
    assert response['ready'] and response['strict_ready']
    assert strict_seen == [[legacy, strict]]
    assert json.loads(node.MANIFEST.read_text()) == [legacy, strict]
    assert hy_seen == [[legacy]] and awg_seen == [[legacy]]


def test_controller_projects_exact_bool_marker_and_rejects_invalid_before_nodes(files, monkeypatch, capsys):
    import mongomock
    db = mongomock.MongoClient().fixture
    legacy, strict = client(1), client(2, pinned_ru_enrolled=True)
    db.xray_clients.insert_many(deepcopy([legacy, strict]))
    credential = files/'mongo-operator.json'; credential.write_text('{"uri":"fixture","database":"fixture"}')
    real_path = Path
    monkeypatch.setattr(controller, 'Path', lambda value: credential if str(value)=='/etc/teavpn/mongo-operator.json'
        else files/'absent-registry' if str(value)=='/etc/teavpn/public-nodes.json' else real_path(value))
    monkeypatch.setattr(controller, 'MongoClient', lambda *a, **kw: {'fixture': db})
    seen = []
    monkeypatch.setattr(controller.subprocess, 'run', lambda *a, **kw:
        seen.append(json.loads(kw['input'])) or SimpleNamespace(stdout='{"ready":true}'))
    controller.execute('sync', [], 'all', 'LOCAL')
    projected = seen[0]['clients']
    assert projected[0] == legacy and projected[1] == strict
    capsys.readouterr()
    db.xray_clients.update_one({'uuid': strict['uuid']}, {'$set': {'pinned_ru_enrolled': 1}})
    with pytest.raises(ValueError, match='boolean'):
        controller.execute('sync', [], 'all', 'LOCAL')
    assert len(seen) == 1
