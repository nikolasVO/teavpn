"""Render the dedicated Strict ingress through the existing HTTPS frontend.

The legacy mobile listener, HAProxy and credentials are outside this renderer's
scope. Applying the output requires the operator's locked, zero-profile CAS.
"""
from copy import deepcopy
import ipaddress
from uuid import UUID

from mobile_ingress import nginx_config


STRICT_PATH = '/api/teavpn-pinned-ru/stream/'
STRICT_PORT = 18082
PUBLIC_PORT = 443
TLS_NAME = 'teavpn.cc'
CERTIFICATE = '/etc/teavpn/tls/teavpn.cc/fullchain.pem'
PRIVATE_KEY = '/etc/teavpn/tls/teavpn.cc/privkey.pem'

LOCATION = '''    location ^~ /api/teavpn-pinned-ru/stream/ {
        proxy_pass http://127.0.0.1:18082;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header Connection "";
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_buffering off;
        proxy_request_buffering off;
        proxy_cache off;
        proxy_read_timeout 3600s;
        proxy_send_timeout 3600s;
        gzip off;
    }
'''


def loopback_base(base, manifest):
    """Change exactly one unused, dedicated TLS ingress to loopback XHTTP."""
    tags = manifest.get('inbound_tags')
    if (manifest.get('dedicated_process') is not True
            or manifest.get('routing_scope') != 'pinned_ru_split'
            or manifest.get('domain_context') != 'persistent-fakedns-v1'
            or manifest.get('profiles') != []
            or not isinstance(tags, list) or len(tags) != 1):
        raise ValueError('Unused dedicated Strict manifest required')
    inbounds = base.get('inbounds', [])
    matches = [item for item in inbounds if item.get('tag') == tags[0]]
    if len(matches) != 1:
        raise ValueError('Exactly one dedicated Strict inbound required')
    current = matches[0]
    try:
        public = ipaddress.ip_address(current.get('listen'))
    except ValueError as error:
        raise ValueError('Expected public TLS ingress address') from error
    if not isinstance(public, ipaddress.IPv4Address) or not public.is_global:
        raise ValueError('Expected public TLS ingress address')
    expected_stream = {'network': 'tcp', 'security': 'tls', 'tlsSettings': {
        'certificates': [{'certificateFile': CERTIFICATE, 'keyFile': PRIVATE_KEY}]}}
    if (current.get('protocol') != 'vless' or current.get('port') != 9443
            or current.get('streamSettings') != expected_stream
            or current.get('settings') != {'decryption': 'none', 'clients': []}
            or current.get('sniffing') not in (None, {'enabled': False})):
        raise ValueError('Expected unused reviewed TCP/TLS Strict ingress')
    result = deepcopy(base)
    replacement = next(item for item in result['inbounds'] if item.get('tag') == tags[0])
    replacement.update(listen='127.0.0.1', port=STRICT_PORT, sniffing={'enabled': False}, streamSettings={
        'network': 'xhttp', 'security': 'none',
        'xhttpSettings': {'path': STRICT_PATH, 'mode': 'packet-up'}})
    return result


def patch_config(current):
    """Insert one owned location into the exact existing mobile frontend."""
    if current != nginx_config():
        raise ValueError('Unknown or already modified mobile HTTPS frontend')
    anchor = '    location / {\n'
    if current.count(anchor) != 1 or STRICT_PATH in current:
        raise ValueError('Ambiguous mobile frontend anchor')
    return current.replace(anchor, LOCATION + anchor, 1)


def client_outbound(credential_id, address):
    """Return verified HTTPS transport; the caller supplies a derived identity."""
    if not isinstance(credential_id, str) or str(UUID(credential_id)) != credential_id:
        raise ValueError('Canonical derived credential required')
    try:
        public = ipaddress.ip_address(address)
    except ValueError as error:
        raise ValueError('Approved public ingress address required') from error
    if not isinstance(public, ipaddress.IPv4Address) or not public.is_global:
        raise ValueError('Approved public ingress address required')
    return {'protocol': 'vless', 'settings': {'vnext': [{
        'address': str(public), 'port': PUBLIC_PORT,
        'users': [{'id': credential_id, 'encryption': 'none'}]}]},
        'streamSettings': {'network': 'xhttp', 'security': 'tls',
            'tlsSettings': {'serverName': TLS_NAME},
            'xhttpSettings': {'path': STRICT_PATH, 'mode': 'packet-up'}}}
