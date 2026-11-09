"""Deterministic failover restricted to the administrator's ordered route list.

This manager has no provider API and cannot discover, replace or create servers.
Only explicit route health (VPN handshake + transit) affects routing. TCP/TLS
checks and anonymous client reports alone never declare a route working.
"""
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import time


@dataclass(frozen=True)
class Selection:
    route_id: str | None
    state: dict
    reason: str
    changed: bool


def _epoch(value):
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00')).timestamp()
    except (ValueError, TypeError):
        return 0.0


def select_route(primary_id, fallback_ids, allow_failover, observations, state=None, *, now=None,
                 failure_threshold=2, recovery_seconds=30, base_backoff=5, max_backoff=300,
                 freshness_seconds=180, unavailable_route_ids=()):
    now = time.time() if now is None else float(now)
    permitted = [str(primary_id)] + ([str(key) for key in fallback_ids if str(key) != str(primary_id)] if allow_failover else [])
    permitted = list(dict.fromkeys(permitted))
    state = deepcopy(state or {})
    previous = state.get('active_route_id')
    routes = state.setdefault('routes', {})
    eligible = {}
    for route_id in permitted:
        item = routes.setdefault(route_id, {'failures': 0, 'retry_at': 0, 'healthy_since': None})
        observation = observations.get(route_id) or {}
        observed_at = _epoch(observation.get('observed_at'))
        fresh = 0 <= now - observed_at <= freshness_seconds
        status = observation.get('status') if fresh else 'unknown'
        if observation.get('scope') not in (None, 'route'):
            status = 'unknown'
        if observed_at > item.get('last_observed_at', 0) and fresh:
            item['last_observed_at'] = observed_at
            if status == 'unhealthy':
                item['failures'] += 1
                item['healthy_since'] = None
                item['retry_at'] = now + min(max_backoff, base_backoff * 2 ** min(item['failures'] - 1, 20))
            elif status == 'healthy':
                item['healthy_since'] = item.get('healthy_since') or observed_at
                # A success completes backoff. Primary recovery still has a hold-down.
                item['failures'] = 0
                item['retry_at'] = 0
        # Health collectors may already have counted independent repeated failures.
        confirmed_down = status == 'unhealthy' and (item['failures'] >= failure_threshold or observation.get('consecutive_failures', 0) >= failure_threshold)
        eligible[route_id] = not confirmed_down and now >= item.get('retry_at', 0)
        if status == 'unhealthy':
            # Do not issue a known failed route during failure confirmation/backoff.
            eligible[route_id] = False
        elif status == 'unknown' and item.get('failures', 0):
            # Stale samples do not turn a known down route back into a working one.
            eligible[route_id] = False
        if route_id in unavailable_route_ids:
            # Provisioning and maintenance are per-request gates, never failed
            # network samples persisted into the connection health state.
            eligible[route_id] = False
    primary = str(primary_id)
    selected = None
    if previous in permitted and previous != primary and eligible.get(previous):
        healthy_since = routes[primary].get('healthy_since')
        if eligible[primary] and healthy_since is not None and now - healthy_since >= recovery_seconds:
            selected, reason = primary, 'primary_recovered'
        else:
            selected, reason = previous, 'fallback_hold_down'
    elif eligible.get(primary):
        selected, reason = primary, 'primary'
    elif allow_failover:
        selected = next((route_id for route_id in permitted[1:] if eligible.get(route_id)), None)
        reason = 'permitted_fallback' if selected else 'no_permitted_route'
    else:
        reason = 'fallback_forbidden'
    state['active_route_id'] = selected
    state['updated_at'] = now
    # Remove remnants after an administrator withdraws a fallback authorization.
    state['routes'] = {key: value for key, value in routes.items() if key in permitted}
    return Selection(selected, state, reason, previous != selected)


async def choose_route(db, primary, fallbacks, context_key, *, now=None, unavailable_route_ids=()):
    moment = time.time() if now is None else (_epoch(now) if not isinstance(now, (float, int)) else float(now))
    permitted_fallbacks = [route for route in fallbacks if route.get('id') in primary.get('fallback_route_ids', [])]
    if not primary.get('auto_failover'):
        permitted_fallbacks = []
    routes = {route['id']: route for route in [primary] + permitted_fallbacks}
    key = hashlib.sha256(str(context_key).encode()).hexdigest()
    observations = {}
    for route_id in routes:
        observation = await db.vpn_infra_health.find_one({'scope': 'route', 'target_id': route_id}, {'_id': 0})
        if observation:
            observations[route_id] = observation
    # Optimistic revision protects state and event counters against parallel refreshes.
    for _ in range(3):
        document = await db.vpn_infra_connection_state.find_one({'id': key}, {'_id': 0})
        version = (document or {}).get('version', 0)
        selection = select_route(primary['id'], [route['id'] for route in permitted_fallbacks],
                                 primary.get('auto_failover', False), observations,
                                 (document or {}).get('state'), now=moment,
                                 unavailable_route_ids=set(unavailable_route_ids))
        replacement = {'id': key, 'version': version + 1, 'state': selection.state,
                       'updated_at': datetime.fromtimestamp(moment, timezone.utc).isoformat(),
                       'primary_route_id': primary['id'], 'reason': selection.reason}
        if document:
            result = await db.vpn_infra_connection_state.update_one({'id': key, 'version': version}, {'$set': replacement})
            if not result.matched_count:
                continue
        else:
            try:
                await db.vpn_infra_connection_state.insert_one(replacement)
            except Exception as exc:
                if type(exc).__name__ == 'DuplicateKeyError':
                    continue
                raise
        if selection.changed and selection.route_id and selection.route_id != primary['id']:
            await db.vpn_infra_events.insert_one({'kind': 'failover', 'primary_route_id': primary['id'],
                                                'route_id': selection.route_id, 'source': 'server',
                                                'observed_at': replacement['updated_at']})
        return routes.get(selection.route_id)
    # No unbounded retries or unapproved fallback when coordination is contested.
    return None
