"""Protocol compilers. No remote writes and no implicit transport negotiation.

XHTTP over HTTP/2 is an ALPN setting of the existing XHTTP/TLS transport,
not a second VPN protocol. AWG is deliberately not an Xray outbound.
"""
from copy import deepcopy
import base64
import ipaddress
import json
import re
from pathlib import Path
from uuid import UUID


XRAY_PROTOCOLS = frozenset({'vless_xhttp_tls', 'vless_reality'})
AWG = 'amneziawg_3_1'
PROTOCOLS = {
    'vless_xhttp_tls': {'name': 'VLESS + XHTTP + TLS', 'engine': 'xray', 'transport': 'tcp',
                        'clients': ['android', 'openwrt', 'third_party'], 'existing': True},
    'vless_reality': {'name': 'VLESS + REALITY / Vision', 'engine': 'xray', 'transport': 'tcp',
                      'clients': ['android', 'openwrt', 'third_party'], 'existing': True},
    AWG: {'name': 'AmneziaWG 3.1', 'engine': 'amneziawg', 'transport': 'udp',
          'clients': ['third_party'], 'existing': False, 'required_format': 'awg',
          'requires_runtime_attestation': True},
}


class ProtocolError(ValueError):
    """A safe to display compilation/capability error, never key material."""


def supported_protocols(client_type, *, config_format='xray'):
    if client_type == 'third_party' and config_format == 'awg':
        return [AWG]
    return [key for key in XRAY_PROTOCOLS if client_type in PROTOCOLS[key]['clients']]


def supports_client(protocol, client_type, *, config_format='xray'):
    return protocol in supported_protocols(client_type, config_format=config_format)


def capabilities():
    """Server catalog, including unsupported native AWG and unimplemented iOS core."""
    result = deepcopy(PROTOCOLS)
    for value in result.values():
        value['client_support'] = {client: client in value['clients']
                                   for client in ('android', 'ios', 'openwrt', 'third_party')}
    return result


def endpoint_for(server, protocol):
    endpoints = server.get('endpoints', [])
    if isinstance(endpoints, dict):
        selected = endpoints.get(protocol)
    else:
        matches = [item for item in endpoints if item.get('protocol') == protocol]
        selected = matches[0] if len(matches) == 1 else None
    if not selected or protocol not in server.get('protocols', [protocol]):
        raise ProtocolError('Server has no endpoint for this protocol')
    return deepcopy(selected)


def _text(value, maximum=512):
    if not isinstance(value, str) or not value or len(value) > maximum or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ProtocolError('Invalid protocol parameter')
    return value


def _hostname(value):
    value = _text(value, 253).strip('[]')
    try:
        ipaddress.ip_address(value)
    except ValueError:
        if not re.fullmatch(r'(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?', value) or '..' in value:
            raise ProtocolError('Invalid endpoint hostname')
    return value


def _key(value, *, urlsafe=False):
    try:
        value = _text(value, 64)
        decoded = base64.b64decode(value + '=' * (-len(value) % 4), altchars=b'-_' if urlsafe else None, validate=True)
        if len(decoded) != 32:
            raise ValueError()
    except (ValueError, TypeError):
        raise ProtocolError('Expected a base64 encoded 32 byte key') from None
    return value


def _template_outbound(tag):
    template = Path(__file__).resolve().parents[1] / 'client_template.json'
    document = json.loads(template.read_text().replace('__UUID__', '00000000-0000-4000-8000-000000000001'))
    found = [item for item in document['outbounds'] if item.get('tag') == tag]
    if len(found) != 1 or found[0].get('protocol') != 'vless':
        raise ProtocolError('Unknown canonical Xray template tag')
    return deepcopy(found[0])


