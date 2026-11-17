"""Bound background retirement work so dead hosts cannot stall live issuance."""
from copy import deepcopy
import math


def due(nodes, state, now, selected='all'):
    if (state.get('schema_version') != 1 or not isinstance(state.get('hosts'), dict)
            or not isinstance(now, (int, float)) or not math.isfinite(now)):
        raise ValueError('Invalid retired node retry state')
    candidates = []
    for node in nodes:
        row = state['hosts'].get(node['host'], {})
        if (not isinstance(row, dict) or type(row.get('attempts', 0)) is not int
                or row.get('attempts', 0) < 0 or type(row.get('done', False)) is not bool
                or not isinstance(row.get('next_attempt_at', 0), (int, float))
                or not math.isfinite(row.get('next_attempt_at', 0))):
            raise ValueError('Invalid retired node retry record')
        if selected != 'all':
            if node['name'] == selected:
                return [node]
        elif not row.get('done') and row.get('next_attempt_at', 0) <= now:
            candidates.append((row.get('last_attempt_at', 0), node['name'], node))
    # At most one bounded SSH timeout per background pass. Old failures must
    # not keep newer retirement requests from receiving their first attempt.
    return [min(candidates, key=lambda item: item[:2])[2]] if candidates else []


def record(state, host, acknowledged, now):
    result = deepcopy(state)
    old = result['hosts'].get(host, {})
    attempts = min(1000, old.get('attempts', 0) + 1)
    result['hosts'][host] = {'done': bool(acknowledged), 'attempts': attempts,
        'last_attempt_at': now,
        'next_attempt_at': now + min(3600, 30 * 2 ** min(attempts - 1, 7))}
    return result
