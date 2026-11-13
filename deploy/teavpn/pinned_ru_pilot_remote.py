#!/usr/bin/env python3
"""Isolated strict pilot worker. Invoked only by pinned_ru_pilot.py over SSH.

All runtime files and temporary firewall rules belong to one root-only nonce.
No legacy config, unit, credential, profile or API enrollment is modified.
"""
import argparse
from copy import deepcopy
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time

import pinned_ru_runtime as runtime

BASE = Path(__file__).resolve().parent


def require_base():
    if (os.geteuid() != 0 or BASE.parent != Path('/root/teavpn-migration-stage')
            or not re.fullmatch(r'strict-pilot-[0-9a-f]{16}', BASE.name) or BASE.is_symlink()):
        raise ValueError('Unexpected isolated pilot directory')
    BASE.chmod(0o700)


def fingerprint():
    files = [Path(name) for name in ('/usr/local/etc/xray/config.json',
        '/etc/teavpn/relay-role.json', '/etc/teavpn/clients.json')]
    return {'files': {str(path): hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None for path in files},
            'service': subprocess.check_output(['systemctl', 'show', 'xray', '-p', 'MainPID', '-p', 'ActiveState'], text=True).splitlines()}


def rules(additions):
    path = BASE / 'firewall.json'
    current = json.loads(path.read_text()) if path.exists() else []
    for source, port, action in additions:
        source = str(ipaddress.ip_address(source))
        if type(port) is not int or port not in (28443, 28444) or action not in ('ACCEPT', 'DROP'):
            raise ValueError('Unexpected pilot firewall rule')
        rule = ['-s', source + '/32', '-p', 'tcp', '--dport', str(port), '-m', 'comment',
                '--comment', BASE.name, '-j', action]
        if rule not in current:
            subprocess.run(['iptables', '-I', 'INPUT', '1', *rule], check=True, capture_output=True)
            current.append(rule)
            runtime.atomic_json(path, current)


def probe(outbound, target, timeout_seconds=3):
    configuration = json.loads((BASE / 'settings.json').read_text())
    if outbound['protocol'] == 'freedom':
        outbound = {'protocol': 'freedom', 'settings': {'redirect': configuration['endpoint_ip'] + ':28444'}}
    with socket.socket() as reservation:
        reservation.bind(('127.0.0.1', 0))
        port = reservation.getsockname()[1]
    username, password = secrets.token_hex(8), secrets.token_hex(16)
    config = {'log': {'loglevel': 'none'}, 'inbounds': [{'listen': '127.0.0.1', 'port': port,
        'protocol': 'socks', 'settings': {'auth': 'password', 'accounts': [{'user': username, 'pass': password}]}}],
        'outbounds': [{**outbound, 'tag': 'probe'}]}
    with tempfile.TemporaryDirectory(prefix='probe-', dir=BASE) as temporary:
        candidate = Path(temporary) / 'config.json'
        runtime.atomic_json(candidate, config)
        log = (Path(temporary) / 'core.log').open('w')
        process = subprocess.Popen([str(BASE / 'xray'), 'run', '-config', str(candidate)],
                                   stdout=log, stderr=log, stdin=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + 2
            while True:
                if process.poll() is not None:
                    raise ValueError('Pilot health core failed')
                try:
                    with socket.create_connection(('127.0.0.1', port), timeout=.1):
                        break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise ValueError('Pilot health core timeout')
                    time.sleep(.02)
            curl_config = '\n'.join(['silent', 'show-error', 'fail', 'http1.1',
                'max-time = ' + str(timeout_seconds), 'connect-timeout = ' + str(timeout_seconds),
                'max-redirs = 0', 'proto = "=https"', 'max-filesize = 1024',
                'proxy = "socks5h://127.0.0.1:' + str(port) + '"',
                'proxy-user = "' + username + ':' + password + '"',
                'cacert = ' + json.dumps(str(BASE / 'ca.pem')),
                'url = ' + json.dumps('https://strict-health.example/source/' + configuration['nonce']), ''])
            response = subprocess.run(['curl', '--config', '-'], input=curl_config, capture_output=True,
                text=True, timeout=timeout_seconds + 1, check=True)
            observed = str(ipaddress.ip_address(response.stdout.strip()))
            if observed not in target['expected_egress_ips']:
                raise ValueError('Pilot egress mismatch')
            return {'measured_exit_ip': observed, 'vpn_handshake': True, 'transit': True}
        finally:
            process.terminate()
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=1)
            log.close()