def validate_endpoint(protocol, endpoint):
    if protocol not in PROTOCOLS:
        raise ProtocolError('Unsupported protocol')
    if endpoint.get('template_tag'):
        if protocol not in XRAY_PROTOCOLS:
            raise ProtocolError('AWG has no Xray template')
        outbound = _template_outbound(endpoint['template_tag'])
        expected = 'tls' if protocol == 'vless_xhttp_tls' else 'reality'
        stream = outbound.get('streamSettings', {})
        networks = {'xhttp','splithttp'} if protocol == 'vless_xhttp_tls' else {'tcp','raw'}
        if stream.get('security') != expected or stream.get('network') not in networks:
            raise ProtocolError('Template transport does not match the protocol')
        # A canonical tag is an immutable reference, never a route to override it.
        if endpoint.get('host') and endpoint['host'] != outbound['settings']['vnext'][0]['address']:
            raise ProtocolError('Canonical template host cannot be overridden')
        return endpoint
    _hostname(endpoint.get('host', endpoint.get('address')))
    if type(endpoint.get('port')) is not int or not 1 <= endpoint['port'] <= 65535:
        raise ProtocolError('Invalid endpoint port')
    if endpoint.get('fingerprint', 'chrome') not in ('chrome','firefox','safari','ios','android','edge','random','randomized'):
        raise ProtocolError('Unsupported uTLS fingerprint')
    if protocol == 'vless_xhttp_tls':
        _hostname(endpoint.get('server_name') or endpoint.get('host', endpoint.get('address')))
        path = endpoint.get('path', endpoint.get('xhttp_path', '/'))
        if not _text(path).startswith('/') or '?' in path or '#' in path:
            raise ProtocolError('Invalid XHTTP path')
        if endpoint.get('alpn') and (not isinstance(endpoint['alpn'], list) or not set(endpoint['alpn']) <= {'h2','http/1.1'}):
            raise ProtocolError('Only HTTP/2 and HTTP/1.1 XHTTP TLS transports are supported')
        if endpoint.get('xhttp_host'):
            _hostname(endpoint['xhttp_host'])
    elif protocol == 'vless_reality':
        _hostname(endpoint.get('server_name'))
        _key(endpoint.get('public_key', endpoint.get('reality_public_key')), urlsafe=True)
        short_id = endpoint.get('short_id', endpoint.get('reality_short_id', ''))
        if not isinstance(short_id, str) or not re.fullmatch(r'(?:[0-9a-fA-F]{2}){0,8}', short_id):
            raise ProtocolError('Invalid REALITY short ID')
        spider_x = endpoint.get('spider_x') or '/'
        if not _text(spider_x,256).startswith('/'):
            raise ProtocolError('Invalid REALITY spider path')
    else:
        _key(endpoint.get('public_key'))
        if endpoint.get('awg_version') != '3.1' or not endpoint.get('secret_ref'):
            raise ProtocolError('AWG requires an explicitly verified 3.1 runtime and encrypted parameters')
    return endpoint


def compile_outbound(server, protocol, uuid):
    """Compile public Xray endpoint data with an already authorized UUID.

    The caller must verify route and per-profile provisioning receipts first.
    A returned outbound is sensitive client configuration, never admin telemetry.
    """
    if protocol not in XRAY_PROTOCOLS:
        raise ProtocolError('This client engine cannot compile AmneziaWG')
    try:
        credential = str(UUID(str(uuid)))
    except (ValueError, TypeError, AttributeError):
        raise ProtocolError('Invalid VPN credential') from None
    endpoint = endpoint_for(server, protocol)
    validate_endpoint(protocol, endpoint)
    if endpoint.get('template_tag'):
        outbound = _template_outbound(endpoint['template_tag'])
        for target in outbound['settings']['vnext']:
            for user in target['users']:
                user['id'] = credential
        return outbound
    user = {'id': credential, 'encryption': 'none'}
    stream = {'network': 'xhttp' if protocol == 'vless_xhttp_tls' else 'tcp',
              'security': 'tls' if protocol == 'vless_xhttp_tls' else 'reality'}
    if protocol == 'vless_xhttp_tls':
        stream['tlsSettings'] = {'serverName': endpoint.get('server_name') or endpoint.get('host', endpoint.get('address')),
                                 'allowInsecure': False, 'alpn': endpoint.get('alpn') or ['h2','http/1.1'],
                                 'fingerprint': endpoint.get('fingerprint') or 'chrome'}
        stream['xhttpSettings'] = {'mode': 'auto', 'path': endpoint.get('path', endpoint.get('xhttp_path', '/'))}
        if endpoint.get('xhttp_host'):
            stream['xhttpSettings']['host'] = endpoint['xhttp_host']
    else:
        user['flow'] = 'xtls-rprx-vision'
        stream['realitySettings'] = {'serverName': endpoint['server_name'],
                                     'publicKey': endpoint.get('public_key', endpoint.get('reality_public_key')),
                                     'shortId': endpoint.get('short_id', endpoint.get('reality_short_id', '')),
                                     'fingerprint': endpoint.get('fingerprint') or 'chrome',
                                     'spiderX': endpoint.get('spider_x') or '/'}
    return {'tag': 'proxy', 'protocol': 'vless', 'settings': {'vnext': [
        {'address': endpoint.get('host', endpoint.get('address')), 'port': endpoint['port'], 'users': [user]}]},
            'streamSettings': stream}


