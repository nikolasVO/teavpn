"""Ingress DNS uses authenticated exit hops without opening a client bypass."""
from copy import deepcopy
from pathlib import Path
import sys

import pytest
from services import relay_routing as relay

OWNER = '005b4b35-78db-4e0d-9e57-494275b1c328'


def configuration():
    return {'api': {'tag': 'api', 'services': ['StatsService', 'RoutingService']},
            'inbounds': [
                {'tag': 'api-in', 'protocol': 'dokodemo-door', 'port': 10085,
                 'listen': '127.0.0.1'},
                {'tag': 'vpn', 'protocol': 'vless', 'port': 443,
                 'settings': {'clients': []}}],
            'routing': {'rules': [
                {'type': 'field', 'inboundTag': ['api-in'], 'outboundTag': 'api'}]}}


def role():
    return {'mode': 'ingress', 'countries': {
        'NL': [{'protocol': 'vless'}, {'protocol': 'vless'}],
        'DE': [{'protocol': 'vless'}], 'PL': [{'protocol': 'vless'}]}}


def test_missing_dns_gets_ipv4_resolvers_and_existing_doh_options_are_preserved():
    base = configuration()
    original = deepcopy(base)
    result = relay.apply_relay(base, [{'uuid': OWNER}], role())
    assert base == original
    assert result['dns'] == {'tag': relay.INTERNAL_DNS_TAG,
                             'servers': ['1.1.1.1', '8.8.8.8'], 'queryStrategy': 'UseIPv4'}
    configured = {'servers': ['https://1.1.1.1/dns-query',
                              {'address': 'https://8.8.8.8/dns-query', 'skipFallback': True}],
                  'hosts': {'example.test': '203.0.113.1'}, 'disableCache': True,
                  'queryStrategy': 'UseIPv4', 'tag': 'old-unrouted-dns'}
    base['dns'] = deepcopy(configured)
    result = relay.apply_relay(base, [{'uuid': OWNER}], role())
    assert result['dns'] == {**configured, 'tag': relay.INTERNAL_DNS_TAG}
    assert base['dns'] == configured
    assert relay.apply_relay(result, [{'uuid': OWNER}], role()) == result


def test_dns_can_only_reach_public_resolvers_through_observed_authenticated_exits():
    result = relay.apply_relay(configuration(), [{'uuid': OWNER}], role())
    rules = result['routing']['rules']
    guard = next(i for i, item in enumerate(rules) if item.get('ip') == relay.PRIVATE)
    dns_rule = rules[guard + 1]
    assert dns_rule == {'type': 'field', 'inboundTag': [relay.INTERNAL_DNS_TAG],
                        'ip': ['1.1.1.1/32', '8.8.8.8/32'], 'port': '53,443',
                        'network': 'tcp,udp', 'balancerTag': relay.INTERNAL_DNS_TAG}
    assert not set(dns_rule['inboundTag']) & {item['tag'] for item in result['inbounds']}
    dns_balancer = next(item for item in result['routing']['balancers']
                        if item['tag'] == relay.INTERNAL_DNS_TAG)
    exits = [item['tag'] for item in result['outbounds'] if item['protocol'] == 'vless']
    assert len(exits) == 4
    assert dns_balancer['selector'] == exits
    assert dns_balancer['fallbackTag'] == exits[0]
    assert dns_balancer['strategy'] == {'type': 'leastPing'}
    assert result['burstObservatory']['subjectSelector'] == exits
    # A customer's DNS destination cannot acquire the internal server tag;
    # its country rule still applies, and unauthenticated/unknown users deny.
    assert all('vpn' not in r.get('inboundTag', []) for r in rules
               if r.get('balancerTag') == relay.INTERNAL_DNS_TAG)
    assert rules[-1] == {'type': 'field', 'inboundTag': ['vpn'], 'outboundTag': 'block'}
    assert not any(item.get('outboundTag') == 'direct' for item in rules)


def test_internal_dns_does_not_create_an_exit_role_or_other_role_route():
    base = configuration()
    for policy in ({'mode': 'exit'}, {'mode': 'other'}):
        assert relay.apply_relay(base, [], policy) == base


def test_reserved_dns_identity_cannot_be_assigned_to_a_customer_inbound():
    base = configuration()
    base['inbounds'][1]['tag'] = relay.INTERNAL_DNS_TAG
    with pytest.raises(ValueError, match='Reserved relay DNS tag'):
        relay.apply_relay(base, [{'uuid': OWNER}], role())


def test_fallback_domain_hot_updates_preserve_static_dns_and_deny_dns_rule_changes():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'deploy' / 'teavpn'))
    from harden_xray import prepare_routing_api
    from node_control import routing_hot_eligible
    policy = role()
    before = prepare_routing_api(relay.apply_relay(configuration(), [{'uuid': OWNER}], policy))
    policy['ru_country_direct_domains'] = {'NL': ['full:example.org']}
    after = prepare_routing_api(relay.apply_relay(before, [{'uuid': OWNER}], policy))
    assert before['outbounds'][0]['tag'] == after['outbounds'][0]['tag'] == 'block'
    assert routing_hot_eligible(before, after)
    rule = next(item for item in after['routing']['rules']
                if item.get('balancerTag') == relay.INTERNAL_DNS_TAG)
    rule['ip'].append('9.9.9.9/32')
    assert not routing_hot_eligible(before, after)
