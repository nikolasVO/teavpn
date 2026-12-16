"""Opt-in retention policy. No new TTL index or legacy deletion by default.

Each enabled policy requires explicit reviewed durations. BSON retention_at is a
terminal timestamp for VPN sessions, expiry for tap sessions, and last server
write for events/counters. Backups and other collections are outside this policy.
"""
import os
from pymongo.errors import OperationFailure

FIELD = 'retention_at'
INDEX = FIELD + '_ttl'
POLICIES = {
    'vpn_sessions': 'TEAVPN_TTL_SESSION_DAYS',
    'brew_tap_sessions': 'TEAVPN_TTL_SESSION_DAYS',
    'brew_events': 'TEAVPN_TTL_EVENT_DAYS',
    'xray_traffic_daily': 'TEAVPN_TTL_COUNTER_DAYS',
    'node_traffic_daily': 'TEAVPN_TTL_COUNTER_DAYS',
}


def ttl_seconds():
    enabled = os.environ.get('TEAVPN_RETENTION_POLICY_ENABLED', 'false').strip().lower()
    if enabled not in ('true', 'false'):
        raise ValueError('TEAVPN_RETENTION_POLICY_ENABLED must be true or false')
    if enabled == 'false':
        return {}
    result = {}
    for collection, name in POLICIES.items():
        raw = os.environ.get(name, '')
        if not raw.isdecimal() or not 1 <= int(raw) <= 3650:
            raise ValueError(name + ' requires an explicit reviewed 1..3650 day duration')
        result[collection] = int(raw) * 86400
    return result


def index_options(collection, seconds):
    options = {'expireAfterSeconds': seconds, 'name': INDEX}
    if collection == 'vpn_sessions':
        options['partialFilterExpression'] = {'status': {'$in': [
            'disconnected', 'force_disconnected', 'stale_disconnected']}}
    return options


async def ensure_indexes(db):
    durations = ttl_seconds()
    existing = {name: (await db[name].index_information()).get(INDEX) for name in POLICIES}
    # Validate all existing indexes before creating any. A disabled env flag does
    # not disable Mongo's existing TTL monitor, so do not silently claim it does.
    for collection, index in existing.items():
        if not durations:
            if index is not None:
                raise RuntimeError('Retention index exists while policy is disabled: ' + collection)
            continue
        options = index_options(collection, durations[collection])
        if index is not None and (index.get('key') != [(FIELD, 1)] or
                index.get('expireAfterSeconds') != options['expireAfterSeconds'] or
                index.get('partialFilterExpression') != options.get('partialFilterExpression')):
            raise RuntimeError('Retention policy/index drift requires a reviewed migration: ' + collection)
    for collection, seconds in durations.items():
        if existing[collection] is not None:
            continue
        # No collMod or legacy backfill: both can cause irreversible deletion.
        try:
            await db[collection].create_index(FIELD, **index_options(collection, seconds))
        except OperationFailure:
            raise RuntimeError('Retention index creation failed; no automatic policy rewrite') from None
    return {'enabled': bool(durations), 'ttl_seconds': durations}
