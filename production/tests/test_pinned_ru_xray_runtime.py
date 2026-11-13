"""Isolated real-core tests. Loopback exit labels never assert RU geography."""
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import threading
import time

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from services.pinned_ru.compiler import compile_gateway, credential, strict_client_runtime
from test_pinned_ru_policy import OWNER, manifest

XRAY = os.environ.get('XRAY_TEST_BINARY')
pytestmark = pytest.mark.skipif(not XRAY, reason='XRAY_TEST_BINARY required for actual isolated cores')


def port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def start(stack, directory, name, config, listen_port):
    path = directory/(name + '.json'); path.write_text(json.dumps(config)); path.chmod(0o600)
    checked = subprocess.run([XRAY, 'run', '-test', '-config', str(path)], capture_output=True, timeout=10)
    assert checked.returncode == 0, checked.stderr.decode()
    log = stack.enter_context((directory/(name + '.log')).open('w'))
    process = subprocess.Popen([XRAY, 'run', '-config', str(path)], stdout=log, stderr=log)
    def stop():
        if process.poll() is None:
            process.terminate(); process.wait(timeout=5)
    stack.callback(stop)
    deadline = time.monotonic()+5
    while time.monotonic()<deadline:
        assert process.poll() is None, (directory/(name + '.log')).read_text()
        try:
            with socket.create_connection(('127.0.0.1', listen_port), timeout=.1):
                return process
        except OSError:
            time.sleep(.03)
    pytest.fail('core did not start')


def dns_query(dns_port, domain, qtype=1):
    question = b''.join(bytes([len(label)])+label.encode() for label in domain.split('.'))+b'\0'+struct.pack('!HH', qtype, 1)
    payload = struct.pack('!HHHHHH', 42, 0x100, 1, 0, 0, 0)+question
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(3); s.sendto(payload, ('127.0.0.1', dns_port)); reply = s.recv(8192)
    answers = struct.unpack('!HHHHHH', reply[:12])[3]
    return socket.inet_ntoa(reply[-4:]) if qtype == 1 and answers else None


def socks_client(dns_port, socks_port, outbound):
    config = strict_client_runtime(outbound, {'tag': 'test-socks', 'listen': '127.0.0.1',
        'port': socks_port, 'protocol': 'socks', 'settings': {'udp': True}})
    config['inbounds'].append({'tag': 'dns', 'listen': '127.0.0.1', 'port': dns_port, 'protocol': 'dokodemo-door',
        'settings': {'address': '1.1.1.1', 'port': 53, 'network': 'tcp,udp'}})
    return config


def test_stock_fakedns_reuses_address_after_restart_and_eviction(tmp_path):
    dns_port, socks_port = port(), port()
    # No outbound request is made in this test; only local synthetic DNS.
    config = socks_client(dns_port, socks_port, {'tag': 'proxy', 'protocol': 'blackhole'})
    config['fakedns'] = [{'ipPool': '198.18.0.0/30', 'poolSize': 2}]
    with ExitStack() as stack:
        core = start(stack, tmp_path, 'first-dns', config, socks_port)
        old = dns_query(dns_port, 'ozon.ru')
        assert old and old.startswith('198.')
        assert dns_query(dns_port, 'ozon.ru', 28) is None
        core.terminate(); core.wait(timeout=5)
        start(stack, tmp_path, 'second-dns', config, socks_port)
        reassigned = [dns_query(dns_port, 'unrelated'+str(i)+'.example') for i in range(20)]
        # Reproduction of the compatibility blocker: a cached mandatory FakeIP
        # can now identify a different name. Never enable foreign routing based
        # solely on the existence of a stock FakeDNS entry.
        assert old in reassigned


