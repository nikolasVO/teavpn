"""Bounded public-address canary. Input credentials and raw bodies never leave RAM."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import select
import socket
import subprocess
import tempfile
import time
from types import SimpleNamespace

@contextmanager
def process(args, **kwargs):
    child = subprocess.Popen([str(x) for x in args], **kwargs)
    try: yield child
    finally:
        if child.poll() is None:
            child.terminate()
            try: child.wait(timeout=3)
            except subprocess.TimeoutExpired: child.kill(); child.wait(timeout=3)


def free_port():
    with socket.socket() as connection:
        connection.bind(('127.0.0.1', 0)); return connection.getsockname()[1]


lab = SimpleNamespace(process=process, free_port=free_port)
XRAY = os.environ.get('TEA_GOST_PROBE_XRAY', '/opt/xray')
BRIDGE = os.environ.get('TEA_GOST_PROBE_BRIDGE', '/bridge/tea-gost')


def curl(port, url, expected_size=None):
    start = time.monotonic()
    result = subprocess.run(['curl', '--disable', '--silent', '--fail', '--max-time', '20',
        '--connect-timeout', '10', '--proto', '=https', '--noproxy', '',
        '--proxy', f'socks5h://127.0.0.1:{port}', url], capture_output=True, timeout=23)
    body = result.stdout
    return {'passed': result.returncode == 0 and bool(body) and (expected_size is None or len(body) == expected_size),
            'curl_code': result.returncode, 'bytes': len(body), 'sha256': hashlib.sha256(body).hexdigest(),
            'request_duration_ms': round((time.monotonic() - start) * 1000)}, body


def config(settings, port, *, local_port=None, wrong_identity=False):
    identity = settings['identity']
    user = {'id': '22222222-2222-4222-8222-222222222222' if wrong_identity else identity['id'], 'encryption': 'none'}
    if identity['flow']: user['flow'] = identity['flow']
    return {'log': {'loglevel': 'none'}, 'inbounds': [{'listen': '127.0.0.1', 'port': port,
        'protocol': 'socks', 'settings': {'auth': 'noauth', 'udp': False}}],
        'outbounds': [{'protocol': 'vless', 'settings': {'vnext': [{'address': '127.0.0.1' if local_port else settings['host'],
            'port': local_port or 443, 'users': [user]}]}, 'streamSettings': {'network': 'tcp', 'security': 'reality',
                'realitySettings': {'serverName': identity['server_name'], 'fingerprint': 'firefox',
                    'publicKey': identity['public_key'], 'shortId': identity['short_id']}}}]}


@contextmanager
def xray(directory, name, value):
    path = directory / (name + '.json'); path.write_text(json.dumps(value)); path.chmod(0o600)
    with lab.process([XRAY, 'run', '-config', path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
        deadline = time.monotonic() + 5
        while True:
            if proc.poll() is not None: raise RuntimeError('Probe Xray startup failed')
            try:
                with socket.create_connection(('127.0.0.1', value['inbounds'][0]['port']), timeout=.1): break
            except OSError:
                if time.monotonic() >= deadline: raise RuntimeError('Probe SOCKS readiness timeout')
                time.sleep(.025)
        yield


def run():
    settings = json.loads(Path(os.environ.get('TEA_GOST_PROBE_INPUT', '/private.json')).read_text())
    report = {'isp_bypass_verified': False, 'operator_restrictions_tested': False,
              'physical_mobile_tested': False, 'customer_profiles_changed': False,
              'network_vantage': os.environ.get('TEA_GOST_PROBE_VANTAGE', 'Container NAT through existing host routing; no operator whitelist assertion.')}
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        certificate = directory / 'server.pem'; certificate.write_text(settings['certificate_pem'])
        socks = lab.free_port()
        with xray(directory, 'control', config(settings, socks)):
            control, body = curl(socks, 'https://www.cloudflare.com/cdn-cgi/trace')
            control['egress_verified'] = ('ip=' + settings['host']) in body.decode(errors='replace').splitlines()
            report['direct_control'] = control
            report['direct_health'], _ = curl(socks, 'https://teavpn.cc/api/health')
        args = [BRIDGE, 'client', '127.0.0.1', '0', settings['host'], str(settings['port']),
                settings['server_name'], str(certificate), '-', '-', '-', '150']
        with lab.process(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                         env={**os.environ, 'OPENSSL_CONF': '/dev/null', 'LD_LIBRARY_PATH': ''}) as bridge:
            if not select.select([bridge.stdout], [], [], 5)[0]: raise RuntimeError('Probe bridge readiness timeout')
            ready = json.loads(bridge.stdout.readline())
            with xray(directory, 'gost', config(settings, socks, local_port=ready['port'])):
                trace, body = curl(socks, 'https://www.cloudflare.com/cdn-cgi/trace')
                trace['egress_verified'] = ('ip=' + settings['host']) in body.decode(errors='replace').splitlines()
                report['gost_trace'] = trace
                report['health'], _ = curl(socks, 'https://teavpn.cc/api/health')
                with ThreadPoolExecutor(max_workers=4) as pool:
                    report['downloads'] = list(pool.map(lambda _: curl(socks,
                        'https://speed.cloudflare.com/__down?bytes=262144', 262144)[0], range(8)))
            with xray(directory, 'denied', config(settings, socks, local_port=ready['port'], wrong_identity=True)):
                denied, body = curl(socks, 'https://www.cloudflare.com/cdn-cgi/trace')
                report['wrong_vless_uuid_rejected'] = not denied['passed'] and denied['curl_code'] != 7 and not body
            bridge.terminate(); bridge.wait(timeout=5)
            report['native_bridge'] = json.loads(bridge.stdout.readline())
    report['passed'] = (report['direct_control']['passed'] and report['direct_control']['egress_verified'] and report['direct_health']['passed']
        and report['gost_trace']['passed'] and report['gost_trace']['egress_verified'] and report['health']['passed']
        and all(row['passed'] for row in report['downloads']) and report['wrong_vless_uuid_rejected']
        and report['native_bridge']['authenticated'] >= 11)
    return report


if __name__ == '__main__':
    os.umask(0o077)
    try:
        result = run()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyError) as exc:
        result = {'passed': False, 'error_type': type(exc).__name__, 'isp_bypass_verified': False}
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result['passed'] else 1)