AWG_NUMBERS = {'Jc','Jmin','Jmax','S1','S2','S3','S4'}
AWG_RANGES = {'H1','H2','H3','H4','ContentPaddingAddition','RekeyAfterTime','RekeyTimeout',
              'RejectAfterTime','KeepaliveTimeout','MaxHandshakeAttempts'}
AWG_BOOLEANS = {'RandomTrailers','DisableCookies'}
AWG_FIELDS = AWG_NUMBERS | AWG_RANGES | AWG_BOOLEANS | {'HeaderProtectionKey','I1','I2','I3','I4','I5'}


def validate_awg_parameters(parameters):
    """Validate known upstream 3.1 fields, without inventing DPI signatures."""
    if not isinstance(parameters, dict) or set(parameters) - AWG_FIELDS:
        raise ProtocolError('Unknown AWG parameter')
    _key(parameters.get('HeaderProtectionKey'))
    for field, value in parameters.items():
        if field in AWG_NUMBERS:
            if type(value) is not int or not 0 <= value <= 65535:
                raise ProtocolError('Invalid AWG numeric parameter')
        elif field in AWG_RANGES:
            if not re.fullmatch(r'\d+(?:-\d+)?', str(value)):
                raise ProtocolError('Invalid AWG range')
            limits = [int(number) for number in str(value).split('-')]
            if any(number > (4294967295 if field.startswith('H') and len(field) == 2 else 65535) for number in limits) or limits[0] > limits[-1]:
                raise ProtocolError('Invalid AWG range limits')
        elif field in AWG_BOOLEANS:
            if type(value) is not bool:
                raise ProtocolError('Invalid AWG boolean')
        elif field.startswith('I'):
            _text(value, 4096)
    if any(parameters.get(field, 0) < 12 for field in ('S1','S2','S3','S4')):
        raise ProtocolError('AWG Header Protection requires S1-S4 >= 12')
    if parameters.get('Jmin', 0) > parameters.get('Jmax', 0):
        raise ProtocolError('AWG Jmin cannot exceed Jmax')
    ranges = []
    for field, default in zip(('H1','H2','H3','H4'), (1,2,3,4)):
        points = [int(number) for number in str(parameters.get(field, default)).split('-')]
        ranges.append((points[0], points[-1]))
    for index, (low, high) in enumerate(ranges):
        if any(low <= other_high and other_low <= high for other_low, other_high in ranges[index+1:]):
            raise ProtocolError('AWG H1-H4 ranges must not overlap')
    return parameters


def generate_awg_peer():
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    import os
    key = X25519PrivateKey.generate()
    encode = lambda value: base64.b64encode(value).decode('ascii')
    return {'private_key': encode(key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())),
            'public_key': encode(key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)),
            'preshared_key': encode(os.urandom(32))}


def compile_awg_config(server, credential, parameters, *, client_type='third_party', runtime_verified=False):
    if client_type != 'third_party' or not runtime_verified:
        raise ProtocolError('AWG 3.1 requires an attested compatible external client')
    endpoint = endpoint_for(server, AWG)
    validate_endpoint(AWG, endpoint)
    validate_awg_parameters(parameters)
    private_key = _key(credential.get('private_key'))
    preshared_key = _key(credential.get('preshared_key'))
    addresses = credential.get('addresses', [credential.get('address')])
    dns = credential.get('dns', [])
    if not addresses or not dns:
        raise ProtocolError('AWG peer requires allocated tunnel addresses and tunnel DNS')
    try:
        addresses = [str(ipaddress.ip_interface(address)) for address in addresses]
        dns = [str(ipaddress.ip_address(address)) for address in dns]
    except (ValueError, TypeError):
        raise ProtocolError('Invalid AWG address allocation') from None
    # A v4-only peer still routes v6 into the tunnel; kernel drops unsupported v6
    # rather than allowing WAN IPv6. Host kill switch is a separate runtime gate.
    lines = ['[Interface]', 'PrivateKey = ' + private_key, 'Address = ' + ', '.join(addresses),
             'DNS = ' + ', '.join(dns), 'MTU = 1280']
    for field, value in sorted(parameters.items()):
        lines.append(field + ' = ' + (str(value).lower() if isinstance(value, bool) else str(value)))
    host = endpoint['host']
    if ':' in host:
        host = '[' + host.strip('[]') + ']'
    lines += ['', '[Peer]', 'PublicKey = ' + endpoint['public_key'], 'PresharedKey = ' + preshared_key,
              'AllowedIPs = 0.0.0.0/0, ::/0', 'Endpoint = ' + host + ':' + str(endpoint['port']),
              'PersistentKeepalive = 25', '']
    return '\n'.join(lines)
