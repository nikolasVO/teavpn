#!/usr/bin/env python3
"""Isolated TLS cipher experiments. Successful transfers never imply ISP bypass."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import random
import re
import shutil
import socket
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
CASES = {
    'aes': 'TLS_AES_128_GCM_SHA256',
    'sm4-gcm': 'TLS_SM4_GCM_SM3',
    'sm4-ccm': 'TLS_SM4_CCM_SM3',
}
SIZES = {'small.bin': 4096, 'large.bin': 262144}


def payload(name):
    return hashlib.shake_256(b'TeaVPN cipher lab v1 ' + name.encode()).digest(SIZES[name])


def run(binary, args, data=None, timeout=15):
    return subprocess.run([binary, *args], input=data, capture_output=True, timeout=timeout,
                          env={**os.environ, 'OPENSSL_CONF': os.devnull})


def inventory(binary):
    version = run(binary, ['version']).stdout.decode(errors='replace').strip()
    listing = run(binary, ['ciphers', '-v'])
    names = {line.split()[0] for line in listing.stdout.decode(errors='replace').splitlines() if line.split()}
    return {'version': version, 'binary_sha256': hashlib.sha256(Path(binary).read_bytes()).hexdigest(),
            'tls13_suites_advertised': {name: suite in names for name, suite in CASES.items()},
            'gost_suites_advertised': sorted(name for name in names if 'GOST' in name),
            'note': 'Advertisement is not a successful handshake or product certification.'}


def validate_target(address, port, server_name):
    ip = ipaddress.ip_address(address)
    if ip.is_unspecified or ip.is_multicast or not 1 <= port <= 65535:
        raise ValueError('A unicast numeric IP and port 1..65535 are required')
    if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?', server_name):
        raise ValueError('Invalid TLS server name')
    return f'[{ip}]:{port}' if ip.version == 6 else f'{ip}:{port}'


def assess(response, diagnostic, returncode, timed_out, case, name):
    """Require verified TLS, exact suite and complete content, including its hash."""
    header, separator, body = response.partition(b'\r\n\r\n')
    suite_match = re.search(r'(?:Ciphersuite:|Cipher is|Cipher\s*:)\s*(\S+)', diagnostic)
    negotiated = suite_match.group(1) if suite_match else None
    protocol = re.search(r'Protocol(?: version)?\s*:\s*(\S+)', diagnostic)
    verified = bool(re.search(r'Verification:\s*OK\b', diagnostic))
    content_ok = (bool(separator) and header.startswith(b'HTTP/1.0 200 ') and
                  len(body) == SIZES[name] and
                  hashlib.sha256(body).digest() == hashlib.sha256(payload(name)).digest())
    result = {'case': case, 'file': name, 'expected_bytes': SIZES[name], 'body_bytes': len(body),
              'returncode': returncode, 'timed_out': timed_out, 'negotiated_suite': negotiated,
              'protocol': protocol.group(1) if protocol else None,
              'certificate_verified': verified, 'content_verified': content_ok}
    result['passed'] = (not timed_out and returncode == 0 and verified and content_ok and
                        negotiated == CASES[case] and result['protocol'] == 'TLSv1.3')
    if not result['passed']:
        if timed_out:
            reason = 'timeout_not_proof_of_filtering'
        elif 'certificate verify failed' in diagnostic.lower() or 'Verification error:' in diagnostic:
            reason = 'certificate_verification_failed'
        elif negotiated is None:
            reason = 'client_or_handshake_failure_not_proof_of_filtering'
        elif not content_ok:
            reason = 'http_or_incomplete_or_wrong_content'
        else:
            reason = 'unexpected_tls_or_process_result'
        result['failure'] = reason
    return result


def probe(binary, address, port, server_name, ca, case, name, timeout=15, sm2=True):
    target = validate_target(address, port, server_name)
    args = ['s_client', '-connect', target, '-servername', server_name,
            '-verify_hostname', server_name, '-CAfile', str(ca), '-verify_return_error',
            '-tls1_3', '-ciphersuites', CASES[case], '-brief', '-ign_eof']
    if sm2:
        # Identical authentication and key exchange for the AES/SM4 comparison.
        args += ['-sigalgs', 'sm2sig_sm3', '-groups', 'SM2']
    request = f'GET /{name} HTTP/1.0\r\nHost: {server_name}\r\nConnection: close\r\n\r\n'.encode()
    started = time.monotonic()
    try:
        proc = run(binary, args, request, timeout)
        response, diagnostic, code, timed_out = proc.stdout, proc.stderr, proc.returncode, False
    except subprocess.TimeoutExpired as exc:
        response, diagnostic, code, timed_out = exc.stdout or b'', exc.stderr or b'', None, True
    result = assess(response, diagnostic.decode(errors='replace'), code, timed_out, case, name)
    result['elapsed_ms'] = round((time.monotonic() - started) * 1000)
    return result


def certificate(binary, directory, kind):
    cert, key = directory / (kind + '.pem'), directory / (kind + '.key')
    algorithm = ['-newkey', 'SM2', '-sm3'] if kind == 'sm2' else ['-newkey', 'rsa:2048']
    proc = run(binary, ['req', '-new', '-x509', '-nodes', '-days', '1', '-subj', '/CN=localhost',
                        '-addext', 'subjectAltName=DNS:localhost', *algorithm,
                        '-keyout', str(key), '-out', str(cert)])
    if proc.returncode:
        raise ValueError('Local certificate generation failed for ' + kind)
    return cert, key


@contextmanager
def server(binary, directory, cert, key, sm2):
    with socket.socket() as reservation:
        reservation.bind(('127.0.0.1', 0))
        port = reservation.getsockname()[1]
    args = [binary, 's_server', '-accept', f'127.0.0.1:{port}', '-cert', str(cert),
            '-key', str(key), '-tls1_3', '-WWW', '-quiet']
    if sm2:
        args += ['-sigalgs', 'sm2sig_sm3', '-groups', 'SM2']
    proc = subprocess.Popen(args, cwd=directory, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            env={**os.environ, 'OPENSSL_CONF': os.devnull})
    try:
        deadline = time.monotonic() + 5
        while True:
            if proc.poll() is not None:
                raise ValueError('Local TLS server failed to start')
            try:
                with socket.create_connection(('127.0.0.1', port), timeout=.1):
                    break
            except OSError:
                if time.monotonic() >= deadline:
                    raise ValueError('Local TLS server readiness timeout')
                time.sleep(.05)
        yield port
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)


def series(binary, address, port, name, ca, repeats, timeout, cases, sm2=True):
    observations = []
    for repetition in range(repeats):
        order = list(cases)
        random.SystemRandom().shuffle(order)
        for case in order:
            for filename in SIZES:
                row = probe(binary, address, port, name, ca, case, filename, timeout, sm2)
                row['round'] = repetition + 1
                observations.append(row)
    return observations


def selftest(binary, repeats):
    observations = []
    with tempfile.TemporaryDirectory(prefix='teavpn-cipher-') as temp:
        directory = Path(temp)
        private, public = directory / 'private', directory / 'public'
        private.mkdir(mode=0o700)
        public.mkdir(mode=0o700)
        for name in SIZES:
            (public / name).write_bytes(payload(name))
        rsa_cert, rsa_key = certificate(binary, private, 'rsa')
        with server(binary, public, rsa_cert, rsa_key, False) as port:
            rows = series(binary, '127.0.0.1', port, 'localhost', rsa_cert, repeats, 10, ['aes'], False)
            for row in rows:
                row['control'] = 'ordinary_rsa_certificate'
            observations.extend(rows)
        cert, key = certificate(binary, private, 'sm2')
        with server(binary, public, cert, key, True) as port:
            observations.extend(series(binary, '127.0.0.1', port, 'localhost', cert, repeats, 10, CASES))
            # A different CA must fail even though it is generated by the same tool.
            negative = probe(binary, '127.0.0.1', port, 'localhost', rsa_cert, 'aes', 'small.bin')
            wrong_name = probe(binary, '127.0.0.1', port, 'wrong.localhost', cert, 'aes', 'small.bin')
    ca_rejected = negative.get('failure') == 'certificate_verification_failed'
    name_rejected = wrong_name.get('failure') == 'certificate_verification_failed'
    return {'observations': observations,
            'wrong_ca_rejected': ca_rejected, 'wrong_hostname_rejected': name_rejected,
            'gost': {'status': 'not_tested', 'reason': 'A working GOST TLS stack and matching certificates are required; this lab does not certify products.'},
            'selftest_passed': all(row['passed'] for row in observations) and ca_rejected and name_rejected}


def save_report(report, output):
    output = output or ROOT / 'artifacts/cipher-lab/reports' / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json')
    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    return str(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['inventory', 'selftest', 'fixtures', 'probe'])
    parser.add_argument('--openssl', default='openssl')
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--timeout', type=int, default=15)
    parser.add_argument('--address')
    parser.add_argument('--port', type=int, default=443)
    parser.add_argument('--server-name')
    parser.add_argument('--ca', type=Path)
    parser.add_argument('--directory', type=Path, default=ROOT / 'artifacts/cipher-lab/fixtures')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 5 or not 1 <= args.timeout <= 30:
        parser.error('Use 1..5 repeats and a timeout of 1..30 seconds')
    os.umask(0o077)
    try:
        if args.mode == 'fixtures':
            args.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            for name in SIZES:
                with (args.directory / name).open('xb') as stream:
                    stream.write(payload(name))
            print(json.dumps({'fixtures': str(args.directory), 'sizes': SIZES}))
            return 0
        binary = shutil.which(args.openssl)
        if not binary:
            raise ValueError('TLS executable not found')
        binary = str(Path(binary).resolve())
        report = {'version': 1, 'checked_at': datetime.now(timezone.utc).isoformat(),
                  'mode': args.mode, 'client': inventory(binary), 'restrictions_verified': False,
                  'isp_bypass_verified': False, 'mikrotik_tested': False,
                  'note': 'Only probe traverses the current network. Local selftest does not traverse an ISP. No certification claim is tested.'}
        if args.mode == 'selftest':
            report.update(selftest(binary, args.repeats))
        elif args.mode == 'probe':
            if not args.address or not args.server_name or not args.ca or not args.ca.is_file():
                raise ValueError('probe requires --address, --server-name and a dedicated --ca file')
            report['target'] = validate_target(args.address, args.port, args.server_name)
            report['observations'] = series(binary, args.address, args.port, args.server_name,
                                            args.ca, args.repeats, args.timeout, CASES)
        output = save_report(report, args.output)
        print(json.dumps({'report': output, **report}, indent=2))
        if args.mode == 'selftest':
            return 0 if report['selftest_passed'] else 1
        if args.mode == 'probe':
            return 0 if all(row['passed'] for row in report['observations']) else 1
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        # Do not export raw TLS subprocess logs, certificates or private keys.
        print(json.dumps({'error': str(exc) if isinstance(exc, ValueError) else type(exc).__name__}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
