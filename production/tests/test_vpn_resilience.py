import ast
import copy
import importlib.util
import json
from pathlib import Path
import sys

import pytest

from services import vpn_resilience as policy
from services.relay_routing import apply_relay, entitled_clients, provisioned_template

ROOT = Path(__file__).resolve().parents[2]
OWNER = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
SERVICE = 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'


def outbound(tag, host='8.8.8.8'):
    return {'tag': tag, 'protocol': 'vless', 'settings': {'vnext': [
        {'address': host, 'port': 443, 'users': [{'id': OWNER, 'encryption': 'none'}]}]},
        'streamSettings': {'network': 'tcp', 'security': 'reality', 'realitySettings': {
            'serverName': 'example.com', 'publicKey': 'test-public-key', 'shortId': '01234567'}}}


def spec():
    return {'version': 1, 'ru_routes': [outbound('tea-ru-0')],
            'foreign_routes': [outbound('tea-foreign-0', '1.1.1.1')],
            'blocked_domains': ['ozon.ru', 'vk.ru']}


def test_publication_requires_actual_profile_installation_receipt(monkeypatch):
    monkeypatch.setattr(policy, 'publication', lambda: {'schema_version': 1, 'enabled': True,
        'nodes': [{'name': 'GB', 'country': 'GB', 'outbound': outbound('unused')}],
        'ru_direct_domains': ['vk.ru', 'ozone.ru']})
    client = {'uuid': OWNER}
    assert policy.specification(client, spec()['ru_routes']) is None
    client['direct_fallback_ready'] = ['FI']
    assert policy.specification(client, spec()['ru_routes']) is None
    client['direct_fallback_ready'] = ['GB']
    value = policy.specification(client, spec()['ru_routes'])
    identity = value['foreign_routes'][0]['settings']['vnext'][0]['users'][0]['id']
    assert identity == policy.direct_uuid(OWNER, 'GB')
    assert identity != OWNER
    assert len(value['blocked_domains']) >= 52
    assert {'vk.ru', 'ozone.ru', 'ozon.ru'} <= set(value['blocked_domains'])
    client['pinned_ru_enrolled'] = True
    assert policy.specification(client, spec()['ru_routes']) is None


def test_no_wan_fallback_and_mandatory_domains_cannot_reach_foreign_pool():
    value = policy.compile_config({'inbounds': []}, spec())
    assert all(o['protocol'] != 'freedom' for o in value['outbounds'])
    balancers = {v['tag']: v for v in value['routing']['balancers']}
    assert balancers['tea-ru-only']['fallbackTag'] == 'block'
    assert balancers['tea-primary']['fallbackTag'] == 'tea-emergency'
    assert balancers['tea-foreign']['fallbackTag'] == 'block'
    assert balancers['tea-ru-only']['selector'] == ['tea-ru-0']
    rules = value['routing']['rules']
    assert rules[2]['domain'] == ['domain:ozon.ru', 'domain:vk.ru']
    assert rules[2]['balancerTag'] == 'tea-ru-only'
    assert rules[3]['inboundTag'] == ['tea-emergency']
    assert rules[3]['balancerTag'] == 'tea-foreign'
    assert value['dns']['tag'] == rules[0]['inboundTag'][0]
    assert set(value['observatory']['subjectSelector']) == {'tea-ru-0', 'tea-foreign-0'}


def test_duplicate_route_tags_and_malformed_domains_are_rejected():
    bad = spec()
    bad['foreign_routes'][0]['tag'] = 'tea-ru-0'
    with pytest.raises(ValueError):
        policy.compile_config({}, bad)
    for name in ['*.ru', 'https://ozon.ru', 'ozon.ru/path', '127.0.0.1', 'ozon.ru\n']:
        bad = spec()
        bad['blocked_domains'] = [name]
        with pytest.raises(ValueError):
            policy.compile_config({}, bad)


