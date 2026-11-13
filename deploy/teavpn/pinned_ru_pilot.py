#!/usr/bin/env python3
"""Prepare or execute an isolated production-network strict acceptance fixture.

Requires the owner's existing pinned-host SSH helper, never passwords on argv.
Temporary processes, source-scoped firewall rules, certificates and UUIDs are
removed in finally. This does not activate a customer, publish a route or replace
the legacy Xray binary/config/service. All generated material is private output.
"""
import argparse
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import ipaddress
import json
import os
from pathlib import Path
import secrets
import shlex
import socket
import struct
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'production/api'))
from services.pinned_ru.compiler import credential, strict_client_runtime
from services.pinned_ru.policy import CAPABILITIES, MODE, mandatory_domains

NODES = {'ru3': '193.106.175.39', 'ru4': '193.106.175.37', 'de': '45.129.242.244'}


def free_port():
    with socket.socket() as connection:
        connection.bind(('127.0.0.1', 0))
        return connection.getsockname()[1]


def private_json(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n')
    path.chmod(0o600)


def issue_certificate(ca, ca_key, names):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    certificate = x509.CertificateBuilder().subject_name(x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, names[0])])).issuer_name(ca.subject).public_key(key.public_key()).serial_number(
        x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(hours=2)).add_extension(
        x509.SubjectAlternativeName([x509.DNSName(name) for name in names]), critical=False).sign(ca_key, hashes.SHA256())
    return (certificate.public_bytes(serialization.Encoding.PEM).decode(),
            key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode())


def outbound(address, identity, ca_file):
    return {'protocol': 'vless', 'settings': {'vnext': [{'address': address, 'port': 28443,
        'users': [{'id': identity, 'encryption': 'none'}]}]}, 'streamSettings': {'network': 'tcp', 'security': 'tls',
        'tlsSettings': {'serverName': 'strict-transit.example', 'certificates': [{'certificateFile': str(ca_file), 'usage': 'verify'}]}}}


def server_config(directory, identity=None, gateway=False):
    inbound = {'tag': 'strict', 'listen': '127.0.0.1' if gateway else '0.0.0.0', 'port': 28443,
        'protocol': 'vless', 'settings': {'decryption': 'none', 'clients': [] if gateway else [
            {'id': identity, 'email': 'isolated-pilot-infrastructure'}]},
        'streamSettings': {'network': 'tcp', 'security': 'tls', 'tlsSettings': {'certificates': [
            {'certificateFile': str(directory / 'transit.pem'), 'keyFile': str(directory / 'transit-key.pem')}]}}}
    return {'log': {'loglevel': 'none'}, 'inbounds': [inbound,
        {'tag': 'api-in', 'listen': '127.0.0.1', 'port': 28445, 'protocol': 'dokodemo-door', 'settings': {'address': '127.0.0.1'}}],
        'stats': {}, 'api': {'tag': 'api', 'services': ['StatsService']},
        'policy': {'levels': {'0': {'statsUserUplink': True, 'statsUserDownlink': True}}},
        'outbounds': [{'protocol': 'freedom', 'tag': 'direct', 'settings': {'redirect': NODES['de'] + ':28444'}}],
        'routing': {'rules': [{'type': 'field', 'inboundTag': ['api-in'], 'outboundTag': 'api'}]}}


