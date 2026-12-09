"""Opt-in GOST envelope around an already authorized VLESS/REALITY connection.

No UUIDs, routing rules, leases or capabilities are created here. Publication
requires a root-owned receipt after a public, authenticated data-plane probe.
"""
from copy import deepcopy
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import stat

CAPABILITY = 'gost-tls-v1'
MULTI_CAPABILITY = 'gost-tls-v2'
PORT443_CAPABILITY = 'gost-tls-443-v1'
PUBLICATION = Path('/etc/teavpn/gost-entries.json')


def entries(path=None, now=None):
    now = now or datetime.now(timezone.utc)
    try:
        descriptor = os.open(path or PUBLICATION, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor) as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022
                    or not 0 < info.st_size <= 65536):
                return []
            document = json.load(stream)
        if (document.get('schema_version') != 1 or document.get('enabled') is not True
                or not isinstance(document.get('entries'), list) or not 1 <= len(document['entries']) <= 8):
            return []
        result, seen = [], set()
        for row in document['entries']:
            host = row['host']
            if (host in seen or not isinstance(host, str) or not ipaddress.IPv4Address(host).is_global
                    or type(row['port']) is not int or not (row['port'] == 443 or 1024 <= row['port'] <= 65535)
                    or row['upstream_port'] != 443 or row['server_name'] != 'gost.teavpn.cc'
                    or row.get('authenticated_probe_passed') is not True
                    or not re.fullmatch(r'[0-9a-f]{64}', row['runtime_sha256'])):
                return []
            seen.add(host)
            expiry = datetime.fromisoformat(row['certificate_expires_at'].replace('Z', '+00:00'))
            checked = datetime.fromisoformat(row['checked_at'].replace('Z', '+00:00'))
            pem = row['server_certificate_pem']
            if (expiry.tzinfo is None or checked.tzinfo is None or expiry <= now
                    or not 0 <= (now - checked).total_seconds() <= 900
                    or not isinstance(pem, str) or not 100 <= len(pem) <= 8192
                    or not pem.startswith('-----BEGIN CERTIFICATE-----\n')
                    or not pem.rstrip().endswith('-----END CERTIFICATE-----')):
                return []
            result.append({'version': 1, 'host': host, 'port': row['port'],
                           'server_name': row['server_name'], 'server_certificate_pem': pem})
        return result
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return []


def attach(config, capabilities, *, published=None):
    """Wrap only already-authorized transports; v2 preserves resilience routing."""
    capabilities = set(capabilities or [])
    multiple = MULTI_CAPABILITY in capabilities
    if not multiple and not {CAPABILITY, PORT443_CAPABILITY} & capabilities:
        return config
    metadata = config.get('teavpn', {})
    if any(key in metadata for key in ('pinned_ru', 'gost_tls')) or ('resilience' in metadata and not multiple):
        return config
    selected = [row for row in config.get('outbounds', []) if row.get('protocol') == 'vless']
    if len(selected) != 1:
        return config
    transports = list(selected)
    if multiple:
        spec = metadata.get('resilience', {})
        transports += spec.get('ru_routes', []) + spec.get('foreign_routes', [])
    hosts = set()
    for outbound in transports:
        stream = outbound.get('streamSettings', {})
        supported = (stream.get('network'), stream.get('security')) in (
            ('tcp', 'reality'), ('xhttp', 'tls'))
        peers = outbound.get('settings', {}).get('vnext', [])
        if outbound.get('protocol') == 'vless' and supported and len(peers) == 1 and peers[0].get('port') == 443:
            hosts.add(peers[0].get('address'))
    published = entries() if published is None else published
    matches = [row for row in published if row['host'] in hosts and (
        row.get('port') != 443 or multiple or PORT443_CAPABILITY in capabilities)]
    if not matches:
        return config
    result = deepcopy(config)
    result.setdefault('teavpn', {})['gost_tls'] = deepcopy(
        {'version': 2, 'entries': sorted(matches, key=lambda row: row['host'])} if multiple else matches[0])
    return result
