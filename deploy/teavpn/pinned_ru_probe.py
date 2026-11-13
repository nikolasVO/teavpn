"""Standalone authenticated egress probes for nodes without the API package.

The fixed public-target and credential-on-stdin contracts match infra_verify;
this module deliberately requires only Python's standard library.
"""
import ipaddress
import json
import os
from pathlib import Path
import secrets
import signal
import sys
import socket
import subprocess
import tempfile
import time
from urllib.parse import urlsplit


def public_addresses(answers):
    addresses = list(dict.fromkeys(answer[4][0] for answer in answers))
    if not addresses or len(addresses) > 32:
        raise ValueError('DNS returned no bounded public address set')
    if any(not ipaddress.ip_address(address).is_global for address in addresses):
        raise ValueError('Endpoint resolves to a prohibited address')
    return addresses


def approved_target(document):
    if not isinstance(document, dict) or set(document) != {'url','expected_egress_ips'}:
        raise ValueError('Probe target requires URL and expected egress IP allowlist')
    url = urlsplit(document['url'])
    if url.scheme != 'https' or not url.hostname or url.port not in (None,443) or url.username or url.password or url.fragment or url.query:
        raise ValueError('Probe target must be an HTTPS host on port 443 without credentials or query')
    if any(ord(char) < 32 for char in document['url']):
        raise ValueError('Invalid probe target')
    expected = [str(ipaddress.ip_address(value)) for value in document['expected_egress_ips']]
    if not expected or any(not ipaddress.ip_address(value).is_global for value in expected):
        raise ValueError('Expected public egress IPs must be explicitly specified')
    answers = socket.getaddrinfo(url.hostname, 443, type=socket.SOCK_STREAM)
    addresses = public_addresses(answers)
    return url, addresses[0], expected


def _probe_direct(outbound, target, *, scratch=None, binary='/usr/local/bin/xray', timeout_seconds=15):
    if not 1 <= timeout_seconds <= 30:
        raise ValueError('Invalid probe timeout')
    url, address, expected = approved_target(target)
    with socket.socket() as reservation:
        reservation.bind(('127.0.0.1', 0))
        port = reservation.getsockname()[1]
    username, password = secrets.token_hex(12), secrets.token_hex(24)
    config = {'log': {'loglevel': 'none'}, 'inbounds': [
        {'tag': 'probe', 'listen': '127.0.0.1', 'port': port, 'protocol': 'socks',
         'settings': {'auth': 'password', 'accounts': [{'user': username, 'pass': password}], 'udp': False}}],
              'outbounds': [{**outbound, 'tag': 'proxy'}],
              'routing': {'rules': [{'type': 'field', 'inboundTag': ['probe'], 'outboundTag': 'proxy'}]}}
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix='work-', dir=scratch) as directory:
        os.chmod(directory, 0o700)
        path = Path(directory) / 'config.json'
        path.write_text(json.dumps(config))
        path.chmod(0o600)
        subprocess.run([binary, 'run', '-test', '-config', str(path)], capture_output=True, timeout=20, check=True)
        process = subprocess.Popen([binary, 'run', '-config', str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise ValueError('Isolated Xray probe failed to start')
                try:
                    with socket.create_connection(('127.0.0.1', port), timeout=0.1):
                        break
                except OSError:
                    time.sleep(0.05)
            else:
                raise ValueError('Isolated Xray probe did not become ready')
            connect_address = '[' + address + ']' if ':' in address else address
            # Credentials are supplied on stdin, not process command lines.
            curl_config = '\n'.join([
                'silent', 'show-error', 'fail', f'max-time = {timeout_seconds}', f'connect-timeout = {min(5, timeout_seconds)}', 'max-redirs = 0',
                'max-filesize = 1024', 'proto = "=https"',
                'noproxy = ""',
                f'proxy = "socks5h://127.0.0.1:{port}"', f'proxy-user = "{username}:{password}"',
                'url = ' + json.dumps(target['url']),
                f'connect-to = "{url.hostname}:443:{connect_address}:443"', ''])
            response = subprocess.run(['/usr/bin/curl','--disable','--config','-'], input=curl_config, text=True,
                                      capture_output=True, timeout=timeout_seconds + 2, check=True)
            measured_ip = str(ipaddress.ip_address(response.stdout.strip()))
            if measured_ip not in expected:
                raise ValueError('Authenticated egress did not match the configured foreign exit')
            return {'vpn_handshake': True, 'transit': True, 'measured_exit_ip': measured_ip,
                    'route_probe_duration_ms': round((time.monotonic() - started) * 1000, 2)}
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


def probe_xray(outbound, target, *, binary='/usr/local/bin/xray', timeout_seconds=3):
    """Bound DNS, native startup and authenticated traffic by one deadline.

    The caller owns both scratch and the whole child process group. Credentials
    travel only on stdin and private files, never argv, environment or logs.
    A deadline may add at most one second of bounded process-group cleanup.
    """
    if type(timeout_seconds) is not int or not 1 <= timeout_seconds <= 30:
        raise ValueError('Invalid probe timeout')
    with tempfile.TemporaryDirectory(prefix='teavpn-pinned-probe-') as scratch:
        os.chmod(scratch, 0o700)
        request = json.dumps({'outbound': outbound, 'target': target, 'binary': binary,
                              'timeout_seconds': timeout_seconds, 'scratch': scratch})
        started = time.monotonic()
        process = subprocess.Popen([sys.executable, '-I', '-S', str(Path(__file__).resolve()),
                                    '--probe-child'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, text=True, start_new_session=True)
        try:
            output, _ = process.communicate(request, timeout=timeout_seconds)
            if process.returncode or len(output) > 4096:
                raise ValueError('Authenticated egress probe failed')
            receipt = json.loads(output)
            if (set(receipt) != {'vpn_handshake', 'transit', 'measured_exit_ip', 'route_probe_duration_ms'}
                    or receipt['vpn_handshake'] is not True or receipt['transit'] is not True):
                raise ValueError('Invalid authenticated probe receipt')
            receipt['route_probe_duration_ms'] = round((time.monotonic()-started)*1000, 2)
            return receipt
        finally:
            # A normal child exit can still leave a failed native subprocess.
            # Its session was created by this Popen; never choose a PID from IO.
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=.25)
            except subprocess.TimeoutExpired:
                pass
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait(timeout=.75)
            for stream in (process.stdin, process.stdout):
                if stream is not None:
                    stream.close()


def _child():
    try:
        raw = sys.stdin.read(1_000_001)
        if len(raw) > 1_000_000:
            raise ValueError('Probe request too large')
        request = json.loads(raw)
        scratch = Path(request['scratch'])
        info = scratch.lstat()
        if scratch.is_symlink() or not scratch.is_dir() or info.st_uid != os.geteuid() or info.st_mode & 0o777 != 0o700:
            raise ValueError('Private owned scratch required')
        result = _probe_direct(request['outbound'], request['target'], scratch=scratch,
                               binary=request['binary'], timeout_seconds=request['timeout_seconds'])
        print(json.dumps(result), flush=True)
    except Exception:
        # Exceptions can include credentials/configuration; emit no traceback.
        raise SystemExit(1)


if __name__ == '__main__':
    os.umask(0o077)
    if sys.argv[1:] != ['--probe-child']:
        raise SystemExit(2)
    _child()