def dns_query(listen, domain):
    question = b''.join(bytes([len(label)]) + label.encode() for label in domain.split('.')) + b'\0' + struct.pack('!HH', 1, 1)
    packet = struct.pack('!HHHHHH', 42, 0x100, 1, 0, 0, 0) + question
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as connection:
        connection.settimeout(3)
        connection.sendto(packet, ('127.0.0.1', listen))
        response = connection.recv(8192)
    if struct.unpack('!HHHHHH', response[:12])[3] == 0:
        raise ValueError('Pilot synthetic DNS returned no mapping')
    return socket.inet_ntoa(response[-4:])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--operator-helper', type=Path, required=True)
    parser.add_argument('--host-binary', type=Path, required=True)
    parser.add_argument('--server-binary', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--quick-accounting', action='store_true', help='Recheck durable restart/ACK without repeating the measured failure timers')
    parser.add_argument('--direct-ssh', action='store_true', help='Use the same pinned identity/host keys without the optional jump host')
    args = parser.parse_args()
    os.umask(0o077)
    output = args.output.resolve()
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    spec = importlib.util.spec_from_file_location('pilot_operator', args.operator_helper.resolve())
    operator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(operator)
    # macOS TMPDIR may exceed Unix-domain socket's 104-byte path limit.
    control_directory = Path(tempfile.mkdtemp(prefix='tvpn-pilot-', dir='/tmp'))
    original_ssh = operator.ssh
    def pilot_ssh(host):
        argv = original_ssh(host)
        if args.direct_ssh:
            filtered = []
            index = 0
            while index < len(argv):
                if argv[index] == '-o' and index + 1 < len(argv) and argv[index + 1].startswith('ProxyCommand='):
                    index += 2
                else:
                    filtered.append(argv[index])
                    index += 1
            argv = filtered
        return argv[:-1] + ['-o', 'ControlMaster=auto', '-o', 'ControlPersist=120',
            '-o', 'ControlPath=' + str(control_directory / '%C')] + argv[-1:]
    operator.ssh = pilot_ssh
    nonce = secrets.token_hex(8)
    remote_name = 'strict-pilot-' + nonce
    remote = Path('/root/teavpn-migration-stage') / remote_name
    server_binary = args.server_binary.resolve()
    host_binary = args.host_binary.resolve()
    binary_sha = hashlib.sha256(server_binary.read_bytes()).hexdigest()
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Isolated TeaVPN pilot ' + nonce)])
    ca = x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(ca_key.public_key()).serial_number(
        x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(hours=2)).add_extension(
        x509.BasicConstraints(ca=True, path_length=None), critical=True).sign(ca_key, hashes.SHA256())
    ca_pem = ca.public_bytes(serialization.Encoding.PEM).decode()
    (output / 'ca.pem').write_text(ca_pem)
    owner, ru4_identity, de_identity = str(uuid4()), str(uuid4()), str(uuid4())
    fixtures = {}
    for name, host in NODES.items():
        transit_cert, transit_key = issue_certificate(ca, ca_key, ['strict-transit.example'])
        files = {'ca.pem': ca_pem, 'transit.pem': transit_cert, 'transit-key.pem': transit_key}
        if name == 'de':
            endpoint_cert, endpoint_key = issue_certificate(ca, ca_key,
                ['strict-health.example', 'foreign.example'] + mandatory_domains() + ['api.' + name for name in mandatory_domains()])
            files.update({'endpoint.pem': endpoint_cert, 'endpoint-key.pem': endpoint_key})
        allow = [(NODES['ru3'], 28443, 'ACCEPT')] if name in ('ru4', 'de') else []
        if name == 'de':
            allow += [(source, 28444, 'ACCEPT') for source in (NODES['ru3'], NODES['ru4'])]
        fixtures[name] = {'files': files, 'allow': allow, 'endpoint': name == 'de', 'settings': {
            'nonce': nonce, 'owner': owner, 'binary_sha256': binary_sha, 'endpoint_ip': NODES['de']}}
    profile = {'owner_uuid': owner, 'subscription_id': 'isolated-pilot-' + nonce,
               'inbound_tag': 'strict', 'countries': ['DE']}
    nodes = []
    for name in ('ru3', 'ru4'):
        node = {'id': name, 'country_code': 'RU', 'approved': True,
            'role': 'RU_LOCAL_EGRESS' if name == 'ru3' else 'RU_REMOTE_EGRESS', 'supports_udp': True,
            'approved_exit_ips': [NODES[name]], 'observed_exit_ip': NODES[name],
            'health': {'status': 'UP', 'last_success_at': time.time(), 'consecutive_failures': 0},
            'probe_url': 'https://strict-health.example/', 'transit_accounting': 'infrastructure'}
        if name == 'ru4':
            node['outbound'] = outbound(NODES['ru4'], ru4_identity, remote / 'ca.pem')
        nodes.append(node)
    foreign = {'id': 'de', 'country_code': 'DE', 'role': 'SELECTED_FOREIGN_EGRESS',
        'approved': True, 'transit_accounting': 'infrastructure', 'approved_exit_ips': [NODES['de']],
        'observed_exit_ip': NODES['de'], 'health': {'status': 'UP', 'last_success_at': time.time()},
        'outbound': outbound(NODES['de'], de_identity, remote / 'ca.pem')}
    manifest = {'policy': {'schema_version': 1, 'policy_version': 1, 'mode': MODE,
        'issued_at': now.isoformat(), 'mandatory_domains': mandatory_domains(), 'min_safe_policy_schema': 1,
        'min_safe_client_version': 6, 'min_safe_router_version': '0.2.0', 'capabilities': CAPABILITIES},
        'dedicated_process': True, 'inbound_tags': ['strict'], 'local_egress_id': 'ru3',
        'routing_scope': 'pinned_ru_split', 'domain_context': 'persistent-fakedns-v1',
        'egresses': nodes, 'foreign_egresses': [foreign], 'profiles': [profile],
        'monitor': {'interval_seconds': 15, 'timeout_seconds': 3, 'failure_threshold': 3}}
    plan = {'nonce': nonce, 'remote_directory': str(remote), 'nodes': NODES,
            'binary_sha256': binary_sha, 'host_binary_sha256': hashlib.sha256(host_binary.read_bytes()).hexdigest(),
            'temporary_ports': [28443, 28444, 28445], 'customer_enrollment': False,
            'legacy_modified': False, 'controlled_redirect_fixture': True, 'origin_scope': 'managed_connections',
            'monitor': manifest['monitor']}
    private_json(output / 'plan.json', plan)
    private_json(output / 'private-manifest.json', manifest)
    if not args.execute:
        control_directory.rmdir()
        print(json.dumps({'prepared': True, 'executed': False, 'output': str(output)}))
        return
    prepared = []
    report = {'plan': plan, 'stages': [], 'cleanup': {}, 'complete': False}
    def remote_action(name, action, value=None):
        program = 'import sys;sys.path.insert(0,' + repr(str(remote)) + ');import pinned_ru_pilot_remote as p;import json; x=json.load(sys.stdin);print(json.dumps(p.main(x["action"],x.get("value",{}))))'
        response = operator.py(NODES[name], program, {'action': action, 'value': value or {}}, timeout=45)
        return json.loads(response.stdout)
    def stage(label, value):
        row = {'stage': label, 'at': time.time(), **value}
        report['stages'].append(row)
        private_json(output / 'report.json', report)
        print(json.dumps(row), flush=True)
    try:
        for name, host in NODES.items():
            source = '''import json,subprocess
r=subprocess.run(['curl','-fsS','--max-time','8','https://1.1.1.1/cdn-cgi/trace'],capture_output=True,text=True,check=True)
values=dict(line.split('=',1) for line in r.stdout.splitlines() if '=' in line)
print(json.dumps({key:values.get(key) for key in ('ip','loc','warp')}))'''
            geo = json.loads(operator.py(host, source, timeout=20).stdout)
            if geo['ip'] != host or geo['loc'] != ('DE' if name == 'de' else 'RU') or geo['warp'] != 'off':
                raise ValueError('Node source IP or geographic receipt changed')
            stage('cloudflare-geoip-receipt-' + name, geo)
        for name, host in NODES.items():
            sources = [(ROOT / 'deploy/teavpn' / filename, remote_name + '/' + filename) for filename in
                       ('pinned_ru_runtime.py', 'pinned_ru_pilot_remote.py', 'pinned_ru_monitor.py', 'pinned_ru_stats.py')]
            sources.append((server_binary, remote_name + '/xray'))
            sources += [(ROOT / 'production/api/services/pinned_ru' / filename, remote_name + '/pinned_ru/' + filename)
                        for filename in ('__init__.py', 'policy.py', 'compiler.py', 'seed.json')]
            if args.quick_accounting and name == 'ru3':
                sources.append((ROOT/'production/tests/test_pinned_ru_stats_spool.py', remote_name+'/test_pinned_ru_stats_spool.py'))
            operator.stage(host, sources)
            prepared.append(name)
            stage('prepared-' + name, remote_action(name, 'prepare', fixtures[name]))
        if args.quick_accounting:
            tested = remote_action('ru3', 'unit')
            stage('root-linux-runtime-regressions', tested)
            if tested['exit_code'] != 0:
                raise RuntimeError('Root Linux runtime regression failed')
        stage('ru4-exit-started', remote_action('ru4', 'start-exit', {'config': server_config(remote, ru4_identity)}))
        stage('de-exit-started', remote_action('de', 'start-exit', {'config': server_config(remote, de_identity)}))
        stage('gateway-started', remote_action('ru3', 'start-gateway', {'base': server_config(remote, gateway=True), 'role': {'pinned_ru': manifest}}))
        # Prove expected source IP through each isolated egress before trusting it.
        for name in ('ru3', 'ru4', 'de'):
            candidate = {'protocol': 'freedom'} if name == 'ru3' else outbound(NODES[name], ru4_identity if name == 'ru4' else de_identity, remote / 'ca.pem')
            measured = remote_action('ru3', 'probe', {'outbound': candidate, 'target': {'expected_egress_ips': [NODES[name]]}})
            stage('authenticated-egress-' + name, measured)
        with ExitStack() as stack:
            forwarded = free_port()
            ssh = operator.ssh(NODES['ru3'])
            command = ssh[:-1] + ['-o', 'ExitOnForwardFailure=yes', '-N', '-L',
                '127.0.0.1:' + str(forwarded) + ':127.0.0.1:28443', ssh[-1]]
            tunnel = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            stack.callback(lambda: (tunnel.terminate(), tunnel.wait(timeout=10)))
            deadline = time.monotonic() + 10
            while True:
                if tunnel.poll() is not None:
                    raise RuntimeError('Pinned operator tunnel failed')
                try:
                    with socket.create_connection(('127.0.0.1', forwarded), timeout=.1):
                        break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise RuntimeError('Pinned operator tunnel readiness timeout')
                    time.sleep(.05)
            socks, dns = free_port(), free_port()
            client_outbound = outbound('127.0.0.1', credential(owner, 'DE'), output / 'ca.pem')
            client_outbound['settings']['vnext'][0]['port'] = forwarded
            config = strict_client_runtime(client_outbound, {'tag': 'socks', 'listen': '127.0.0.1', 'port': socks, 'protocol': 'socks'})
            config['inbounds'].append({'tag': 'dns', 'listen': '127.0.0.1', 'port': dns, 'protocol': 'dokodemo-door',
                'settings': {'address': '1.1.1.1', 'port': 53, 'network': 'tcp,udp'}})
            initializer_path = ROOT / 'shared/network/persistent-fakedns/init_state.py'
            init_spec = importlib.util.spec_from_file_location('pilot_allocator', initializer_path)
            initializer = importlib.util.module_from_spec(init_spec)
            init_spec.loader.exec_module(initializer)
            allocator = output / 'allocator'
            initializer.provision(allocator, [('198.18.0.0/15', 65535)])
            config['env'] = {'TEAVPN_FAKEDNS_STATE_DIR': str(allocator),
                             'TEAVPN_FAKEDNS_MANDATORY_DOMAINS': json.dumps(mandatory_domains())}
            private_json(output / 'client.json', config)
            log = stack.enter_context((output / 'client.log').open('w'))
            client = subprocess.Popen([str(host_binary), 'run', '-config', str(output / 'client.json')], stdout=log, stderr=log)
            stack.callback(lambda: (client.terminate(), client.wait(timeout=10)))
            time.sleep(.4)
            if client.poll() is not None:
                raise RuntimeError('Patched strict client failed')
            def request(domain, expected=None):
                fake = dns_query(dns, domain)
                result = subprocess.run(['curl', '--silent', '--show-error', '--fail', '--http1.1', '--noproxy', '',
                    '--max-time', '4', '--connect-timeout', '3', '--cacert', str(output / 'ca.pem'),
                    '--socks5', '127.0.0.1:' + str(socks), '--resolve', domain + ':443:' + fake,
                    'https://' + domain + '/source/' + nonce], capture_output=True, text=True, timeout=6)
                observed = result.stdout.strip() if result.returncode == 0 else None
                if expected is not None and observed != expected:
                    raise ValueError('Controlled source IP did not match approved egress')
                return observed
            for domain in mandatory_domains():
                request(domain, NODES['ru3'])
            request('api.ozon.ru', NODES['ru3'])
            request('foreign.example', NODES['de'])
            stage('all-fifty-main-ru-and-selected-de', {'mandatory_count': 50, 'subdomain_checked': True, 'passed': True})
            stage('actual-stats-main-generation', remote_action('ru3', 'stats'))
            stage('initial-health', remote_action('ru3', 'sample'))
            for failed, expected in (() if args.quick_accounting else (('ru3', NODES['ru4']), ('ru4', None))):
                fault = remote_action('de', 'fault', {'source': NODES[failed]})
                stage('fault-' + failed, fault)
                deadline = time.monotonic() + 60
                next_sample = time.monotonic() + 15
                success = False
                while time.monotonic() < deadline:
                    time.sleep(max(0, next_sample - time.monotonic()))
                    measured = remote_action('ru3', 'sample')
                    stage('health-after-' + failed, measured)
                    next_sample += 15
                    if measured.get('application'):
                        observed = request('ozon.ru')
                        if observed == expected:
                            request('foreign.example', NODES['de'])
                            elapsed = time.time() - fault['injected_at']
                            assert elapsed <= 60
                            application = measured['application']
                            assert application['old_connections_reset_at'] is not None
                            stage('switched-after-' + failed, {'elapsed_seconds': elapsed,
                                'pinned_source': observed, 'foreign_source': NODES['de'], 'application': application,
                                'old_connections_reset': True, 'passed': True})
                            stage('actual-stats-after-' + failed, remote_action('ru3', 'stats'))
                            success = True
                            break
                if not success:
                    raise RuntimeError('Pilot switching deadline was not met')
            for name in ('ru3', 'ru4', 'de'):
                stats = remote_action(name, 'stats')
                if stats['uplink'] <= 0 or stats['downlink'] <= 0:
                    raise ValueError('Actual strict/service stats missing')
                stage('actual-stats-' + name, stats)
            before_restart = remote_action('ru3', 'stats')
            stage('same-config-controlled-restart', remote_action('ru3', 'reapply'))
            request('foreign.example', NODES['de'])
            after_restart = remote_action('ru3', 'stats')
            assert after_restart['collector_generation'] != before_restart['collector_generation']
            final_old = next(row for row in after_restart['drained']
                             if row['collector_generation'] == before_restart['collector_generation'])
            assert final_old['billable'] is True
            assert final_old['uplink'] >= before_restart['uplink'] and final_old['downlink'] >= before_restart['downlink']
            assert final_old['sampled_ns'] >= before_restart['sampled_ns']
            assert after_restart['accounting_gap'] is None
            stage('actual-durable-final-counters-after-restart', after_restart)
            # ACK here is only the owned fixture receipt after locally comparing
            # bytes. Production ACK independently requires persisted Mongo proof.
            acked = remote_action('ru3', 'ack', {'ids': [final_old['spool_id']]})
            assert acked['acked'] == 1
            assert remote_action('ru3', 'ack', {'ids': [final_old['spool_id']]})['acked'] == 0
            stage('fixture-receipt-ack-idempotent', {'passed': True})
            stage('retired-ephemeral-owner', remote_action('ru3', 'retire'))
            if request('foreign.example') is not None:
                raise ValueError('Retired strict identity was still accepted')
            stage('retired-owner-rejected-by-actual-core', {'passed': True})
            stage('stopped-actual-gateway', remote_action('ru3', 'stop-gateway'))
            stopped = remote_action('ru3', 'stats')
            assert stopped['running'] is False and stopped['drained'] and stopped['accounting_gap'] is None
            assert remote_action('ru3', 'ack', {'ids': [final_old['spool_id']]})['acked'] == 0
            assert len(remote_action('ru3', 'stats')['drained']) == len(stopped['drained'])
            stage('stopped-core-unacked-generations-retained', stopped)
            stage('controlled-endpoint-receipts', remote_action('de', 'requests'))
            report['complete'] = True
    finally:
        for name in reversed(prepared):
            try:
                report['cleanup'][name] = remote_action(name, 'cleanup')
            except BaseException as error:
                report['cleanup'][name] = {'cleaned': False, 'error': type(error).__name__}
        for host in NODES.values():
            try:
                subprocess.run(pilot_ssh(host)[:-1] + ['-O', 'exit', pilot_ssh(host)[-1]],
                               capture_output=True, timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                pass
        for socket_path in control_directory.iterdir():
            socket_path.unlink(missing_ok=True)
        control_directory.rmdir()
        private_json(output / 'report.json', report)
        print(json.dumps({'complete': report['complete'], 'cleanup': report['cleanup']}), flush=True)
    if not all(row.get('cleaned') and row.get('legacy_unchanged') for row in report['cleanup'].values()):
        raise RuntimeError('Pilot cleanup or legacy preservation check failed')


if __name__ == '__main__':
    main()
