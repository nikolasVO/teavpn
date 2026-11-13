"""Dedicated counters and bounded immutable receipts for controlled ingress stops.

Only an explicit ACK removes a receipt after the caller proves its counters
were persisted. Infrastructure counters remain live telemetry, never billable
receipts. Abrupt process death is reported as a gap, not lossless accounting.
"""
import fcntl
import hashlib
import heapq
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import time

DESCRIPTOR = Path('/etc/teavpn/pinned-ru-runtime.json')
MAX_SPOOL_FILES = 256
MAX_SPOOL_BYTES = 64_000_000
MAX_SNAPSHOT_BYTES = 4_000_000
MAX_BATCH_FILES = 16
MAX_BATCH_BYTES = 2_000_000
SPOOL_ID = re.compile(r'[0-9a-f]{40,64}')


def private_json(path, *, max_bytes=1000000):
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077 or info.st_size > max_bytes:
            raise ValueError('Private root runtime state required')
        return json.load(stream)


def _live_sample(settings, directory):
    from pinned_ru_runtime import process_identity, owns_listener
    binary = Path(settings['binary'])
    address = settings['stats_address']
    if not isinstance(address, str) or not re.fullmatch(r'127\.0\.0\.1:[0-9]{1,5}', address) or not 1 <= int(address.split(':')[1]) <= 65535:
        raise ValueError('Strict StatsService must be loopback only')
    state_path = directory/'process.json'
    if not state_path.exists():
        return None
    state = private_json(state_path)
    before = process_identity(state['pid'])
    expected = [entry.encode() for entry in state['command']]
    if not before or before['started'] != state['started'] or before['command'] != expected or expected[0] != os.fsencode(binary):
        return None
    info = binary.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022
            or hashlib.sha256(binary.read_bytes()).hexdigest() != settings['binary_sha256']):
        raise ValueError('Unreviewed strict runtime binary')
    if not owns_listener(before, '127.0.0.1', int(address.split(':')[1])):
        raise ValueError('Strict StatsService listener does not belong to the exact runtime process')
    result = subprocess.run([str(binary), 'api', 'statsquery', '-s', address],
                            check=True, capture_output=True, text=True, timeout=5)
    if (process_identity(state['pid']) != before or private_json(directory/'process.json') != state
            or not owns_listener(before, '127.0.0.1', int(address.split(':')[1]))):
        raise ValueError('Strict runtime changed while counters were sampled')
    boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    return {'generation': boot+':'+str(state['pid'])+':'+state['started'],
            'xray': json.loads(result.stdout), 'sampled_ns': time.time_ns(),
            'billable': state.get('billable', settings.get('accounting') == 'ingress')}


def _spool(directory, *, create=False):
    from pinned_ru_runtime import private_directory
    directory = private_directory(directory)
    spool = directory/'stats-spool'
    if not spool.exists():
        if not create:
            return None
        spool.mkdir(mode=0o700)
        descriptor = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    return private_directory(spool)


