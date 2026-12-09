"""Disposable, local-only GOST TLS and VLESS carrier integration experiment."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import threading
import time
import uuid

OPENSSL = '/opt/gost/bin/openssl'
CASES = {
    'aes-rsa': ('TLS_AES_128_GCM_SHA256', 'rsa'),
    'aes-gost-auth': ('TLS_AES_128_GCM_SHA256', 'gost'),
    'kuznyechik-l': ('TLS_GOSTR341112_256_WITH_KUZNYECHIK_MGM_L', 'gost'),
    'kuznyechik-s': ('TLS_GOSTR341112_256_WITH_KUZNYECHIK_MGM_S', 'gost'),
    'magma-l': ('TLS_GOSTR341112_256_WITH_MAGMA_MGM_L', 'gost'),
    'magma-s': ('TLS_GOSTR341112_256_WITH_MAGMA_MGM_S', 'gost'),
}
SIZES = {'small.bin': 4096, 'large.bin': 262144}


def payload(name):
    return hashlib.shake_256(b'TeaVPN GOST lab v1 ' + name.encode()).digest(SIZES[name])


def command(args, data=None, timeout=20):
    return subprocess.run([str(x) for x in args], input=data, capture_output=True, timeout=timeout)


def checked(args):
    proc = command(args)
    if proc.returncode:
        raise ValueError('Laboratory command failed: ' + str(args[1]))
    return proc


def options(case):
    suite, auth = CASES[case]
    args = ['-tls1_3', '-ciphersuites', suite]
    if auth == 'gost':
        args += ['-groups', 'GC256A', '-sigalgs', 'gostr34102012_256a']
    else:
        args += ['-groups', 'X25519', '-sigalgs', 'rsa_pss_rsae_sha256']
    return args


def certificates(directory, auth):
    pairs = {}
    for role in ('server', 'client', 'untrusted'):
        key, cert = directory / (auth + '-' + role + '.key'), directory / (auth + '-' + role + '.pem')
        algorithm = (['-newkey', 'gost2012_256', '-pkeyopt', 'paramset:TCA', '-md_gost12_256']
                     if auth == 'gost' else ['-newkey', 'rsa:2048', '-sha256'])
        checked([OPENSSL, 'req', '-new', '-x509', '-nodes', '-days', '1',
                 '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost',
                 '-addext', 'basicConstraints=critical,CA:TRUE', *algorithm,
                 '-keyout', key, '-out', cert])
        pairs[role] = (cert, key)
    return pairs


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def wait_bound(port, process):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise ValueError('Laboratory process exited before readiness')
        with socket.socket() as sock:
            try:
                sock.bind(('127.0.0.1', port))
            except OSError:
                return
        time.sleep(.025)
    raise ValueError('Laboratory listener readiness timeout')


@contextmanager
def process(args, **kwargs):
    proc = subprocess.Popen([str(x) for x in args], **kwargs)
    try:
        yield proc
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=2)


def server_args(port, case, pairs):
    cert, key = pairs['server']
    return [OPENSSL, 's_server', '-accept', f'127.0.0.1:{port}', '-cert', cert, '-key', key,
            '-CAfile', pairs['client'][0], '-Verify', '1', '-verify_return_error',
            '-quiet', *options(case)]


def client_args(address, case, pairs, hostname='localhost', trusted=True, client_cert=True):
    args = [OPENSSL, 's_client', '-connect', address, '-servername', hostname,
            '-verify_hostname', hostname, '-verify_return_error',
            '-CAfile', pairs['server' if trusted else 'untrusted'][0],
            '-brief', '-ign_eof', '-nocommands', *options(case)]
    if client_cert:
        args += ['-cert', pairs['client'][0], '-key', pairs['client'][1]]
    return args


def tls_evidence(diagnostic, case):
    suite = re.search(r'Ciphersuite:\s*(\S+)', diagnostic)
    protocol = re.search(r'Protocol version:\s*(\S+)', diagnostic)
    result = {'suite': suite.group(1) if suite else None,
              'protocol': protocol.group(1) if protocol else None,
              'certificate_verified': bool(re.search(r'Verification:\s*OK\b', diagnostic))}
    result['verified'] = (result['suite'] == CASES[case][0] and result['protocol'] == 'TLSv1.3'
                          and result['certificate_verified'])
    return result


def assess(response, diagnostic, returncode, timed_out, case, name):
    header, separator, body = response.partition(b'\r\n\r\n')
    expected = payload(name)
    content = (bool(separator) and header.startswith(b'HTTP/1.0 200 ') and len(body) == len(expected)
               and hashlib.sha256(body).digest() == hashlib.sha256(expected).digest())
    tls = tls_evidence(diagnostic, case)
    return {'case': case, 'file': name, 'body_bytes': len(body), 'content_verified': content,
            'tls': tls, 'returncode': returncode, 'timed_out': timed_out,
            'passed': not timed_out and returncode == 0 and content and tls['verified']}


def fetch(port, case, pairs, name, **kwargs):
    request = f'GET /{name} HTTP/1.0\r\nHost: localhost\r\nConnection: close\r\n\r\n'.encode()
    started = time.monotonic()
    try:
        proc = command(client_args(f'127.0.0.1:{port}', case, pairs, **kwargs), request, timeout=5)
        row = assess(proc.stdout, proc.stderr.decode(errors='replace'), proc.returncode, False, case, name)
    except subprocess.TimeoutExpired as exc:
        row = assess(exc.stdout or b'', (exc.stderr or b'').decode(errors='replace'), None, True, case, name)
    row['elapsed_ms'] = round((time.monotonic() - started) * 1000)
    return row


@contextmanager
def https_server(public, pairs, case):
    port = free_port()
    with process([*server_args(port, case, pairs), '-WWW'], cwd=public,
                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
        wait_bound(port, proc)
        yield port


def xray_config(role, port, user_id, target_port=None, fixture_port=None):
    if role == 'server':
        return {'log': {'loglevel': 'none'}, 'inbounds': [{'listen': '127.0.0.1', 'port': port,
            'protocol': 'vless', 'settings': {'decryption': 'none', 'clients': [{'id': user_id}]},
            'streamSettings': {'network': 'tcp', 'security': 'none'}}],
            'outbounds': [{'tag': 'fixture', 'protocol': 'freedom'}, {'tag': 'deny', 'protocol': 'blackhole'}],
            'routing': {'rules': [{'type': 'field', 'ip': ['127.0.0.1/32'], 'port': str(fixture_port),
                                  'outboundTag': 'fixture'},
                                 {'type': 'field', 'network': 'tcp,udp', 'outboundTag': 'deny'}]}}
    return {'log': {'loglevel': 'none'}, 'inbounds': [{'listen': '127.0.0.1', 'port': port,
        'protocol': 'socks', 'settings': {'auth': 'noauth', 'udp': False}}],
        'outbounds': [{'protocol': 'vless', 'settings': {'vnext': [{'address': '127.0.0.1',
            'port': target_port, 'users': [{'id': user_id, 'encryption': 'none'}]}]},
            'streamSettings': {'network': 'tcp', 'security': 'none'}}]}


@contextmanager
def xray(directory, name, config):
    path = directory / (name + '.json')
    path.write_text(json.dumps(config))
    checked(['/opt/xray', 'run', '-test', '-config', path])
    with process(['/opt/xray', 'run', '-config', path], stdout=subprocess.DEVNULL,
                 stderr=subprocess.DEVNULL) as proc:
        wait_bound(config['inbounds'][0]['port'], proc)
        yield proc


class Fixture(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests += 1
        if self.path != '/large.bin':
            self.send_error(404)
            return
        body = payload('large.bin')
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.server.requests += 1
        size = int(self.headers.get('Content-Length', '0'))
        if self.path != '/large.bin' or size != SIZES['large.bin']:
            self.send_error(400)
            return
        body = self.rfile.read(size)
        self.server.upload_verified = (len(body) == size and
            hashlib.sha256(body).digest() == hashlib.sha256(payload('large.bin')).digest())
        if not self.server.upload_verified:
            self.send_error(400)
            return
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def vless_test(directory, pairs, wrong_identity=False, upload=False):
    """One stream: SOCKS -> VLESS -> mTLS/GOST -> VLESS -> fixed HTTP fixture.

    OpenSSL CLI processes bridge stdin/stdout to the inner TCP sockets. This is
    deliberately a one-connection lab prototype, not a production proxy daemon.
    """
    case = 'kuznyechik-l'
    server_id = str(uuid.uuid4())
    client_id = str(uuid.uuid4()) if wrong_identity else server_id
    vless_port, tls_port, socks_port = (free_port() for _ in range(3))
    fixture = ThreadingHTTPServer(('127.0.0.1', 0), Fixture)
    fixture.requests, fixture.upload_verified = 0, False
    worker = threading.Thread(target=fixture.serve_forever, daemon=True)
    worker.start()
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    listener.listen(1)
    listener.settimeout(8)
    bridge_port = listener.getsockname()[1]
    errors = []
    with tempfile.TemporaryFile() as diagnostic:
        def client_bridge():
            try:
                with listener.accept()[0] as incoming:
                    with process(client_args(f'127.0.0.1:{tls_port}', case, pairs),
                                 stdin=incoming, stdout=incoming, stderr=diagnostic) as proc:
                        try:
                            proc.wait(timeout=8)
                        except subprocess.TimeoutExpired:
                            pass
            except (OSError, ValueError):
                errors.append('client_bridge_failed')
        try:
            with xray(directory, 'server', xray_config('server', vless_port, server_id,
                                                      fixture_port=fixture.server_port)):
                with socket.create_connection(('127.0.0.1', vless_port), timeout=3) as backend:
                    backend.settimeout(None)
                    with process([*server_args(tls_port, case, pairs), '-naccept', '1'],
                                 stdin=backend, stdout=backend, stderr=subprocess.DEVNULL) as tls_server:
                        wait_bound(tls_port, tls_server)
                        bridge = threading.Thread(target=client_bridge, daemon=True)
                        bridge.start()
                        with xray(directory, 'client', xray_config('client', socks_port, client_id,
                                                                  target_port=bridge_port)):
                            args = ['curl', '--disable', '--silent', '--fail', '--max-time', '5',
                                '--connect-timeout', '3', '--http1.0', '--noproxy', '', '--proto', '=http',
                                '--proxy', f'socks5h://127.0.0.1:{socks_port}',
                                f'http://127.0.0.1:{fixture.server_port}/large.bin']
                            if upload:
                                fixture_file = directory / 'upload.bin'
                                fixture_file.write_bytes(payload('large.bin'))
                                args += ['--header', 'Expect:', '--data-binary', '@' + str(fixture_file)]
                            proc = command(args, timeout=7)
                        bridge.join(timeout=9)
        finally:
            listener.close()
            fixture.shutdown()
            fixture.server_close()
            worker.join(timeout=2)
        diagnostic.seek(0)
        tls = tls_evidence(diagnostic.read().decode(errors='replace'), case)
    content_ok = len(proc.stdout) == SIZES['large.bin'] and hashlib.sha256(proc.stdout).digest() == hashlib.sha256(payload('large.bin')).digest()
    success = (proc.returncode == 0 and content_ok and tls['verified'] and not errors
               and (not upload or fixture.upload_verified))
    return {'case': case, 'wrong_vless_identity': wrong_identity, 'curl_code': proc.returncode,
            'direction': 'upload_and_download' if upload else 'download',
            'body_bytes': len(proc.stdout), 'content_verified': content_ok, 'tls': tls,
            'upload_verified': fixture.upload_verified, 'fixture_requests': fixture.requests,
            'passed': success if not wrong_identity else
                      tls['verified'] and not success and not proc.stdout and fixture.requests == 0}


def selftest(repeats=3):
    results, negatives = [], {}
    with tempfile.TemporaryDirectory(prefix='gost-lab-', dir='/tmp') as temp:
        directory = Path(temp)
        private, public = directory / 'private', directory / 'public'
        private.mkdir(mode=0o700)
        public.mkdir(mode=0o700)
        for name in SIZES:
            (public / name).write_bytes(payload(name))
        identities = {auth: certificates(private, auth) for auth in ('gost', 'rsa')}
        for case, (_, auth) in CASES.items():
            with https_server(public, identities[auth], case) as port:
                for repetition in range(repeats):
                    for name in SIZES:
                        results.append({**fetch(port, case, identities[auth], name), 'round': repetition + 1})
                if case == 'kuznyechik-l':
                    for name, changes in [('wrong_ca', {'trusted': False}),
                                          ('wrong_hostname', {'hostname': 'wrong.localhost'}),
                                          ('no_client_certificate', {'client_cert': False})]:
                        row = fetch(port, case, identities[auth], 'small.bin', **changes)
                        negatives[name] = not row['passed'] and row['body_bytes'] == 0 and not row['timed_out'] and row['returncode'] != 0
        vless = [vless_test(private, identities['gost']), vless_test(private, identities['gost'], upload=True),
                 vless_test(private, identities['gost'], wrong_identity=True)]
    return {'observations': results, 'negative_controls': negatives, 'vless': vless,
            'passed': all(row['passed'] for row in results) and all(negatives.values()) and all(row['passed'] for row in vless)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repeats', type=int, default=3)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 5:
        parser.error('Use 1..5 repeats')
    os.umask(0o077)
    report = {'schema_version': 1, 'checked_at': datetime.now(timezone.utc).isoformat(),
              'role': 'experimental-only', 'production_routing_changed': False,
              'certified_product': False, 'national_ca_tested': False, 'isp_bypass_verified': False,
              'scope': 'Loopback inside an offline container; fresh private lab identities only.',
              'dependencies': json.loads(Path('/opt/gost/release.json').read_text()),
              'openssl_version': checked([OPENSSL, 'version']).stdout.decode().strip(),
              'xray_sha256': hashlib.sha256(Path('/opt/xray').read_bytes()).hexdigest(),
              'xray_version': checked(['/opt/xray', 'version']).stdout.decode().splitlines()[0]}
    try:
        report.update(selftest(args.repeats))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        report.update({'passed': False, 'error': str(exc) if isinstance(exc, ValueError) else type(exc).__name__})
    print(json.dumps(report, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
