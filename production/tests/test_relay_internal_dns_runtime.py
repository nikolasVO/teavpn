"""Opt-in, isolated proof that ingress DNS needs an authenticated EU route.

The three ingress transports use plain loopback VLESS in this fixture: their
tags, user routing, internal DNS and the authenticated second hop are real.
No public network, production configuration or production identity is used.
"""
from copy import deepcopy
import json
import os
import re
from pathlib import Path
import socket
import socketserver
import struct
import subprocess
import tempfile
import threading
import time
import uuid


PRIVATE = ['0.0.0.0/8', '10.0.0.0/8', '100.64.0.0/10', '127.0.0.0/8',
           '169.254.0.0/16', '172.16.0.0/12', '192.168.0.0/16', '224.0.0.0/4',
           '240.0.0.0/4', '::/128', '::1/128', 'fc00::/7', 'fe80::/10', 'ff00::/8']
INGRESSES = ('vless-reality', 'vless-max', 'vless-xhttp')
DOMAIN = 'isolated-dns.teavpn.invalid'
PRIVATE_DOMAIN = 'isolated-private.teavpn.invalid'
PUBLIC_ADDRESS = '93.184.216.34'


def free_port():
    with socket.socket() as stream:
        stream.bind(('127.0.0.1', 0))
        return stream.getsockname()[1]


