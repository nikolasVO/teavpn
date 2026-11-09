"""Root-owned additive Xray route overlays shared by normal entitlement sync.

Every new identity is tied to an active legacy entitlement. Namespace remnants
are removed before rebuilding, so revoke/expiry can never preserve credentials
just because an email prefix happens to match.
"""
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
from uuid import UUID

MANIFEST = Path('/etc/teavpn/infra-bindings.json')
PREFIX = 'teavpn-infra-'


def read_manifest(path=MANIFEST):
    if not path.exists():
        return []
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o077 or st.st_size > 2097152:
        raise ValueError('Infrastructure binding manifest must be a root-only regular file')
    bindings = json.loads(path.read_text())
    if not isinstance(bindings, list) or len(bindings) > 10000:
        raise ValueError('Invalid infrastructure binding manifest')
    return bindings


def binding_id(value):
    return str(UUID(str(value)))


def tag(identity):
    return PREFIX + binding_id(identity)


def _client_ids(current):
    return {entry.get('id') for inbound in current.get('inbounds', [])
            for entry in inbound.get('settings', {}).get('clients', [])}


def validate_binding(binding):
    if not isinstance(binding, dict) or set(binding) - {'id','route_id','profile_id','owner_uuid','expires_at','config_digest',
                                                     'inbound_tag','client_uuid','protocol','outbound','revoked'}:
        raise ValueError('Unknown infrastructure binding field')
    for key in ('id','route_id','owner_uuid','client_uuid'):
        binding_id(binding[key])
    if not isinstance(binding.get('profile_id'), str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}', binding['profile_id']):
        raise ValueError('Invalid infrastructure profile identity')
    if binding['owner_uuid'] == binding['client_uuid']:
        raise ValueError('Infrastructure identity must be separate from the legacy identity')
    expiry = datetime.fromisoformat(binding['expires_at'].replace('Z', '+00:00'))
    if expiry.tzinfo is None:
        raise ValueError('Binding expiration must have a timezone')
    if not re.fullmatch(r'[0-9a-f]{64}', binding.get('config_digest','')):
        raise ValueError('Binding requires a configuration digest')
    if not isinstance(binding.get('inbound_tag'), str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,100}', binding['inbound_tag']):
        raise ValueError('Invalid inbound tag')
    if binding.get('protocol') not in ('vless_xhttp_tls','vless_reality'):
        raise ValueError('Unsupported binding protocol')
    outbound = binding.get('outbound')
    if not isinstance(outbound, dict) or outbound.get('protocol') not in ('vless','freedom'):
        raise ValueError('Only encrypted VLESS transit or explicit direct foreign exit is supported')
    if set(outbound) - {'tag','protocol','settings','streamSettings'}:
        raise ValueError('Unknown outbound field')
    if outbound['protocol'] == 'vless':
        if outbound.get('streamSettings', {}).get('security') not in ('tls','reality'):
            raise ValueError('Unencrypted transit is forbidden')
        targets = outbound.get('settings', {}).get('vnext', [])
        if len(targets) != 1 or len(targets[0].get('users', [])) != 1:
            raise ValueError('Transit must pin one foreign endpoint and identity')
        binding_id(targets[0]['users'][0]['id'])
        settings = outbound['streamSettings']
        if settings.get('tlsSettings', {}).get('allowInsecure'):
            raise ValueError('Insecure transit TLS is forbidden')
        if 'sockopt' in settings or 'proxySettings' in outbound:
            raise ValueError('Transit cannot select an arbitrary socket or proxy')
    elif outbound.get('settings', {}) != {}:
        raise ValueError('Foreign exit freedom settings must be empty')
    return binding


def apply_bindings(config, bindings, active_owner_uuids, *, now=None):
    result = deepcopy(config)
    now = now or datetime.now(timezone.utc)
    original_rules = result.setdefault('routing', {}).get('rules', [])
    # Namespace is reserved to this root-owned module, never legacy provisioning.
    result['outbounds'] = [outbound for outbound in result.get('outbounds', [])
                           if not str(outbound.get('tag', '')).startswith(PREFIX)]
    result['routing']['rules'] = [rule for rule in original_rules if not str(rule.get('ruleTag', '')).startswith(PREFIX)]
    for inbound in result.get('inbounds', []):
        if inbound.get('protocol') == 'vless':
            clients = inbound.setdefault('settings', {}).get('clients', [])
            inbound['settings']['clients'] = [client for client in clients
                                               if not str(client.get('email', '')).startswith(PREFIX)]
    legacy_ids = _client_ids(result)
    client_ids, ids = set(), set()
    pins = []
    for source in bindings:
        binding = validate_binding(source)
        identity = binding['id']
        if identity in ids or binding['client_uuid'] in client_ids or binding['client_uuid'] in legacy_ids:
            raise ValueError('Duplicate infrastructure identity')
        ids.add(identity)
        client_ids.add(binding['client_uuid'])
        if binding.get('revoked') or binding['owner_uuid'] not in active_owner_uuids:
            continue
        expires = datetime.fromisoformat(binding['expires_at'].replace('Z', '+00:00'))
        if expires <= now:
            continue
        inbounds = [inbound for inbound in result.get('inbounds', []) if inbound.get('tag') == binding['inbound_tag']]
        if len(inbounds) != 1 or inbounds[0].get('protocol') != 'vless':
            raise ValueError('Binding requires an existing VLESS inbound')
        inbound = inbounds[0]
        settings = inbound.get('streamSettings', {})
        reality = settings.get('security') == 'reality'
        # XHTTP may terminate trusted TLS at the existing nginx reverse proxy.
        if binding['protocol'] == 'vless_reality' and not reality:
            raise ValueError('REALITY binding requires a REALITY inbound')
        if binding['protocol'] == 'vless_xhttp_tls' and settings.get('network') not in ('xhttp','splithttp'):
            raise ValueError('XHTTP binding requires an XHTTP inbound')
        email = tag(identity)
        client = {'id': binding['client_uuid'], 'email': email}
        if reality:
            client['flow'] = 'xtls-rprx-vision'
        inbound.setdefault('settings', {}).setdefault('clients', []).append(client)
        outbound = deepcopy(binding['outbound'])
        outbound['tag'] = email
        result['outbounds'].append(outbound)
        pins.append({'type': 'field', 'ruleTag': email, 'user': [email], 'outboundTag': email})
    rules = result['routing']['rules']
    protected = [rule for rule in rules if rule.get('inboundTag') == ['api-in']
                 or rule.get('ruleTag') in ('teavpn-private-isolation','teavpn-private-block')]
    rest = [rule for rule in rules if rule not in protected]
    result['routing']['rules'] = protected + pins + rest
    return result
