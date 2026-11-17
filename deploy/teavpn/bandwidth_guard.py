#!/usr/bin/env python3
"""Conservative per-host transfer budget; never resets on a calendar boundary.

Counts physical interface RX + TX in overlapping hourly buckets for 31 days.
This is a local reserve, not a replacement for the provider's billing meter.
"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

WINDOW = 31 * 86400
CONFIG = Path('/etc/teavpn/bandwidth-budget.json')
STATE = Path('/var/lib/teavpn/bandwidth-budget.json')
LOCK = Path('/run/lock/teavpn-bandwidth-budget.lock')
SUSPENDED = Path('/var/lib/teavpn/bandwidth-suspended.json')


def advance(previous, counters, boot_id, now, limit, reserve=10):
    """Include pre-enrollment counters; counter resets cannot erase usage."""
    if (type(now) is not int or now < 0 or type(limit) is not int or limit <= 0
            or type(reserve) is not int or not 1 <= reserve <= 50
            or not isinstance(boot_id, str) or not boot_id
            or not counters or any(not re.fullmatch(r'[a-zA-Z0-9_.:-]{1,32}', k)
                or type(v) is not int or v < 0 for k, v in counters.items())):
        raise ValueError('Invalid bandwidth sample')
    if previous is None:
        previous = {'version': 1, 'boot_id': boot_id, 'sampled_at': now,
                    'counters': {}, 'buckets': {}, 'blocked': False}
    if (previous.get('version') != 1 or type(previous.get('sampled_at')) is not int
            or now < previous['sampled_at'] or set(previous.get('counters', {})) - set(counters)
            or not isinstance(previous.get('buckets'), dict)
            or type(previous.get('blocked')) is not bool):
        raise ValueError('Invalid or regressing bandwidth state')
    for key, value in previous['buckets'].items():
        if not key.isdecimal() or type(value) is not int or value < 0 or int(key) > now:
            raise ValueError('Invalid bandwidth history')
    before = previous['counters'] if previous['boot_id'] == boot_id else {}
    if any(type(v) is not int or v < 0 for v in before.values()):
        raise ValueError('Invalid previous bandwidth counters')
    delta = sum(value - before.get(name, 0) if value >= before.get(name, 0) else value
                for name, value in counters.items())
    # Attribute a late sample to the current bucket: a monitoring interruption
    # delays expiry and therefore cannot reduce the protected billing window.
    buckets = {key: value for key, value in previous['buckets'].items()
               if int(key) + 3600 > now - WINDOW}
    bucket = str(now // 3600 * 3600)
    buckets[bucket] = buckets.get(bucket, 0) + delta
    used = sum(buckets.values())
    threshold = limit * (100 - reserve) // 100
    # Retain a 10% hysteresis band after exhaustion.
    blocked = used >= threshold or (previous['blocked'] and used >= max(0, threshold-limit//10))
    return {'version': 1, 'boot_id': boot_id, 'sampled_at': now,
            'counters': counters, 'buckets': buckets, 'blocked': blocked,
            'used_bytes': used, 'limit_bytes': limit, 'stop_at_bytes': threshold,
            'accounting': 'rx_plus_tx_rolling_31_days'}


def atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temp = tempfile.mkstemp(prefix='.bandwidth-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream); stream.flush(); os.fsync(stream.fileno())
        os.replace(temp, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try: os.fsync(directory)
        finally: os.close(directory)
    finally:
        Path(temp).unlink(missing_ok=True)


def sample(config, initialize=False, persist=True):
    if not STATE.exists() and not initialize:
        raise ValueError('Bandwidth state missing; explicit initialization required')
    interfaces = config['interfaces']
    if (not isinstance(interfaces, list) or not interfaces or len(set(interfaces)) != len(interfaces)
            or any(not re.fullmatch(r'[a-zA-Z0-9_.:-]{1,32}', x) or x == 'lo' for x in interfaces)):
        raise ValueError('Explicit public interfaces required')
    counters = {}
    for interface in interfaces:
        for direction in ('rx', 'tx'):
            counters[interface+':'+direction] = int((Path('/sys/class/net') / interface / 'statistics' / (direction+'_bytes')).read_text())
    prior = json.loads(STATE.read_text()) if STATE.exists() else None
    result = advance(prior, counters, Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
                     int(time.time()), config['limit_bytes'], config.get('reserve_percent', 10))
    if persist:
        atomic(STATE, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('init', 'sample', 'check'))
    args = parser.parse_args()
    os.umask(0o077)
    config = json.loads(CONFIG.read_text())
    units = config.get('units', ['xray.service'])
    if (not isinstance(units, list) or not units or any(
            not re.fullmatch(r'(?:xray|teavpn-transit-[a-z0-9-]+)\.(?:service|socket)', unit) for unit in units)):
        raise ValueError('Only VPN services may be managed')
    if args.action == 'check':
        # ExecCondition inherits the VPN unit's read-only filesystem. Atomic
        # snapshots make an unlocked read safe; only the timer advances state.
        result = sample(config, persist=False)
        raise SystemExit(1 if result['blocked'] else 0)
    with LOCK.open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            result = sample(config, initialize=args.action == 'init')
        except Exception:
            if args.action != 'check':
                subprocess.run(['systemctl', 'stop', *units], check=True, timeout=40)
            raise
        blocked = result['blocked']
    if blocked and args.action != 'check':
        # SSH, MongoDB, HTTP, and management transports are deliberately excluded.
        if not SUSPENDED.exists():
            active = [unit for unit in units if subprocess.run(
                ['systemctl', 'is-active', '--quiet', unit], timeout=5).returncode == 0]
            atomic(SUSPENDED, active)
        subprocess.run(['systemctl', 'stop', *units], check=True, timeout=40)
    elif not blocked and args.action == 'sample' and SUSPENDED.exists():
        resume = json.loads(SUSPENDED.read_text())
        if not isinstance(resume, list) or not set(resume) <= set(units):
            raise ValueError('Invalid suspended VPN service list')
        if resume:
            subprocess.run(['systemctl', 'start', *resume], check=True, timeout=40)
        SUSPENDED.unlink()
    print(json.dumps({key: result[key] for key in ('sampled_at', 'used_bytes', 'limit_bytes', 'stop_at_bytes', 'blocked', 'accounting')}))
    # ExecCondition exit 1 prevents automatic or manual restarts while exhausted.
    if blocked and args.action == 'check':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
