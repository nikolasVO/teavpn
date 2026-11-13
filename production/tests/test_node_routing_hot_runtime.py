"""Opt-in isolated Xray proof: existing TCP survives, new routes fail closed."""
from copy import deepcopy
import json
import os
from pathlib import Path
import socket
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'deploy' / 'teavpn'))
import node_control as node
from harden_xray import prepare_routing_api, PRIVATE_TARGETS


def free_port():
    with socket.socket() as stream:
        stream.bind(('127.0.0.1', 0))
        return stream.getsockname()[1]


def exercise_real_core(binary):
    owner = uuid.UUID('005b4b35-78db-4e0d-9e57-494275b1c328')
    api_port, vpn_port = free_port(), free_port()
    entered = []

    class Echo(socketserver.BaseRequestHandler):
        def handle(self):
            entered.append(True)
            while True:
                data = self.request.recv(1024)
                if not data:
                    return
                self.request.sendall(data)

    class Server(socketserver.ThreadingTCPServer):
        daemon_threads = True

    echo = Server(('127.0.0.1', 0), Echo)
    thread = threading.Thread(target=echo.serve_forever, daemon=True)
    thread.start()
    saved = {name: getattr(node, name) for name in ('CONFIG', 'ROUTING_PENDING', 'XRAY_BINARY', 'ROUTING_API')}
    process = None
    connection = None
    try:
        with tempfile.TemporaryDirectory(prefix='teavpn-hot-routing-') as directory:
            directory = Path(directory)
            node.CONFIG = directory / 'config.json'
            node.ROUTING_PENDING = directory / 'pending.json'
            node.XRAY_BINARY = binary
            node.ROUTING_API = '127.0.0.1:' + str(api_port)
            config = {
                'log': {'loglevel': 'debug', 'error': str(directory / 'core.log')},
                'api': {'tag': 'api', 'services': ['StatsService', 'RoutingService']},
                'inbounds': [
                    {'tag': 'api-in', 'listen': '127.0.0.1', 'port': api_port,
                     'protocol': 'dokodemo-door', 'settings': {'address': '127.0.0.1'}},
                    {'tag': 'vpn', 'listen': '127.0.0.1', 'port': vpn_port,
                     'protocol': 'vless', 'settings': {'decryption': 'none', 'clients': [
                         {'id': str(owner), 'email': 'owner_NL'}]}}],
                'outbounds': [
                    {'tag': 'block', 'protocol': 'blackhole'},
                    {'tag': 'direct', 'protocol': 'freedom'},
                    {'tag': 'tea-control-443', 'protocol': 'freedom', 'settings': {
                        'redirect': '127.0.0.1:' + str(echo.server_address[1])}},
                    {'tag': 'tea-exit-nl-0', 'protocol': 'freedom'}],
                'routing': {'domainStrategy': 'IPOnDemand', 'balancers': [
                    {'tag': 'tea-country-nl', 'selector': ['tea-exit-nl-0']}], 'rules': [
                    {'type': 'field', 'inboundTag': ['api-in'], 'outboundTag': 'api'},
                    {'type': 'field', 'inboundTag': ['vpn'], 'domain': ['full:teavpn.cc'],
                     'port': '443', 'outboundTag': 'tea-control-443'},
                    {'type': 'field', 'ip': PRIVATE_TARGETS, 'outboundTag': 'block'},
                    {'type': 'field', 'inboundTag': ['vpn'], 'user': ['owner_NL'],
                     'balancerTag': 'tea-country-nl'},
                    {'type': 'field', 'inboundTag': ['vpn'], 'outboundTag': 'block'}]}}
            config = prepare_routing_api(config)
            node.atomic_json(node.CONFIG, config)
            subprocess.run([binary, 'run', '-test', '-config', str(node.CONFIG)], capture_output=True, check=True, timeout=10)
            process = subprocess.Popen([binary, 'run', '-config', str(node.CONFIG)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            deadline = time.monotonic() + 5
            while True:
                assert process.poll() is None
                try:
                    node._verify_routing(config)
                    break
                except Exception:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(.1)

            def connect(domain='teavpn.cc', port=443, ip=None):
                stream = socket.create_connection(('127.0.0.1', vpn_port), timeout=2)
                address = b'\x01' + socket.inet_aton(ip) if ip else b'\x02' + bytes([len(domain)]) + domain.encode()
                stream.sendall(b'\x00' + owner.bytes + b'\x00\x01' + struct.pack('!H', port) + address)
                return stream

            def exchange(stream, data):
                stream.sendall(data)
                result = b''
                while len(result) < len(data):
                    part = stream.recv(len(data) - len(result))
                    assert part
                    result += part
                assert result == data

            connection = connect()
            connection.sendall(b'initial')
            try:
                assert connection.recv(2) == b'\x00\x00'
            except TimeoutError:
                raise AssertionError((directory / 'core.log').read_text()) from None
            assert connection.recv(7) == b'initial'
            exchange(connection, b'before-update')
            updated = deepcopy(config)
            updated['routing']['rules'].insert(3, {'type': 'field', 'inboundTag': ['vpn'],
                'user': ['owner_NL'], 'domain': ['full:synthetic.example'], 'outboundTag': 'direct'})
            updated = prepare_routing_api(updated)
            candidate, rollback = directory / 'new.json', directory / 'old.json'
            node.atomic_json(candidate, updated)
            node.atomic_json(rollback, config)
            subprocess.run([binary, 'run', '-test', '-config', str(candidate)], capture_output=True, check=True, timeout=10)
            result = node.hot_update_routing(config, updated, candidate, rollback)
            assert result == {'ready': True, 'changed': True, 'routing_update': 'hot'}
            assert process.poll() is None
            exchange(connection, b'after-update')
            assert json.loads(node.CONFIG.read_text()) == updated

            count = len(entered)
            with connect(ip='127.0.0.1', port=echo.server_address[1]) as private:
                try:
                    answer = private.recv(2)
                    if answer == b'\x00\x00':
                        assert private.recv(1) == b''
                    else:
                        assert not answer
                except ConnectionResetError:
                    pass
            assert len(entered) == count

            # Prove upstream's empty-list interval cannot select the RU direct
            # outbound. This deliberately removes the isolated API route too;
            # this disposable child is terminated in finally, never restarted.
            empty = directory / 'empty.json'
            node.atomic_json(empty, {'routing': {'rules': []}})
            node._routing_command('adrules', empty)
            with connect() as blocked:
                try:
                    assert blocked.recv(2) in (b'', b'\x00\x00')
                    assert blocked.recv(1) == b''
                except ConnectionResetError:
                    pass
            assert len(entered) == count
            exchange(connection, b'existing-tunnel-after-empty-rules')
            return {'hot_update': True, 'same_process': True, 'existing_tcp_preserved': True,
                    'private_target_blocked': True, 'empty_rules_default_blocked': True,
                    'complete_runtime_rules_verified': True}
    finally:
        if connection:
            connection.close()
        if process and process.poll() is None:
            process.terminate()
            process.wait(timeout=5)
        echo.shutdown()
        echo.server_close()
        for name, value in saved.items():
            setattr(node, name, value)


def test_real_xray_preserves_tcp_and_blocks_during_empty_rule_window():
    import pytest
    binary = os.environ.get('XRAY_TEST_BINARY')
    if not binary:
        pytest.skip('Set XRAY_TEST_BINARY for an isolated real-core check')
    version = subprocess.run([binary, 'version'], capture_output=True, text=True, check=True, timeout=5).stdout
    if 'Xray 26.3.27 ' not in version:
        pytest.skip('This loopback redirect proof requires the production upstream Xray 26.3.27 build')
    assert all(exercise_real_core(binary).values())


if __name__ == '__main__':
    print(json.dumps(exercise_real_core(os.environ.get('XRAY_TEST_BINARY', '/usr/local/bin/xray'))))
