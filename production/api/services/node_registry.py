"""Public connection parameters, atomically published by the separate root controller.

No cloud tokens, SSH keys or client UUIDs belong in this file. A missing file keeps
the shipped topology; a corrupt existing file must not silently restore old IPs.
"""
import copy
import ipaddress
import json
import os
import re
from pathlib import Path

from fastapi import HTTPException


def registry_path():
    return Path(os.environ.get('TEAVPN_NODE_REGISTRY', '/etc/teavpn/public-nodes.json'))


def validate_registry(document, template):
    if document.get('version') != 1 or not isinstance(document.get('overrides'), dict):
        raise ValueError('Unsupported node registry')
    nodes = {o['tag']: o for o in template['outbounds'] if o['protocol'] == 'vless'}
    if not isinstance(document.get('retired_hosts', []), list):
        raise ValueError('Invalid retired hosts')
    for host in document.get('retired_hosts', []):
        address = ipaddress.ip_address(host)
        if address.version != 4 or not address.is_global:
            raise ValueError('Invalid retired host')
    for tag, entry in document['overrides'].items():
        if tag not in nodes or not isinstance(entry, dict):
            raise ValueError('Unknown VPN outbound')
        if set(entry) - {'address', 'port', 'server_name', 'public_key', 'short_id', 'operation_id'}:
            raise ValueError('Unsupported node parameters')
        address = ipaddress.ip_address(entry['address'])
        if address.version != 4 or not address.is_global:
            raise ValueError('A public IPv4 address is required')
        if type(entry.get('port', 443)) is not int or not 1 <= entry.get('port', 443) <= 65535:
            raise ValueError('Invalid VPN port')
        if 'server_name' in entry and not re.fullmatch(r'(?=.{1,253}$)[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*', entry['server_name']):
            raise ValueError('Invalid TLS server name')
        reality = nodes[tag]['streamSettings']['security'] == 'reality'
        if ('public_key' in entry or 'short_id' in entry) and not reality:
            raise ValueError('REALITY parameters on another transport')
        if 'public_key' in entry and not re.fullmatch(r'[A-Za-z0-9_-]{43}', entry['public_key']):
            raise ValueError('Invalid REALITY public key')
        if 'short_id' in entry and not re.fullmatch(r'(?:[0-9a-fA-F]{2}){0,8}', entry['short_id']):
            raise ValueError('Invalid REALITY short ID')
        if not isinstance(entry.get('operation_id', ''), str):
            raise ValueError('Invalid operation ID')
    return document


def apply_registry(template, document):
    validate_registry(document, template)
    config = copy.deepcopy(template)
    dns_updates = {}
    for outbound in config['outbounds']:
        entry = document['overrides'].get(outbound['tag'])
        if entry is None:
            continue
        target = outbound['settings']['vnext'][0]
        stream = outbound['streamSettings']
        tls = stream.get('realitySettings', stream.get('tlsSettings', {}))
        old_address, old_name = target['address'], tls.get('serverName')
        target['address'] = entry['address']
        if 'port' in entry:
            target['port'] = entry['port']
        for domain, value in config.get('dns', {}).get('hosts', {}).items():
            if domain in (old_address, old_name) or value == old_address:
                previous = dns_updates.setdefault(domain, entry['address'])
                if previous != entry['address']:
                    raise ValueError('Conflicting addresses for a shared DNS name')
        if 'server_name' in entry:
            tls['serverName'] = entry['server_name']
            # XHTTP host must agree with the certificate and the new front end.
            for key in ('xhttpSettings', 'wsSettings'):
                if key in stream:
                    options = stream[key]
                    if options.get('host') == old_name:
                        options['host'] = entry['server_name']
                    if options.get('headers', {}).get('Host') == old_name:
                        options['headers']['Host'] = entry['server_name']
        if 'public_key' in entry:
            tls['publicKey'] = entry['public_key']
        if 'short_id' in entry:
            tls['shortId'] = entry['short_id']
    config.setdefault('dns', {}).setdefault('hosts', {}).update(dns_updates)
    return config


def current_registry(template):
    try:
        document = json.loads(registry_path().read_text())
    except FileNotFoundError:
        return {'version': 1, 'overrides': {}}
    except (OSError, ValueError):
        raise HTTPException(503, 'VPN topology temporarily unavailable') from None
    try:
        return validate_registry(document, template)
    except (ValueError, TypeError, KeyError, AttributeError):
        raise HTTPException(503, 'VPN topology temporarily unavailable') from None
