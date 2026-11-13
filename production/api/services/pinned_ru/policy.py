"""Pure service policy and IP-scoped RU eligibility; no network side effects."""
from copy import deepcopy
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import time

MODE = 'PINNED_RU_STRICT'
SCHEMA = 1
FAKE_NETWORKS = ['198.18.0.0/15', 'fc00::/18']
NODE_INTERVAL = 15
NODE_TIMEOUT = 3
NODE_FAILURES = 3
ASSIGNMENT_TTL = 86400
MAX_BYTES = 262144
CAPABILITIES = ['pinned-ru-strict-v1', 'fakedns-vless-domain-v1', 'no-public-bypass-v1', 'persistent-fakedns-v1']
MIN_CLIENT_VERSION = 6
MIN_ROUTER_VERSION = '0.2.0'


class PolicyError(ValueError):
    pass


def canonical_domain(value):
    if not isinstance(value, str) or value != value.strip() or not value:
        raise PolicyError('invalid_domain')
    value = value.translate(str.maketrans({'。': '.', '．': '.', '｡': '.'}))
    if value.endswith('.'):
        value = value[:-1]
    try:
        value = value.encode('idna').decode('ascii').lower()
    except UnicodeError:
        raise PolicyError('invalid_idna') from None
    if len(value) > 253 or len(value.split('.')) < 2 or any(
        not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', p) for p in value.split('.')):
        raise PolicyError('invalid_dns_labels')
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return value
    raise PolicyError('ip_is_not_domain')


def seed():
    return json.loads(Path(__file__).with_name('seed.json').read_text())


def mandatory_domains():
    return [d for s in seed()['services'] for d in s['domains']]


def service_for(domain, services=None):
    name = canonical_domain(domain)
    matches = [(len(d), s['id']) for s in (services or seed()['services']) for raw in s['domains']
               for d in [canonical_domain(raw)] if name == d or name.endswith('.' + d)]
    return max(matches)[1] if matches else None


def service_groups(policy, approved_dependencies=None):
    """Every signed addition participates in routing and shared assignment.

    A dependency must also be in the signed client list: otherwise the client
    cannot apply its protocol guard using the same domain classification.
    """
    validate_policy(policy)
    groups = deepcopy(seed()['services'])
    by_id = {group['id']: group for group in groups}
    assigned = {domain: group['id'] for group in groups for domain in group['domains']}
    signed = set(policy['mandatory_domains'])
    for identity, domains in (approved_dependencies or {}).items():
        if identity not in by_id:
            raise PolicyError('unknown_dependency_service')
        for domain in domains:
            domain = canonical_domain(domain)
            if domain not in signed:
                raise PolicyError('dependency_not_in_signed_policy')
            existing = assigned.get(domain) or service_for(domain)
            if existing and existing != identity:
                raise PolicyError('dependency_service_conflict')
            assigned[domain] = identity
            by_id[identity]['domains'].append(domain)
    for domain in policy['mandatory_domains']:
        if any(domain in group['domains'] for group in groups):
            continue
        identity = service_for(domain)
        if identity:
            by_id[identity]['domains'].append(domain)
        else:
            groups.append({'id': 'policy-' + hashlib.sha256(domain.encode()).hexdigest()[:24], 'domains': [domain]})
    for group in groups:
        group['domains'] = sorted(set(group['domains']), key=lambda d: (-len(d), d))
    return sorted(groups, key=lambda g: (-max(map(len, g['domains'])), g['id']))


def canonical_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode()


def validate_policy(value):
    fields = {'schema_version', 'policy_version', 'issued_at', 'mode', 'mandatory_domains',
              'min_safe_policy_schema', 'min_safe_client_version', 'min_safe_router_version', 'capabilities'}
    if not isinstance(value, dict) or set(value) != fields:
        raise PolicyError('invalid_policy_fields')
    if not isinstance(value, dict) or value.get('mode') != MODE or type(value.get('schema_version')) is not int or value['schema_version'] != SCHEMA:
        raise PolicyError('unsupported_policy_schema')
    if type(value.get('policy_version')) is not int or not 1 <= value['policy_version'] < 2**53:
        raise PolicyError('invalid_policy_version')
    if type(value.get('min_safe_policy_schema')) is not int or value.get('min_safe_policy_schema') != SCHEMA:
        raise PolicyError('unsafe_policy_contract')
    domains = value.get('mandatory_domains')
    if not isinstance(domains, list) or not 50 <= len(domains) <= 2000:
        raise PolicyError('invalid_mandatory_domains')
    normalized = [canonical_domain(d) for d in domains]
    if len(set(normalized)) != len(normalized) or not set(mandatory_domains()) <= set(normalized):
        raise PolicyError('mandatory_seed_removed')
    if any(d != n for d, n in zip(domains, normalized)):
        raise PolicyError('policy_domains_not_canonical')
    if type(value.get('min_safe_client_version')) is not int or value['min_safe_client_version'] < MIN_CLIENT_VERSION:
        raise PolicyError('unsafe_client_version')
    if not re.fullmatch(r'\d+\.\d+\.\d+', value.get('min_safe_router_version', '')):
        raise PolicyError('invalid_router_version')
    if tuple(map(int, value['min_safe_router_version'].split('.'))) < tuple(map(int, MIN_ROUTER_VERSION.split('.'))):
        raise PolicyError('unsafe_router_version')
    if (not isinstance(value.get('capabilities'), list) or set(value['capabilities']) !=
            set(CAPABILITIES)):
        raise PolicyError('missing_domain_capability')
    from datetime import datetime
    try:
        issued = datetime.fromisoformat(value['issued_at'].replace('Z', '+00:00'))
        if issued.tzinfo is None or issued.timestamp() > time.time() + 300:
            raise ValueError()
    except (KeyError, ValueError, TypeError, AttributeError):
        raise PolicyError('invalid_policy_time') from None
    return deepcopy(value)


def public_ip(value):
    try:
        address = ipaddress.ip_address(value)
        if not address.is_global or address.is_multicast or '%' in str(value):
            raise ValueError()
        return str(address)
    except (ValueError, TypeError):
        raise PolicyError('egress_requires_public_ip') from None


def eligible_egresses(egresses, service_id, now=None):
    """Profile freshness is advisory; deny is bound to an exact observed IP."""
    now = time.time() if now is None else now
    result = []
    for node in egresses:
        if (node.get('role') not in ('RU_LOCAL_EGRESS', 'RU_REMOTE_EGRESS') or node.get('country_code') != 'RU'
                or node.get('approved') is not True or node.get('admin_deny') or node.get('maintenance')):
            continue
        try:
            observed = public_ip(node.get('observed_exit_ip'))
            approved = {public_ip(x) for x in node['approved_exit_ips']}
        except (KeyError, PolicyError, TypeError):
            continue
        health = node.get('health', {})
        if (observed not in approved or health.get('status') in ('NODE_DOWN', 'ADMIN_DENY')
                or health.get('consecutive_failures', 0) >= health.get('failure_threshold', NODE_FAILURES)
                or not health.get('last_success_at') or health['last_success_at'] > now + 5):
            continue
        service = node.get('services', {}).get(service_id, {})
        if (service.get('exit_ip') == observed and service.get('status') in ('CONFIRMED_SERVICE_DENY', 'ADMIN_DENY')
                and (service.get('status') == 'ADMIN_DENY' or service.get('deny_until', now + 1) > now)):
            continue
        result.append(node)
    return result


def choose_egress(egresses, subscription_id, service_group_id, previous=None, now=None, local_id=None):
    now = time.time() if now is None else now
    candidates = eligible_egresses(egresses, service_group_id, now)
    key = [subscription_id, service_group_id]
    if previous and previous.get('key') == key:
        existing = next((n for n in candidates if n['id'] == previous.get('egress_id')
                         and n['observed_exit_ip'] == previous.get('exit_ip')), None)
        if existing:
            return {**previous, 'action': existing['role'], 'expires_at': now + ASSIGNMENT_TTL, 'last_used_at': now}
    if not candidates:
        return {'key': key, 'action': 'BLOCK', 'reason': 'no_eligible_ru_egress'}
    # Prefer the local approved exit on first assignment; preserve remote sticky
    # assignments after ingress changes. Hash breaks ties consistently across nodes.
    selected = max(candidates, key=lambda n: (n['id'] == local_id,
        hashlib.sha256(canonical_bytes(key + [n['id']])).digest()))
    return {'key': key, 'action': selected['role'], 'egress_id': selected['id'],
            'exit_ip': selected['observed_exit_ip'], 'expires_at': now + ASSIGNMENT_TTL, 'last_used_at': now}


def observe_node(node, success, observed_ip=None, now=None, failure_threshold=NODE_FAILURES):
    result = deepcopy(node)
    health = result.setdefault('health', {})
    health['failure_threshold'] = failure_threshold
    now = time.time() if now is None else now
    try:
        verified = success is True and public_ip(observed_ip) in {public_ip(x) for x in node['approved_exit_ips']}
    except (PolicyError, TypeError, KeyError):
        verified = False
    if verified:
        result['observed_exit_ip'] = public_ip(observed_ip)
        health.update(status='UP', last_success_at=now, checked_at=now, consecutive_failures=0)
    else:
        failures = health.get('consecutive_failures', 0) + 1
        health.update(checked_at=now, consecutive_failures=failures)
        if failures >= failure_threshold:
            health['status'] = 'NODE_DOWN'
    # Operator revocation is separate and never cleared by probes.
    return result


def destination_action(domain=None, *, trusted=False, conflicting=False, fake_without_mapping=False):
    if fake_without_mapping:
        return 'BLOCK'
    if not trusted or conflicting or domain is None:
        return 'RU'
    try:
        return 'RU' if service_for(domain) else 'SELECTED_FOREIGN_EGRESS'
    except PolicyError:
        return 'RU'
