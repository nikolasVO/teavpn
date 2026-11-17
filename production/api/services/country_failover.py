"""Country preference and authenticated foreign exit reserves.

The inbound identity (and billing owner) never changes. These groups are used
only after Russian domain rules, on the infrastructure's encrypted exit hops.
"""
from copy import deepcopy
import re


def install(config, groups, *, prefix='tea-country-', maintenance=()):
    result = deepcopy(config)
    if not groups or any(not re.fullmatch(r'[A-Z]{2}', code) or not tags
                         for code, tags in groups.items()):
        raise ValueError('Explicit nonempty country groups required')
    if not isinstance(maintenance, (list, tuple)) or not set(maintenance) <= set(groups):
        raise ValueError('Maintenance must name approved countries')
    tags = [tag for group in groups.values() for tag in group]
    existing = {row['tag']: row for row in result.get('outbounds', [])}
    if (len(tags) != len(set(tags)) or any(existing.get(tag, {}).get('protocol') != 'vless' for tag in tags)
            or existing.get('block', {}).get('protocol') != 'blackhole'):
        raise ValueError('Only distinct authenticated exits may be selected')
    routing = result.setdefault('routing', {})
    names = {prefix + code.lower() for code in groups}
    excluded = {tag for country, group in groups.items() if country in maintenance for tag in group}
    balancers = [row for row in routing.get('balancers', []) if row['tag'] not in names]
    for row in balancers:
        if excluded.intersection(row.get('selector', [])):
            remaining = [tag for tag in row['selector'] if tag not in excluded]
            row['selector'] = remaining or [row['tag'] + '-maintenance']
            if row.get('fallbackTag') in excluded:
                row['fallbackTag'] = remaining[0] if remaining else 'block'
    loops = []
    for code, preferred in groups.items():
        name = prefix + code.lower()
        reserve = [tag for country, group in groups.items()
                   if country != code and country not in maintenance for tag in group]
        fallback = 'block'
        if reserve:
            fallback = name + '-fallback'
            if fallback in existing:
                raise ValueError('Reserved country fallback tag collision')
            result['outbounds'].append({'tag': fallback, 'protocol': 'loopback',
                                       'settings': {'inboundTag': fallback}})
            loops.append({'type': 'field', 'inboundTag': [fallback], 'balancerTag': name + '-reserve'})
            balancers.append({'tag': name + '-reserve', 'selector': reserve,
                              'fallbackTag': 'block', 'strategy': {'type': 'leastPing'}})
        balancers.append({'tag': name,
                          'selector': [name + '-maintenance'] if code in maintenance else list(preferred),
                          'fallbackTag': fallback,
                          'strategy': {'type': 'leastPing'}})
    # Private-target blocks retain precedence over loopback re-entry.
    rules = routing.get('rules', [])
    guards = [row for row in rules if row.get('outboundTag') == 'api'
              or row.get('outboundTag') == 'block' and 'ip' in row]
    routing['rules'] = guards + loops + [row for row in rules if row not in guards]
    routing['balancers'] = balancers
    result.pop('observatory', None)
    previous = result.get('burstObservatory', {}).get('subjectSelector', [])
    result['burstObservatory'] = {'subjectSelector': list(dict.fromkeys(previous + tags)),
        'pingConfig': {'destination': 'https://1.1.1.1/cdn-cgi/trace',
                       'interval': '10s', 'sampling': 3, 'timeout': '4s'}}
    return result


RECOVERY_SECONDS = 60


def decide(previous, samples, now, *, maintenance=()):
    """Two failures in six fresh rounds quarantine; 60 clean seconds recover."""
    states = {}
    for country, good in samples.items():
        old = previous.get(country, {})
        history = [(at, ok) for at, ok in old.get('history', [])
                   if now - 90 <= at < now][-5:] + [(now, good)]
        failures = sum(not ok for _, ok in history)
        denied = old.get('quarantined', False) or failures >= 2
        since = old.get('healthy_since') if good else None
        if good and (not isinstance(since, (int, float)) or not 0 <= now - since <= 300):
            since = now
        if denied and good and failures == 0 and now - since >= RECOVERY_SECONDS:
            denied = False
        last_success = now if good else old.get('last_success_at')
        recent_success = isinstance(last_success, (int, float)) and 0 <= now - last_success <= 25
        states[country] = {'history': history, 'quarantined': denied,
                           'healthy_since': since, 'last_success_at': last_success,
                           'last_failure_at': now if not good else old.get('last_failure_at'),
                           'maintenance': country in maintenance,
                           'available': country not in maintenance and not denied and (good or recent_success)}
    choices = {}
    for preferred in samples:
        old_choice = previous.get(preferred, {}).get('effective_country')
        order = list(dict.fromkeys([preferred, old_choice] + list(samples)))
        choices[preferred] = next((code for code in order if code in states and states[code]['available']), None)
        states[preferred]['effective_country'] = choices[preferred]
    return states, choices
