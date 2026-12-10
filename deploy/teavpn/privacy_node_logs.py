#!/usr/bin/env python3
"""Stage a logging-only Xray change; never truncate or delete existing logs.

prepare CONFIG writes a root-only rollback copy, candidate and hash receipt.
activate STATE / rollback STATE must be run during an agreed maintenance window:
restarting Xray can interrupt current tunnels. No routing/quota/grant changes.
"""
import argparse
import fcntl
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile

LOG = {'access': 'none', 'error': 'none', 'loglevel': 'none', 'dnsLog': False}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def candidate(raw):
    config = json.loads(raw)
    config['log'] = LOG.copy()
    return (json.dumps(config, indent=2) + '\n').encode()


def run(args):
    result = subprocess.run(args, capture_output=True, timeout=30)
    if result.returncode:
        raise RuntimeError('Command failed: ' + args[0])


def prepare(config):
    config = Path(config)
    if not config.is_absolute() or config.is_symlink() or not config.is_file():
        raise ValueError('Expected absolute regular configuration path')
    raw = config.read_bytes()
    state = Path(tempfile.mkdtemp(prefix=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-'),
                                  dir='/var/backups/teavpn/privacy-node'))
    (state / 'previous.json').write_bytes(raw)
    (state / 'candidate.json').write_bytes(candidate(raw))
    run(['/usr/local/bin/xray', 'run', '-test', '-config', str(state / 'candidate.json')])
    metadata = {'config': str(config), 'previous_sha256': sha(raw),
                'candidate_sha256': sha((state / 'candidate.json').read_bytes())}
    (state / 'receipt.json').write_text(json.dumps(metadata, indent=2) + '\n')
    print(json.dumps({'prepared': True, 'state': str(state), **metadata}))


def install(config, raw):
    descriptor, temporary = tempfile.mkstemp(prefix='.privacy-', dir=config.parent)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, config)
    finally:
        Path(temporary).unlink(missing_ok=True)


def activate(state, rollback=False):
    state = Path(state)
    # Refuse symlinks, non-private state, and changed snapshots.
    for path in [state, *(state / name for name in ('receipt.json', 'previous.json', 'candidate.json'))]:
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077:
            raise ValueError('Expected root-owned private deployment state')
    metadata = json.loads((state / 'receipt.json').read_text())
    before, after = (state / 'previous.json').read_bytes(), (state / 'candidate.json').read_bytes()
    if sha(before) != metadata['previous_sha256'] or sha(after) != metadata['candidate_sha256'] or candidate(before) != after:
        raise ValueError('Snapshot mismatch or non-logging change')
    config = Path(metadata['config'])
    if not config.is_absolute() or config.is_symlink() or not config.is_file():
        raise ValueError('Configuration path changed')
    expected, target = (after, before) if rollback else (before, after)
    if config.read_bytes() != expected:
        raise ValueError('Configuration changed since preparation; refusing overwrite')
    run(['/usr/local/bin/xray', 'run', '-test', '-config', str(state / ('previous.json' if rollback else 'candidate.json'))])
    install(config, target)
    try:
        run(['systemctl', 'restart', 'xray'])
        run(['systemctl', 'is-active', '--quiet', 'xray'])
    except Exception:
        install(config, expected)
        run(['systemctl', 'restart', 'xray'])
        run(['systemctl', 'is-active', '--quiet', 'xray'])
        raise RuntimeError('Activation failed; previous running configuration restored') from None
    print(json.dumps({'active': not rollback, 'rolled_back': rollback, 'config_sha256': sha(target)}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['prepare', 'activate', 'rollback'])
    parser.add_argument('path')
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit('Run as root')
    os.umask(0o077)
    if args.action == 'prepare':
        Path('/var/backups/teavpn/privacy-node').mkdir(mode=0o700, parents=True, exist_ok=True)
        prepare(args.path)
    else:
        with open('/run/lock/teavpn-fleet-deploy.lock', 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            activate(args.path, rollback=args.action == 'rollback')
