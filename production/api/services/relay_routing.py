"""Country routes through Russian ingress nodes; no credentials are generated here."""
from copy import deepcopy
import ipaddress
import re
import json
import os
import stat
import time
from uuid import UUID, uuid5
from datetime import datetime, timezone

COUNTRIES = ('NL', 'DE', 'EE', 'PL', 'LV', 'GB', 'FI', 'SG', 'KG')
VISION = 'xtls-rprx-vision'
INTERNAL_DNS_TAG = 'tea-internal-dns'
INTERNAL_DNS_RESOLVERS = ['1.1.1.1/32', '8.8.8.8/32']
PRIVATE = ['0.0.0.0/8', '10.0.0.0/8', '100.64.0.0/10', '127.0.0.0/8',
           '169.254.0.0/16', '172.16.0.0/12', '192.168.0.0/16', '224.0.0.0/4',
           '240.0.0.0/4', '::/128', '::1/128', 'fc00::/7', 'fe80::/10', 'ff00::/8']


def owner_uuid(owner):
    return str(UUID(str(owner.get('uuid') if isinstance(owner, dict) else owner)))


def scoped_uuid(owner, country):
    if country not in COUNTRIES:
        raise ValueError('Unsupported relay country')
    return str(uuid5(UUID(owner_uuid(owner)), 'teavpn:relay:' + country))


def country_for_tag(tag):
    match = re.fullmatch(r'proxy-ru[1-4]-(nl|de|ee|pl|lv|gb|fi|sg|kg)', tag)
    return match[1].upper() if match else None


def configured_countries(countries):
    countries = tuple(countries)
    if (not countries or len(countries) != len(set(countries))
            or not set(countries) <= set(COUNTRIES)):
        raise ValueError('At least one supported country is required')
    return countries


def render_clients(owners, countries=COUNTRIES):
    countries = configured_countries(countries)
    return [{'id': scoped_uuid(owner, country), 'email': owner + '_' + country, 'flow': VISION}
            for owner in sorted({owner_uuid(c) for c in owners}) for country in countries]


def entitled_clients(clients, role):
    if role.get('mode') != 'exit':
        return list(clients)
    service = owner_uuid(role['service_uuid'])
    if role.get('direct_fallback_country') in COUNTRIES:
        return [client for client in clients if client.get('pinned_ru_enrolled') is not True]
    # The caller still validates status, deadline and quota for this identity.
    return [client for client in clients if owner_uuid(client) == service]


def balancer(tag, selectors):
    selectors = list(selectors)
    return {'tag': tag, 'selector': selectors, 'fallbackTag': selectors[0],
            'strategy': {'type': 'leastPing'}}


def build_public_template(base, entries, countries=COUNTRIES):
    result = deepcopy(base)
    countries = configured_countries(countries)
    entries = list(entries)
    names = [entry['name'] for entry in entries]
    if set(names) != {'RU3', 'RU4'} or len(names) != 2:
        raise ValueError('Only the two current Russian ingress nodes are permitted')
    outbounds = []
    for entry in entries:
        if not ipaddress.ip_address(entry['host']).is_global:
            raise ValueError('Ingress must be public')
        for country in countries:
            tag = 'proxy-' + entry['name'].lower() + '-' + country.lower()
            outbounds.append({'tag': tag, 'protocol': 'vless', 'settings': {'vnext': [{
                'address': entry['host'], 'port': 443, 'users': [{'id': '__UUID__',
                'encryption': 'none', 'flow': VISION}]}]}, 'streamSettings': {
                'network': 'tcp', 'security': 'reality', 'realitySettings': {
                    'serverName': entry.get('server_name', 'www.cloudflare.com'),
                    'fingerprint': 'chrome', 'publicKey': entry['public_key'],
                    'shortId': entry['short_id']}}})
    tags = [o['tag'] for o in outbounds]
    outbounds += [{'tag': 'direct', 'protocol': 'freedom', 'settings': {}},
                  {'tag': 'block', 'protocol': 'blackhole', 'settings': {}}]
    result['outbounds'] = outbounds
    result['dns'] = {'queryStrategy': 'UseIPv4',
                     'servers': ['https://1.1.1.1/dns-query', 'https://8.8.8.8/dns-query']}
    result['routing'] = {'domainStrategy': 'IPOnDemand',
        'balancers': [balancer('tea-public-relay', tags)], 'rules': [
            {'type': 'field', 'protocol': ['bittorrent'], 'outboundTag': 'block'},
            {'type': 'field', 'ip': PRIVATE, 'outboundTag': 'direct'},
            {'type': 'field', 'network': 'tcp,udp', 'balancerTag': 'tea-public-relay'}]}
    result.pop('observatory', None)
    result['burstObservatory'] = {'subjectSelector': tags, 'pingConfig': {
        'destination': 'https://www.gstatic.com/generate_204', 'interval': '30s',
        'sampling': 2, 'timeout': '6s'}}
    return result


