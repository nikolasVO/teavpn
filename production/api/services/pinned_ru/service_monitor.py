"""Central browser job queue, bounded evidence and IP-scoped service diagnostics.

No user history, customer credentials or arbitrary URLs enter this pipeline.
Only a root configured worker can claim/report Mongo jobs; public API methods
remain administrative. The existing root controller publishes route overlays.
"""
import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import time

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from .monitor_state import (DEFAULTS, IDENTITY, identifier, normalize_result,
                            pair_id, projection, settings as validate_settings, transition)
from .policy import PolicyError, canonical_bytes, canonical_domain, mandatory_domains, public_ip, seed

MAX_PAIRS = 2000
_tick_lock = asyncio.Lock()


def profiles():
    configured = os.environ.get('TEAVPN_SERVICE_PROFILES_FILE')
    paths = [Path(configured)] if configured else [Path('/etc/teavpn/service-probe-profiles.json'),
        Path(__file__).resolve().parents[4]/'shared/network/service-probes/profiles.json']
    path = next((p for p in paths if p.is_file()), None)
    if path is None:
        return {}
    if path.is_symlink() or path.stat().st_size > 1_000_000:
        raise PolicyError('invalid_probe_profile_registry')
    document = json.loads(path.read_text())
    if document.get('schema_version') != 1 or not isinstance(document.get('profiles'), list):
        raise PolicyError('invalid_probe_profile_registry')
    known = {row['id']: row for row in seed()['services']}
    result = {}
    for row in document['profiles']:
        identity = identifier(row['service_id'])
        if identity in result or type(row.get('revision')) is not int or row['revision'] < 1:
            raise PolicyError('invalid_registered_service_profile')
        if identity not in known:
            domains = row.get('domains')
            if (not identity.startswith('auto-') or row.get('policy') != 'AUTO_RU'
                    or not isinstance(domains, list) or not 1 <= len(domains) <= 16
                    or any(canonical_domain(d) != d for d in domains)
                    or set(domains) & set(mandatory_domains())):
                raise PolicyError('explicit_auto_ru_registry_profile_required')
        if row.get('profile_status') not in ('VERIFIED', 'UNVERIFIED') or type(row.get('enabled')) is not bool:
            raise PolicyError('invalid_profile_verification')
        if row['profile_status'] == 'VERIFIED':
            import re
            if not re.fullmatch(r'[0-9a-f]{64}', str(row.get('verification_evidence_sha256'))):
                raise PolicyError('actual_profile_verification_evidence_required')
        identifier(row['scenario_id'])
        result[identity] = row
    return result


async def get_settings(db):
    row = await db.pinned_ru_monitor_state.find_one({'_id': 'settings'}) or {}
    return validate_settings(row.get('settings'))


async def ensure_indexes(db):
    await db.pinned_ru_probe_results.create_index('purge_at', expireAfterSeconds=0)
    await db.pinned_ru_probe_results.create_index([('service_id', 1), ('checked_at', -1)])
    await db.pinned_ru_service_health.create_index([('service_id', 1), ('egress_id', 1), ('expected_exit_ip', 1)])
    await db.pinned_ru_probe_jobs.create_index([('state', 1), ('available_at', 1), ('priority', 1)])
    await db.pinned_ru_monitor_audit.create_index('revision', unique=True)
    await db.pinned_ru_monitor_candidates.create_index('domain', unique=True)
    await db.pinned_ru_monitor_state.update_one({'_id': 'settings'}, {'$setOnInsert': {'settings': DEFAULTS}}, upsert=True)


async def audit(db, action, actor, detail, *, now=None):
    now = time.time() if now is None else now
    counter = await db.pinned_ru_monitor_state.find_one_and_update({'_id': 'audit_revision'},
        {'$inc': {'revision': 1}}, upsert=True, return_document=ReturnDocument.AFTER)
    revision = counter['revision']
    await db.pinned_ru_monitor_audit.insert_one({'revision': revision, 'action': action,
        'actor': str(actor)[:128], 'detail': detail, 'created_at': now})
    return revision