def _spool_lock(spool, exclusive):
    descriptor = os.open(spool/'.lock', os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW, 0o600)
    info = os.fstat(descriptor)
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or stat.S_IMODE(info.st_mode) != 0o600:
        os.close(descriptor)
        raise ValueError('Private spool lock required')
    fcntl.flock(descriptor, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
    return os.fdopen(descriptor, 'r+')


def _validate_snapshot(value, identity):
    if (not isinstance(value, dict) or value.get('spool_id') != identity
            or set(value) != {'generation', 'xray', 'sampled_ns', 'billable', 'spool_id'}
            or not SPOOL_ID.fullmatch(identity) or not isinstance(value.get('generation'), str)
            or not re.fullmatch(r'[0-9a-f-]{36}:[1-9][0-9]*:[0-9]+', value['generation'])
            or type(value.get('sampled_ns')) is not int or value['sampled_ns'] < 1
            or type(value.get('billable')) is not bool or not isinstance(value.get('xray'), dict)):
        raise ValueError('Invalid strict counter snapshot')
    canonical = json.dumps({key: value[key] for key in ('generation', 'xray', 'sampled_ns', 'billable')},
                           sort_keys=True, separators=(',', ':')).encode()
    if hashlib.sha256(canonical).hexdigest() != identity:
        raise ValueError('Strict counter receipt checksum mismatch')
    return value


def drained(directory):
    spool = _spool(directory)
    if spool is None:
        return []
    with _spool_lock(spool, False):
        paths = sorted(spool.glob('*.json'))
        if len(paths) > MAX_SPOOL_FILES or sum(path.lstat().st_size for path in paths) > MAX_SPOOL_BYTES:
            raise ValueError('Strict counter spool exceeds its bounds')
        oldest = []
        for index, path in enumerate(paths):
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600:
                raise ValueError('Private regular counter snapshot required')
            row = _validate_snapshot(private_json(path, max_bytes=MAX_SNAPSHOT_BYTES), path.stem)
            entry = (-row['sampled_ns'], index, row, info.st_size)
            if len(oldest) < MAX_BATCH_FILES:
                heapq.heappush(oldest, entry)
            elif row['sampled_ns'] < -oldest[0][0]:
                heapq.heapreplace(oldest, entry)
        result, size = [], 0
        for _, _, row, receipt_size in sorted(oldest, key=lambda entry: -entry[0]):
            if result and size + receipt_size > MAX_BATCH_BYTES:
                break
            result.append(row)
            size += receipt_size
        return result


def persist_snapshot(directory, snapshot):
    """Durable, immutable counter receipt written before a controlled stop.

    Identity includes sampled_ns so ACK of an earlier receipt cannot unlink a
    later snapshot of the same generation. Mongo ingestion remains cumulative.
    """
    from pinned_ru_runtime import atomic_json
    spool = _spool(directory, create=True)
    value = {key: snapshot[key] for key in ('generation', 'xray', 'sampled_ns', 'billable')}
    canonical = json.dumps(value, sort_keys=True, separators=(',', ':')).encode()
    identity = hashlib.sha256(canonical).hexdigest()
    value['spool_id'] = identity
    _validate_snapshot(value, identity)
    serialized_size = len(json.dumps(value, separators=(',', ':')).encode())
    if serialized_size > MAX_SNAPSHOT_BYTES:
        raise ValueError('Strict counter snapshot is too large')
    with _spool_lock(spool, True):
        path = spool/(identity+'.json')
        if path.exists():
            if private_json(path, max_bytes=MAX_SNAPSHOT_BYTES) != value:
                raise ValueError('Strict counter receipt identity changed')
            return identity
        paths = list(spool.glob('*.json'))
        if len(paths) >= MAX_SPOOL_FILES or sum(item.lstat().st_size for item in paths)+serialized_size > MAX_SPOOL_BYTES:
            raise ValueError('Strict counter spool is full; receipt not discarded')
        atomic_json(path, value)
    return identity


def drain_before_stop(directory, state):
    """Read the exact still-live process and fsync its last measured counters."""
    if state.get('billable') is not True:
        return None
    binary = state['command'][0]
    config_path = Path(state['command'][-1])
    if config_path.parent != directory:
        raise ValueError('Counter source is outside the private runtime')
    config = private_json(config_path, max_bytes=MAX_SNAPSHOT_BYTES)
    api_tag = config.get('api', {}).get('tag')
    candidates = [inbound for inbound in config.get('inbounds', []) if inbound.get('protocol') == 'dokodemo-door'
                  and inbound.get('listen') == '127.0.0.1'
                  and {'type': 'field', 'inboundTag': [inbound.get('tag')], 'outboundTag': api_tag}
                      in config.get('routing', {}).get('rules', [])]
    if len(candidates) != 1:
        raise ValueError('Controlled stop needs the exact StatsService socket')
    application = private_json(directory/'application.json')
    settings = {'binary': binary, 'binary_sha256': application['binary_sha256'],
                'stats_address': '127.0.0.1:'+str(candidates[0]['port']),
                'accounting': 'ingress' if state.get('billable') else 'infrastructure'}
    snapshot = _live_sample(settings, directory)
    if snapshot is None:
        return None
    return persist_snapshot(directory, snapshot)


def ack(identities):
    """Root-only ACK after Mongo proof; never choose a path from an ID."""
    if os.geteuid() != 0 or not isinstance(identities, list) or len(identities) > MAX_SPOOL_FILES:
        raise ValueError('Bounded root counter ACK required')
    if any(not isinstance(identity, str) or not SPOOL_ID.fullmatch(identity) for identity in identities):
        raise ValueError('Invalid counter receipt ID')
    if len(set(identities)) != len(identities):
        raise ValueError('Duplicate counter receipt ACK')
    if not DESCRIPTOR.exists():
        return {'acked': 0}
    settings = private_json(DESCRIPTOR)
    spool = _spool(Path(settings['directory']))
    if spool is None:
        return {'acked': 0}
    removed = 0
    with _spool_lock(spool, True):
        for identity in identities:
            path = spool/(identity+'.json')
            if not path.exists():
                continue
            _validate_snapshot(private_json(path, max_bytes=MAX_SNAPSHOT_BYTES), identity)
            path.unlink()
            removed += 1
        descriptor = os.open(spool, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    return {'acked': removed}


def sample():
    if not DESCRIPTOR.exists():
        return None
    from pinned_ru_runtime import private_directory, manager_lock
    settings = private_json(DESCRIPTOR)
    directory = private_directory(settings['directory'])
    # Order is manager -> spool, matching controlled restart. A snapshot's NS
    # watermark must never be assigned after a newer final receipt was written.
    with manager_lock(directory, False):
        receipts = drained(directory)
        current = _live_sample(settings, directory)
        result = {**current} if current else {'running': False}
        result['drained'] = receipts
        gap_path = directory/'accounting-gap.json'
        if gap_path.exists():
            result['accounting_gap'] = private_json(gap_path)
        return result