def personalize(config, owner):
    result = deepcopy(config)
    for outbound in result.get('outbounds', []):
        country = country_for_tag(outbound.get('tag', ''))
        if country:
            outbound['settings']['vnext'][0]['users'][0]['id'] = scoped_uuid(owner, country)
    return result


def provisioned_template(config, client):
    """Publish only ingresses that acknowledged this profile's latest manifest."""
    if client.get('is_service') or 'relay_ingress_ready' not in client:
        return config
    ready = client['relay_ingress_ready']
    if not isinstance(ready, list):raise ValueError('Invalid ingress receipt')
    names = {'ru1' if name == 'RU' else name.lower() for name in ready
             if name in ('RU','RU2','RU3','RU4')}
    result = deepcopy(config)
    result['outbounds'] = [o for o in result['outbounds'] if not country_for_tag(o.get('tag',''))
                           or o['tag'].split('-')[1] in names]
    tags = [o['tag'] for o in result['outbounds'] if country_for_tag(o.get('tag',''))]
    if not tags:
        # A later RU outage cannot withdraw an already installed foreign key.
        # Keep this profile's own RU candidates for automatic recovery; they
        # grant no access until a node actually installs the entitlement.
        from services.vpn_resilience import specification
        if specification(client, [o for o in config['outbounds'] if country_for_tag(o.get('tag', ''))]):
            result = deepcopy(config)
            result.setdefault('teavpn', {})['ru_installation_pending'] = True
            return result
        raise ValueError('No provisioned ingress')
    result['routing']['balancers'] = [balancer('tea-public-relay', tags)]
    result['burstObservatory']['subjectSelector'] = tags
    return result


async def rank_outbounds(db, outbounds):
    """A recent authenticated probe takes precedence over a TCP/TLS handshake."""
    if not hasattr(db, 'release_checks'):
        return list(outbounds)
    receipt = await db.release_checks.find_one({'id': 'data-plane-canary'}, {'_id': 0}) or {}
    try:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(
            receipt['checked_at'].replace('Z', '+00:00'))).total_seconds()
    except (KeyError, ValueError, TypeError):
        return list(outbounds)
    if not 0 <= age <= 300:
        return list(outbounds)
    channels = receipt.get('channels', {})
    def rank(outbound):
        state = channels.get(outbound['tag'], {}).get('up')
        return 0 if state is True else 2 if state is False else 1
    available = [outbound for outbound in outbounds if rank(outbound) < 2]
    if not available:
        from fastapi import HTTPException
        raise HTTPException(503, 'VPN route temporarily unavailable')
    return sorted(available, key=rank)


async def route_status(db, outbound):
    """Observed exit is separate from the saved country preference."""
    tag = outbound.get('tag', '')
    country = country_for_tag(tag)
    if not country and re.fullmatch(r'(?:mobile|max)-ru[34]-(nl|de|ee|pl|lv|gb|fi|sg|kg)', tag):
        country = tag.rsplit('-', 1)[1].upper()
    if not country or not hasattr(db, 'release_checks'):
        return {}
    receipt = await db.release_checks.find_one({'id': 'data-plane-canary'}, {'_id': 0}) or {}
    try:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(receipt['checked_at'])).total_seconds()
    except (KeyError, TypeError, ValueError):
        return {}
    row = receipt.get('channels', {}).get(outbound['tag'], {})
    if (not 0 <= age <= 180 or receipt.get('kind') != 'authenticated_tunnel'
            or row.get('up') is not True or row.get('preferred_country') != country
            or row.get('effective_country') not in COUNTRIES):
        return {}
    return {'preferred_country': country, 'effective_country': row['effective_country'],
            'failover_active': row['effective_country'] != country,
            'route_observed_at': receipt['checked_at']}


