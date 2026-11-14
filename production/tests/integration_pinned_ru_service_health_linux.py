"""Owned Linux-container fixture for real core reset, exact overlay and drain.

The systemd restart callback invokes the same real manager in this disposable
container; it cannot exercise a host unit. Synthetic loopback plaintext VLESS
traffic tests the overlay, not public TLS/geo attestation. No production paths
are available outside the container. No snapshot is ACKed without a collector.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'deploy/teavpn'), str(ROOT/'production/api/services')]
import pinned_ru_service_health as health
import pinned_ru_runtime as runtime
import pinned_ru_stats as stats
from pinned_ru.compiler import compile_gateway, credential
from pinned_ru.policy import CAPABILITIES, mandatory_domains


def free_port():
    with socket.socket() as stream:
        stream.bind(('127.0.0.1', 0)); return stream.getsockname()[1]


def main():
    assert sys.platform == 'linux' and os.geteuid() == 0 and Path('/.dockerenv').exists()
    assert os.environ.get('TEAVPN_SERVICE_HEALTH_FIXTURE') == '1'
    os.umask(0o077)
    # The core correctly blocks private targets. A public-shaped /32 exists
    # only on this network-none container's loopback; nothing reaches Google.
    subprocess.run(['/usr/sbin/ip', 'address', 'add', '8.8.8.8/32', 'dev', 'lo'], check=True)
    owner = str(uuid.uuid4())
    work = Path(tempfile.mkdtemp(prefix='teavpn-service-health-fixture-'))
    directory = work/'runtime'; directory.mkdir(mode=0o700)
    source = Path(os.environ['TEAVPN_FIXTURE_XRAY'])
    binary = work/'xray'; shutil.copyfile(source, binary); binary.chmod(0o755)
    binary_sha = hashlib.sha256(binary.read_bytes()).hexdigest()
    legacy = subprocess.Popen(['sleep', '90'])
    legacy_identity = runtime.process_identity(legacy.pid)
    legacy_config = work/'unrelated-legacy.json'; legacy_config.write_text('{"unchanged":true}')
    legacy_sha = hashlib.sha256(legacy_config.read_bytes()).hexdigest()
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            payload = b'owned-controlled-service-response'
            self.send_response(200); self.send_header('Content-Length', str(len(payload))); self.end_headers(); self.wfile.write(payload)
        def log_message(self, *args): pass
    server = ThreadingHTTPServer(('8.8.8.8', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    ingress, api = free_port(), free_port()
    policy = {'schema_version': 1, 'policy_version': 1, 'mode': 'PINNED_RU_STRICT',
        'issued_at': datetime.now(timezone.utc).isoformat(), 'mandatory_domains': mandatory_domains(),
        'min_safe_policy_schema': 1, 'min_safe_client_version': 6, 'min_safe_router_version': '0.2.0', 'capabilities': CAPABILITIES}
    role = {'policy': policy, 'dedicated_process': True, 'inbound_tags': ['strict'], 'local_egress_id': 'fixture-ru',
        'egresses': [{'id': 'fixture-ru', 'role': 'RU_LOCAL_EGRESS', 'country_code': 'RU', 'approved': True,
            'approved_exit_ips': ['8.8.8.8'], 'observed_exit_ip': '8.8.8.8', 'supports_udp': True,
            'health': {'status': 'UP', 'last_success_at': time.time()}}],
        'profiles': [{'owner_uuid': owner, 'subscription_id': 'synthetic-fixture', 'inbound_tag': 'strict', 'countries': ['DE']}]}
    base = {'log': {'loglevel': 'debug'}, 'inbounds': [
        {'tag': 'strict', 'listen': '127.0.0.1', 'port': ingress, 'protocol': 'vless', 'settings': {'clients': [], 'decryption': 'none'}},
        {'tag': 'api-in', 'listen': '127.0.0.1', 'port': api, 'protocol': 'dokodemo-door', 'settings': {'address': '127.0.0.1'}}],
        'api': {'tag': 'api', 'services': ['StatsService']}, 'stats': {},
        'policy': {'levels': {'0': {'statsUserUplink': True, 'statsUserDownlink': True}}},
        'dns': {'hosts': {'domain:ozon.ru': '8.8.8.8', 'domain:wildberries.ru': '8.8.8.8'}, 'servers': ['localhost']},
        'routing': {'rules': [{'type': 'field', 'inboundTag': ['api-in'], 'outboundTag': 'api'}]}, 'outbounds': []}
    descriptor = work/'descriptor.json'
    settings = {'directory': str(directory), 'manifest': str(work/'manifest.json'), 'base_config': str(work/'base.json'),
        'binary': str(binary), 'binary_sha256': binary_sha, 'stats_address': '127.0.0.1:'+str(api), 'accounting': 'ingress'}
    runtime.atomic_json(descriptor, settings); runtime.atomic_json(Path(settings['manifest']), role); runtime.atomic_json(Path(settings['base_config']), base)
    etc = Path('/etc/teavpn'); etc.mkdir(exist_ok=True)
    assert not (etc/'clients.json').exists()
    runtime.atomic_json(etc/'clients.json', [{'uuid': owner, 'status': 'active', 'is_service': True}])
    stats.DESCRIPTOR = descriptor
    health.CGROUP = Path('/proc/self/cgroup').read_text()
    restarts = []
    def restart():
        current = stats.private_json(settings['manifest'])
        config, _ = compile_gateway(base, current, {owner})
        runtime.apply(directory, binary, binary_sha, config, accounting='ingress')
        restarts.append(True)
    def request(domain):
        data = b''
        try:
            with socket.create_connection(('127.0.0.1', ingress), timeout=3) as stream:
                stream.settimeout(3)
                name = domain.encode()
                stream.sendall(b'\x00'+uuid.UUID(credential(owner, 'DE')).bytes+b'\x00\x01'+server.server_port.to_bytes(2,'big')
                    +b'\x02'+bytes([len(name)])+name+b'GET / HTTP/1.1\r\nHost: '+name+b'\r\nConnection: close\r\n\r\n')
                while True:
                    part = stream.recv(65536)
                    if not part: break
                    data += part
        except (ConnectionError, TimeoutError): pass
        return b'owned-controlled-service-response' in data
    try:
        restart(); before = stats.private_json(directory/'process.json')
        assert request('ozon.ru') and request('wildberries.ru')
        live = stats.sample(); assert live['billable'] is True and live['xray']['stat']
        now = time.time()
        noop = {'schema_version': 1, 'revision': 1, 'generated_at': now, 'pairs': []}
        assert health.apply(noop, descriptor=descriptor, restart=restart)['changed'] is False
        assert stats.private_json(directory/'process.json') == before and len(restarts) == 1
        denial = {'schema_version': 1, 'revision': 2, 'generated_at': time.time(), 'pairs': [{
            'service_id': 'ozon-ru', 'egress_id': 'fixture-ru', 'exit_ip': '8.8.8.8',
            'status': 'CONFIRMED_SERVICE_DENY', 'deny_until': time.time()+1800, 'checked_at': time.time()}]}
        reset_receipt = health.apply(denial, descriptor=descriptor, restart=restart)
        assert reset_receipt['changed'] is True and reset_receipt['old_connections_reset_at']
        assert reset_receipt['reset_elapsed_seconds'] < 10
        after = stats.private_json(directory/'process.json')
        old_identity = runtime.process_identity(before['pid'])
        assert after['pid'] != before['pid'] and (old_identity is None or not old_identity['command'])
        assert not request('ozon.ru') and request('wildberries.ru')
        receipts = stats.drained(directory)
        assert len(receipts) == 1 and receipts[0]['billable'] and any(int(r['value']) > 0 for r in receipts[0]['xray']['stat'])
        current = stats.private_json(settings['manifest'])
        stripped = deepcopy(current); stripped['egresses'][0].pop('services', None)
        assert stripped == role
        released = {'schema_version': 1, 'revision': 3, 'generated_at': time.time(), 'pairs': []}
        assert health.apply(released, descriptor=descriptor, restart=restart)['changed'] is True
        assert request('ozon.ru') and request('wildberries.ru')
        assert runtime.process_identity(legacy.pid) == legacy_identity
        assert hashlib.sha256(legacy_config.read_bytes()).hexdigest() == legacy_sha
        print(json.dumps({'passed': True, 'actual_binary_sha256': binary_sha, 'real_core_generations': len(restarts),
            'no_op_kept_pid': True, 'old_sessions_reset': True, 'controlled_nonzero_counter_receipt': True,
            'other_service_preserved': True, 'manual_release_recovered': True, 'unrelated_process_config_unchanged': True,
            'reset_elapsed_seconds': reset_receipt['reset_elapsed_seconds'],
            'production_contacted': False, 'systemd_callback_fixture': True}))
    except BaseException:
        import re
        diagnostic = (directory/'core.log').read_text()[-6000:] if (directory/'core.log').exists() else ''
        print(re.sub(r'[0-9a-f]{8}-[0-9a-f-]{27,}', '<synthetic-owner>', diagnostic), file=sys.stderr)
        raise
    finally:
        runtime.stop(directory)
        legacy.terminate(); legacy.wait(timeout=3)
        server.shutdown(); server.server_close(); thread.join(timeout=3)
        (etc/'clients.json').unlink(missing_ok=True)
        shutil.rmtree(work)


if __name__ == '__main__': main()
