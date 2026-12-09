"""Opt-in real-core failover/recovery; loopback listeners and disposable UUIDs only.

Run from the repository root with --xray pointing to a trusted local Xray binary.
No live VPN configuration, credentials, interfaces or firewall rules are changed.
"""
import argparse
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'api'))
from services.vpn_resilience import compile_config


def port():
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        return listener.getsockname()[1]


def run(binary):
    children = []
    with tempfile.TemporaryDirectory(prefix='teavpn-resilience-') as folder:
        directory = Path(folder)
        def start(name, config):
            path = directory / (name + '.json')
            path.write_text(json.dumps(config))
            path.chmod(0o600)
            tested = subprocess.run([binary, 'run', '-test', '-config', str(path)], capture_output=True, timeout=10)
            if tested.returncode:
                raise RuntimeError('Xray rejected ' + name + ': ' + tested.stdout.decode(errors='replace')[-1500:])
            child = subprocess.Popen([binary, 'run', '-config', str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            children.append(child)
            return child
        def hop(name):
            identity, number = str(uuid.uuid4()), port()
            config = {'log': {'loglevel': 'warning', 'access': str(directory / (name + '.access'))},
                'inbounds': [{'tag': name, 'listen': '127.0.0.1', 'port': number, 'protocol': 'vless',
                    'settings': {'decryption': 'none', 'clients': [{'id': identity}]}}],
                'outbounds': [{'tag': 'internet', 'protocol': 'freedom'}]}
            child = start(name, config)
            route = {'tag': name, 'protocol': 'vless', 'settings': {'vnext': [{'address': '127.0.0.1', 'port': number,
                'users': [{'id': identity, 'encryption': 'none'}]}]}, 'streamSettings': {'network': 'tcp', 'security': 'none'}}
            return child, config, route
        primary, primary_config, ru = hop('primary')
        _, _, foreign = hop('foreign')
        number = port()
        spec = {'version': 1, 'ru_routes': [ru], 'foreign_routes': [foreign], 'blocked_domains': ['example.com']}
        config = compile_config({'inbounds': [{'tag': 'client', 'listen': '127.0.0.1', 'port': number,
            'protocol': 'socks', 'settings': {'auth': 'noauth', 'udp': False}}]}, spec)
        config.pop('teavpn', None)
        config['observatory']['probeInterval'] = '1s'
        def request(url):
            value = subprocess.run(['curl', '--disable', '--silent', '--show-error', '--fail',
                '--socks5-hostname', '127.0.0.1:' + str(number), '--connect-timeout', '2', '--max-time', '4',
                '--output', '/dev/null', '--write-out', '%{http_code}', url], capture_output=True, text=True, timeout=6)
            return value.returncode == 0, value.stdout
        def eventually(url, success):
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                result = request(url)
                if result[0] is success:
                    return result
                time.sleep(.5)
            raise RuntimeError('Expected reachability=' + str(success) + ' for ' + url)
        try:
            start('client', config)
            eventually('https://example.com/', True)
            primary.terminate(); primary.wait(timeout=5)
            # Wait for the negative RU observation; ordinary traffic still works.
            eventually('https://example.com/', False)
            eventually('https://1.1.1.1/cdn-cgi/trace', True)
            foreign_log = (directory / 'foreign.access').read_text()
            if 'tcp:example.com:443' in foreign_log:
                raise RuntimeError('Russian-only domain leaked to the foreign exit')
            start('primary', primary_config)
            eventually('https://example.com/', True)
            return {'passed': True, 'normal_ru': True, 'ru_failure_foreign_fallback': True,
                    'russian_only_blocked': True, 'no_russian_domain_on_foreign': True,
                    'automatic_ru_recovery': True}
        finally:
            for child in children:
                if child.poll() is None:
                    child.terminate()
            for child in children:
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill(); child.wait(timeout=5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--xray', required=True)
    args = parser.parse_args()
    print(json.dumps(run(str(Path(args.xray).resolve()))))
