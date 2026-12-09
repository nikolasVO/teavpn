"""Exercise the native bridge against actual GOST TLS and two Xray processes.

Run inside the pinned gost-lab image, with /bridge/tea-gost and this directory
at /src. No network access or production credentials are needed.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import select
import socket
import socketserver
import subprocess
import tempfile
import threading
import time

spec = importlib.util.spec_from_file_location('lab', '/opt/lab.py')
lab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lab)
BRIDGE = '/bridge/tea-gost'
PROVIDER = '/opt/gost/lib/ossl-modules/gostprov.so'


@contextmanager
def xray(directory, name, config):
    with lab.xray(directory, name, config) as proc:
        # A bind failure can also be TIME_WAIT. Require an accepting listener.
        deadline = time.monotonic() + 5
        while True:
            if proc.poll() is not None:
                raise RuntimeError('Xray exited before accepting connections')
            try:
                with socket.create_connection(('127.0.0.1', config['inbounds'][0]['port']), timeout=.1):
                    break
            except OSError:
                if time.monotonic() >= deadline:
                    raise RuntimeError('Xray did not accept connections')
                time.sleep(.025)
        yield proc


@contextmanager
def bridge(role, port, peer, pairs, *, trusted='server', identity='client', name='localhost', lifetime=120):
    own = 'server' if role == 'server' else identity
    trust = 'client' if role == 'server' else trusted
    args = [BRIDGE, role, '127.0.0.1', str(port), '127.0.0.1', str(peer), name,
            str(pairs[trust][0]) if trust else '-',
            str(pairs[own][0]) if own else '-', str(pairs[own][1]) if own else '-', PROVIDER, str(lifetime)]
    with lab.process(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                     env={**os.environ, 'OPENSSL_CONF': '/dev/null', 'LD_LIBRARY_PATH': ''}) as proc:
        if not select.select([proc.stdout], [], [], 5)[0]:
            raise RuntimeError('Native bridge readiness timeout')
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError('Native bridge failed to start')
        row = json.loads(line)
        assert row['ready'] is True and row['port'] > 0
        yield row['port'], proc


def curl(socks, fixture_port, directory, upload=False):
    args = ['curl', '--disable', '--silent', '--fail', '--max-time', '10', '--noproxy', '',
            '--proxy', f'socks5h://127.0.0.1:{socks}',
            f'http://127.0.0.1:{fixture_port}/large.bin']
    if upload:
        args += ['--header', 'Expect:', '--data-binary', '@' + str(directory / 'large.bin')]
    result = lab.command(args, timeout=12)
    valid = result.returncode == 0 and result.stdout == lab.payload('large.bin')
    return {'passed': valid, 'bytes': len(result.stdout), 'curl_code': result.returncode}


def run():
    report = {}
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        pairs = lab.certificates(directory, 'gost')
        (directory / 'large.bin').write_bytes(lab.payload('large.bin'))
        fixture = lab.ThreadingHTTPServer(('127.0.0.1', 0), lab.Fixture)
        fixture.requests, fixture.upload_verified = 0, False
        thread = threading.Thread(target=fixture.serve_forever, daemon=True)
        thread.start()
        identity = '11111111-1111-4111-8111-111111111111'
        vless_port, socks_port = lab.free_port(), lab.free_port()
        try:
            # Interoperate in each direction with the independent OpenSSL CLI
            # implementation rather than only testing two copies of our bridge.
            with bridge('server', 0, fixture.server_port, pairs) as (tls_port, _):
                result = lab.command(lab.client_args(f'127.0.0.1:{tls_port}', 'kuznyechik-l', pairs),
                    b'GET /large.bin HTTP/1.0\r\nHost: localhost\r\nConnection: close\r\n\r\n', timeout=8)
                report['reference_client'] = lab.assess(result.stdout, result.stderr.decode(errors='replace'),
                    result.returncode, False, 'kuznyechik-l', 'large.bin')
            with lab.https_server(directory, pairs, 'kuznyechik-l') as tls_port:
                with bridge('client', 0, tls_port, pairs) as (local_port, _):
                    with socket.create_connection(('127.0.0.1', local_port), timeout=3) as sock:
                        sock.settimeout(8); sock.sendall(b'GET /large.bin HTTP/1.0\r\nHost: localhost\r\nConnection: close\r\n\r\n')
                        received = bytearray()
                        while True:
                            chunk = sock.recv(65536)
                            if not chunk: break
                            received.extend(chunk)
                    report['reference_server'] = bytes(received).partition(b'\r\n\r\n')[2] == lab.payload('large.bin')
            class HalfClose(socketserver.BaseRequestHandler):
                def handle(self):
                    data = bytearray()
                    while len(data) <= 262144:
                        chunk = self.request.recv(65536)
                        if not chunk: break
                        data.extend(chunk)
                    if bytes(data) == lab.payload('large.bin'):
                        self.request.sendall(bytes(data))
            with socketserver.TCPServer(('127.0.0.1', 0), HalfClose) as half:
                half_thread = threading.Thread(target=half.serve_forever, daemon=True); half_thread.start()
                try:
                    with bridge('server', 0, half.server_address[1], pairs) as (tls_port, _):
                        with bridge('client', 0, tls_port, pairs) as (local_port, _):
                            with socket.create_connection(('127.0.0.1', local_port), timeout=3) as sock:
                                sock.settimeout(8); sock.sendall(lab.payload('large.bin')); sock.shutdown(socket.SHUT_WR)
                                received = bytearray()
                                while True:
                                    chunk = sock.recv(65536)
                                    if not chunk: break
                                    received.extend(chunk)
                            report['tcp_half_close'] = bytes(received) == lab.payload('large.bin')
                finally:
                    half.shutdown(); half_thread.join(timeout=2)
            with xray(directory, 'server', lab.xray_config('server', vless_port, identity,
                                                               fixture_port=fixture.server_port)):
                with bridge('server', 0, vless_port, pairs) as (tls_port, server):
                    with bridge('client', 0, tls_port, pairs) as (local_port, client):
                        with xray(directory, 'client', lab.xray_config('client', socks_port, identity,
                                                                          target_port=local_port)):
                            with ThreadPoolExecutor(max_workers=8) as pool:
                                transfers = list(pool.map(lambda n: curl(socks_port, fixture.server_port,
                                                                        directory, bool(n % 2)), range(24)))
                            report['concurrent_transfers'] = transfers
                            report['sequential_reconnect'] = curl(socks_port, fixture.server_port, directory)
                    negatives = {}
                    for name, changes in [('wrong_ca', {'trusted': 'untrusted'}),
                                          ('wrong_hostname', {'name': 'wrong.localhost'}),
                                          ('wrong_client_certificate', {'identity': 'untrusted'})]:
                        before = fixture.requests
                        with bridge('client', 0, tls_port, pairs, **changes) as (local_port, _):
                            with xray(directory, 'client', lab.xray_config('client', socks_port, identity,
                                                                              target_port=local_port)):
                                row = curl(socks_port, fixture.server_port, directory)
                        negatives[name] = not row['passed'] and row['curl_code'] != 7 and row['bytes'] == 0 and fixture.requests == before
                    with bridge('client', 0, tls_port, pairs) as (local_port, _):
                        before = fixture.requests
                        with xray(directory, 'client', lab.xray_config('client', socks_port,
                                '22222222-2222-4222-8222-222222222222', target_port=local_port)):
                            row = curl(socks_port, fixture.server_port, directory)
                        negatives['wrong_vless_uuid'] = not row['passed'] and row['curl_code'] != 7 and row['bytes'] == 0 and fixture.requests == before
                    args = lab.client_args(f'127.0.0.1:{tls_port}', 'kuznyechik-l', pairs, client_cert=False)
                    row = lab.command(args, b'test', timeout=5)
                    negatives['missing_client_certificate'] = row.returncode != 0 and not row.stdout
                    report['negative_controls'] = negatives
                    # Busy unauthenticated sockets must not delay shutdown by the
                    # handshake deadline or leave detached workers using freed TLS state.
                    sockets = [socket.create_connection(('127.0.0.1', tls_port), timeout=1) for _ in range(40)]
                    time.sleep(.25)
                    start = time.monotonic()
                    server.terminate(); server.wait(timeout=3)
                    report['shutdown_ms'] = round((time.monotonic() - start) * 1000)
                    stats = json.loads(server.stdout.readline())
                    report['server'] = stats
                    for sock in sockets:
                        sock.close()
                # Production mode: GOST authenticates the server; the existing
                # VLESS/REALITY service authenticates users after unwrapping.
                server_pairs = {**pairs, 'client': ('-', '-')}
                with bridge('server', 0, vless_port, server_pairs) as (tls_port, _):
                    with bridge('client', 0, tls_port, pairs, identity=None) as (local_port, _):
                        with xray(directory, 'client', lab.xray_config('client', socks_port, identity,
                                                                          target_port=local_port)):
                            report['server_auth_only'] = curl(socks_port, fixture.server_port, directory)
        finally:
            fixture.shutdown(); fixture.server_close(); thread.join(timeout=2)
    report['passed'] = (all(row['passed'] for row in report['concurrent_transfers'])
                        and report['reference_client']['passed'] and report['reference_server'] and report['tcp_half_close']
                        and report['sequential_reconnect']['passed']
                        and all(report['negative_controls'].values())
                        and report['server_auth_only']['passed']
                        and report['server']['authenticated'] >= 25
                        and report['server']['rejected'] >= 1 and report['shutdown_ms'] < 2000)
    report['isp_bypass_verified'] = False
    print(json.dumps(report, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(run())