async def routing_changed(db):
    """Publish revision and all pairs in ONE document, never a torn snapshot.

    Concurrent writers recompute after a failed CAS. The root controller reads
    only this publication, so an IP/status change cannot reuse a revision.
    Expiry is represented by its absolute deadline, not by wall-clock derived
    UNKNOWN; the gateway expires it independently without a browser/API poll.
    """
    for _ in range(12):
        previous = await db.pinned_ru_monitor_state.find_one({'_id': 'routing_revision'})
        nodes = {n['_id']: n for n in await db.pinned_ru_egress_nodes.find(
            {'approved': True, 'role': 'RU'}).to_list(100)}
        rows = await db.pinned_ru_service_health.find({}).limit(MAX_PAIRS+1).to_list(MAX_PAIRS+1)
        if len(rows) > MAX_PAIRS:
            raise PolicyError('service_health_capacity_exceeded')
        registry, pairs = profiles(), {}
        rank = {'UNKNOWN': 0, 'CONFIRMED_SERVICE_DENY': 1, 'ADMIN_DENY': 2}
        for health in rows:
            node = nodes.get(health.get('egress_id'))
            address = health.get('expected_exit_ip')
            profile = registry.get(health.get('service_id'))
            if not node or address not in node['approved_exit_ips'] or not profile:
                continue
            current = (health.get('profile_revision') == profile['revision']
                       and health.get('scenario_id') == profile['scenario_id'])
            # A manual pair ban survives a scenario update until released.
            if not current and health.get('admin_denied') is not True:
                continue
            key = (health['service_id'], node['_id'], address)
            status, until = 'UNKNOWN', 0
            if health.get('admin_denied') is True:
                status = 'ADMIN_DENY'
            elif (health.get('stable_status') == 'CONFIRMED_SERVICE_DENY'
                    and profile['profile_status'] == 'VERIFIED'):
                status, until = 'CONFIRMED_SERVICE_DENY', health.get('deny_until', 0)
            row = {'service_id': key[0], 'egress_id': key[1], 'exit_ip': key[2],
                   'status': status, 'deny_until': until,
                   'checked_at': health.get('last_checked_at', health.get('admin_changed_at', 0))}
            old = pairs.get(key)
            if old is None or (rank[status], until, row['checked_at']) > (rank[old['status']], old['deny_until'], old['checked_at']):
                pairs[key] = row
        published = [pairs[key] for key in sorted(pairs)]
        digest = hashlib.sha256(canonical_bytes(published)).hexdigest()
        if previous and previous.get('sha256') == digest:
            return previous['revision']
        document = {'_id': 'routing_revision', 'revision': (previous or {}).get('revision', 0)+1,
                    'sha256': digest, 'pairs': published}
        if previous is None:
            try:
                await db.pinned_ru_monitor_state.insert_one(document)
                return document['revision']
            except DuplicateKeyError:
                continue
        updated = await db.pinned_ru_monitor_state.replace_one(
            {'_id': 'routing_revision', 'revision': previous['revision']}, document)
        if updated.modified_count:
            return document['revision']
    raise PolicyError('concurrent_service_snapshot_publication')


