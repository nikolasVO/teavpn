#!/usr/bin/env python3
"""Root-only RU pool measurement. Does not activate enrollment or issue keys.

Default: print a redacted proposed update. --apply is an explicit operator
action on a prepared test gateway. A systemd timer must only be installed after
reviewing actual endpoints and running the canary procedure.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import time

try:
    from pinned_ru.compiler import compile_gateway
    from pinned_ru.policy import NODE_INTERVAL, NODE_TIMEOUT, observe_node, service_groups
except ImportError:
    from services.pinned_ru.compiler import compile_gateway
    from services.pinned_ru.policy import NODE_INTERVAL, NODE_TIMEOUT, observe_node, service_groups


def read_root(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077 or info.st_size > 4000000:
            raise ValueError('Root-only regular manifest required')
        return json.load(stream)


def sample(role, probe, *, now=None):
    result = deepcopy(role)
    pool = result['pinned_ru']['egresses']
    settings = result['pinned_ru'].get('monitor', {})
    timeout = settings.get('timeout_seconds', NODE_TIMEOUT)
    threshold = settings.get('failure_threshold', 3)
    if type(timeout) is not int or not 1 <= timeout <= 30 or type(threshold) is not int or not 1 <= threshold <= 10:
        raise ValueError('Invalid monitor settings')
    def check(node):
        outbound = ({'protocol': 'freedom', 'settings': {}} if node['role'] == 'RU_LOCAL_EGRESS' else node['outbound'])
        try:
            receipt = probe(outbound, {'url': node['probe_url'], 'expected_egress_ips': node['approved_exit_ips']}, timeout_seconds=timeout)
            updated = observe_node(node, True, receipt['measured_exit_ip'], now, failure_threshold=threshold)
        except Exception:
            updated = observe_node(node, False, now=now, failure_threshold=threshold)
        health = updated['health']
        health['failure_threshold'] = threshold
        if health.get('consecutive_failures', 0) >= threshold:
            health['status'] = 'NODE_DOWN'
        return updated
    with ThreadPoolExecutor(max_workers=min(4, max(1, len(pool)))) as workers:
        result['pinned_ru']['egresses'] = list(workers.map(check, pool))
    manifest = result['pinned_ru']
    if manifest.get('country_failover') is True and manifest.get('routing_scope') == 'pinned_ru_split':
        try:
            from country_failover import decide
        except ImportError:
            from services.country_failover import decide
        foreign = manifest.get('foreign_egresses', [])
        def measure_foreign(node):
            try:
                receipt = probe(node['outbound'], {'url': node['probe_url'],
                    'expected_egress_ips': node['approved_exit_ips']}, timeout_seconds=timeout)
                return receipt['measured_exit_ip'] in node['approved_exit_ips']
            except Exception:
                return False
        with ThreadPoolExecutor(max_workers=min(4, max(1, len(foreign)))) as workers:
            samples = dict(zip([n['country_code'] for n in foreign], workers.map(measure_foreign, foreign)))
        previous = {n['country_code']: n.get('health', {}).get('country_failover', {}) for n in foreign}
        clock = time.time() if now is None else now
        states, _ = decide(previous, samples, clock)
        for node in foreign:
            state = states[node['country_code']]
            health = node.setdefault('health', {})
            health['country_failover'] = state
            health['status'] = 'UP' if state['available'] else 'NODE_DOWN'
            health['checked_at'] = clock
            health['last_success_at'] = state.get('last_success_at')
            health['consecutive_failures'] = 0 if state['available'] else threshold
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--role', default='/etc/teavpn/relay-role.json')
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--coordinate', action='store_true', help='Use the existing root Mongo operator credentials for shared assignments')
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise PermissionError('Root operator required')
    from pinned_ru_probe import probe_xray
    import node_control
    role = read_root(args.role)
    updated = sample(role, probe_xray)
    coordination = 'not_requested_read_only'
    if args.coordinate or args.apply:
        from pymongo import MongoClient
        from pymongo.errors import PyMongoError
        try:
            from pinned_ru.assignments import resolve
        except ImportError:
            from services.pinned_ru.assignments import resolve
        credentials = read_root('/etc/teavpn/mongo-operator.json')
        connection = MongoClient(credentials['uri'], serverSelectionTimeoutMS=3000, socketTimeoutMS=3000)
        try:
            assignments = updated['pinned_ru'].setdefault('assignments', {})
            groups = [s['id'] for s in service_groups(updated['pinned_ru']['policy'],
                       updated['pinned_ru'].get('approved_dependencies'))] + ['UNKNOWN']
            for profile in updated['pinned_ru']['profiles']:
                for group in groups:
                    name = profile['subscription_id'] + '|' + group
                    assignments[name] = resolve(connection[credentials['database']].pinned_ru_assignments,
                        updated['pinned_ru']['egresses'], profile['subscription_id'], group, now=time.time(),
                        local_id=updated['pinned_ru'].get('local_egress_id'), cached=assignments.get(name))
            coordination = 'shared_mongo'
        except PyMongoError:
            # The root-owned role is the trusted offline cache. Revalidate its
            # assignments against the measured, approved pool in the compiler;
            # never introduce a foreign exit to regain availability.
            updated['pinned_ru']['assignments'] = deepcopy(role['pinned_ru'].get('assignments', {}))
            coordination = 'mongo_unavailable_trusted_local_cache'
        finally:
            connection.close()
    summary = {'egresses': [{'id': n['id'], 'status': n.get('health', {}).get('status'),
        'failures': n.get('health', {}).get('consecutive_failures')} for n in updated['pinned_ru']['egresses']],
        'applied': False, 'interval_seconds': NODE_INTERVAL, 'sla_verified': False,
        'coordination': coordination}
    if args.apply:
        if Path(args.role) != node_control.RELAY_ROLE:
            raise ValueError('Apply accepts only the installed root role')
        with open('/run/lock/teavpn-node.lock', 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if read_root(args.role) != role:
                raise ValueError('Role changed during measurement')
            clients = read_root(node_control.MANIFEST)
            config = read_root(node_control.CONFIG)
            _, assignments = compile_gateway(config, updated['pinned_ru'], {c['uuid'] for c in node_control.active(clients)})
            updated['pinned_ru']['assignments'] = assignments
            node_control.atomic_json(node_control.RELAY_ROLE, updated)
            try:
                outcome = node_control.sync(clients)
                if not outcome.get('ready'):
                    raise ValueError('Strict gateway update did not complete')
            except Exception:
                # Both generations preserve RU/BLOCK. Never restore a legacy
                # manifest as an emergency availability fallback.
                node_control.atomic_json(node_control.RELAY_ROLE, role)
                raise
            summary.update(applied=True, old_connections_reset_at=time.time() if outcome.get('changed') else None)
    print(json.dumps(summary))


if __name__ == '__main__':
    os.umask(0o077)
    try:
        main()
    except Exception as error:
        print(json.dumps({'applied': False, 'error': type(error).__name__}))
        raise SystemExit(1)
