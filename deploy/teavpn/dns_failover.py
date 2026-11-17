#!/usr/bin/env python3
"""Standby watcher for Njalla's documented per-record DDNS endpoint."""
import fcntl
import ipaddress
import json
import os
import stat
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler

BASE = Path('/etc/teavpn')
CONFIG = BASE / 'dns-failover.json'
STATE = BASE / 'dns-failover-state.json'
ALLOWED = {'teavpn.cc', 'vpn-free.org'}


def private_json(path, default=None):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return default
    with os.fdopen(fd) as stream:
        info = os.fstat(stream.fileno())
        if info.st_uid or stat.S_IMODE(info.st_mode) != 0o600 or not stat.S_ISREG(info.st_mode):
            raise ValueError('Invalid private file permissions')
        return json.load(stream)


def save(path, document):
    fd, temporary = tempfile.mkstemp(prefix='.dns-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(document, stream); stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary): os.unlink(temporary)


def ready(address, node_id):
    address = str(ipaddress.IPv4Address(address))
    try:
        result = subprocess.run([
            '/usr/bin/curl', '-q', '--silent', '--fail', '--proxy', '', '--noproxy', '*',
            '--connect-timeout', '2', '--max-time', '4', '--max-filesize', '65536',
            '--proto', '=https', '--resolve', 'teavpn.cc:443:' + address,
            'https://teavpn.cc/api/ready'], capture_output=True, timeout=6)
        value = json.loads(result.stdout)
        return result.returncode == 0 and value.get('ok') is True and value.get('node_id') == node_id
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs): return None


def update(records, address):
    opener = build_opener(NoRedirect())
    for name, key in records.items():
        if name not in ALLOWED or not isinstance(key, str) or not key:
            raise ValueError('Invalid dynamic record')
        url = 'https://njal.la/update/?' + urlencode({'h': name, 'k': key, 'a': address, 'quiet': ''})
        with opener.open(url, timeout=8) as response:
            # Njalla documents an empty body on quiet success; printed errors
            # must never be recorded as a completed DNS switch.
            if response.status != 200 or response.read(65537).strip():
                raise RuntimeError('DDNS update rejected')


def main():
    os.umask(0o077)
    if os.geteuid() != 0: raise RuntimeError('Root required')
    with open('/run/lock/teavpn-dns-failover.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        config = private_json(CONFIG, {})
        if not config: return
        state = private_json(STATE, {})
        healthy = ready(config['primary_probe_ip'], 'ru-primary')
        state['successes'] = min(3, state.get('successes', 0) + 1) if healthy else 0
        state['failures'] = min(3, state.get('failures', 0) + 1) if not healthy else 0
        state['checked_at'] = int(time.time())
        save(STATE, state)
        if not config.get('enabled') or not config.get('records'): return
        target = 'primary' if state['successes'] >= 3 else 'standby' if state['failures'] >= 3 else None
        if not target or state.get('target') == target: return
        standby_ready = ready('127.0.0.1', config.get('standby_node_id', 'lv-standby'))
        current_ready = healthy if state.get('target') == 'primary' else standby_ready
        if time.time() - state.get('last_switch', 0) < 600 and current_ready: return
        if target == 'standby' and not standby_ready: return
        address = str(ipaddress.IPv4Address(config[target + '_ip']))
        update(config['records'], address)
        state.update(target=target, last_switch=int(time.time()))
        save(STATE, state)
        print('DNS target: ' + target)


if __name__ == '__main__':
    try: main()
    except Exception as error:
        # URLs contain per-record secrets and must never appear in a journal.
        print('DNS watcher: ' + type(error).__name__)
        raise SystemExit(1)
