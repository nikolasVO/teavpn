"""Mobile transports and country profiles, published after ingress attestation."""
from copy import deepcopy
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import stat

from fastapi import HTTPException

from services.relay_routing import PRIVATE, country_for_tag, scoped_uuid

MOBILE_ENTRIES = Path('/etc/teavpn/mobile-entries.json')
INGRESSES = {'RU3': '193.106.175.39', 'RU4': '193.106.175.37'}
COUNTRIES = ('NL', 'DE', 'PL', 'LV', 'GB', 'FI', 'SG', 'KG')
MOBILE_PATH = '/api/teavpn-mobile/stream/'
HAPP_PROFILE_NAMES = {None: '⚡ Автоматически', 'NL': '🇳🇱 Нидерланды',
                      'DE': '🇩🇪 Германия', 'PL': '🇵🇱 Польша',
                      'LV': '🇱🇻 Латвия', 'GB': '🇬🇧 Великобритания · Лондон',
                      'FI': '🇫🇮 Финляндия · Хельсинки', 'SG': '🇸🇬 Сингапур',
                      'KG': '🇰🇬 Кыргызстан · Бишкек'}


def unavailable():
    raise HTTPException(503, 'Mobile VPN transports are not ready',
                        headers={'Cache-Control': 'no-store'})


def validate_manifest(value, now=None):
    """Treat the public manifest as a deployment receipt, never as credentials."""
    now = now or datetime.now(timezone.utc)
    if (not isinstance(value, dict) or value.get('schema_version') != 1
            or value.get('enabled') is not True):
        raise ValueError('Mobile publication disabled')
    rows = value.get('entries')
    if not isinstance(rows, list) or not 1 <= len(rows) <= len(INGRESSES):
        raise ValueError('Invalid mobile entries')
    result, seen = [], set()
    for row in rows:
        if not isinstance(row, dict) or row.get('name') not in INGRESSES or row['name'] in seen:
            raise ValueError('Invalid mobile ingress')
        seen.add(row['name'])
        if 'max_reality_ready' in row and type(row['max_reality_ready']) is not bool:
            raise ValueError('Invalid alternative REALITY readiness receipt')
        if row.get('enabled') is False:
            continue
        if row.get('enabled') is not True or row.get('ready') is not True:
            raise ValueError('Mobile ingress lacks a readiness receipt')
        if (row.get('host') != INGRESSES[row['name']] or row.get('port') != 443
                or row.get('server_name') != 'teavpn.cc' or row.get('path') != MOBILE_PATH):
            raise ValueError('Unexpected mobile endpoint')
        if not ipaddress.ip_address(row['host']).is_global:
            raise ValueError('Mobile ingress must be public')
        countries = row.get('countries')
        if (not isinstance(countries, list) or not countries or len(countries) != len(set(countries))
                or any(country not in COUNTRIES for country in countries)):
            raise ValueError('Invalid mobile countries')
        deadline = datetime.fromisoformat(row['certificate_expires_at'].replace('Z', '+00:00'))
        if deadline.tzinfo is None or deadline <= now:
            raise ValueError('Mobile certificate expired')
        result.append(deepcopy(row))
    if not result:
        raise ValueError('No enabled mobile ingress')
    return result


def read_entries(path=None, now=None):
    path = MOBILE_ENTRIES if path is None else Path(path)
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor) as stream:
            metadata = os.fstat(stream.fileno())
            if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != 0
                    or stat.S_IMODE(metadata.st_mode) & 0o022 or not 0 < metadata.st_size <= 65536):
                raise ValueError('Untrusted mobile manifest')
            return validate_manifest(json.load(stream), now)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        unavailable()


def _legacy_routes(base, client, country):
    ready = client.get('relay_ingress_ready')
    if ready == [] and base.get('teavpn', {}).get('ru_installation_pending'):
        ready = list(INGRESSES)
    if not isinstance(ready, list) or not set(ready) & set(INGRESSES):
        raise ValueError('No provisioned mobile ingress')
    result = {}
    for outbound in base.get('outbounds', []):
        tag = outbound.get('tag', '')
        match = re.fullmatch(r'proxy-(ru3|ru4)-(nl|de|pl|lv|gb|fi|sg|kg)', tag)
        if not match or outbound.get('protocol') != 'vless':
            continue
        name, code = match[1].upper(), country_for_tag(tag)
        if name not in ready or country and code != country:
            continue
        peer = outbound['settings']['vnext'][0]
        stream = outbound['streamSettings']
        if (peer['address'] != INGRESSES[name] or peer['port'] != 443
                or stream.get('network') != 'tcp' or stream.get('security') != 'reality'
                or len(peer['users']) != 1 or peer['users'][0]['id'] != scoped_uuid(client['uuid'], code)):
            raise ValueError('Unexpected canonical fallback route')
        if (name, code) in result:
            raise ValueError('Duplicate canonical fallback route')
        result[name, code] = deepcopy(outbound)
    return result


