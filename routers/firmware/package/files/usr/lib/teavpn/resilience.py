"""Portable Xray policy; kept identical to services.vpn_resilience by tests."""
from copy import deepcopy
import re

def domain(value):
    if not isinstance(value, str) or len(value) > 253 or not re.fullmatch(
            r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}', value):
        raise ValueError('Invalid Russian-only domain')
    return value

def compile_config(config, spec):
    """Compile a complete Xray profile. No freedom/WAN fallback is introduced.

    Two RU balancers share the same observations: mandatory domains fall back
    to block, other traffic falls back through loopback to the foreign pool.
    """
    result = deepcopy(config)
    result.setdefault('dns', {'queryStrategy': 'UseIPv4', 'servers': ['https://1.1.1.1/dns-query']})['tag'] = 'tea-resilience-dns'
    ru = deepcopy(spec['ru_routes'])
    foreign = deepcopy(spec['foreign_routes'])
    if spec.get('version') != 1 or not ru or not foreign:
        raise ValueError('Invalid resilience configuration')
    ru_tags = [row['tag'] for row in ru]
    foreign_tags = [row['tag'] for row in foreign]
    tags = ru_tags + foreign_tags
    if len(set(tags)) != len(tags):
        raise ValueError('Duplicate resilience tag')
    domains = [domain(d) for d in spec['blocked_domains']]
    result['outbounds'] = [{'tag': 'block', 'protocol': 'blackhole', 'settings': {}}] + ru + foreign + [
        {'tag': 'tea-emergency', 'protocol': 'loopback', 'settings': {'inboundTag': 'tea-emergency'}}]
    def balancer(tag, selector, fallback):
        return {'tag': tag, 'selector': selector, 'fallbackTag': fallback,
                'strategy': {'type': 'leastPing'}}
    result['routing'] = {'domainStrategy': 'IPOnDemand', 'balancers': [
        balancer('tea-ru-only', ru_tags, 'block'),
        balancer('tea-primary', ru_tags, 'tea-emergency'),
        balancer('tea-foreign', foreign_tags, 'block')], 'rules': [
            {'type': 'field', 'inboundTag': ['tea-resilience-dns'], 'balancerTag': 'tea-primary'},
            {'type': 'field', 'ip': ['0.0.0.0/8', '10.0.0.0/8', '100.64.0.0/10',
                '127.0.0.0/8', '169.254.0.0/16', '172.16.0.0/12', '192.168.0.0/16',
                '224.0.0.0/3', '::/128', '::1/128', 'fc00::/7', 'fe80::/10', 'ff00::/8'],
             'outboundTag': 'block'},
            {'type': 'field', 'domain': ['domain:' + d for d in domains], 'balancerTag': 'tea-ru-only'},
            {'type': 'field', 'inboundTag': ['tea-emergency'], 'balancerTag': 'tea-foreign'},
            {'type': 'field', 'network': 'tcp,udp', 'balancerTag': 'tea-primary'}]}
    result.pop('burstObservatory', None)
    result['observatory'] = {'subjectSelector': tags,
        'probeURL': 'https://www.gstatic.com/generate_204', 'probeInterval': '10s',
        'enableConcurrency': True}
    result.setdefault('teavpn', {})['resilience'] = deepcopy(spec)
    return result
