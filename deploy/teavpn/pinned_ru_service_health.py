#!/usr/bin/env python3
"""Trusted root-controller snapshots into the dedicated gateway only.

No Mongo/SSH credential or browser payload is accepted from the API caller.
Node health, signed domains, entitlements, transport and legacy Xray are intact.
"""
from copy import deepcopy
import fcntl
import hashlib
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import time

from pinned_ru_runtime import atomic_json, private_directory, process_identity, stop
from pinned_ru_stats import DESCRIPTOR, private_json
from pinned_ru.policy import canonical_bytes, public_ip, service_groups
from pinned_ru.compiler import compile_gateway

SOURCE = 'central-service-monitor-v1'
UNIT = 'teavpn-pinned-ru-gateway.service'
CGROUP = '0::/system.slice/'+UNIT+'\n'


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def validate(snapshot, now):
    if (not isinstance(snapshot, dict) or set(snapshot) != {'schema_version', 'revision', 'generated_at', 'pairs'}
            or snapshot['schema_version'] != 1 or type(snapshot['revision']) is not int
            or snapshot['revision'] < 1 or not finite(snapshot['generated_at'])
            or not now-120 <= snapshot['generated_at'] <= now+5
            or not isinstance(snapshot['pairs'], list) or len(snapshot['pairs']) > 2000):
        raise ValueError('Invalid trusted service-health snapshot')
    identities = set()
    for row in snapshot['pairs']:
        if not isinstance(row, dict) or set(row) != {'service_id', 'egress_id', 'exit_ip', 'status', 'deny_until', 'checked_at'}:
            raise ValueError('Invalid exact-IP service-health pair')
        for name in ('service_id', 'egress_id'):
            if not isinstance(row[name], str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}', row[name]):
                raise ValueError('Invalid service-health identifier')
        if row['exit_ip'] != public_ip(row['exit_ip']):
            raise ValueError('Noncanonical service-health IP')
        identity = (row['service_id'], row['egress_id'], row['exit_ip'])
        if identity in identities:
            raise ValueError('Duplicate service-health pair')
        identities.add(identity)
        if (row['status'] not in ('CONFIRMED_SERVICE_DENY', 'ADMIN_DENY', 'UNKNOWN')
                or not finite(row['checked_at']) or not 0 <= row['checked_at'] <= now+5
                or not finite(row['deny_until']) or not 0 <= row['deny_until'] <= now+86400):
            raise ValueError('Invalid service-health state or lifetime')
    return snapshot


def overlay(manifest, snapshot, now):
    updated = deepcopy(manifest)
    allowed = {g['id'] for g in service_groups(manifest['policy'], manifest.get('approved_dependencies'))}
    for node in updated['egresses']:
        services = node.setdefault('services', {})
        for service_id in list(services):
            if services[service_id].get('source') == SOURCE:
                del services[service_id]
        for row in snapshot['pairs']:
            if row['egress_id'] != node['id'] or row['service_id'] not in allowed:
                continue
            if (row['exit_ip'] != node.get('observed_exit_ip')
                    or row['exit_ip'] not in node.get('approved_exit_ips', [])):
                continue
            existing = services.get(row['service_id'], {})
            if existing.get('status') == 'ADMIN_DENY' and existing.get('source') != SOURCE:
                continue
            if row['status'] == 'ADMIN_DENY' or (row['status'] == 'CONFIRMED_SERVICE_DENY' and row['deny_until'] > now):
                services[row['service_id']] = {key: row[key] for key in ('status', 'deny_until', 'checked_at')}
                services[row['service_id']].update(exit_ip=row['exit_ip'], source=SOURCE)
    return updated


def export_from_mongo(db, now=None):
    """Root-only authoritative read; caller supplies no health data."""
    now = time.time() if now is None else now
    publication = db.pinned_ru_monitor_state.find_one({'_id': 'routing_revision'}) or {}
    if not publication.get('revision'):
        return None
    pairs = publication.get('pairs')
    if hashlib.sha256(canonical_bytes(pairs)).hexdigest() != publication.get('sha256'):
        raise ValueError('Service-health publication digest mismatch')
    return validate({'schema_version': 1, 'revision': publication['revision'],
                     'generated_at': now, 'pairs': pairs}, now)