def with_auto_domains(role, path='/etc/teavpn/ru-fallback-auto.json'):
    result = deepcopy(role)
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(descriptor) as stream:
            info = os.fstat(stream.fileno())
            if info.st_uid or stat.S_IMODE(info.st_mode) != 0o600 or not stat.S_ISREG(info.st_mode):
                return result
            policy = json.load(stream)
        now = time.time()
        result['ru_country_direct_domains'] = {
            country: ['full:' + name for name, deadline in policy.get('countries', {}).get(country, {}).items()
                      if isinstance(deadline, (int, float)) and now < deadline <= now + 21660
                      and re.fullmatch(r'(?=.{1,253}$)(?:[a-z0-9-]+\.)+[a-z]{2,63}', name)]
            for country in COUNTRIES}
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return result


def apply_relay(config, active_owners, role):
    result = deepcopy(config)
    if role.get('mode') == 'exit':
        country = role.get('direct_fallback_country')
        if country is not None:
            if country not in COUNTRIES:
                raise ValueError('Invalid direct fallback country')
            try:
                from services.vpn_resilience import direct_uuid
            except ImportError:
                from vpn_resilience import direct_uuid
            service = owner_uuid(role['service_uuid'])
            for inbound in result.get('inbounds', []):
                if inbound.get('protocol') != 'vless':
                    continue
                clients = []
                for owner in active_owners:
                    identity = owner_uuid(owner)
                    if identity == service:
                        clients.append({'id': identity, 'email': identity, 'flow': VISION})
                    clients.append({'id': direct_uuid(identity, country),
                                    'email': identity + '_emergency_' + country, 'flow': VISION})
                if inbound.get('streamSettings', {}).get('security') != 'reality':
                    for client in clients:
                        client.pop('flow', None)
                inbound.setdefault('settings', {})['clients'] = clients
        for outbound in result.get('outbounds', []):
            if outbound.get('protocol') == 'freedom':
                outbound.setdefault('settings', {})['domainStrategy'] = 'ForceIPv4' if role.get('pinned_ru_egress') else 'UseIPv4'
        return result
    if role.get('mode') != 'ingress':
        return result
    if any(item.get('tag') == INTERNAL_DNS_TAG for item in result.get('inbounds', [])):
        raise ValueError('Reserved relay DNS tag collides with an inbound')
    dns = result.setdefault('dns', {})
    if not isinstance(dns, dict):
        raise ValueError('Invalid relay DNS configuration')
    dns.setdefault('servers', ['1.1.1.1', '8.8.8.8'])
    dns.setdefault('queryStrategy', 'UseIPv4')
    # IPOnDemand needs DNS before user routing can run. Give these internal
    # queries a distinct identity instead of relying on the default outbound.
    dns['tag'] = INTERNAL_DNS_TAG
    topology = role['countries']
    countries = configured_countries(topology)
    if any(not topology[c] for c in countries):
        raise ValueError('Each country needs a verified exit')
    clients = render_clients(active_owners, countries)
    designated = role.get('ingress_inbound_tags')
    if designated is not None:
        if (not isinstance(designated, list) or not designated
                or any(not isinstance(tag, str) or not tag for tag in designated)
                or len(designated) != len(set(designated))):
            raise ValueError('Invalid designated relay ingress tags')
        configured = [item.get('tag') for item in result.get('inbounds', [])]
        if any(configured.count(tag) != 1 for tag in designated):
            raise ValueError('Every designated relay ingress must exist exactly once')
    inbound_tags = []
    all_inbound_tags = []
    for inbound in result['inbounds']:
        if inbound.get('protocol') != 'vless':
            if designated is not None and inbound.get('tag') in designated:
                raise ValueError('A designated relay ingress must use VLESS')
            continue
        stream = inbound.get('streamSettings', {})
        port = inbound.get('port')
        selected = inbound.get('tag') in designated if designated is not None else port == 443
        reality = stream.get('security') == 'reality'
        if designated is not None:
            # Keep existing public profiles valid when adding the mobile path.
            if reality and port in (443, 1443, 1444) and not selected:
                raise ValueError('An existing REALITY ingress must remain selected')
            if selected:
                tcp = stream.get('network', 'tcp') in ('tcp', 'raw')
                private = inbound.get('listen') == '127.0.0.1'
                valid_reality = reality and tcp and (port == 443 or (port in (1443, 1444) and private))
                valid_xhttp = (port == 18081 and private
                               and stream.get('network') in ('xhttp', 'splithttp')
                               and stream.get('security', 'none') == 'none')
                if not (valid_reality or valid_xhttp):
                    raise ValueError('Unsupported or exposed designated relay ingress')
        if selected:
            inbound.setdefault('tag', 'tea-relay-in')
            inbound_tags.append(inbound['tag'])
            original = inbound.get('settings', {}).get('clients', []) if role.get('legacy_clients') else []
            entries = deepcopy(original + clients)
            # Vision is specific to the REALITY/TCP path. XHTTP carries the same
            # scoped identities and billable emails with ordinary VLESS flow.
            if designated is not None and not reality:
                for entry in entries:
                    entry.pop('flow', None)
            inbound.setdefault('settings', {})['clients'] = entries
        all_inbound_tags.append(inbound.get('tag'))
    if not inbound_tags:
        raise ValueError('No designated relay ingress')
    # This role belongs to a dedicated new ingress, not a historical mixed host.
    api_rules = [r for r in result.get('routing', {}).get('rules', []) if r.get('outboundTag') == 'api']
    control = ['full:' + name for name in ('teavpn.cc','www.teavpn.cc','vpn-free.org',
                                          'www.vpn-free.org')]
    rules = api_rules + [
        {'type': 'field', 'inboundTag': all_inbound_tags, 'domain': control,
         'port': str(port), 'outboundTag': 'tea-control-' + str(port)} for port in (443,80)]
    rules += [{'type': 'field', 'ip': PRIVATE, 'outboundTag': 'block'}]
    rules.append({'type': 'field', 'inboundTag': [INTERNAL_DNS_TAG],
                  'ip': INTERNAL_DNS_RESOLVERS, 'port': '53,443',
                  'network': 'tcp,udp', 'balancerTag': INTERNAL_DNS_TAG})
    domains = list(dict.fromkeys(role.get('ru_direct_domains', [])))
    if domains:
        rules.append({'type': 'field', 'inboundTag': all_inbound_tags,
                      'domain': domains, 'outboundTag': 'direct'})
    outbounds = [{'tag': 'direct', 'protocol': 'freedom', 'settings': {'domainStrategy': 'UseIPv4'}},
                 {'tag': 'block', 'protocol': 'blackhole', 'settings': {}}]
    outbounds += [{'tag': 'tea-control-' + str(port), 'protocol': 'freedom',
                   'settings': {'redirect': '127.0.0.1:' + str(local)}}
                  for port,local in ((443,18443),(80,18080))]
    balancers = []
    tags = []
    for country in countries:
        selected = []
        for index, source in enumerate(topology[country]):
            outbound = deepcopy(source)
            if outbound.get('protocol') != 'vless':
                raise ValueError('Only authenticated VLESS exit hops are supported')
            tag = 'tea-exit-' + country.lower() + '-' + str(index)
            outbound['tag'] = tag
            outbounds.append(outbound)
            selected.append(tag)
            tags.append(tag)
        name = 'tea-country-' + country.lower()
        balancers.append(balancer(name, selected))
        emails = [c['email'] for c in clients if c['email'].endswith('_' + country)]
        if emails:
            temporary = role.get('ru_country_direct_domains', {}).get(country, [])
            if temporary:
                rules.append({'type': 'field', 'inboundTag': inbound_tags, 'user': emails,
                              'domain': temporary, 'outboundTag': 'direct'})
            rules.append({'type': 'field', 'inboundTag': inbound_tags,
                          'user': emails, 'balancerTag': name})
    balancers.append(balancer(INTERNAL_DNS_TAG, tags))
    final = {'type': 'field', 'inboundTag': all_inbound_tags}
    if role.get('legacy_clients'):
        country = role.get('legacy_country', 'NL')
        if country not in topology:
            raise ValueError('Invalid historical ingress exit country')
        final['balancerTag'] = 'tea-country-' + country.lower()
    else:
        final['outboundTag'] = 'block'
    rules.append(final)
    result['outbounds'] = outbounds
    result['routing'] = {'domainStrategy': 'IPOnDemand', 'rules': rules, 'balancers': balancers}
    result.pop('observatory', None)
    result['burstObservatory'] = {'subjectSelector': tags, 'pingConfig': {
        'destination': 'https://www.gstatic.com/generate_204', 'interval': '30s',
        'sampling': 2, 'timeout': '6s'}}
    if role.get('country_failover') is True:
        try:
            from country_failover import install
        except ImportError:
            from services.country_failover import install
        groups = {country: [tag for tag in tags if tag.startswith('tea-exit-' + country.lower() + '-')]
                  for country in countries}
        result = install(result, groups, maintenance=role.get('country_failover_maintenance', []))
    if role.get('pinned_ru') is not None:
        try:
            from pinned_ru.compiler import compile_gateway
        except ImportError:
            from services.pinned_ru.compiler import compile_gateway
        result, _ = compile_gateway(result, role['pinned_ru'], {owner_uuid(c) for c in active_owners})
    return result
