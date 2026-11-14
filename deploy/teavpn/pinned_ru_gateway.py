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
import signal
import sys
import threading
import time

from pinned_ru_stats import DESCRIPTOR, private_json
from pinned_ru_runtime import apply, atomic_json, private_directory, process_identity, stop

INTERVAL_SECONDS = 15
MONITOR_STATUS = Path('/run/teavpn-pinned-ru-gateway-status.json')
MONITOR_GAP = Path('/run/teavpn-pinned-ru-gateway-gap.json')
OWNED_CGROUP = None


def record_status(directory, receipt, *, gap=False):
    targets = [MONITOR_STATUS]
    if gap:
        targets.append(MONITOR_GAP)
    if directory is not None:
        targets.append(directory/'status.json')
        if gap:
            targets.append(directory/'monitor-gap.json')
    for target in targets:
        try:
            atomic_json(target, receipt)
        except Exception as write_error:
            print(json.dumps({**receipt, 'status_write_error': type(write_error).__name__}),
                  file=sys.stderr, flush=True)


def failed(directory, error):
    receipt = {'ready': False, 'error': type(error).__name__, 'checked_at': time.time()}
    if directory is not None:
        try:
            stop(directory)
            receipt['route_closed'] = True
        except Exception as stop_error:
            receipt['route_closed'] = False
            receipt['stop_error'] = type(stop_error).__name__
    record_status(directory, receipt, gap=True)
    return receipt


def sync(clients, *, measure=False):
    return reconcile(clients, private_json(DESCRIPTOR), measure=measure)


def reconcile(clients, settings, *, measure=False):
    from pinned_ru.compiler import compile_gateway
    from pinned_ru.policy import service_groups
    from node_control import active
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
                from pinned_ru_probe import probe_xray
                from pinned_ru_monitor import sample
                manifest = sample({'pinned_ru': manifest}, probe_xray)['pinned_ru']
            coordination = 'trusted_local_cache'
            credentials = Path('/etc/teavpn/mongo-operator.json')
            if credentials.exists():
                from pymongo import MongoClient, timeout
                from pymongo.errors import PyMongoError
                from pinned_ru.assignments import resolve
                operator = private_json(credentials)
                connection = MongoClient(operator['uri'], serverSelectionTimeoutMS=3000, socketTimeoutMS=3000)
                try:
                    # One CSOT budget covers the whole profiles x groups batch.
                    with timeout(3):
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
                unchanged = (applied.get('generation') == generation
                    and applied.get('binary') == settings['binary']
                    and applied.get('binary_sha256') == settings['binary_sha256']
                    and state['command'][0] == settings['binary'] and current is not None
                    and current['started'] == state['started']
                    and current['command'] == [entry.encode() for entry in state['command']])
                if unchanged and OWNED_CGROUP is not None:
                    try:
                        unchanged = Path('/proc', str(state['pid']), 'cgroup').read_bytes() == OWNED_CGROUP
                    except FileNotFoundError:
                        unchanged = False
            outcome = {'changed': False} if unchanged else {
                **apply(directory, settings['binary'], settings['binary_sha256'], config), 'changed': True}
            receipt = {'ready': True, 'coordination': coordination, **outcome}
            atomic_json(directory/'status.json', receipt)
            return receipt
        except Exception as error:
            failed(directory, error)
            raise


def serve():
    global OWNED_CGROUP
    previous_group = OWNED_CGROUP
    OWNED_CGROUP = Path('/proc/self/cgroup').read_bytes() if Path('/proc/self/cgroup').exists() else None
    directory = None
    previous_handlers = {}
    stopping = threading.Event()
    def terminate(signum, frame):
        # Do not interrupt runtime.apply between Popen and its durable PID
        # receipt. Finish the transaction, then close that exact process.
        stopping.set()
    try:
        for sig in (signal.SIGTERM, signal.SIGINT):
            previous_handlers[sig] = signal.signal(sig, terminate)
        while not stopping.is_set():
            started = time.monotonic()
            try:
                settings = private_json(DESCRIPTOR)
                selected = private_directory(settings['directory'])
                if directory is not None and selected != directory:
                    stop(directory)
                directory = selected
                # reconcile reloads clients while holding the gateway lock.
                receipt = reconcile(None, settings, measure=True)
                record_status(directory, {**receipt, 'checked_at': time.time()})
                print(json.dumps(receipt), flush=True)
            except Exception as error:
                print(json.dumps(failed(directory, error)), file=sys.stderr, flush=True)
            remaining = INTERVAL_SECONDS - (time.monotonic() - started)
            if remaining > 0 and not stopping.is_set():
                stopping.wait(remaining)
    finally:
        try:
            if directory is not None:
                stop(directory)
            record_status(directory, {'ready': False, 'stopped': True,
                'route_closed': True, 'checked_at': time.time()})
        finally:
            OWNED_CGROUP = previous_group
            for sig, previous in previous_handlers.items():
                signal.signal(sig, previous)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--health', action='store_true')
    mode.add_argument('--serve', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    if args.serve:
        serve()
        return
    try:
        print(json.dumps(sync(private_json('/etc/teavpn/clients.json'), measure=args.health)))
    except Exception as error:
        print(json.dumps({'ready': False, 'error': type(error).__name__}))
        raise SystemExit(1)


if __name__ == '__main__':
    main()
