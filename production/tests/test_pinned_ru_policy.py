"""Controlled policies only: no customers, production nodes or external sites."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import uuid

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from services.pinned_ru import policy as p
from services.pinned_ru.compiler import compile_gateway, credential, email, strict_client_runtime
from services.pinned_ru.signing import sign, verify, transport_binding

OWNER = '005b4b35-78db-4e0d-9e57-494275b1c328'
ROOT = Path(__file__).resolve().parents[2]


def policy(version=1):
    return {'schema_version': 1, 'policy_version': version, 'mode': p.MODE,
        'issued_at': datetime.now(timezone.utc).isoformat(), 'mandatory_domains': p.mandatory_domains(),
        'min_safe_policy_schema': 1, 'min_safe_client_version': 6, 'min_safe_router_version': '0.2.0',
        'capabilities': list(p.CAPABILITIES)}


def remote_outbound():
    return {'protocol': 'vless', 'settings': {'vnext': [{'address': '8.8.4.4', 'port': 443,
        'users': [{'id': OWNER, 'encryption': 'none'}]}]},
        'streamSettings': {'network': 'xhttp', 'security': 'tls',
                          'tlsSettings': {'serverName': 'example.com'}, 'xhttpSettings': {'path': '/test'}}}


def node(identity='a', ip='8.8.8.8', role='RU_LOCAL_EGRESS'):
    return {'id': identity, 'country_code': 'RU', 'approved': True, 'role': role, 'supports_udp': True,
        'approved_exit_ips': [ip], 'observed_exit_ip': ip, 'health': {'last_success_at': 100, 'status': 'UP'},
        'outbound': remote_outbound(), 'transit_accounting': 'infrastructure'}


def manifest():
    return {'policy': policy(), 'dedicated_process': True, 'inbound_tags': ['strict'], 'local_egress_id': 'a',
        'egresses': [node(), node('b', '8.8.4.4', 'RU_REMOTE_EGRESS')],
        'profiles': [{'owner_uuid': OWNER, 'subscription_id': 'subscription1', 'inbound_tag': 'strict', 'countries': ['DE']}]}


def base():
    return {'inbounds': [{'tag': 'strict', 'protocol': 'vless', 'port': 443, 'settings': {'clients': []},
                         'sniffing': {'enabled': True, 'destOverride': ['tls']}}],
        'outbounds': [{'tag': 'direct', 'protocol': 'freedom'}],
        'routing': {'rules': [{'type': 'field', 'domain': ['domain:ozon.ru'], 'outboundTag': 'direct'}]}}


@pytest.fixture(scope='module')
def keys():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return (private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
            private.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))


def test_seed_is_exact_original_fifty_and_embedded_copies_match():
    expected = '''ozon.ru wildberries.ru dns-shop.ru detmir.ru goldapple.ru vseinstrumenti.ru lamoda.ru lemanapro.ru megamarket.ru avito.ru
    sberbank.ru tbank.ru alfabank.ru vtb.ru pay.yandex.ru gosuslugi.ru nalog.gov.ru rosreestr.gov.ru mos.ru pochta.ru mosenergosbyt.ru
    samokat.ru vkusvill.ru 5ka.ru perekrestok.ru magnit.ru dixy.ru av.ru chizhik.club lavka.yandex.ru vkusnoitochka.ru rostics.ru
    kinopoisk.ru ivi.ru okko.tv wink.ru vkvideo.ru rzd.ru aeroflot.ru tutu.ru aviasales.ru 2gis.ru taxi.yandex.ru hh.ru profi.ru auto.ru cian.ru gismeteo.ru vk.com mail.ru'''.split()
    assert set(p.mandatory_domains()) == set(expected) and len(expected) == 50
    assert set((ROOT/'routers/firmware/package/files/usr/lib/teavpn/pinned_ru_domains.txt').read_text().splitlines()) == set(expected)
    assert json.loads((ROOT/'mobile/android/app/src/main/assets/pinned-ru-seed.json').read_text()) == p.seed()
    assert all(s['profile_status'] == 'UNVERIFIED' for s in p.seed()['services'])


@pytest.mark.parametrize('name', ['ozon.ru', 'api.ozon.ru', 'OZON.RU.', 'a.b.ozon.ru'])
def test_boundary_match(name):
    assert p.service_for(name) == 'ozon-ru'


@pytest.mark.parametrize('name', ['notozon.ru', 'ozon.ru.example.com', 'yandex.ru', 'api.yandex.ru'])
def test_no_broad_match(name):
    assert p.service_for(name) is None


def test_normalization_and_invalid_names():
    assert p.canonical_domain('ПРИМЕР.РФ.') == 'xn--e1afmkfd.xn--p1ai'
    for name in ['https://ozon.ru', '*.ozon.ru', 'ozon.ru..', '127.0.0.1', 'ozon.ru:443', 'a..ru']:
        with pytest.raises(p.PolicyError):
            p.canonical_domain(name)


def test_seed_cannot_be_removed_even_with_signing_key():
    changed = policy(); changed['mandatory_domains'][0] = 'other.example'
    with pytest.raises(p.PolicyError, match='mandatory_seed_removed'):
        p.validate_policy(changed)


def test_primary_secondary_both_down_and_sticky_survives_ttl_ingress_change():
    nodes = [node(), node('b', '8.8.4.4', 'RU_REMOTE_EGRESS')]
    first = p.choose_egress(nodes, 's', 'ozon-ru', now=100, local_id='a')
    assert first['egress_id'] == 'a'
    assert p.choose_egress(nodes, 's', 'ozon-ru', first, now=90000, local_id='b')['egress_id'] == 'a'
    for i in range(3):
        nodes[0] = p.observe_node(nodes[0], False, now=100 + i * 15)
    second = p.choose_egress(nodes, 's', 'ozon-ru', first, now=145)
    assert second['egress_id'] == 'b'
    nodes[1]['health']['status'] = 'NODE_DOWN'
    assert p.choose_egress(nodes, 's', 'ozon-ru', now=150)['action'] == 'BLOCK'


def test_service_denial_is_ip_and_service_scoped_and_stale_monitor_does_not_block():
    a = node(); a['services'] = {'ozon-ru': {'exit_ip': '8.8.8.8', 'status': 'CONFIRMED_SERVICE_DENY', 'deny_until': 999999}}
    assert not p.eligible_egresses([a], 'ozon-ru', 200)
    assert p.eligible_egresses([a], 'wildberries-ru', 200)
    a['services']['ozon-ru']['exit_ip'] = '1.1.1.1'
    assert p.eligible_egresses([a], 'ozon-ru', 100000)
    a['admin_deny'] = True
    assert not p.eligible_egresses([p.observe_node(a, True, '8.8.8.8', 200)], 'ozon-ru', 201)


def test_observed_egress_must_match_approved_ip():
    a = node(); a['observed_exit_ip'] = '1.1.1.1'
    assert p.choose_egress([a], 's', 'UNKNOWN', now=100)['action'] == 'BLOCK'
    assert p.destination_action('notpinned.example', trusted=True, conflicting=True) == 'RU'
    assert p.destination_action(None) == 'RU'
    assert p.destination_action(fake_without_mapping=True) == 'BLOCK'


def test_gateway_scopes_ids_disables_sniffing_and_pins_before_legacy_exceptions():
    m = manifest(); actual, assignments = compile_gateway(base(), m, {OWNER}, now=101)
    assert actual['inbounds'][0]['sniffing'] == {'enabled': False}
    assert actual['inbounds'][0]['settings']['clients'][0]['id'] == credential(OWNER, 'DE')
    assert actual['inbounds'][0]['settings']['clients'][0]['email'] == email(OWNER, 'DE')
    rules = actual['routing']['rules']
    pinned = next(i for i, r in enumerate(rules) if 'domain:ozon.ru' in r.get('domain', []) and r.get('user'))
    ordinary = next(i for i, r in enumerate(rules) if r.get('outboundTag') == 'direct')
    assert pinned < ordinary and rules[pinned]['outboundTag'] == 'pinned-ru-a'
    assert len(assignments) == 52 and actual['outbounds'][0]['protocol'] == 'blackhole'
    m['egresses'][0]['health']['status'] = m['egresses'][1]['health']['status'] = 'NODE_DOWN'
    down, _ = compile_gateway(base(), m, {OWNER}, now=101)
    assert all(r['outboundTag'] == 'block' for r in down['routing']['rules'] if r.get('user'))


def test_shared_core_is_rejected_instead_of_changing_legacy_dns_and_default():
    shared = base()
    shared['inbounds'].append({'tag': 'legacy', 'protocol': 'vless', 'port': 8443})
    shared['dns'] = {'tag': 'legacy-dns', 'servers': ['1.1.1.1']}
    original = deepcopy(shared)
    with pytest.raises(p.PolicyError, match='shared_core_dns_isolation_not_supported'):
        compile_gateway(shared, manifest(), {OWNER}, now=101)
    assert shared == original
    m = manifest(); m.pop('dedicated_process')
    with pytest.raises(p.PolicyError, match='dedicated_strict_process_required'):
        compile_gateway(base(), m, {OWNER}, now=101)


def test_dedicated_dns_is_independent_of_active_user_order():
    active, assignments = compile_gateway(base(), manifest(), {OWNER}, now=101)
    inactive, _ = compile_gateway(base(), manifest(), set(), now=101)
    assert active['routing']['rules'][0] == inactive['routing']['rules'][0]
    assert assignments['__gateway_dns__|UNKNOWN']['egress_id'] == 'a'


def test_stale_fakeip_block_and_only_metadata_sniff():
    actual = strict_client_runtime(remote_outbound(), {'tag': 'test', 'protocol': 'socks', 'port': 10808})
    sniff = actual['inbounds'][0]['sniffing']
    assert sniff['destOverride'] == ['fakedns'] and sniff['metadataOnly'] and not sniff['routeOnly']
    assert actual['routing']['rules'][1]['outboundTag'] == 'block'
    assert not any(o['protocol'] == 'freedom' for o in actual['outbounds'])


def test_signature_corruption_rollback_and_transport_binding(keys):
    private, public = keys; binding = transport_binding(remote_outbound(), 'DE')
    envelope = sign(policy(), binding, private, 'test')
    value, digest = verify(envelope, {'test': public}, expected_binding=binding)
    assert value['policy_version'] == 1
    verify(envelope, {'test': public}, floor_version=1, floor_digest=digest)
    for bad, kwargs in [(dict(envelope, signature_b64='AAAA'), {}),
                        (envelope, {'floor_version': 2}), (envelope, {'floor_version': 1, 'floor_digest': '0'*64}),
                        (envelope, {'expected_binding': dict(binding, selected_country='NL')})]:
        with pytest.raises(p.PolicyError):
            verify(bad, {'test': public}, **kwargs)
    other_binding = dict(binding, selected_country='NL')
    changed = sign(value, other_binding, private, 'test')
    verify(changed, {'test': public}, floor_version=1, floor_digest=digest, expected_binding=other_binding)


def test_shared_assignment_survives_ingress_change_and_denial_overrides_it():
    import mongomock
    from services.pinned_ru.assignments import resolve
    collection = mongomock.MongoClient().test.assignments
    a, b = node(), node('b', '8.8.4.4', 'RU_REMOTE_EGRESS')
    first = resolve(collection, [a, b], 'subscription1', 'ozon-ru', now=101, local_id='a')
    assert first['egress_id'] == 'a'
    # Same physical exit is remote from the second ingress; role is recomputed.
    a['role'] = 'RU_REMOTE_EGRESS'; b['role'] = 'RU_LOCAL_EGRESS'
    second = resolve(collection, [a, b], 'subscription1', 'ozon-ru', now=90000, local_id='b')
    assert second['egress_id'] == 'a' and second['action'] == 'RU_REMOTE_EGRESS'
    a['admin_deny'] = True
    assert resolve(collection, [a, b], 'subscription1', 'ozon-ru', now=90001, local_id='b')['egress_id'] == 'b'


def test_split_keeps_every_signed_domain_before_exact_selected_foreign_and_unknown():
    m = manifest()
    m.update(routing_scope='pinned_ru_split', domain_context='persistent-fakedns-v1')
    m['policy']['mandatory_domains'] += ['extra.example', 'api.ozon.ru']
    m['foreign_egresses'] = [{**node('de', '1.1.1.1'), 'country_code': 'DE', 'role': 'SELECTED_FOREIGN_EGRESS'}]
    config, assignments = compile_gateway(base(), m, {OWNER}, now=101)
    rules = [r for r in config['routing']['rules'] if r.get('user') == [email(OWNER, 'DE')]]
    foreign_index = next(i for i, r in enumerate(rules) if r.get('domain') == ['regexp:.'])
    assert rules[foreign_index]['outboundTag'] == 'pinned-ru-foreign-de'
    for domain in m['policy']['mandatory_domains']:
        assert any('domain:'+domain in r.get('domain', []) and r['outboundTag'] == 'pinned-ru-a'
                   for r in rules[:foreign_index])
    assert rules[foreign_index+1]['outboundTag'] == 'pinned-ru-a'
    assert 'subscription1|policy-' in '\n'.join(assignments)
    m['foreign_egresses'][0]['health']['status'] = 'NODE_DOWN'
    down, _ = compile_gateway(base(), m, {OWNER}, now=101)
    assert next(r for r in down['routing']['rules'] if r.get('domain') == ['regexp:.'])['outboundTag'] == 'block'
    m['egresses'][0]['health']['status'] = 'NODE_DOWN'
    m['egresses'][1]['health']['status'] = 'NODE_DOWN'
    m['foreign_egresses'][0]['health']['status'] = 'UP'
    blocked, _ = compile_gateway(base(), m, {OWNER}, now=101)
    assert next(r for r in blocked['routing']['rules'] if r.get('domain') == ['regexp:.'])['outboundTag'] == 'pinned-ru-foreign-de'
    assert all(r['outboundTag'] == 'block' for r in blocked['routing']['rules']
               if any(d.startswith('domain:') for d in r.get('domain', [])) and r.get('user'))


def test_unsigned_dependencies_and_unverified_split_are_rejected():
    m = manifest(); m['approved_dependencies'] = {'ozon-ru': ['extra.example']}
    with pytest.raises(p.PolicyError, match='dependency_not_in_signed_policy'): compile_gateway(base(), m, {OWNER})
    m.pop('approved_dependencies'); m['routing_scope'] = 'pinned_ru_split'
    with pytest.raises(p.PolicyError, match='persistent_domain_context_required'): compile_gateway(base(), m, {OWNER})


def test_foreign_country_reserve_preserves_all_mandatory_ru_rules_and_profile_scope():
    m = manifest()
    m.update(routing_scope='pinned_ru_split', domain_context='persistent-fakedns-v1', country_failover=True)
    m['profiles'][0]['countries'] = ['DE', 'NL']
    m['foreign_egresses'] = [{**node(code.lower(), address), 'country_code': code,
        'role': 'SELECTED_FOREIGN_EGRESS'} for code, address in [('DE', '1.1.1.1'), ('NL', '1.0.0.1'), ('PL', '8.8.8.9')]]
    m['foreign_egresses'][0]['health']['status'] = 'NODE_DOWN'
    result, _ = compile_gateway(base(), m, {OWNER}, now=101)
    rules = result['routing']['rules']
    foreign = next(row for row in rules if row.get('domain') == ['regexp:.'] and row['user'] == [email(OWNER, 'DE')])
    assert foreign['outboundTag'] == 'pinned-ru-foreign-nl'
    assert any('domain:ozon.ru' in row.get('domain', []) and row['outboundTag'] == 'pinned-ru-a'
               for row in rules[:rules.index(foreign)])
    m['foreign_egresses'][1]['health']['status'] = 'NODE_DOWN'
    result, _ = compile_gateway(base(), m, {OWNER}, now=101)
    # PL is approved infrastructure, but is absent from this profile's scope.
    assert next(row for row in result['routing']['rules'] if row.get('domain') == ['regexp:.'])['outboundTag'] == 'block'
    m['country_fallbacks'] = {'DE': ['PL']}
    result, _ = compile_gateway(base(), m, {OWNER}, now=101)
    assert next(row for row in result['routing']['rules'] if row.get('domain') == ['regexp:.'])['outboundTag'] == 'pinned-ru-foreign-pl'
    m['country_fallbacks'] = {'DE': ['US']}
    with pytest.raises(p.PolicyError, match='unapproved_foreign_country_reserve'):
        compile_gateway(base(), m, {OWNER}, now=101)
