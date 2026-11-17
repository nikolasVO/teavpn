#!/usr/bin/env python3
"""Local exit health and hysteresis; applies Xray balancer overrides only.

Each ingress verifies its own authenticated hops. No API, Mongo, customer
reports, notifications or configuration rewrites are needed for a failover.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import tempfile
import time

ROLE = Path('/etc/teavpn/relay-role.json')
EXPECTED = Path('/etc/teavpn/relay-expected-exits.json')
RUNTIME = Path('/run/teavpn-country-failover')
XRAY = '/usr/local/bin/xray'
INTERVAL = 10

try:
    from services.country_failover import decide
except ImportError:
    from country_failover import decide


def read_root_json(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor) as stream:
        info = os.fstat(stream.fileno())
        import stat
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0
                or info.st_mode & 0o022 or not 0 < info.st_size <= 2_000_000):
            raise ValueError('Untrusted country routing input')
        return json.load(stream)


def probe(port, expected):
    """A complete HTTPS response through VLESS must prove the approved exit IP."""
    addresses = []
    for destination in ('https://1.1.1.1/cdn-cgi/trace', 'https://www.cloudflare.com/cdn-cgi/trace') * 2:
        try:
            response = subprocess.run(['curl', '--disable', '--silent', '--show-error', '--fail',
                '--connect-timeout', '3', '--max-time', '4', '--socks5-hostname', '127.0.0.1:' + str(port),
                '--write-out', '\n%{http_code}', destination], capture_output=True, text=True, timeout=5)
            body, _, status = response.stdout.rpartition('\n')
            fields = dict(line.split('=', 1) for line in body.splitlines() if '=' in line)
            if response.returncode or status != '200' or fields.get('ip') not in expected:
                return False
            addresses.append(fields['ip'])
        except (OSError, subprocess.TimeoutExpired):
            return False
    return len(set(addresses)) == 1


class ExitProbes:
    def __init__(self, role, expected, directory):
        self.routes = {}
        self.countries = tuple(role['countries'])
        maintenance = role.get('country_failover_maintenance', [])
        inbounds, outbounds = [], []
        rules = []
        for country, hops in role['countries'].items():
            if not hops or not expected.get(country):
                raise ValueError('Each country needs approved exits')
            if country in maintenance:
                continue
            for index, hop in enumerate(hops):
                tag = 'tea-exit-' + country.lower() + '-' + str(index)
                with socket.socket() as listener:
                    listener.bind(('127.0.0.1', 0))
                    port = listener.getsockname()[1]
                inbound = tag + '-probe'
                inbounds.append({'listen': '127.0.0.1', 'port': port, 'tag': inbound,
                                 'protocol': 'socks', 'settings': {'auth': 'noauth', 'udp': False}})
                outbound = deepcopy(hop)
                if outbound.get('protocol') != 'vless':
                    raise ValueError('Authenticated exit required')
                outbound['tag'] = tag
                outbounds.append(outbound)
                rules.append({'type': 'field', 'inboundTag': [inbound], 'outboundTag': tag})
                self.routes[tag] = country, port
        config = {'log': {'loglevel': 'none'}, 'inbounds': inbounds,
                  'outbounds': [{'tag': 'block', 'protocol': 'blackhole'}] + outbounds,
                  'routing': {'rules': rules}}
        self.path = Path(directory) / 'probe.json'
        self.path.write_text(json.dumps(config))
        self.path.chmod(0o600)
        subprocess.run([XRAY, 'run', '-test', '-config', str(self.path)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
        self.child = subprocess.Popen([XRAY, 'run', '-config', str(self.path)],
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.expected = expected

    def collect(self):
        if self.child.poll() is not None:
            raise RuntimeError('Authenticated probe core stopped')
        def one(item):
            tag, (country, port) = item
            return tag, probe(port, self.expected[country])
        with ThreadPoolExecutor(max_workers=6) as workers:
            routes = dict(workers.map(one, self.routes.items()))
        countries = {country: any(routes[tag] for tag, (code, _) in self.routes.items() if code == country)
                     for country in self.countries}
        targets = {country: next((tag for tag, (code, _) in self.routes.items()
                                 if code == country and routes[tag]), None) for country in countries}
        # The first failed round does not revoke a recently verified hop. The
        # state machine confirms two failures before changing that preference.
        self.last_targets = getattr(self, 'last_targets', {})
        self.last_targets.update({country: tag for country, tag in targets.items() if tag})
        targets = {country: tag or self.last_targets.get(country) for country, tag in targets.items()}
        return countries, targets

    def close(self):
        self.child.terminate()
        try:
            self.child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.child.kill()
            self.child.wait()
        self.path.unlink(missing_ok=True)


def override(country, target, endpoint='127.0.0.1:10085'):
    result = subprocess.run([XRAY, 'api', 'bo', '-s', endpoint,
                             '-b', 'tea-country-' + country.lower(), target],
                            capture_output=True, timeout=5)
    if result.returncode:
        raise RuntimeError('Country override was not acknowledged')


def main():
    os.umask(0o077)
    RUNTIME.mkdir(mode=0o700, exist_ok=True)
    with (RUNTIME / 'worker.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        def stop(*_):
            raise SystemExit(0)
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        previous, observed, tester = {}, None, None
        with tempfile.TemporaryDirectory(prefix='probe-', dir=RUNTIME) as directory:
            try:
                while True:
                    started = time.monotonic()
                    role, expected = read_root_json(ROLE), read_root_json(EXPECTED)
                    if role.get('mode') != 'ingress' or role.get('country_failover') is not True:
                        raise ValueError('Explicit country failover enrollment required')
                    fingerprint = hashlib.sha256(json.dumps([role['countries'], expected,
                        role.get('country_failover_maintenance', [])], sort_keys=True).encode()).hexdigest()
                    if observed != fingerprint:
                        if tester:
                            tester.close()
                        tester = ExitProbes(role, expected, directory)
                        observed, previous = fingerprint, {}
                        if (RUNTIME / 'state.json').exists():
                            saved = read_root_json(RUNTIME / 'state.json')
                            if saved.get('fingerprint') == fingerprint and 0 <= time.time() - saved.get('checked_at', 0) <= 30:
                                previous = saved.get('countries', {})
                        time.sleep(.5)
                    samples, targets = tester.collect()
                    maintenance = role.get('country_failover_maintenance', [])
                    if not isinstance(maintenance, list) or not set(maintenance) <= set(samples):
                        raise ValueError('Invalid country maintenance policy')
                    state, choices = decide(previous, samples, time.time(), maintenance=maintenance)
                    for country, effective in choices.items():
                        override(country, targets.get(effective) or 'block')
                    temporary = RUNTIME / 'state.tmp'
                    temporary.write_text(json.dumps({'checked_at': time.time(), 'countries': state,
                                                     'fingerprint': fingerprint,
                                                     'source': 'authenticated_exit_probes'}))
                    os.replace(temporary, RUNTIME / 'state.json')
                    previous = state
                    # SIGTERM interrupts this bounded scheduling delay.
                    time.sleep(max(0, INTERVAL - (time.monotonic() - started)))
            finally:
                if tester:
                    tester.close()


if __name__ == '__main__':
    main()