async def worker_heartbeat(db, worker_id, *, browser_version=None, egresses=None,
                           capabilities=None, now=None):
    """Trusted daemon API, deliberately absent from public HTTP routes."""
    now = time.time() if now is None else now
    identity = identifier(worker_id)
    await db.pinned_ru_monitor_workers.update_one({'_id': identity}, {'$set': {
        'last_seen_at': now, 'browser_version': str(browser_version or 'unknown')[:128],
        'capabilities': [identifier(v) for v in (capabilities or [])][:16]}}, upsert=True)
    registered = []
    if len(egresses or []) > 100:
        raise PolicyError('too_many_diagnostic_egresses')
    for row in egresses or []:
        if row.get('approved') is not True or row.get('role') not in ('RU', 'FOREIGN', 'RESIDENTIAL_CONTROL'):
            raise PolicyError('unapproved_diagnostic_egress')
        country = row.get('country_code', '')
        if len(country) != 2 or not country.isascii() or not country.isupper():
            raise PolicyError('invalid_diagnostic_country')
        if (row['role'] in ('RU', 'RESIDENTIAL_CONTROL')) != (country == 'RU'):
            raise PolicyError('invalid_diagnostic_egress_role')
        addresses = [public_ip(v) for v in row['approved_exit_ips']]
        if not 1 <= len(addresses) <= 4:
            raise PolicyError('invalid_diagnostic_ip_allowlist')
        registered.append({'_id': identifier(row['id']),
            'country_code': country, 'role': row['role'], 'approved': True,
            'approved_exit_ips': addresses, 'worker_id': identity, 'registered_at': now})
    for row in registered:
        await db.pinned_ru_egress_nodes.update_one({'_id': row['_id']}, {'$set': row}, upsert=True)
    if egresses is not None:
        await db.pinned_ru_egress_nodes.update_many({'worker_id': identity,
            '_id': {'$nin': [r['_id'] for r in registered]}}, {'$set': {'approved': False}})
        await routing_changed(db)


async def enqueue_pair(db, profile, node, expected_ip, *, now, priority=10, force=False):
    job = {'service_id': profile['service_id'], 'scenario_id': profile['scenario_id'],
           'profile_revision': profile['revision'], 'egress_id': node['_id'],
           'expected_exit_ip': public_ip(expected_ip)}
    identity = pair_id(job)
    previous = await db.pinned_ru_probe_jobs.find_one({'_id': identity})
    if previous and previous.get('state') in ('queued', 'running'):
        return False
    health = await db.pinned_ru_service_health.find_one({'_id': identity}) or {}
    if not force and health.get('next_check_at', 0) > now:
        return False
    job.update(_id=identity, state='queued', request_id=secrets.token_hex(24), requested_at=now,
               available_at=now, priority=priority, profile_verified=profile['profile_status'] == 'VERIFIED',
               monitor_policy=profile.get('policy', 'PINNED_RU'),
               egress_country=node['country_code'], egress_role=node['role'], attempt=0)
    if previous is None:
        try:
            await db.pinned_ru_probe_jobs.insert_one(job)
            return True
        except DuplicateKeyError:
            return False
    result = await db.pinned_ru_probe_jobs.replace_one({'_id': identity,
        'request_id': previous['request_id'], 'state': previous['state']}, job)
    return result.modified_count == 1


async def request_check(db, service_id, egress_ids=None, *, now=None, force=False):
    now = time.time() if now is None else now
    registry = profiles()
    profile = registry.get(service_id)
    if not profile or not profile['enabled']:
        raise PolicyError('registered_safe_profile_required')
    requested = set(egress_ids or [])
    if len(requested) > 20:
        raise PolicyError('too_many_diagnostic_egresses')
    nodes = await db.pinned_ru_egress_nodes.find({'approved': True}).to_list(100)
    if requested-set(n['_id'] for n in nodes):
        raise PolicyError('unknown_diagnostic_egress')
    queued = 0
    for node in nodes:
        if requested and node['_id'] not in requested:
            continue
        for address in node['approved_exit_ips']:
            identity = pair_id({'service_id': service_id, 'scenario_id': profile['scenario_id'],
                'profile_revision': profile['revision'], 'egress_id': node['_id'], 'expected_exit_ip': address})
            health = await db.pinned_ru_service_health.find_one({'_id': identity}) or {}
            # Administrative "check" cannot bypass a 429/challenge backoff.
            immediate = force and health.get('last_outcome') not in ('RATE_LIMITED', 'CAPTCHA_OR_BOT_CHALLENGE', 'AUTH_REQUIRED')
            priority = 0 if health.get('denial_observations') else 10 if node['role'] == 'RU' else 20
            queued += bool(await enqueue_pair(db, profile, node, address, now=now, priority=priority, force=immediate))
    return {'queued': queued, 'registered_service_id': service_id}


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