def _proof(settings):
    from node_control import active
    directory = private_directory(settings['directory'])
    with (directory/'gateway.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        manifest = private_json(settings['manifest'])
        config, _ = compile_gateway(private_json(settings['base_config']), manifest,
            {c['uuid'] for c in active(private_json('/etc/teavpn/clients.json'))})
        expected = hashlib.sha256(canonical_bytes(config)).hexdigest()
        applied = private_json(directory/'application.json')
        state = private_json(directory/'process.json')
        identity = process_identity(state['pid'])
        binary = Path(settings['binary'])
        info = binary.lstat()
        executable = Path('/proc', str(state['pid']), 'exe').stat()
        if (not identity or identity['started'] != state['started']
                or identity['command'] != [s.encode() for s in state['command']]
                or not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022
                or (info.st_dev, info.st_ino) != (executable.st_dev, executable.st_ino)
                or hashlib.sha256(binary.read_bytes()).hexdigest() != settings['binary_sha256']
                or applied.get('binary') != settings['binary']
                or applied.get('binary_sha256') != settings['binary_sha256']
                or applied['generation'] != expected
                or state['command'] != [settings['binary'], 'run', '-config', str(directory/('config-'+expected+'.json'))]
                or CGROUP not in Path('/proc', str(state['pid']), 'cgroup').read_text()):
            raise ValueError('Dedicated service-health application is not ready')
        return {'ready': True, 'generation': expected,
                'old_connections_reset_at': applied.get('old_connections_reset_at')}


def apply(snapshot, *, descriptor=DESCRIPTOR, restart=None, now=None):
    now = time.time() if now is None else now
    validate(snapshot, now)
    if not Path(descriptor).exists():
        return {'ready': True, 'configured': False}
    settings = private_json(descriptor)
    directory = private_directory(settings['directory'])
    receipt_path = directory/'service-health-state.json'
    digest = hashlib.sha256(canonical_bytes({'revision': snapshot['revision'], 'pairs': snapshot['pairs']})).hexdigest()
    from node_control import active
    with (directory/'gateway.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        previous = private_json(receipt_path) if receipt_path.exists() else {}
        if snapshot['revision'] < previous.get('revision', 0):
            raise ValueError('Stale service-health revision')
        if snapshot['revision'] == previous.get('revision') and digest != previous.get('sha256'):
            raise ValueError('Conflicting service-health revision')
        manifest = private_json(settings['manifest'])
        updated = overlay(manifest, snapshot, now)
        config, _ = compile_gateway(private_json(settings['base_config']), updated,
            {c['uuid'] for c in active(private_json('/etc/teavpn/clients.json'))})
        expected = hashlib.sha256(canonical_bytes(config)).hexdigest()
        applied = private_json(directory/'application.json') if (directory/'application.json').exists() else {}
        changed = applied.get('generation') != expected
        started = time.monotonic()
        atomic_json(Path(settings['manifest']), updated)
        reset_at = previous.get('old_connections_reset_at')
        reset_elapsed = previous.get('reset_elapsed_seconds')
        if changed:
            # Close the exact old process before waiting on the unit's graceful
            # supervisor shutdown. gateway->manager is the established order;
            # no daemon reconcile can reopen the old generation in this gap.
            reset_at = stop(directory) or time.time()
            reset_elapsed = time.monotonic()-started
        atomic_json(receipt_path, {'revision': snapshot['revision'], 'sha256': digest, 'accepted_at': now,
            'old_connections_reset_at': reset_at, 'reset_elapsed_seconds': reset_elapsed})
    # Never spawn the managed core in the controller's cgroup. A full restart
    # closes its exact old sessions after a durable final-counter snapshot.
    if changed:
        if restart is None:
            restart = lambda: subprocess.run(['systemctl', 'restart', UNIT], capture_output=True, timeout=45, check=True)
        restart()
    deadline = time.monotonic()+10
    while True:
        try:
            proof = _proof(settings)
            return {**proof, 'configured': True, 'changed': changed, 'revision': snapshot['revision'],
                    'old_connections_reset_at': reset_at or proof.get('old_connections_reset_at'),
                    'reset_elapsed_seconds': reset_elapsed}
        except (ValueError, FileNotFoundError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(.1)