def apply_gateway(retire=False):
    from pinned_ru.compiler import compile_gateway
    role = json.loads((BASE / 'role.json').read_text())
    base = json.loads((BASE / 'base.json').read_text())
    settings = json.loads((BASE / 'settings.json').read_text())
    config, assignments = compile_gateway(base, role['pinned_ru'], set() if retire else {settings['owner']}, now=time.time())
    # Explicit controlled-endpoint fixture. Never copy this redirect into the
    # installed strict service or use the result as a public-site profile proof.
    for outbound in config['outbounds']:
        if outbound.get('tag') == 'pinned-ru-ru3':
            outbound['settings']['redirect'] = settings['endpoint_ip'] + ':28444'
    role['pinned_ru']['assignments'] = assignments
    runtime.atomic_json(BASE / 'role.json', role)
    result = runtime.apply(BASE / 'runtime', BASE / 'xray', settings['binary_sha256'], config, accounting='ingress')
    return result


def serve():
    configuration = json.loads((BASE / 'settings.json').read_text())
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != '/source/' + configuration['nonce']:
                self.send_error(404)
                return
            record = {'source_ip': self.client_address[0], 'at': time.time(),
                      'server_name': getattr(self.connection, '_pilot_sni', None)}
            with (BASE / 'requests.jsonl').open('a') as log:
                os.chmod(log.name, 0o600)
                log.write(json.dumps(record) + '\n')
            payload = self.client_address[0].encode()
            self.send_response(200)
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(('0.0.0.0', 28444), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(BASE / 'endpoint.pem', BASE / 'endpoint-key.pem')
    context.set_alpn_protocols(['http/1.1'])
    context.set_servername_callback(lambda connection, name, context: setattr(connection, '_pilot_sni', name))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    server.serve_forever()


def main(action, value):
    require_base()
    if action == 'cleanup':
        if (BASE / 'runtime').exists():
            runtime.stop(BASE / 'runtime')
        if (BASE / 'endpoint').exists():
            runtime.stop(BASE / 'endpoint', drain=False)
        # Also recover a rule inserted immediately before an interrupted local
        # journal write. Only this exact nonce comment belongs to this fixture.
        live = subprocess.check_output(['iptables', '-S', 'INPUT'], text=True)
        for line in reversed(live.splitlines()):
            rule = shlex.split(line)
            if '--comment' in rule and rule[rule.index('--comment') + 1] == BASE.name:
                subprocess.run(['iptables', '-D', 'INPUT', *rule[2:]], check=True, capture_output=True)
        before = json.loads((BASE / 'before.json').read_text()) if (BASE / 'before.json').exists() else None
        after = fingerprint()
        result = {'cleaned': True, 'legacy_unchanged': before == after, 'legacy_after': after}
        shutil.rmtree(BASE)
        return result
    if action == 'prepare':
        if (BASE / 'settings.json').exists():
            raise ValueError('Pilot already initialized')
        runtime.atomic_json(BASE / 'before.json', fingerprint())
        for name, data in value['files'].items():
            if not re.fullmatch(r'[a-z0-9_-]+\.pem', name):
                raise ValueError('Unexpected private pilot file')
            (BASE / name).write_text(data)
            (BASE / name).chmod(0o600)
        runtime.atomic_json(BASE / 'settings.json', value['settings'])
        (BASE / 'xray').chmod(0o700)
        (BASE / 'runtime').mkdir(mode=0o700)
        rules(value.get('allow', []))
        if value.get('endpoint'):
            endpoint = BASE / 'endpoint'
            endpoint.mkdir(mode=0o700)
            command = [sys.executable, str(Path(__file__)), 'serve']
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, start_new_session=True)
            identity = runtime.process_identity(process.pid)
            runtime.atomic_json(endpoint / 'process.json', {'pid': process.pid, 'started': identity['started'], 'command': command})
        return {'prepared': True, 'legacy': fingerprint()}
    settings = json.loads((BASE / 'settings.json').read_text())
    if action == 'unit':
        result = subprocess.run([sys.executable, '-W', 'ignore::ResourceWarning',
            str(BASE/'test_pinned_ru_stats_spool.py'), '-v'], capture_output=True, text=True,
            env={**os.environ, 'TEAVPN_TEST_XRAY_BINARY': str(BASE/'xray')}, timeout=40)
        return {'exit_code': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr}
    if action == 'start-exit':
        return runtime.apply(BASE / 'runtime', BASE / 'xray', settings['binary_sha256'], value['config'], accounting='infrastructure')
    if action == 'start-gateway':
        runtime.atomic_json(BASE / 'base.json', value['base'])
        runtime.atomic_json(BASE / 'role.json', value['role'])
        return apply_gateway()
    if action == 'sample':
        from pinned_ru_monitor import sample
        role = json.loads((BASE / 'role.json').read_text())
        updated = sample(role, probe)
        changed = any(a['health'].get('status') != b['health'].get('status') for a, b in zip(
            role['pinned_ru']['egresses'], updated['pinned_ru']['egresses']))
        runtime.atomic_json(BASE / 'role.json', updated)
        applied = apply_gateway() if changed else None
        return {'at': time.time(), 'egresses': [{'id': node['id'], 'status': node['health']['status'],
            'failures': node['health'].get('consecutive_failures', 0)} for node in updated['pinned_ru']['egresses']],
            'application': applied}
    if action == 'probe':
        return probe(value['outbound'], value['target'])
    if action == 'fault':
        rules([(value['source'], 28444, 'DROP')])
        return {'injected_at': time.time(), 'source': value['source']}
    if action == 'requests':
        path = BASE / 'requests.jsonl'
        return {'requests': [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []}
    if action in ('stats', 'ack'):
        import pinned_ru_stats
        descriptor = BASE / 'stats-descriptor.json'
        runtime.atomic_json(descriptor, {'directory': str(BASE / 'runtime'), 'binary': str(BASE / 'xray'),
            'binary_sha256': settings['binary_sha256'], 'stats_address': '127.0.0.1:28445',
            'accounting': 'ingress' if (BASE / 'base.json').exists() else 'infrastructure'})
        pinned_ru_stats.DESCRIPTOR = descriptor
        if action == 'ack':
            return pinned_ru_stats.ack(value['ids'])
        sample = pinned_ru_stats.sample()
        def summary(row):
            counters = row.get('xray', {}).get('stat', [])
            return {'uplink': sum(int(value.get('value', 0)) for value in counters if value['name'].endswith('>>>uplink')),
                'downlink': sum(int(value.get('value', 0)) for value in counters if value['name'].endswith('>>>downlink')),
                'counters': len(counters), 'collector_generation': row.get('generation'),
                'billable': row.get('billable'), 'sampled_ns': row.get('sampled_ns'),
                **({'spool_id': row['spool_id']} if 'spool_id' in row else {})}
        return {**summary(sample), 'drained': [summary(row) for row in sample['drained']],
                'running': sample.get('running', True), 'accounting_gap': sample.get('accounting_gap'),
                'application': json.loads((BASE / 'runtime/application.json').read_text())}
    if action == 'reapply':
        return apply_gateway()
    if action == 'stop-gateway':
        return {'stopped_at': runtime.stop(BASE / 'runtime')}
    if action == 'retire':
        return apply_gateway(retire=True)
    raise ValueError('Unknown pilot action')


if __name__ == '__main__':
    os.umask(0o077)
    if len(sys.argv) == 2 and sys.argv[1] == 'serve':
        require_base()
        serve()
    else:
        request = json.load(sys.stdin)
        try:
            print(json.dumps(main(request['action'], request.get('value', {}))))
        except BaseException as error:
            (BASE / 'error.txt').write_text(__import__('traceback').format_exc())
            print(json.dumps({'error': type(error).__name__}))
            raise SystemExit(1)