async def _lock(db, name, token, now, duration, worker):
    try:
        return await db.pinned_ru_monitor_locks.find_one_and_update({'_id': name,
            'lease_until': {'$lte': now}, 'next_start_at': {'$lte': now}},
            {'$set': {'lease_until': now+duration, 'next_start_at': now,
                      'token_hash': token_hash(token), 'worker_id': worker}},
            upsert=True, return_document=ReturnDocument.AFTER)
    except DuplicateKeyError:
        return None


async def _unlock(db, name, token, now, gap=0):
    await db.pinned_ru_monitor_locks.update_one({'_id': name, 'token_hash': token_hash(token)},
        {'$set': {'lease_until': now, 'next_start_at': now+gap}})


async def claim_job(db, worker_id, *, now=None, lease_seconds=120):
    now = time.time() if now is None else now
    identifier(worker_id)
    if type(lease_seconds) is not int or not 60 <= lease_seconds <= 180:
        raise PolicyError('invalid_probe_lease')
    opts = await get_settings(db)
    if not opts['browser_enabled']:
        return None
    token = secrets.token_hex(32)
    slot = None
    for index in range(opts['global_parallelism']):
        name = 'browser:'+str(index)
        if await _lock(db, name, token, now, lease_seconds, worker_id):
            slot = name
            break
    if slot is None:
        return None
    query = {'$or': [{'state': 'queued', 'available_at': {'$lte': now}},
                     {'state': 'running', 'lease_until': {'$lte': now}}]}
    candidates = await db.pinned_ru_probe_jobs.find(query).sort([('priority', 1), ('available_at', 1)]).limit(32).to_list(32)
    registry = profiles()
    for row in candidates:
        registered = registry.get(row['service_id'])
        node = await db.pinned_ru_egress_nodes.find_one({'_id': row['egress_id'], 'approved': True})
        if (not registered or not registered['enabled'] or registered['revision'] != row['profile_revision']
                or registered['scenario_id'] != row['scenario_id'] or not node
                or row['expected_exit_ip'] not in node['approved_exit_ips']):
            await db.pinned_ru_probe_jobs.update_one({'_id': row['_id'], 'request_id': row['request_id']},
                {'$set': {'state': 'cancelled', 'reason': 'registered_pair_changed'}})
            continue
        service_lock = 'service:'+row['service_id']
        if not await _lock(db, service_lock, token, now, lease_seconds, worker_id):
            continue
        condition = {'_id': row['_id'], 'request_id': row['request_id'], 'state': row['state']}
        if row['state'] == 'running':
            condition['lease_until'] = {'$lte': now}
        job = await db.pinned_ru_probe_jobs.find_one_and_update(condition,
            {'$set': {'state': 'running', 'worker_id': worker_id, 'lease_token_hash': token_hash(token),
                      'lease_until': now+lease_seconds, 'lock_slot': slot}, '$inc': {'attempt': 1}},
            return_document=ReturnDocument.AFTER)
        if job:
            return {**job, 'lease_token': token}
        await _unlock(db, service_lock, token, now)
    await _unlock(db, slot, token, now)
    return None


async def heartbeat_job(db, job_id, worker_id, lease_token, *, now=None):
    now = time.time() if now is None else now
    row = await db.pinned_ru_probe_jobs.find_one({'_id': job_id, 'state': 'running',
        'worker_id': worker_id, 'lease_token_hash': token_hash(lease_token), 'lease_until': {'$gt': now}})
    if not row:
        return False
    await db.pinned_ru_probe_jobs.update_one({'_id': job_id, 'lease_token_hash': token_hash(lease_token)},
        {'$set': {'lease_until': now+120}})
    for name in (row['lock_slot'], 'service:'+row['service_id']):
        await db.pinned_ru_monitor_locks.update_one({'_id': name, 'token_hash': token_hash(lease_token)},
            {'$set': {'lease_until': now+120}})
    return True


