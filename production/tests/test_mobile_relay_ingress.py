"""Both public VPN transports share entitlements and RU-to-EU isolation."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from uuid import uuid4

import pytest
from services import relay_routing as relay

OWNER = '005b4b35-78db-4e0d-9e57-494275b1c328'
COUNTRIES = ('NL', 'DE', 'PL')


def configuration():
    return {'api': {'tag': 'api', 'services': ['StatsService', 'RoutingService']},
            'inbounds': [
                {'tag': 'api-in', 'protocol': 'dokodemo-door', 'listen': '127.0.0.1', 'port': 10085},
                {'tag': 'vless-reality', 'protocol': 'vless', 'listen': '127.0.0.1', 'port': 1443,
                 'settings': {'clients': [], 'decryption': 'none'},
                 'streamSettings': {'network': 'tcp', 'security': 'reality',
                                    'tcpSettings': {'acceptProxyProtocol': True},
                                    'realitySettings': {'privateKey': 'synthetic-key', 'shortIds': ['1234'],
                                                        'serverNames': ['www.cloudflare.com']}}},
                {'tag': 'vless-xhttp', 'protocol': 'vless', 'listen': '127.0.0.1', 'port': 18081,
                 'settings': {'clients': [], 'decryption': 'none'},
                 'streamSettings': {'network': 'xhttp', 'security': 'none',
                                    'xhttpSettings': {'path': '/synthetic-mobile/', 'mode': 'packet-up'}}}],
            'routing': {'rules': [{'type': 'field', 'inboundTag': ['api-in'], 'outboundTag': 'api'}]}}


def role():
    return {'mode': 'ingress', 'ingress_inbound_tags': ['vless-reality', 'vless-xhttp'],
            'countries': {country: [{'protocol': 'vless'}] for country in COUNTRIES},
            'ru_country_direct_domains': {'NL': ['full:example.com']}}


def test_reality_and_xhttp_share_scoped_identity_and_billable_email_without_vision_on_xhttp():
    base = configuration()
    original = deepcopy(base)
    result = relay.apply_relay(base, [{'uuid': OWNER}], role())
    assert base == original
    bytag = {item['tag']: item for item in result['inbounds']}
    real = bytag['vless-reality']['settings']['clients']
    mobile = bytag['vless-xhttp']['settings']['clients']
    expected = {(relay.scoped_uuid(OWNER, c), OWNER + '_' + c) for c in COUNTRIES}
    assert {(c['id'], c['email']) for c in real} == {(c['id'], c['email']) for c in mobile} == expected
    assert all(c['flow'] == relay.VISION for c in real)
    assert all('flow' not in c for c in mobile)
    assert bytag['vless-reality']['streamSettings'] == original['inbounds'][1]['streamSettings']
    assert bytag['vless-xhttp']['streamSettings'] == original['inbounds'][2]['streamSettings']
    assert relay.apply_relay(result, [{'uuid': OWNER}], role()) == result


def test_both_ingress_paths_keep_api_panel_private_country_and_final_deny_rules():
    result = relay.apply_relay(configuration(), [{'uuid': OWNER}], role())
    rules = result['routing']['rules']
    tags = ['vless-reality', 'vless-xhttp']
    assert rules[0] == {'type': 'field', 'inboundTag': ['api-in'], 'outboundTag': 'api'}
    assert len([r for r in rules if str(r.get('outboundTag', '')).startswith('tea-control-')]) == 2
    guard = next(i for i, r in enumerate(rules) if r.get('ip') == relay.PRIVATE)
    assert rules[guard]['outboundTag'] == 'block'
    for index, rule in enumerate(rules):
        if rule.get('user'):
            assert index > guard and rule['inboundTag'] == tags
            assert rule['user'] and all(email.startswith(OWNER + '_') for email in rule['user'])
        if rule.get('outboundTag', '').startswith('tea-control-'):
            assert index < guard and rule['inboundTag'] == tags
    assert rules[-1] == {'type': 'field', 'inboundTag': tags, 'outboundTag': 'block'}
    assert {b['tag'] for b in result['routing']['balancers']} == {
        *('tea-country-' + c.lower() for c in COUNTRIES), relay.INTERNAL_DNS_TAG}
    assert all(b['fallbackTag'].startswith('tea-exit-') for b in result['routing']['balancers'])


@pytest.mark.parametrize('updates', [
    {'status': 'disabled'}, {'status': 'expired'},
    {'expires_at': '2020-01-01T00:00:00+00:00'},
    {'traffic_limit_gb': 1, 'traffic_used_bytes': 1073741824},
])
def test_candidate_revokes_both_transports_together(tmp_path, monkeypatch, updates):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'deploy' / 'teavpn'))
    import node_control
    monkeypatch.setitem(sys.modules, 'relay_routing', relay)
    manifest = tmp_path / 'role.json'
    manifest.write_text(json.dumps(role()))
    monkeypatch.setattr(node_control, 'RELAY_ROLE', manifest)
    base = relay.apply_relay(configuration(), [{'uuid': OWNER}], role())
    result = node_control.candidate(base, [{'uuid': OWNER, 'status': 'active', **updates}])
    assert all(not item['settings']['clients'] for item in result['inbounds'] if item['protocol'] == 'vless')
    assert not any(rule.get('user') for rule in result['routing']['rules'])
    assert result['routing']['rules'][-1]['outboundTag'] == 'block'


def test_non_designated_vless_does_not_receive_scoped_identity_and_remains_denied():
    base = configuration()
    base['inbounds'].append({'tag': 'unmanaged', 'protocol': 'vless', 'port': 20000,
                             'settings': {'clients': []}})
    result = relay.apply_relay(base, [{'uuid': OWNER}], role())
    assert not result['inbounds'][-1]['settings']['clients']
    assert 'unmanaged' in result['routing']['rules'][-1]['inboundTag']
    assert not any('unmanaged' in r.get('inboundTag', []) for r in result['routing']['rules'] if r.get('user'))


@pytest.mark.parametrize('mutation', [
    lambda c, r: r.__setitem__('ingress_inbound_tags', ['vless-xhttp']),
    lambda c, r: r.__setitem__('ingress_inbound_tags', ['vless-reality', 'missing']),
    lambda c, r: r.__setitem__('ingress_inbound_tags', ['vless-reality', 'vless-reality']),
    lambda c, r: c['inbounds'][2].__setitem__('listen', '0.0.0.0'),
    lambda c, r: c['inbounds'][1].__setitem__('listen', '0.0.0.0'),
    lambda c, r: c['inbounds'][2].__setitem__('port', 18082),
    lambda c, r: c['inbounds'][2]['streamSettings'].__setitem__('security', 'tls'),
    lambda c, r: c['inbounds'][2].__setitem__('protocol', 'socks'),
])
def test_invalid_or_exposed_mobile_ingress_selection_fails_closed(mutation):
    base, policy = configuration(), role()
    mutation(base, policy)
    with pytest.raises(ValueError):
        relay.apply_relay(base, [{'uuid': OWNER}], policy)


def test_legacy_client_vision_is_removed_from_xhttp_without_identity_change():
    base, policy = configuration(), role()
    legacy = {'id': str(uuid4()), 'email': 'synthetic-legacy', 'flow': relay.VISION}
    base['inbounds'][2]['settings']['clients'] = [legacy]
    policy.update(legacy_clients=True, legacy_country='NL')
    result = relay.apply_relay(base, [{'uuid': OWNER}], policy)
    assert {k: v for k, v in legacy.items() if k != 'flow'} in result['inbounds'][2]['settings']['clients']


def test_fallback_only_change_still_uses_hot_update_with_both_transports():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'deploy' / 'teavpn'))
    from harden_xray import prepare_routing_api
    from node_control import routing_hot_eligible
    policy = role()
    before = prepare_routing_api(relay.apply_relay(configuration(), [{'uuid': OWNER}], policy))
    policy['ru_country_direct_domains']['NL'].append('full:another.example')
    after = prepare_routing_api(relay.apply_relay(before, [{'uuid': OWNER}], policy))
    assert routing_hot_eligible(before, after)


def max_configuration():
    config, policy = configuration(), role()
    maximum = deepcopy(config['inbounds'][1])
    maximum.update(tag='vless-max', port=1444)
    maximum['streamSettings']['realitySettings']['dest'] = 'max.ru:443'
    maximum['streamSettings']['realitySettings']['serverNames'] = ['max.ru']
    config['inbounds'].append(maximum)
    policy['ingress_inbound_tags'].append('vless-max')
    return config, policy


def test_max_reality_is_additive_and_uses_same_identity_with_vision():
    base, policy = max_configuration()
    result = relay.apply_relay(base, [{'uuid': OWNER}], policy)
    reality, xhttp, maximum = result['inbounds'][1:]
    assert maximum['settings']['clients'] == reality['settings']['clients']
    assert all(c['flow'] == relay.VISION for c in maximum['settings']['clients'])
    assert all('flow' not in c for c in xhttp['settings']['clients'])
    assert maximum['streamSettings']['realitySettings']['dest'] == 'max.ru:443'
    assert reality['streamSettings']['realitySettings']['serverNames'] == ['www.cloudflare.com']
    assert result['routing']['rules'][-1]['inboundTag'] == ['vless-reality', 'vless-xhttp', 'vless-max']


@pytest.mark.parametrize('updates', [
    {'status': 'disabled'}, {'status': 'expired'},
    {'expires_at': '2020-01-01T00:00:00+00:00'},
    {'traffic_limit_gb': 1, 'traffic_used_bytes': 1073741824},
])
def test_candidate_revokes_all_three_transport_variants(tmp_path, monkeypatch, updates):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'deploy' / 'teavpn'))
    import node_control
    monkeypatch.setitem(sys.modules, 'relay_routing', relay)
    base, policy = max_configuration()
    manifest = tmp_path / 'role.json'
    manifest.write_text(json.dumps(policy))
    monkeypatch.setattr(node_control, 'RELAY_ROLE', manifest)
    original = relay.apply_relay(base, [{'uuid': OWNER}], policy)
    result = node_control.candidate(original, [{'uuid': OWNER, 'status': 'active', **updates}])
    assert all(not i['settings']['clients'] for i in result['inbounds'] if i.get('protocol') == 'vless')
    assert not any(r.get('user') for r in result['routing']['rules'])


def test_existing_max_ingress_cannot_be_silently_dropped():
    base, policy = max_configuration()
    policy['ingress_inbound_tags'].remove('vless-max')
    with pytest.raises(ValueError, match='REALITY ingress must remain selected'):
        relay.apply_relay(base, [{'uuid': OWNER}], policy)