def test_exit_accepts_only_scoped_emergency_identity_and_preserves_service():
    owners = [{'uuid': OWNER}, {'uuid': SERVICE}, {'uuid': 'cccccccc-cccc-4ccc-8ccc-cccccccccccc', 'pinned_ru_enrolled': True}]
    role = {'mode': 'exit', 'service_uuid': SERVICE, 'direct_fallback_country': 'GB'}
    allowed = entitled_clients(owners, role)
    assert len(allowed) == 2
    original = {'inbounds': [{'tag': 'vpn', 'protocol': 'vless',
        'settings': {'clients': []}, 'streamSettings': {'security': 'reality'}}]}
    value = apply_relay(original, allowed, role)
    entries = value['inbounds'][0]['settings']['clients']
    assert {e['id'] for e in entries} == {SERVICE, policy.direct_uuid(OWNER, 'GB'), policy.direct_uuid(SERVICE, 'GB')}
    assert OWNER not in {e['id'] for e in entries}
    assert next(e for e in entries if e['id'] == policy.direct_uuid(OWNER, 'GB'))['email'] == OWNER + '_emergency_GB'
    assert entitled_clients(owners, {'mode': 'exit', 'service_uuid': SERVICE}) == [owners[1]]


def test_a_later_total_ru_outage_keeps_an_acknowledged_foreign_fallback(monkeypatch):
    monkeypatch.setattr(policy, 'publication', lambda: {'schema_version': 1, 'enabled': True,
        'nodes': [{'name': 'GB', 'country': 'GB', 'outbound': outbound('unused')}], 'ru_direct_domains': []})
    base = {'outbounds': [outbound('proxy-ru3-gb')], 'routing': {}, 'burstObservatory': {}}
    client = {'uuid': OWNER, 'relay_ingress_ready': [], 'direct_fallback_ready': ['GB']}
    result = provisioned_template(base, client)
    assert result['teavpn']['ru_installation_pending'] is True
    assert result['outbounds'] == base['outbounds']
    client['direct_fallback_ready'] = []
    with pytest.raises(ValueError, match='No provisioned ingress'):
        provisioned_template(base, client)


def test_router_and_export_compilers_have_identical_routing_policy():
    filename = ROOT / 'routers/firmware/package/files/usr/lib/teavpn/resilience.py'
    loader = importlib.util.spec_from_file_location('router_resilience_test', filename)
    router = importlib.util.module_from_spec(loader)
    loader.loader.exec_module(router)
    assert router.compile_config({'inbounds': []}, spec()) == policy.compile_config({'inbounds': []}, spec())
    # Protect the deliberately portable copies from drifting after later fixes.
    def functions(source):
        return {n.name: ast.dump(n, include_attributes=False) for n in ast.parse(source).body
                if isinstance(n, ast.FunctionDef) and n.name in ('domain', 'compile_config')}
    assert functions(filename.read_text()) == functions(Path(policy.__file__).read_text())


def test_router_validates_each_transport_and_never_keeps_local_bypass_in_fallback(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / 'routers/firmware/package/files/usr/lib/teavpn'))
    directory = ROOT / 'routers/firmware/package/files/usr/lib/teavpn'
    def load(name):
        loader = importlib.util.spec_from_file_location(name, directory / (name + '.py'))
        module = importlib.util.module_from_spec(loader)
        monkeypatch.setitem(sys.modules, name, module)
        loader.loader.exec_module(module)
        return module
    core = load('core')
    load('pinned_ru')
    from datetime import datetime, timedelta, timezone
    monkeypatch.setattr(core, 'CONFIG', tmp_path / 'etc')
    monkeypatch.setattr(core, 'RUN', tmp_path / 'run')
    lease = {'version': 1, 'country': 'GB', 'valid_until': (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
             'outbound': outbound('proxy'), 'resilience': spec()}
    before = copy.deepcopy(lease)
    value = core.xray_config(lease, ['example.org'])
    assert lease == before
    assert not any(o['protocol'] == 'freedom' for o in value['outbounds'])
    assert any('domain:example.org' in r.get('domain', []) and r['balancerTag'] == 'tea-ru-only'
               for r in value['routing']['rules'])
    assert any(i['listen'] == '127.0.0.1' and i['port'] == 10809 for i in value['inbounds'])
    lease['resilience']['foreign_routes'][0]['streamSettings']['security'] = 'none'
    with pytest.raises(core.Error):
        core.xray_config(lease, [])