async def complete_job(db, job, result, lease_token=None, *, now=None):
    now = time.time() if now is None else now
    token = lease_token or job.get('lease_token', '')
    current = await db.pinned_ru_probe_jobs.find_one({'_id': job['_id']})
    if (not current or current.get('request_id') != job['request_id']
            or current.get('lease_token_hash') != token_hash(token)):
        raise PolicyError('probe_lease_lost')
    if current.get('state') == 'completed':
        return projection(await db.pinned_ru_service_health.find_one({'_id': job['_id']}) or {}, now, await get_settings(db))
    if current.get('state') != 'running' or current.get('lease_until', 0) <= now:
        raise PolicyError('probe_lease_expired')
    # A worker cannot promote an unreviewed registry profile by setting a flag.
    result = {**result, 'profile_verified': result.get('profile_verified') is True and current.get('profile_verified') is True}
    normalized = normalize_result(result, current, now)
    normalized.update(_id=current['request_id'], pair_id=current['_id'],
        purge_at=datetime.fromtimestamp(now, timezone.utc)+timedelta(days=(await get_settings(db))['result_retention_days']))
    try:
        await db.pinned_ru_probe_results.insert_one(normalized)
    except DuplicateKeyError:
        normalized = await db.pinned_ru_probe_results.find_one({'_id': current['request_id']})
    for observation in normalized.get('dependency_observations', []):
        domain = observation['domain']
        identity = hashlib.sha256(domain.encode()).hexdigest()
        await db.pinned_ru_monitor_candidates.update_one({'_id': identity}, {'$setOnInsert': {
            'id': identity, 'domain': domain, 'service_id': current['service_id'],
            'reason': 'blocked_subresource_observed', 'status': 'CANDIDATE', 'created_at': now,
            'created_by': 'central_browser', 'evidence_verified': False}, '$set': {
            'last_observed_at': now, 'observation_sha256': observation['evidence_sha256'],
            'observation_kind': observation['kind']}}, upsert=True)
    opts = await get_settings(db)
    peer_results = await db.pinned_ru_probe_results.find({
        'service_id': normalized['service_id'], 'scenario_id': normalized['scenario_id'],
        'profile_revision': normalized['profile_revision'], 'environment_sha256': normalized['environment_sha256'],
        'expected_exit_ip': {'$ne': normalized['expected_exit_ip']},
        'checked_at': {'$gte': now-opts['comparison_max_age_seconds'], '$lte': now},
    }).sort('checked_at', -1).limit(100).to_list(100)
    approved = {n['_id']: n['approved_exit_ips'] for n in
        await db.pinned_ru_egress_nodes.find({'approved': True}).to_list(100)}
    latest, comparison = set(), None
    for peer in peer_results:
        identity = peer['pair_id']
        if identity in latest:
            continue
        latest.add(identity)
        if (peer['status'] == 'AVAILABLE' and peer['egress_verified'] and peer['profile_verified']
                and peer['scenario_completed'] and peer['expected_exit_ip'] in approved.get(peer['egress_id'], [])):
            comparison = peer
            break
    changed = None
    for _ in range(8):
        previous = await db.pinned_ru_service_health.find_one({'_id': current['_id']})
        health = transition(previous, normalized, now, opts, comparison)
        health.update(_id=current['_id'], revision=(previous or {}).get('revision', 0)+1)
        if previous is None:
            try:
                await db.pinned_ru_service_health.insert_one(health)
                changed = health
                break
            except DuplicateKeyError:
                continue
        updated = await db.pinned_ru_service_health.replace_one({'_id': previous['_id'], 'revision': previous['revision']}, health)
        if updated.modified_count:
            changed = health
            break
    if changed is None:
        raise PolicyError('concurrent_service_health_update')
    revision = await routing_changed(db)
    await db.pinned_ru_probe_results.update_one({'_id': normalized['_id']}, {'$set': {'health_applied': True}})
    await db.pinned_ru_probe_jobs.update_one({'_id': current['_id'], 'lease_token_hash': token_hash(token)},
        {'$set': {'state': 'completed', 'completed_at': now, 'routing_revision': revision}})
    for name in (current['lock_slot'], 'service:'+current['service_id']):
        await _unlock(db, name, token, now, opts['service_gap_seconds'] if name.startswith('service:') else 0)
    return changed


