#!/usr/bin/env python3
"""Opt-in dedicated gateway: health, shared assignments and entitlement sync.

No legacy process/config is controlled here. The root descriptor is installed
only for a reviewed gateway. Missing/invalid strict state stops its own process;
it never substitutes a legacy/foreign default for mandatory destinations.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import time

from pinned_ru_stats import DESCRIPTOR, private_json
from pinned_ru_runtime import apply, atomic_json, private_directory, process_identity, stop


def sync(clients, *, measure=False):
    from pinned_ru.compiler import compile_gateway
    from pinned_ru.policy import service_groups
    from node_control import active
    settings = private_json(DESCRIPTOR)
    directory = private_directory(settings['directory'])
    with (directory/'gateway.lock').open('a') as lock:
        os.chmod(lock.name, 0o600)
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            if measure:
                clients = private_json('/etc/teavpn/clients.json')
            manifest = private_json(settings['manifest'])
            source = private_json(settings['base_config'])
            if measure:
                from infra_verify import probe_xray
                from pinned_ru_monitor import sample
                manifest = sample({'pinned_ru': manifest}, probe_xray)['pinned_ru']
            coordination = 'trusted_local_cache'
            credentials = Path('/etc/teavpn/mongo-operator.json')
            if credentials.exists():
                from pymongo import MongoClient
                from pymongo.errors import PyMongoError
                from pinned_ru.assignments import resolve
                operator = private_json(credentials)
                connection = MongoClient(operator['uri'], serverSelectionTimeoutMS=3000, socketTimeoutMS=3000)
                try:
                    assignments = manifest.setdefault('assignments', {})
                    groups = service_groups(manifest['policy'], manifest.get('approved_dependencies'))
                    for profile in manifest['profiles']:
                        for group in [g['id'] for g in groups]+['UNKNOWN']:
                            key = profile['subscription_id']+'|'+group
                            assignments[key] = resolve(connection[operator['database']].pinned_ru_assignments,
                                manifest['egresses'], profile['subscription_id'], group, now=time.time(),
                                local_id=manifest.get('local_egress_id'), cached=assignments.get(key))
                    coordination = 'shared_mongo'
                except PyMongoError:
                    # Every cached assignment is revalidated by the compiler.
                    coordination = 'mongo_unavailable_trusted_local_cache'
                finally:
                    connection.close()
            config, assignments = compile_gateway(source, manifest, {c['uuid'] for c in active(clients)})
            manifest['assignments'] = assignments
            atomic_json(Path(settings['manifest']), manifest)
            generation = hashlib.sha256(json.dumps(config, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
            application = directory/'application.json'
            unchanged = False
            if application.exists() and (directory/'process.json').exists():
                applied = private_json(application)
                state = private_json(directory/'process.json')
                current = process_identity(state['pid'])
                unchanged = (applied.get('generation') == generation and current is not None
                    and current['started'] == state['started']
                    and current['command'] == [entry.encode() for entry in state['command']])
            outcome = {'changed': False} if unchanged else {
                **apply(directory, settings['binary'], settings['binary_sha256'], config), 'changed': True}
            receipt = {'ready': True, 'coordination': coordination, **outcome}
            atomic_json(directory/'status.json', receipt)
            return receipt
        except Exception as error:
            stop(directory)
            atomic_json(directory/'status.json', {'ready': False, 'error': type(error).__name__, 'checked_at': time.time()})
            raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--health', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(sync(private_json('/etc/teavpn/clients.json'), measure=args.health)))
    except Exception as error:
        print(json.dumps({'ready': False, 'error': type(error).__name__}))
        raise SystemExit(1)