def exercise_internal_dns(binary):
    queries, echoes = [], []

    class DNS(socketserver.BaseRequestHandler):
        def handle(self):
            packet, stream = self.request
            if len(packet) < 17:
                return
            position, labels = 12, []
            while position < len(packet) and packet[position]:
                size = packet[position]
                labels.append(packet[position + 1:position + size + 1].decode('ascii'))
                position += size + 1
            position += 1
            question = packet[12:position + 4]
            qtype, qclass = struct.unpack('!HH', packet[position:position + 4])
            name = '.'.join(labels).lower()
            queries.append({'name': name, 'qtype': qtype})
            address = '127.0.0.1' if name == PRIVATE_DOMAIN else PUBLIC_ADDRESS
            answer = (b'\xc0\x0c' + struct.pack('!HHIH', 1, 1, 30, 4)
                      + socket.inet_aton(address)) if qtype == qclass == 1 else b''
            response = (packet[:2] + struct.pack('!HHHHH', 0x8180, 1,
                        int(bool(answer)), 0, 0) + question + answer)
            stream.sendto(response, self.client_address)

    class Echo(socketserver.BaseRequestHandler):
        def handle(self):
            data = self.request.recv(1024)
            if data:
                echoes.append(data)
                self.request.sendall(data)

    class TCPServer(socketserver.ThreadingTCPServer):
        daemon_threads = True

    dns = socketserver.ThreadingUDPServer(('127.0.0.1', 0), DNS)
    echo = TCPServer(('127.0.0.1', 0), Echo)
    for server in (dns, echo):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    hop, owner, unrouted = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    eu_port = free_port()
    ports = {tag: free_port() for tag in INGRESSES}
    children = []

    def stop(process):
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)

    try:
        with tempfile.TemporaryDirectory(prefix='teavpn-internal-dns-') as directory:
            directory = Path(directory)

            def start(name, config):
                path = directory / (name + '.json')
                path.write_text(json.dumps(config))
                os.chmod(path, 0o600)
                checked = subprocess.run([binary, 'run', '-test', '-config', str(path)],
                                         capture_output=True, timeout=10)
                diagnostic = re.sub(r'(?i)\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b',
                                    '<synthetic-identity>', checked.stderr.decode() + checked.stdout.decode())
                assert checked.returncode == 0, 'Disposable ' + name + ' rejected: ' + diagnostic
                process = subprocess.Popen([binary, 'run', '-config', str(path)],
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                children.append(process)
                for inbound in config['inbounds']:
                    deadline = time.monotonic() + 5
                    while True:
                        assert process.poll() is None, 'Disposable ' + name + ' stopped'
                        try:
                            with socket.create_connection(('127.0.0.1', inbound['port']), .2):
                                break
                        except OSError:
                            assert time.monotonic() < deadline, 'Disposable listener not ready'
                            time.sleep(.03)
                return process

            eu = {'log': {'loglevel': 'none'}, 'inbounds': [{
                'tag': 'authenticated-hop', 'listen': '127.0.0.1', 'port': eu_port,
                'protocol': 'vless', 'settings': {'decryption': 'none', 'clients': [
                    {'id': str(hop), 'email': 'synthetic-hop'}]}}], 'outbounds': [
                {'tag': 'block', 'protocol': 'blackhole'},
                {'tag': 'fake-dns', 'protocol': 'freedom', 'settings': {
                    'redirect': '127.0.0.1:' + str(dns.server_address[1])}},
                {'tag': 'echo', 'protocol': 'freedom', 'settings': {
                    'redirect': '127.0.0.1:' + str(echo.server_address[1])}}],
                'routing': {'domainStrategy': 'AsIs', 'rules': [
                    {'type': 'field', 'inboundTag': ['authenticated-hop'],
                     'ip': ['1.1.1.1/32'], 'port': '53', 'network': 'udp',
                     'outboundTag': 'fake-dns'},
                    {'type': 'field', 'inboundTag': ['authenticated-hop'],
                     'ip': [PUBLIC_ADDRESS + '/32'], 'port': '443', 'network': 'tcp',
                     'outboundTag': 'echo'},
                    {'type': 'field', 'inboundTag': ['authenticated-hop'],
                     'domain': ['full:' + DOMAIN, 'full:' + PRIVATE_DOMAIN],
                     'port': '443', 'network': 'tcp',
                     'outboundTag': 'echo'}]}}
            start('eu', eu)
            # A short explicit timeout keeps the regression test fast. Production
            # defaults can stall longer. A failed lookup may eventually fall
            # through to the country rule; permanent domain failure is not assumed.
            ru = {'log': {'loglevel': 'none'}, 'dns': {'queryStrategy': 'UseIPv4',
                  'servers': [{'address': '1.1.1.1', 'port': 53, 'timeoutMs': 500}]},
                'inbounds': [{'tag': tag, 'listen': '127.0.0.1', 'port': ports[tag],
                    'protocol': 'vless', 'settings': {'decryption': 'none', 'clients': [
                        {'id': str(owner), 'email': 'synthetic-owner_NL'},
                        {'id': str(unrouted), 'email': 'synthetic-unrouted'}]}}
                    for tag in INGRESSES], 'outbounds': [
                    {'tag': 'block', 'protocol': 'blackhole'},
                    {'tag': 'authenticated-eu', 'protocol': 'vless', 'settings': {
                        'vnext': [{'address': '127.0.0.1', 'port': eu_port, 'users': [
                            {'id': str(hop), 'encryption': 'none'}]}]}}],
                'routing': {'domainStrategy': 'IPOnDemand', 'rules': [
                    {'type': 'field', 'ip': PRIVATE, 'outboundTag': 'block'},
                    {'type': 'field', 'inboundTag': list(INGRESSES),
                     'user': ['synthetic-owner_NL'], 'outboundTag': 'authenticated-eu'},
                    {'type': 'field', 'inboundTag': list(INGRESSES), 'outboundTag': 'block'}]}}

            def request(tag, *, domain=False, identity=owner, private=False, timeout=1.5):
                name = DOMAIN if domain is True else domain
                address = (b'\x02' + bytes([len(name)]) + name.encode()) if domain else (
                    b'\x01' + socket.inet_aton('127.0.0.1' if private else PUBLIC_ADDRESS))
                payload = b'synthetic-domain-proof' if domain else b'synthetic-ip-proof'
                try:
                    with socket.create_connection(('127.0.0.1', ports[tag]), timeout) as stream:
                        stream.settimeout(timeout)
                        stream.sendall(b'\x00' + identity.bytes + b'\x00\x01'
                                       + struct.pack('!H', 443) + address + payload)
                        answer = b''
                        while len(answer) < len(payload) + 2:
                            chunk = stream.recv(len(payload) + 2 - len(answer))
                            if not chunk:
                                break
                            answer += chunk
                        return answer == b'\x00\x00' + payload
                except (OSError, TimeoutError):
                    return False

            def measured(tag, **kwargs):
                started = time.monotonic()
                result = request(tag, **kwargs)
                return {'forwarded': result, 'seconds': round(time.monotonic() - started, 4)}

            broken = start('ru-untagged', ru)
            numeric_before = {tag: request(tag) for tag in INGRESSES}
            assert all(numeric_before.values()), 'Numeric baseline must traverse the authenticated EU hop'
            untagged = {tag: measured(tag, domain=True, timeout=2) for tag in INGRESSES}
            private_before = measured(INGRESSES[0], domain=PRIVATE_DOMAIN, timeout=2)
            assert not queries, 'Untagged DNS unexpectedly reached the EU DNS destination'
            stop(broken)
            fixed = deepcopy(ru)
            fixed['dns']['tag'] = 'tea-internal-dns'
            fixed['routing']['balancers'] = [{'tag': 'tea-internal-dns',
                'selector': ['authenticated-eu'], 'fallbackTag': 'authenticated-eu',
                'strategy': {'type': 'leastPing'}}]
            # Resolve the same leastPing dependency as production. Its synthetic
            # probe has no matching EU route and is blackholed, so the configured
            # authenticated fallback is exercised without any external request.
            fixed['burstObservatory'] = {'subjectSelector': ['authenticated-eu'],
                'pingConfig': {'destination': 'http://93.184.216.35:443/probe',
                               'interval': '1h', 'sampling': 1, 'timeout': '100ms'}}
            fixed['routing']['rules'].insert(1, {'type': 'field',
                'inboundTag': ['tea-internal-dns'], 'ip': ['1.1.1.1/32', '8.8.8.8/32'],
                'port': '53,443', 'network': 'tcp,udp', 'balancerTag': 'tea-internal-dns'})
            start('ru-tagged', fixed)
            tagged = {tag: measured(tag, domain=True, timeout=3) for tag in INGRESSES}
            assert all(probe['forwarded'] for probe in tagged.values()), 'Tagged DNS did not restore domain forwarding'
            assert queries and all(q['name'] == DOMAIN and q['qtype'] == 1 for q in queries), 'Unexpected DNS query'
            echo_count = len(echoes)
            private_domain_denied = {tag: not request(tag, domain=PRIVATE_DOMAIN, timeout=.5)
                                     for tag in INGRESSES}
            denied = {tag: not request(tag, identity=unrouted, timeout=.5) for tag in INGRESSES}
            private_denied = {tag: not request(tag, private=True, timeout=.5) for tag in INGRESSES}
            unknown_denied = not request(INGRESSES[0], identity=uuid.uuid4(), timeout=.5)
            assert all(denied.values()) and all(private_denied.values()) and unknown_denied
            assert all(private_domain_denied.values()), 'Resolved private target bypassed the first guard'
            assert any(q['name'] == PRIVATE_DOMAIN for q in queries), 'Private-domain guard was not resolved'
            assert len(echoes) == echo_count, 'A denied request reached the EU TCP target'
            assert fixed['outbounds'][0] == {'tag': 'block', 'protocol': 'blackhole'}
            return {'numeric_ip_baseline': numeric_before, 'untagged_domain_results': untagged,
                    'untagged_private_domain_result': private_before,
                    'untagged_dns_received_by_eu': 0,
                    'tagged_domain_results': tagged, 'tagged_internal_dns_received_by_eu': len(queries),
                    'resolved_private_domain_blocked': private_domain_denied,
                    'authenticated_but_unrouted_users_blocked': denied,
                    'private_targets_blocked': private_denied, 'unknown_identity_blocked': unknown_denied,
                    'blackhole_default_preserved': True, 'live_configuration_changed': False,
                    'all_children_temporary_loopback_only': True,
                    'fixture_dns_timeout_ms': 500,
                    'untagged_dns_failure_can_fall_through_to_country_route': True}
    finally:
        for process in reversed(children):
            stop(process)
        for server in (dns, echo):
            server.shutdown()
            server.server_close()


def test_real_ingress_internal_dns_uses_authenticated_exit():
    import pytest
    binary = os.environ.get('XRAY_TEST_BINARY')
    if not binary:
        pytest.skip('Set XRAY_TEST_BINARY for the isolated production-core DNS proof')
    version = subprocess.run([binary, 'version'], capture_output=True, text=True,
                             check=True, timeout=5).stdout
    if 'Xray 26.3.27 ' not in version:
        pytest.skip('This regression proof targets production upstream Xray 26.3.27')
    result = exercise_internal_dns(binary)
    assert all(probe['forwarded'] for probe in result['tagged_domain_results'].values())


if __name__ == '__main__':
    print(json.dumps(exercise_internal_dns(os.environ['XRAY_TEST_BINARY']), indent=2))