async def enqueue_due(db, *, now=None):
    now = time.time() if now is None else now
    if not (await get_settings(db))['browser_enabled']:
        return {'queued': 0, 'browser_enabled': False}
    queued = 0
    for service_id, profile in profiles().items():
        if profile['enabled']:
            queued += (await request_check(db, service_id, now=now))['queued']
    return {'queued': queued, 'browser_enabled': True}


async def tick(db, *, now=None, publisher=None):
    """Scheduler tick only; expensive browsers live in isolated central daemons."""
    if _tick_lock.locked():
        return {'deduplicated': True}
    async with _tick_lock:
        now = time.time() if now is None else now
        result = await enqueue_due(db, now=now)
        revision = await db.pinned_ru_monitor_state.find_one({'_id': 'routing_revision'}) or {}
        published = await db.pinned_ru_monitor_state.find_one({'_id': 'published_revision'}) or {}
        if revision.get('revision', 0) > published.get('revision', 0):
            if publisher is None:
                from services.node_control import control
                publisher = lambda: control('strict_health')
            try:
                receipt = await asyncio.to_thread(publisher)
                if not receipt or not all(isinstance(v, dict) and v.get('ready') is True for v in receipt.values()):
                    raise PolicyError('service_health_nodes_not_ready')
                await db.pinned_ru_monitor_state.update_one({'_id': 'published_revision'},
                    {'$max': {'revision': revision['revision']}, '$set': {'published_at': now, 'last_error': None}}, upsert=True)
                result['published'] = True
            except Exception as error:
                await db.pinned_ru_monitor_state.update_one({'_id': 'published_revision'},
                    {'$set': {'last_error': type(error).__name__, 'failed_at': now}}, upsert=True)
                result.update(published=False, error=type(error).__name__)
        return result


async def health_rows(db, service_id=None, egress_id=None, *, limit=200, now=None):
    now = time.time() if now is None else now
    query = {key: value for key, value in [('service_id', service_id), ('egress_id', egress_id)] if value}
    rows = await db.pinned_ru_service_health.find(query, {'_id': 0}).sort('last_checked_at', -1).to_list(min(max(limit, 1), MAX_PAIRS))
    options = await get_settings(db)
    return [projection(row, now, options) for row in rows]


async def catalog(db, *, now=None):
    registry = profiles()
    health = await health_rows(db, limit=MAX_PAIRS, now=now)
    result = []
    registered = seed()['services'] + [{'id': identity, 'domains': row['domains']}
        for identity, row in registry.items() if row.get('policy') == 'AUTO_RU']
    options = await get_settings(db)
    for service in registered:
        row = registry.get(service['id'], {})
        matching = [h for h in health if h['service_id'] == service['id'] and h.get('profile_revision') == row.get('revision')]
        latest = max(matching, key=lambda r: r.get('last_checked_at', 0), default={})
        denied = sum(h['status'] in ('CONFIRMED_SERVICE_DENY', 'ADMIN_DENY') for h in matching)
        result.append({'id': service['id'], 'name': service['domains'][0], 'domains': service['domains'],
            'policy': row.get('policy', 'PINNED_RU'), 'profile': {'status': row.get('profile_status', 'UNVERIFIED'),
                'enabled': row.get('enabled') is True,
                'scenario_id': row.get('scenario_id'), 'revision': row.get('revision')},
            'health': {**{k: latest.get(k) for k in ('status', 'last_outcome', 'last_success_at', 'last_checked_at', 'confidence')},
                'status': latest.get('status', 'UNVERIFIED' if row.get('profile_status') != 'VERIFIED' else 'UNKNOWN'),
                'denied_pairs': denied, 'total_pairs': len(matching)},
            'auto_ru': {'mode': 'observe', 'eligible': row.get('policy') == 'AUTO_RU' and any(
                h.get('egress_role') == 'FOREIGN' and h.get('comparison_role') in ('RU', 'RESIDENTIAL_CONTROL')
                and h.get('status') == 'CONFIRMED_SERVICE_DENY'
                and len(h.get('denial_observations', [])) >= options['auto_ru_confirmations'] for h in matching)}})
    return result