def build_mobile_config(client, base, *, country=None, entries=None):
    """All selected transports retain the existing owner/country authorization."""
    if country is not None and country not in COUNTRIES:
        raise HTTPException(422, 'Unsupported VPN country')
    try:
        enabled = read_entries() if entries is None else validate_manifest(entries)
        published = {country_for_tag(row.get('tag', '')) for row in base.get('outbounds', [])}
        if country is not None and country not in published:
            # Saved country URLs remain usable after a physical exit is retired.
            # Export the available, correctly named countries with Auto routing.
            country = None
        legacy = _legacy_routes(base, client, country)
        mobile, alternatives = [], []
        for entry in enabled:
            name = entry['name']
            for code in COUNTRIES:
                if code not in entry['countries'] or (name, code) not in legacy:
                    continue
                mobile.append({'tag': 'mobile-' + name.lower() + '-' + code.lower(),
                    'protocol': 'vless', 'settings': {'vnext': [{
                        'address': entry['host'], 'port': 443, 'users': [{
                            'id': scoped_uuid(client['uuid'], code), 'encryption': 'none'}]}]},
                    'streamSettings': {'network': 'xhttp', 'security': 'tls',
                        'tlsSettings': {'serverName': entry['server_name'],
                                        'fingerprint': 'firefox', 'alpn': ['h2', 'http/1.1']},
                        'xhttpSettings': {'host': entry['server_name'], 'path': entry['path'],
                            'mode': 'packet-up', 'extra': {'xPaddingBytes': '100-1000',
                                'scMaxEachPostBytes': 65536, 'scMinPostsIntervalMs': 30,
                                'xmux': {'maxConcurrency': '1-2', 'hKeepAlivePeriod': 30}}}}})
                if entry.get('max_reality_ready') is True:
                    alternative = deepcopy(legacy[name, code])
                    alternative['tag'] = 'max-' + name.lower() + '-' + code.lower()
                    reality = alternative['streamSettings']['realitySettings']
                    reality['serverName'] = 'max.ru'
                    reality['fingerprint'] = 'firefox'
                    alternatives.append(alternative)
        if not mobile:
            raise ValueError('No provisioned mobile transport')
        routes = mobile + alternatives + list(legacy.values())
        tags = [outbound['tag'] for outbound in routes]
        result = {'remarks': HAPP_PROFILE_NAMES[country],
            'log': {'loglevel': 'warning'}, 'inbounds': deepcopy(base.get('inbounds', [])),
            'dns': {'queryStrategy': 'UseIPv4',
                    'servers': ['https://1.1.1.1/dns-query', 'https://8.8.8.8/dns-query']},
            'outbounds': [{'tag': 'block', 'protocol': 'blackhole', 'settings': {}}] + routes,
            'routing': {'domainStrategy': 'IPOnDemand', 'balancers': [{
                'tag': 'tea-mobile-auto', 'selector': tags, 'fallbackTag': tags[0],
                'strategy': {'type': 'leastPing'}}], 'rules': [
                    {'type': 'field', 'ip': PRIVATE, 'outboundTag': 'block'},
                    {'type': 'field', 'network': 'tcp,udp', 'balancerTag': 'tea-mobile-auto'}]},
            'burstObservatory': {'subjectSelector': tags, 'pingConfig': {
                'destination': 'https://1.1.1.1/cdn-cgi/trace', 'interval': '30s',
                'sampling': 1, 'timeout': '8s'}}}
        if base.get('teavpn', {}).get('resilience'):
            from services.vpn_resilience import compile_config
            spec = deepcopy(base['teavpn']['resilience'])
            spec['ru_routes'] = routes
            result = compile_config(result, spec)
        return result
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        unavailable()


def build_happ_profiles(client, base, *, country=None, entries=None):
    """Present Auto and country choices without changing the canonical template.

    A collection shares one deployment receipt. Each country retains only its
    authorized transports, while its internal balancer can select a live entry.
    """
    if country is not None and country not in COUNTRIES:
        raise HTTPException(422, 'Unsupported VPN country')
    try:
        enabled = read_entries() if entries is None else validate_manifest(entries)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        unavailable()
    receipt = {'schema_version': 1, 'enabled': True, 'entries': enabled}
    if country is not None:
        return [build_mobile_config(client, base, country=country, entries=receipt)]
    automatic = build_mobile_config(client, base, entries=receipt)
    # A legacy fallback alone does not attest a mobile transport for a country.
    available = {row['tag'].rsplit('-', 1)[-1].upper()
                 for row in automatic['outbounds']
                 if row.get('protocol') == 'vless' and row['tag'].startswith('mobile-')}
    return [automatic] + [build_mobile_config(client, base, country=code, entries=receipt)
                          for code in COUNTRIES if code in available]
