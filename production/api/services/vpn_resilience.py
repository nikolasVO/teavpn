"""Authenticated foreign fallback; Russian-only domains never enter its pool.

The root-owned publication is an installation receipt, not a source of user
credentials. A profile receives only nodes which acknowledged its entitlement.
"""
from copy import deepcopy
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
from uuid import UUID, uuid5

PUBLICATION = Path('/etc/teavpn/direct-fallback.json')
SEED = Path(__file__).with_name('pinned_ru') / 'seed.json'


def direct_uuid(owner, country):
    if not re.fullmatch(r'[A-Z]{2}', country):
        raise ValueError('Invalid fallback country')
    return str(uuid5(UUID(str(owner)), 'teavpn:direct-fallback:' + country))


def publication():
    try:
        fd = os.open(PUBLICATION, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd) as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022
                or not 0 < info.st_size <= 131072):
            raise ValueError('Untrusted fallback publication')
        value = json.load(stream)
    if value.get('schema_version') != 1 or value.get('enabled') is not True:
        return None
    if not isinstance(value.get('nodes'), list) or not 1 <= len(value['nodes']) <= 8:
        raise ValueError('Invalid fallback publication')
    return value


def domain(value):
    if not isinstance(value, str) or len(value) > 253 or not re.fullmatch(
            r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}', value):
        raise ValueError('Invalid Russian-only domain')
    return value


def specification(client, ru_routes):
    if client.get('pinned_ru_enrolled') is True:
        return None  # Existing signed strict scopes cannot be silently weakened.
    ready = client.get('direct_fallback_ready', [])
    if not isinstance(ready, list) or not ready:
        return None
    receipt = publication()
    if receipt is None:
        return None
    routes = []
    for row in receipt['nodes']:
        if row.get('name') not in ready:
            continue
        country = row['country']
        outbound = deepcopy(row['outbound'])
        peer = outbound['settings']['vnext'][0]
        if (outbound.get('protocol') != 'vless' or len(outbound['settings']['vnext']) != 1
                or not ipaddress.ip_address(peer['address']).is_global
                or type(peer['port']) is not int or not 1 <= peer['port'] <= 65535
                or outbound['streamSettings'].get('security') != 'reality'
                or outbound['streamSettings'].get('network') not in ('tcp', 'raw')):
            raise ValueError('Invalid fallback endpoint')
        peer['users'] = [{'id': direct_uuid(client['uuid'], country), 'encryption': 'none',
                          'flow': 'xtls-rprx-vision'}]
        outbound = {key: outbound[key] for key in ('protocol', 'settings', 'streamSettings')}
        outbound['streamSettings'].pop('sockopt', None)
        outbound['tag'] = 'tea-foreign-' + country.lower()
        routes.append(outbound)
    if not routes:
        return None
    if len({r['tag'] for r in routes}) != len(routes):
        raise ValueError('Duplicate fallback country')
    seed = json.loads(SEED.read_text())
    domains = sorted({domain(d) for service in seed['services'] for d in service['domains']}
                     | {domain(d) for d in receipt.get('ru_direct_domains', [])})
    return {'version': 1, 'ru_routes': deepcopy(ru_routes), 'foreign_routes': routes,
            'blocked_domains': domains}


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