async def overview(db, *, now=None):
    now = time.time() if now is None else now
    services = await catalog(db, now=now)
    workers = await db.pinned_ru_monitor_workers.find({}).sort('last_seen_at', -1).limit(1).to_list(1)
    worker = workers[0] if workers else {}
    options = await get_settings(db)
    alerts = [{'code': 'STALE_SERVICE_RESULT', 'severity': 'warning',
               **{k: h[k] for k in ('service_id', 'egress_id', 'expected_exit_ip')}}
              for h in await health_rows(db, limit=MAX_PAIRS, now=now) if h['stale_alert']]
    if options['browser_enabled'] and now-worker.get('last_seen_at', 0) > 180:
        alerts.append({'code': 'CENTRAL_BROWSER_WORKER_OFFLINE', 'severity': 'warning'})
    publisher = await db.pinned_ru_monitor_state.find_one({'_id': 'published_revision'}) or {}
    if publisher.get('last_error'):
        alerts.append({'code': 'SERVICE_HEALTH_PUBLICATION_PENDING', 'severity': 'warning'})
    return {'permissions': {'read': True, 'write': False}, 'settings': options,
        'worker': {'online': now-worker.get('last_seen_at', 0) <= 180,
                   'last_seen_at': worker.get('last_seen_at'), 'browser_version': worker.get('browser_version')},
        'alerts': alerts, 'counts': {'services': len(services),
            'verified_profiles': sum(s['profile']['status'] == 'VERIFIED' for s in services),
            'queued': await db.pinned_ru_probe_jobs.count_documents({'state': 'queued'}),
            'running': await db.pinned_ru_probe_jobs.count_documents({'state': 'running'})}, 'services': services}


async def change_settings(db, changes, actor, *, now=None):
    now = time.time() if now is None else now
    current = await get_settings(db)
    updated = validate_settings({**current, **changes})
    if updated['auto_ru_mode'] == 'enforce':
        # Current signed schema has mandatory rules only. A UI switch cannot
        # invent native capabilities or an operator-applied transport receipt.
        raise PolicyError('auto_ru_requires_signed_additional_rule_contract_and_applied_receipts')
    revision = await audit(db, 'settings_updated', actor, {'previous': current, 'settings': updated}, now=now)
    await db.pinned_ru_monitor_state.update_one({'_id': 'settings'},
        {'$set': {'settings': updated, 'revision': revision}}, upsert=True)
    return {'settings': updated, 'revision': revision, 'mandatory_policy_changed': False}


async def rollback_settings(db, revision, actor, reason, *, now=None):
    original = await db.pinned_ru_monitor_audit.find_one({'revision': revision, 'action': 'settings_updated'})
    if not original:
        raise PolicyError('monitor_revision_not_found')
    restored = await change_settings(db, original['detail']['settings'], actor, now=now)
    await audit(db, 'monitor_rollback', actor, {'restored_revision': revision,
        'new_revision': restored['revision'], 'reason': reason}, now=now)
    return {**restored, 'restored_revision': revision}


