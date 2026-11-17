"""Additive strict gateway overlay for explicitly enrolled, dedicated inbounds."""
from copy import deepcopy
import hashlib
import re
from uuid import UUID, uuid5
from .policy import (FAKE_NETWORKS, MODE, PolicyError, canonical_bytes, choose_egress,
                     mandatory_domains, validate_policy, service_groups, public_ip)

PREFIX = 'pinned-ru-'


def credential(owner, country):
    if not re.fullmatch(r'[A-Z]{2}', country):
        raise PolicyError('invalid_country')
    return str(uuid5(UUID(owner), 'teavpn:pinned-ru:' + country))


def email(owner, country):
    # Existing collector splits at '_' and bills the original owner's UUID.
    return str(UUID(owner)) + '_PINNED_' + country


def compile_gateway(config, manifest, active_owner_ids, *, now=None):
    """Root-reviewed manifest, installed separately from legacy profiles.

    Policy transitions use a full validated restart, never the non-atomic hot
    routing API. Only dedicated inbounds can carry the strict credentials.
    Returned assignments must be persisted/distributed by the operator before
    enabling another ingress for the same subscription.
    """
    policy = validate_policy(manifest['policy'])
    result = deepcopy(config)
    inbounds = result.get('inbounds', [])
    inbound_by_tag = {i.get('tag'): i for i in inbounds}
    strict_inbounds = manifest.get('inbound_tags', [])
    if (manifest.get('dedicated_process') is not True or len(inbound_by_tag) != len(inbounds)
            or not strict_inbounds or len(set(strict_inbounds)) != len(strict_inbounds)):
        raise PolicyError('dedicated_strict_process_required')
    # Stock Xray's resolver is process-global, with no originating user/inbound
    # context. Changing its DNS route on a shared core also changes legacy DNS.
    # Refuse that topology rather than silently blocking or rerouting legacy.
    api_tag = result.get('api', {}).get('tag')
    for inbound in inbounds:
        if inbound.get('tag') in strict_inbounds:
            continue
        api_rule = {'type': 'field', 'inboundTag': [inbound.get('tag')], 'outboundTag': api_tag}
        if (not api_tag or inbound.get('protocol') != 'dokodemo-door'
                or inbound.get('listen') not in ('127.0.0.1', '::1')
                or inbound.get('settings', {}).get('address') not in ('127.0.0.1', '::1')
                or api_rule not in result.get('routing', {}).get('rules', [])):
            raise PolicyError('shared_core_dns_isolation_not_supported')
    profiles = manifest.get('profiles', [])
    tags = set()
    identities = []
    assignments = deepcopy(manifest.get('assignments', {}))
    routing_scope = manifest.get('routing_scope', 'all_public_ru_safe')
    if manifest.get('verified_foreign_domains'):
        raise PolicyError('strict_split_domain_provenance_not_supported')
    if routing_scope not in ('all_public_ru_safe', 'pinned_ru_split'):
        raise PolicyError('invalid_routing_scope')
    if routing_scope == 'pinned_ru_split' and manifest.get('domain_context') != 'persistent-fakedns-v1':
        raise PolicyError('persistent_domain_context_required')
    groups = service_groups(policy, manifest.get('approved_dependencies')) + [{'id': 'UNKNOWN', 'domains': []}]
    strict_rules = []
    egresses = manifest.get('egresses', [])
    if len({n.get('id') for n in egresses}) != len(egresses):
        raise PolicyError('duplicate_egress_id')
    egress_tags = {}
    new_outbounds = []
    for node in egresses:
        identity = node.get('id', '')
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', identity):
            raise PolicyError('invalid_egress_id')
        tag = PREFIX + identity
        egress_tags[identity] = tag
        if node.get('role') == 'RU_LOCAL_EGRESS':
            if identity != manifest.get('local_egress_id'):
                raise PolicyError('local_egress_is_not_this_gateway')
            outbound = {'protocol': 'freedom', 'settings': {'domainStrategy': 'ForceIPv4'}}
        elif node.get('role') == 'RU_REMOTE_EGRESS':
            if node.get('transit_accounting') != 'infrastructure':
                raise PolicyError('remote_ru_transit_must_not_bill_user_twice')
            outbound = deepcopy(node.get('outbound', {}))
            stream = outbound.get('streamSettings', {})
            if (outbound.get('protocol') != 'vless' or stream.get('security') not in ('tls', 'reality')
                    or stream.get('tlsSettings', {}).get('allowInsecure')
                    or stream.get('tlsSettings', {}).get('allowInsecureIfPinnedPeerCertificate')
                    or outbound.get('proxySettings') or outbound.get('sendThrough')):
                raise PolicyError('remote_ru_requires_encrypted_vless')
        else:
            raise PolicyError('foreign_egress_in_ru_pool')
        outbound['tag'] = tag
        new_outbounds.append(outbound)
    foreign_tags = {}
    if routing_scope == 'pinned_ru_split':
        for node in manifest.get('foreign_egresses', []):
            country = node.get('country_code', '')
            if not re.fullmatch(r'[A-Z]{2}', country) or country == 'RU' or country in foreign_tags:
                raise PolicyError('invalid_foreign_country')
            if (node.get('role') != 'SELECTED_FOREIGN_EGRESS' or node.get('approved') is not True
                    or node.get('transit_accounting') != 'infrastructure'):
                raise PolicyError('unapproved_foreign_egress')
            measured = public_ip(node.get('observed_exit_ip'))
            if measured not in {public_ip(ip) for ip in node.get('approved_exit_ips', [])}:
                raise PolicyError('foreign_egress_ip_mismatch')
            # Foreign reserves remain separate from every mandatory RU rule.
            health = node.get('health', {})
            healthy = (not node.get('admin_deny') and not node.get('maintenance')
                       and health.get('status') == 'UP' and health.get('last_success_at')
                       and health.get('consecutive_failures', 0) < health.get('failure_threshold', 3))
            outbound = deepcopy(node.get('outbound', {}))
            stream = outbound.get('streamSettings', {})
            if (outbound.get('protocol') != 'vless' or stream.get('security') not in ('tls', 'reality')
                    or stream.get('tlsSettings', {}).get('allowInsecure')
                    or stream.get('tlsSettings', {}).get('allowInsecureIfPinnedPeerCertificate')
                    or outbound.get('proxySettings') or outbound.get('sendThrough')):
                raise PolicyError('foreign_requires_encrypted_vless')
            tag = PREFIX + 'foreign-' + country.lower()
            outbound['tag'] = tag
            new_outbounds.append(outbound)
            foreign_tags[country] = tag if healthy else 'block'
    for tag in strict_inbounds:
        inbound = inbound_by_tag.get(tag, {})
        if inbound.get('protocol') != 'vless':
            raise PolicyError('strict_vless_inbound_missing')
        inbound.setdefault('settings', {})['clients'] = []
        # The authenticated managed client carries the restored domain. No SNI,
        # ECH outer-name or payload may replace that trusted destination.
        inbound['sniffing'] = {'enabled': False}
        tags.add(tag)
    for profile in profiles:
        owner = str(UUID(profile['owner_uuid']))
        if owner not in active_owner_ids:
            continue
        inbound_tag = profile['inbound_tag']
        if inbound_tag not in tags:
            raise PolicyError('profile_not_on_dedicated_inbound')
        for country in profile['countries']:
            user = email(owner, country)
            client = {'id': credential(owner, country), 'email': user}
            if inbound_by_tag[inbound_tag].get('streamSettings', {}).get('security') == 'reality':
                client['flow'] = 'xtls-rprx-vision'
            inbound_by_tag[inbound_tag]['settings']['clients'].append(client)
            identities.append(user)
            scope = {'type': 'field', 'inboundTag': [inbound_tag], 'user': [user]}
            # IPv6 is explicitly unsupported in v1 until a measured approved v6
            # egress exists. Raw stale FakeIP and private addresses fail closed.
            strict_rules.append({**scope, 'ip': FAKE_NETWORKS + ['::/0'], 'outboundTag': 'block'})
            for group in groups:
                key = profile['subscription_id'] + '|' + group['id']
                choice = choose_egress(egresses, profile['subscription_id'], group['id'],
                    assignments.get(key), now, manifest.get('local_egress_id'))
                assignments[key] = choice
                target = egress_tags.get(choice.get('egress_id'), 'block')
                if group['domains']:
                    domains = list(group['domains'])
                    # Include approved additions only, never aliases discovered
                    # incidentally in page resources.
                    selected_node = next((n for n in egresses if egress_tags[n['id']] == target), {})
                    if target != 'block' and selected_node.get('supports_udp') is not True:
                        strict_rules.append({**scope, 'domain': ['domain:' + d for d in domains],
                                             'network': 'udp', 'outboundTag': 'block'})
                    strict_rules.append({**scope, 'domain': ['domain:' + d for d in domains], 'outboundTag': target})
                else:
                    if routing_scope == 'pinned_ru_split':
                        # Only a restored domain reaches this rule. Raw IPs,
                        # unknown destinations and stale FakeIPs stay RU/BLOCK.
                        foreign = foreign_tags.get(country, 'block')
                        if foreign == 'block' and manifest.get('country_failover') is True:
                            alternatives = list(profile['countries'])
                            approved_reserves = manifest.get('country_fallbacks', {}).get(country, [])
                            if not isinstance(approved_reserves, list) or any(code not in foreign_tags for code in approved_reserves):
                                raise PolicyError('unapproved_foreign_country_reserve')
                            alternatives += approved_reserves
                            foreign = next((foreign_tags[code] for code in alternatives
                                            if foreign_tags.get(code, 'block') != 'block'), 'block')
                        strict_rules.append({**scope, 'domain': ['regexp:.'], 'outboundTag': foreign})
                    if target != 'block':
                        node = next(n for n in egresses if egress_tags[n['id']] == target)
                        if node.get('supports_udp') is not True:
                            strict_rules.append({**scope, 'network': 'udp', 'outboundTag': 'block'})
                    strict_rules.append({**scope, 'network': 'tcp,udp', 'outboundTag': target})
    for inbound in strict_inbounds:
        strict_rules.append({'type': 'field', 'inboundTag': [inbound], 'outboundTag': 'block'})
    routing = result.setdefault('routing', {})
    old_rules = [r for r in routing.get('rules', []) if not str(r.get('ruleTag', '')).startswith(PREFIX)]
    # Security/API rules retain precedence; country-wide/default rules follow.
    protected, rest = [], []
    for r in old_rules:
        if r.get('outboundTag') == 'api' or (r.get('outboundTag') == 'block' and 'ip' in r):
            protected.append(r)
        else:
            rest.append(r)
    for index, rule in enumerate(strict_rules):
        rule['ruleTag'] = PREFIX + str(index)
    routing['rules'] = protected + strict_rules + rest
    # Dedicated-process DNS is infrastructure traffic, independent of which
    # user's profile happened to be compiled last. No foreign fallback.
    dns_key = '__gateway_dns__|UNKNOWN'
    dns_choice = choose_egress(egresses, '__gateway_dns__', 'UNKNOWN', assignments.get(dns_key),
                               now, manifest.get('local_egress_id'))
    assignments[dns_key] = dns_choice
    dns_target = egress_tags.get(dns_choice.get('egress_id'), 'block')
    result.setdefault('dns', {})['tag'] = 'pinned-ru-dns'
    routing['rules'].insert(0, {'ruleTag': 'pinned-ru-dns', 'type': 'field',
                              'inboundTag': ['pinned-ru-dns'], 'outboundTag': dns_target})
    # Block default on absent match, even while a new config is being installed.
    original = [o for o in result.get('outbounds', []) if not o.get('tag', '').startswith(PREFIX)]
    original = [o for o in original if o.get('tag') != 'block']
    result['outbounds'] = [{'tag': 'block', 'protocol': 'blackhole'}] + original + new_outbounds
    result['remarks'] = 'PINNED_RU_STRICT ' + str(policy['policy_version']) + ' ' + hashlib.sha256(canonical_bytes(policy)).hexdigest()
    return result, assignments


def strict_client_runtime(proxy, inbound, *, dns_address='1.1.1.1'):
    """Shared reference compiler; Android implements the same bounded schema."""
    proxy = deepcopy(proxy)
    proxy['tag'] = 'proxy'
    inbound = deepcopy(inbound)
    inbound['sniffing'] = {'enabled': True, 'destOverride': ['fakedns'], 'metadataOnly': True, 'routeOnly': False}
    return {'log': {'loglevel': 'warning'},
        'fakedns': [{'ipPool': '198.18.0.0/15', 'poolSize': 65535}],
        'dns': {'queryStrategy': 'UseIPv4', 'servers': ['fakedns']},
        'inbounds': [inbound], 'outbounds': [proxy, {'tag': 'block', 'protocol': 'blackhole'},
            {'tag': 'dns-out', 'protocol': 'dns', 'settings': {'nonIPQuery': 'drop'}}],
        'routing': {'domainStrategy': 'AsIs', 'rules': [
            {'type': 'field', 'port': '53', 'outboundTag': 'dns-out'},
            {'type': 'field', 'ip': FAKE_NETWORKS + ['::/0'], 'outboundTag': 'block'},
            {'type': 'field', 'network': 'tcp,udp', 'outboundTag': 'proxy'}]}}