@pytest.mark.parametrize('split', [False, True])
def test_actual_vless_path_ru_failover_and_no_foreign_fallback(tmp_path, split):
    if split and 'teavpn-persistent-fakedns-v1' not in subprocess.check_output([XRAY, 'version'], text=True):
        pytest.skip('split requires the actual persistent FakeDNS core')
    with ExitStack() as stack:
        received = {'RU_A': [], 'RU_B': [], 'FOREIGN': []}
        def endpoint(label):
            class Handler(BaseHTTPRequestHandler):
                def do_GET(self):
                    received[label].append(self.client_address[0])
                    raw = json.dumps({'egress': label, 'source_ip': self.client_address[0]}).encode()
                    self.send_response(200); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
                def log_message(self, *args): pass
            server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            stack.callback(server.server_close); stack.callback(server.shutdown)
            udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            udp.bind(('127.0.0.1', server.server_port)); udp.settimeout(.2)
            alive = threading.Event(); alive.set()
            def echo_udp():
                while alive.is_set():
                    try:
                        data, address = udp.recvfrom(2048)
                        received[label].append(address[0]); udp.sendto(label.encode()+b':'+data, address)
                    except socket.timeout: pass
                    except OSError: break
            threading.Thread(target=echo_udp, daemon=True).start()
            stack.callback(udp.close); stack.callback(alive.clear)
            return server.server_port
        targets = {label: endpoint(label) for label in received}
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'example.com')]); now = datetime.now(timezone.utc)
        cert = x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key()).serial_number(
            x509.random_serial_number()).not_valid_before(now-timedelta(minutes=1)).not_valid_after(now+timedelta(days=1)).add_extension(
            x509.SubjectAlternativeName([x509.DNSName('example.com')]), critical=False).add_extension(
            x509.BasicConstraints(ca=True, path_length=None), critical=True).sign(key, hashes.SHA256())
        certificate, private = tmp_path/'ca.pem', tmp_path/'key.pem'
        certificate.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        private.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        private.chmod(0o600)
        def inbound(tag, listen):
            return {'tag': tag, 'listen': '127.0.0.1', 'port': listen, 'protocol': 'vless',
                'settings': {'decryption': 'none', 'clients': [{'id': OWNER, 'email': OWNER}]},
                'streamSettings': {'network': 'tcp', 'security': 'tls', 'tlsSettings': {'certificates': [
                    {'certificateFile': str(certificate), 'keyFile': str(private)}]}}}
        def outbound(listen, identity=OWNER):
            return {'protocol': 'vless', 'settings': {'vnext': [{'address': '127.0.0.1', 'port': listen,
                'users': [{'id': identity, 'encryption': 'none'}]}]}, 'streamSettings': {'network': 'tcp', 'security': 'tls',
                'tlsSettings': {'serverName': 'example.com', 'certificates': [{'certificateFile': str(certificate), 'usage': 'verify'}]}}}
        remote_port, gateway_port, legacy_port, foreign_port, stats_port = port(), port(), port(), port(), port()
        for name, listen, target in [('ru-b', remote_port, 'RU_B'), ('foreign', foreign_port, 'FOREIGN')]:
            start(stack, tmp_path, name, {'inbounds': [inbound(name, listen)], 'outbounds': [
                {'protocol': 'freedom', 'settings': {'redirect': '127.0.0.1:'+str(targets[target]),
                    'finalRules': [{'action': 'allow', 'ip': ['127.0.0.1/32'], 'port': str(targets[target])}]}}]}, listen)
        m = manifest(); m['egresses'][1]['outbound'] = outbound(remote_port)
        if split:
            m.update(routing_scope='pinned_ru_split', domain_context='persistent-fakedns-v1')
            m['foreign_egresses'] = [{'id': 'de', 'role': 'SELECTED_FOREIGN_EGRESS', 'country_code': 'DE',
                'approved': True, 'approved_exit_ips': ['1.1.1.1'], 'observed_exit_ip': '1.1.1.1',
                'health': {'status': 'UP', 'last_success_at': 100}, 'transit_accounting': 'infrastructure',
                'outbound': outbound(foreign_port)}]
        start(stack, tmp_path, 'legacy-gateway', {'inbounds': [inbound('legacy', legacy_port)],
            'outbounds': [outbound(foreign_port)]}, legacy_port)
        base = {'log': {'loglevel': 'warning'}, 'inbounds': [inbound('strict', gateway_port)],
            'outbounds': [{'tag': 'foreign', **outbound(foreign_port)}], 'routing': {'rules': [
                {'type': 'field', 'inboundTag': ['legacy'], 'outboundTag': 'foreign'}]}}
        base.update(stats={}, api={'tag': 'api', 'services': ['StatsService']},
                    policy={'levels': {'0': {'statsUserUplink': True, 'statsUserDownlink': True}}})
        base['inbounds'].append({'tag': 'api-in', 'listen': '127.0.0.1', 'port': stats_port,
            'protocol': 'dokodemo-door', 'settings': {'address': '127.0.0.1'}})
        base['routing']['rules'].insert(0, {'type': 'field', 'inboundTag': ['api-in'], 'outboundTag': 'api'})
        def gateway(name):
            config, assignments = compile_gateway(base, m, {OWNER}, now=101)
            # Fixture-only redirection keeps every packet on authorized loopback
            # endpoints. The production compiler never creates this redirect.
            next(o for o in config['outbounds'] if o['tag'] == 'pinned-ru-a')['settings']['redirect'] = '127.0.0.1:'+str(targets['RU_A'])
            next(o for o in config['outbounds'] if o['tag'] == 'pinned-ru-a')['settings']['finalRules'] = [
                {'action': 'allow', 'ip': ['127.0.0.1/32'], 'port': str(targets['RU_A'])}]
            m['assignments'] = assignments
            return start(stack, tmp_path, name, config, gateway_port)
        gateway_process = gateway('gateway-a')
        dns_port, client_port = port(), port()
        client_config = socks_client(dns_port, client_port, outbound(gateway_port, credential(OWNER, 'DE')))
        if split:
            import importlib.util
            initializer_path = Path(__file__).resolve().parents[2]/'shared/network/persistent-fakedns/init_state.py'
            spec = importlib.util.spec_from_file_location('pinned_ru_fixture_init', initializer_path)
            initializer = importlib.util.module_from_spec(spec); spec.loader.exec_module(initializer)
            allocator = tmp_path/'allocator'; initializer.provision(allocator, [('198.18.0.0/15', 65535)])
            client_config['env'] = {'TEAVPN_FAKEDNS_STATE_DIR': str(allocator),
                'TEAVPN_FAKEDNS_MANDATORY_DOMAINS': json.dumps(m['policy']['mandatory_domains']),
                'TEAVPN_FAKEDNS_SAFE_RU_ONLY': ''}
        client_process = start(stack, tmp_path, 'client', client_config, client_port)
        legacy_socks = port()
        start(stack, tmp_path, 'legacy-client', {'inbounds': [{'protocol': 'socks', 'listen': '127.0.0.1', 'port': legacy_socks}],
            'outbounds': [outbound(legacy_port)]}, legacy_socks)
        def request(destination, socks=client_port, host=None):
            args = ['curl', '--silent', '--show-error', '--noproxy', '', '--max-time', '3', '--socks5', '127.0.0.1:'+str(socks)]
            if host: args += ['-H', 'Host: '+host]
            return subprocess.run(args+['http://'+destination+'/'], capture_output=True, text=True, timeout=5)
        def udp_request(destination):
            with socket.create_connection(('127.0.0.1', client_port), timeout=3) as control:
                control.sendall(b'\x05\x01\x00'); assert control.recv(2) == b'\x05\x00'
                control.sendall(b'\x05\x03\x00\x01'+b'\x00'*6)
                reply = control.recv(64); assert reply[:2] == b'\x05\x00' and reply[3] == 1
                remote_port = struct.unpack('!H', reply[8:10])[0]
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
                    udp.settimeout(3)
                    payload = b'\x00\x00\x00\x01'+socket.inet_aton(destination)+struct.pack('!H', 443)+b'controlled-udp-443'
                    udp.sendto(payload, ('127.0.0.1', remote_port))
                    return udp.recv(2048)
        fake = dns_query(dns_port, 'ozon.ru')
        response = request(fake, host='unrelated.example')
        assert response.returncode == 0, response.stderr
        assert json.loads(response.stdout) == {'egress': 'RU_A', 'source_ip': '127.0.0.1'}
        assert b'RU_A:controlled-udp-443' in udp_request(fake)
        assert json.loads(request('8.8.8.8').stdout)['egress'] == 'RU_A'  # UNKNOWN
        assert request('198.19.255.254').returncode != 0  # no mapping
        assert not received['FOREIGN']
        if split:
            foreign_fake = dns_query(dns_port, 'foreign.example')
            assert json.loads(request(foreign_fake, host='foreign.example').stdout)['egress'] == 'FOREIGN'
            before = len(received['FOREIGN'])
            assert request(foreign_fake, host='ozon.ru').returncode != 0
            assert len(received['FOREIGN']) == before
            with pytest.raises(socket.timeout): udp_request(foreign_fake)
            client_process.terminate(); client_process.wait(timeout=5)
            client_process = start(stack, tmp_path, 'client-restarted', client_config, client_port)
            assert request(fake, host='ozon.ru').returncode != 0
            assert dns_query(dns_port, 'ozon.ru') == fake
            assert json.loads(request(fake, host='ozon.ru').stdout)['egress'] == 'RU_A'
        stats = subprocess.run([XRAY, 'api', 'statsquery', '-s', '127.0.0.1:'+str(stats_port)], capture_output=True, text=True, timeout=5, check=True)
        from traffic_collector import parse_stats
        measured = parse_stats(json.loads(stats.stdout))
        assert measured[OWNER[:8]]['up'] > 0 and measured[OWNER[:8]]['down'] > 0
        assert json.loads(request('8.8.8.8', legacy_socks).stdout)['egress'] == 'FOREIGN'
        foreign_before = len(received['FOREIGN'])
        gateway_process.terminate(); gateway_process.wait(timeout=5)
        m['egresses'][0]['health']['status'] = 'NODE_DOWN'
        gateway_process = gateway('gateway-b')
        assert json.loads(request(fake).stdout)['egress'] == 'RU_B'
        assert b'RU_B:controlled-udp-443' in udp_request(fake)
        gateway_process.terminate(); gateway_process.wait(timeout=5)
        m['egresses'][1]['health']['status'] = 'NODE_DOWN'
        gateway('gateway-block')
        assert request(fake).returncode != 0 and request('8.8.8.8').returncode != 0
        assert len(received['FOREIGN']) == foreign_before
        assert json.loads(request('8.8.8.8', legacy_socks).stdout)['egress'] == 'FOREIGN'