async def admin_pair(db, service_id, egress_id, exit_ip, denied, actor, reason, *, now=None):
    now = time.time() if now is None else now
    profile = profiles().get(service_id)
    node = await db.pinned_ru_egress_nodes.find_one({'_id': egress_id, 'approved': True})
    address = public_ip(exit_ip)
    if not profile or not node or address not in node['approved_exit_ips']:
        raise PolicyError('registered_exact_service_egress_pair_required')
    identity = {'service_id': service_id, 'scenario_id': profile['scenario_id'], 'profile_revision': profile['revision'],
                'egress_id': egress_id, 'expected_exit_ip': address}
    if not denied:
        await db.pinned_ru_service_health.update_many({'service_id': service_id, 'egress_id': egress_id,
            'expected_exit_ip': address}, {'$set': {'admin_denied': False}, '$inc': {'revision': 1}})
    await db.pinned_ru_service_health.update_one({'_id': pair_id(identity)}, {'$set': {
        **identity, 'admin_denied': denied, 'admin_reason': reason, 'admin_actor': str(actor)[:128],
        'admin_changed_at': now, 'profile_verified': profile['profile_status'] == 'VERIFIED'},
        '$inc': {'revision': 1}}, upsert=True)
    await routing_changed(db)
    revision = await audit(db, 'service_pair_admin_deny' if denied else 'service_pair_admin_release', actor,
        {'service_id': service_id, 'egress_id': egress_id, 'exit_ip': address, 'reason': reason}, now=now)
    return {'revision': revision, 'service_id': service_id, 'egress_id': egress_id,
            'exit_ip': address, 'admin_denied': denied, 'node_health_changed': False}


async def create_candidate(db, domain, reason, actor, service_id=None, *, now=None):
    now = time.time() if now is None else now
    domain = canonical_domain(domain)
    if service_id and service_id not in {s['id'] for s in seed()['services']} | set(profiles()):
        raise PolicyError('unknown_dependency_service_group')
    identity = hashlib.sha256(domain.encode()).hexdigest()
    await db.pinned_ru_monitor_candidates.update_one({'_id': identity}, {'$setOnInsert': {
        'id': identity, 'domain': domain, 'service_id': service_id, 'reason': reason,
        'status': 'CANDIDATE', 'created_at': now, 'created_by': str(actor)[:128],
        'evidence_verified': False}}, upsert=True)
    await audit(db, 'candidate_added', actor, {'id': identity, 'domain': domain,
        'service_id': service_id, 'reason': reason}, now=now)
    return {'id': identity, 'domain': domain, 'status': 'CANDIDATE', 'route_changed': False}


async def approve_dependency(db, candidate_id, actor, reason, *, now=None):
    row = await db.pinned_ru_monitor_candidates.find_one({'_id': candidate_id})
    if not row or not row.get('service_id'):
        raise PolicyError('bound_dependency_candidate_required')
    if row.get('evidence_verified') is not True or not row.get('evidence_sha256'):
        raise PolicyError('verified_dependency_evidence_required')
    # Approval never broadens the client's trusted classification behind its
    # back. A separately installed signed policy and gateway receipt must exist.
    enrollments = await db.pinned_ru_enrollments.find({'status': 'enabled'}).to_list(10000)
    from .policy import validate_policy
    ready = False
    for enrollment in enrollments:
        try:
            policy = validate_policy(enrollment['policy'])
            digest = hashlib.sha256(canonical_bytes(policy)).hexdigest()
            if row['domain'] not in policy['mandatory_domains']:
                continue
            receipts = [c.get('gateway_receipt', {}) for c in enrollment['countries'].values()]
            if receipts and all(r.get('source') == 'operator_verified' and r.get('policy_sha256') == digest
                    and r.get('applied_policy_version') == policy['policy_version']
                    and r.get('domain_restoration_verified') is True and r.get('old_connections_reset_at')
                    for r in receipts):
                ready = True
        except (KeyError, TypeError, ValueError):
            continue
    if not ready:
        raise PolicyError('dependency_requires_signed_policy_and_applied_gateway_receipt')
    revision = await audit(db, 'dependency_approved', actor, {'id': candidate_id,
        'domain': row['domain'], 'service_id': row['service_id'], 'reason': reason}, now=now)
    await db.pinned_ru_monitor_candidates.update_one({'_id': candidate_id}, {'$set': {
        'status': 'APPROVED', 'approved_by': str(actor)[:128], 'approved_at': time.time() if now is None else now,
        'approval_revision': revision}})
    return {'id': candidate_id, 'status': 'APPROVED', 'revision': revision,
            'mandatory_seed_changed': False, 'route_changed': False}
