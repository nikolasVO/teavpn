"""Remote half of integration_pinned_ru_router.py; no production interfaces.

This file is executed only by the opt-in pinned-host harness. Every networking
mutation targets a new, owned network namespace. The only optional host change
is temporary loading of the exact signed official veth module; no package is
installed and the module is unloaded after all owned namespaces are removed.
"""
import base64
from datetime import datetime, timedelta, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import uuid


def command(args, *, data=None, check=True, timeout=15):
    result = subprocess.run(args, input=data, capture_output=True, text=True, timeout=timeout)
    if check and result.returncode:
        label = ' '.join(v if len(v) < 150 else '<fixture-program>' for v in args)
        raise RuntimeError('Fixture command failed (' + str(result.returncode) + '): ' + label
                           + ': ' + (result.stderr + result.stdout)[-1500:])
    return result


def require(value, reason):
    if not value:
        raise RuntimeError(reason)


def endpoint(log, role):
    def record(kind, peer, destination):
        with Path(log).open('a') as stream:
            stream.write(json.dumps({'kind': kind, 'peer': peer, 'destination': destination}) + '\n')

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            address = self.connection.getsockname()[0]
            record('http', self.client_address[0], address)
            body = json.dumps({'role': role, 'peer': self.client_address[0], 'destination': address}).encode()
            self.send_response(200)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    ports = [80] if role == 'LAN' else [8080]
    class FixtureServer(ThreadingHTTPServer):
        def server_bind(self):
            # HTTPServer.server_bind calls getfqdn(0.0.0.0), which would query
            # the unreachable household resolver before listen() in this NS.
            TCPServer.server_bind(self)
            self.server_name = 'controlled-fixture'
            self.server_port = self.server_address[1]
    for port in ports:
        server = FixtureServer(('0.0.0.0', port), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        if role != 'LAN':
            class IPv6Server(FixtureServer):
                address_family = socket.AF_INET6
            server6 = IPv6Server(('fd92:3::9', port), Handler)
            threading.Thread(target=server6.serve_forever, daemon=True).start()
    if role != 'LAN':
        def udp(family, address, port):
            sock = socket.socket(family, socket.SOCK_DGRAM)
            sock.bind((address, port))
            while True:
                data, peer = sock.recvfrom(4096)
                record('udp-' + str(port), peer[0], sock.getsockname()[0])
                sock.sendto(b'controlled:' + data, peer)
        for family, address, port in [(socket.AF_INET, '0.0.0.0', 443),
                                      (socket.AF_INET, '0.0.0.0', 53),
                                      (socket.AF_INET6, 'fd92:3::9', 443),
                                      (socket.AF_INET6, 'fd92:3::9', 53)]:
            threading.Thread(target=udp, args=(family, address, port), daemon=True).start()
    threading.Event().wait(100)


def client_action(options):
    if options['kind'] == 'dns-many':
        answers = {domain: client_action({**options, 'kind': 'dns', 'domain': domain})
                   for domain in options['domains']}
        return {'ok': all(value.get('ok') and value.get('address') for value in answers.values()),
                'addresses': {domain: value.get('address') for domain, value in answers.items()}}
    family = socket.AF_INET6 if ':' in options['host'] else socket.AF_INET
    try:
        if options['kind'] == 'http':
            with socket.socket(family, socket.SOCK_STREAM) as stream:
                stream.settimeout(2)
                stream.connect((options['host'], options['port']))
                stream.sendall(('GET / HTTP/1.0\r\nHost: ' + options.get('http_host', 'fixture.example') + '\r\n\r\n').encode())
                data = b''
                while True:
                    part = stream.recv(8192)
                    if not part:
                        break
                    data += part
            body = json.loads(data.split(b'\r\n\r\n', 1)[1])
            return {'ok': True, 'body': body}
        with socket.socket(family, socket.SOCK_DGRAM) as stream:
            stream.settimeout(2)
            if options['kind'] == 'dns':
                name = options.get('domain', 'ozon.ru')
                question = b''.join(bytes([len(label)]) + label.encode() for label in name.split('.'))
                question += b'\0' + struct.pack('!HH', options.get('qtype', 1), 1)
                payload = struct.pack('!HHHHHH', 42, 0x100, 1, 0, 0, 0) + question
            else:
                payload = b'fixture-udp-443'
            stream.sendto(payload, (options['host'], options['port']))
            data = stream.recv(8192)
        if options['kind'] == 'dns':
            answers = struct.unpack('!HHHHHH', data[:12])[3]
            return {'ok': True, 'answers': answers,
                    'address': socket.inet_ntoa(data[-4:]) if answers and options.get('qtype', 1) == 1 else None}
        return {'ok': data == b'controlled:' + payload}
    except (OSError, ValueError, IndexError) as error:
        return {'ok': False, 'error': type(error).__name__}


def root_snapshot():
    links = json.loads(command(['ip', '-j', 'link', 'show']).stdout)
    rules = json.loads(command(['nft', '-j', 'list', 'ruleset']).stdout)
    def stable(value):
        if isinstance(value, dict):
            result = {}
            for key, item in value.items():
                if key in ['handle', 'expires']:
                    continue
                if key == 'counter' and isinstance(item, dict):
                    result[key] = {k: stable(v) for k, v in item.items() if k not in ['packets', 'bytes']}
                else:
                    result[key] = stable(item)
            return result
        if isinstance(value, list):
            return [stable(item) for item in value]
        return value
    definitions = [stable(item) for item in rules['nftables'] if 'metainfo' not in item]
    service = json.loads(command(['ubus', 'call', 'service', 'list', '{"name":"teavpn"}']).stdout)
    pids = sorted(instance['pid'] for item in service.values()
                  for instance in item.get('instances', {}).values() if instance.get('pid'))
    return {'interfaces': sorted(x['ifname'] for x in links),
            'ip_rules': json.loads(command(['ip', '-j', 'rule', 'show']).stdout),
            'nft_definitions': definitions,
            'persistent_config_sha256': {name: hashlib.sha256(Path(name).read_bytes()).hexdigest()
                for name in ['/etc/config/network', '/etc/config/firewall', '/etc/config/wireless']},
            'teavpn_running': command(['/etc/init.d/teavpn', 'running'], check=False).returncode == 0,
            'teavpn_pids': pids,
            'oom_kill_count': next((int(line.split()[1]) for line in Path('/proc/vmstat').read_text().splitlines()
                                   if line.startswith('oom_kill ')), None),
            'oom_message_count': sum(any(token in line.lower() for token in
                                    ['out of memory', 'killed process', 'oom-kill'])
                                     for line in command(['dmesg']).stdout.splitlines())}


def authenticated_extract(base, destination, selected):
    """Use apk's signed-index/digest chain in an isolated package root.

    OpenWrt APKs have no individual signature. The normal installer verifies
    their identity against the authenticated repository index. Clone installed
    metadata so existing dependencies are recognized, disable every script/hook,
    and reject any solver action other than adding the explicitly selected files.
    The running router's package database is read only.
    """
    destination.mkdir()
    original = Path('/lib/apk/db/installed')
    original_hash = hashlib.sha256(original.read_bytes()).hexdigest()
    for name in ['lib/apk/db/installed', 'etc/apk/world', 'etc/apk/arch']:
        source = Path('/') / name
        if source.exists():
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    args = base + ['--root', str(destination), '--keys-dir', '/etc/apk/keys',
                   '--no-scripts', '--no-commit-hooks', 'add']
    constraints = [p['name'] + '=' + p['version'] for p in selected]
    simulation = command(args + ['--simulate'] + constraints, timeout=45)
    actions = simulation.stdout + simulation.stderr
    require(not any(v in actions for v in ['Upgrading ', 'Downgrading ', 'Removing ', 'Replacing ']),
            'fixture package solver may not change existing packages')
    installs = set(re.findall(r'\bInstalling ([a-zA-Z0-9+_.-]+) \(', actions))
    require(installs == {p['name'] for p in selected}, 'fixture package solver must add only requested packages: ' + actions[-1500:])
    command(args + constraints, timeout=60)
    require(hashlib.sha256(original.read_bytes()).hexdigest() == original_hash,
            'host package database changed unexpectedly')


def load_exact_veth(directory):
    """Official signature+kernel ABI check; extract only, never apk add/upgrade."""
    require(not Path('/sys/module/veth').exists(), 'veth already loaded; caller must skip module loader')
    installed = json.loads(command(['apk', 'query', '--from', 'installed', '--format', 'json',
                                    '--fields', 'name,version', 'kernel']).stdout)
    require(len(installed) == 1, 'one installed virtual kernel required')
    kernel = installed[0]['version']
    require(kernel == '6.12.112~f0a7348f9cb959e1bf4d0447669b031e-r1', 'unreviewed kernel ABI')
    require(os.uname().release == '6.12.112', 'running kernel differs from package ABI')
    source = ('https://downloads.openwrt.org/releases/25.12.6/targets/mediatek/filogic/'
              'kmods/6.12.112-1-f0a7348f9cb959e1bf4d0447669b031e/packages.adb')
    configured = [line.strip() for p in Path('/etc/apk/repositories.d').glob('*') if p.is_file()
                  for line in p.read_text().splitlines()]
    require(source in configured, 'exact official feed must already be configured')
    repo = directory / 'repo'
    repo.write_text(source + '\n')
    cache = directory / 'cache'
    cache.mkdir()
    base = ['apk', '--repositories-file', str(repo), '--cache-dir', str(cache), '--timeout', '20']
    command(base + ['update'], timeout=45)
    candidates = json.loads(command(base + ['query', '--from', 'repositories', '--format', 'json',
                                           '--fields', 'name,version,depends', 'kmod-veth']).stdout)
    require(len(candidates) == 1 and candidates[0]['name'] == 'kmod-veth'
            and candidates[0]['version'] == '6.12.112-r1'
            and candidates[0]['depends'] == ['kernel=' + kernel], 'exact module/kernel dependency required')
    command(base + ['fetch', '--output', str(directory), 'kmod-veth'], timeout=45)
    packages = list(directory.glob('*.apk'))
    require(len(packages) == 1 and packages[0].name == 'kmod-veth-6.12.112-r1.apk', 'one exact veth package required')
    extracted = directory / 'extracted'
    authenticated_extract(base, extracted, candidates)
    modules = list(extracted.rglob('*.ko'))
    require(len(modules) == 1 and modules[0].name == 'veth.ko', 'one veth module required')
    vermagic = re.search(rb'vermagic=([^\0]+)', modules[0].read_bytes())
    require(vermagic and vermagic[1].startswith(b'6.12.112 '), 'kernel vermagic mismatch')
    package_hash = hashlib.sha256(packages[0].read_bytes()).hexdigest()
    command(['insmod', str(modules[0])])
    require(Path('/sys/module/veth').exists(), 'veth module did not load')
    return {'temporary_module': 'veth', 'package': packages[0].name, 'package_sha256': package_hash,
            'repository_signature_and_package_digest_verified': True,
            'exact_kernel_abi': kernel, 'package_database_changed': False}


def stage_openssl(directory):
    source = 'https://downloads.openwrt.org/releases/25.12.6/packages/aarch64_cortex-a53/base/packages.adb'
    configured = [line.strip() for p in Path('/etc/apk/repositories.d').glob('*') if p.is_file()
                  for line in p.read_text().splitlines()]
    require(source in configured, 'official OpenWrt base feed must already be configured')
    directory.mkdir()
    (directory / 'repo').write_text(source + '\n')
    (directory / 'cache').mkdir()
    base = ['apk', '--repositories-file', str(directory / 'repo'), '--cache-dir', str(directory / 'cache'), '--timeout', '20']
    command(base + ['update'], timeout=45)
    candidates = json.loads(command(base + ['query', '--from', 'repositories', '--format', 'json',
                                           '--fields', 'name,version,depends', 'openssl-util']).stdout)
    require(len(candidates) == 1 and candidates[0]['name'] == 'openssl-util', 'one official openssl CLI required')
    selected = list(candidates)
    for dependency in candidates[0]['depends']:
        if command(['apk', 'info', '-e', dependency], check=False).returncode == 0:
            continue
        # Only a missing configuration package can be staged additionally.
        # Never replace system libc, libssl or libcrypto to make this test run.
        require(dependency == 'libopenssl-conf', 'openssl shared-library dependencies must already be installed: ' + dependency)
        conf = json.loads(command(base + ['query', '--from', 'repositories', '--format', 'json',
                                          '--fields', 'name,version,depends', dependency]).stdout)
        require(len(conf) == 1 and conf[0]['name'] == 'libopenssl-conf', 'one official openssl configuration package required')
        for required in conf[0].get('depends', []):
            require(command(['apk', 'info', '-e', required], check=False).returncode == 0,
                    'openssl configuration dependencies must already be installed')
        selected += conf
    command(base + ['fetch', '--output', str(directory)] + [p['name'] for p in selected], timeout=45)
    packages = list(directory.glob('*.apk'))
    require(len(packages) == len(selected)
            and all(any(p.name == s['name'] + '-' + s['version'] + '.apk' for s in selected) for p in packages),
            'only openssl CLI and its configuration package may be extracted')
    authenticated_extract(base, directory / 'extracted', selected)
    binary = directory / 'extracted/usr/bin/openssl'
    require(binary.is_file(), 'official openssl binary missing')
    configurations = list((directory / 'extracted').rglob('openssl.cnf'))
    if configurations:
        require(len(configurations) == 1, 'one fixture openssl configuration required')
        os.environ['OPENSSL_CONF'] = str(configurations[0])
    version = command([str(binary), 'version']).stdout.strip()
    os.environ['PATH'] = str(binary.parent) + ':' + os.environ['PATH']
    return {'packages': [p.name for p in packages],
            'repository_signature_and_package_digest_verified': True, 'version': version,
            'package_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in packages},
            'package_database_changed': False}


def main(payload):
    before = root_snapshot()
    world_before = hashlib.sha256(Path('/etc/apk/world').read_bytes()).hexdigest()
    identity = uuid.uuid4().hex[:8]
    directory = Path('/tmp') / ('teavpn-strict-test-' + identity)
    directory.mkdir(mode=0o700)
    namespaces = {role: 'tpru' + identity + role for role in ['r', 'c', 'w']}
    created = []
    processes = []
    logs = []
    loaded_module = False
    checks = []
    result = {}

    def ns(role, args, **kwargs):
        require(role in namespaces, 'unknown fixture namespace')
        environment = kwargs.pop('environment', None)
        if environment:
            args = ['env'] + [k + '=' + v for k, v in environment.items()] + args
        return command(['ip', 'netns', 'exec', namespaces[role]] + args, **kwargs)

    def start(role, name, args, extra_env=None):
        log = (directory / (name + '.log')).open('w')
        logs.append(log)
        env = dict(os.environ, GOMEMLIMIT='16MiB', GOGC='20', **(extra_env or {}))
        process = subprocess.Popen(['ip', 'netns', 'exec', namespaces[role]] + args,
                                   stdout=log, stderr=log, env=env)
        processes.append(process)
        time.sleep(.2)
        require(process.poll() is None, 'fixture process failed to start: ' + name)
        return process

    def action(kind, host, port, **options):
        value = {'kind': kind, 'host': host, 'port': port, **options}
        return json.loads(ns('c', ['python3', str(directory / 'fixture.py'), 'client', json.dumps(value)], timeout=5).stdout)

    def endpoint_events():
        path = directory / 'wan-events.jsonl'
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def apply_rules(rules):
        exists = ns('r', ['nft', 'list', 'table', 'inet', 'teavpn'], check=False).returncode == 0
        batch = ('delete table inet teavpn\n' if exists else '') + rules
        ns('r', ['nft', '-c', '-f', '-'], data=batch)
        ns('r', ['nft', '-f', '-'], data=batch)

    try:
        custom = payload['custom_xray']
        binary = Path(custom['path'])
        require(binary.parent.parent == Path('/overlay')
                and re.fullmatch(r'teavpn-strict-core-[a-zA-Z0-9_]+', binary.parent.name)
                and not binary.is_symlink() and binary.name == 'xray', 'owned staged core path required')
        digest = hashlib.sha256()
        with binary.open('rb') as stream:
            for part in iter(lambda: stream.read(65536), b''):
                digest.update(part)
        require(digest.hexdigest() == custom['sha256'], 'staged core SHA256 mismatch')
        core_root = binary.parent
        (core_root / 'usr/bin').mkdir(parents=True)
        os.link(binary, core_root / 'usr/bin/xray')
        (core_root / 'etc').mkdir()
        shutil.copyfile('/etc/openwrt_release', core_root / 'etc/openwrt_release')
        (core_root / 'usr/share/teavpn').mkdir(parents=True)
        (core_root / 'usr/share/teavpn/strict-core.json').write_text(json.dumps({'sha256': custom['sha256']}))
        os.environ['PATH'] = str(binary.parent) + ':' + os.environ['PATH']
        memory = next(int(x.split()[1]) for x in Path('/proc/meminfo').read_text().splitlines()
                      if x.startswith('MemAvailable:'))
        require(memory >= 75000, 'not enough free memory for two isolated cores')
        result['initial_memory_available_kib'] = memory
        if shutil.which('openssl') is None:
            require(payload.get('allow_staged_openssl') is True, 'openssl unavailable; explicit staged CLI option required')
            result['openssl'] = stage_openssl(directory / 'openssl')
        if not Path('/sys/module/veth').exists():
            require(payload.get('allow_exact_veth_module') is True, 'veth unavailable; explicit exact module option required')
            result['module'] = load_exact_veth(directory)
            loaded_module = True
        else:
            result['module'] = {'preexisting': True}
        for role, name in namespaces.items():
            require(re.fullmatch(r'tpru[a-f0-9]{8}[rcw]', name), 'owned namespace name required')
            command(['ip', 'netns', 'add', name])
            created.append(name)
            ns(role, ['ip', 'link', 'set', 'lo', 'up'])
        ns('r', ['ip', 'link', 'add', 'test-lan', 'type', 'veth', 'peer', 'name', 'test-client'])
        ns('r', ['ip', 'link', 'set', 'test-client', 'netns', namespaces['c']])
        ns('r', ['ip', 'link', 'add', 'test-wan', 'type', 'veth', 'peer', 'name', 'test-server'])
        ns('r', ['ip', 'link', 'set', 'test-server', 'netns', namespaces['w']])
        for role, interface, addresses in [
            ('r', 'test-lan', ['10.203.1.1/24', 'fd92:1::1/64']),
            ('c', 'test-client', ['10.203.1.2/24', 'fd92:1::2/64']),
            ('r', 'test-wan', ['10.203.2.1/24', 'fd92:2::1/64']),
            ('w', 'test-server', ['10.203.2.2/24', 'fd92:2::2/64'])]:
            for address in addresses:
                ns(role, ['ip', 'address', 'add', address, 'dev', interface])
            ns(role, ['ip', 'link', 'set', interface, 'up'])
        for address in ['8.8.8.8/32', '9.9.9.9/32', '1.1.1.1/32', 'fd92:3::9/128']:
            ns('w', ['ip', 'address', 'add', address, 'dev', 'lo'])
        ns('c', ['ip', 'route', 'add', 'default', 'via', '10.203.1.1'])
        ns('c', ['ip', '-6', 'route', 'add', 'default', 'via', 'fd92:1::1'])
        ns('r', ['ip', 'route', 'add', 'default', 'via', '10.203.2.2'])
        ns('r', ['ip', '-6', 'route', 'add', 'default', 'via', 'fd92:2::2'])
        ns('w', ['ip', 'route', 'add', '10.203.1.0/24', 'via', '10.203.2.1'])
        ns('w', ['ip', '-6', 'route', 'add', 'fd92:1::/64', 'via', 'fd92:2::1'])
        ns('r', ['sysctl', '-w', 'net.ipv4.ip_forward=1'])
        ns('r', ['sysctl', '-w', 'net.ipv6.conf.all.forwarding=1'])
        for name, raw in payload['files'].items():
            require(name in ['core.py', 'engine.py', 'pinned_ru.py', 'pinned_ru_domains.txt', 'fixture.py'], 'unapproved fixture source')
            target = directory / name
            target.write_bytes(base64.b64decode(raw, validate=True))
            target.chmod(0o600)
        (directory / 'keys').mkdir()
        (directory / 'keys/fixture.pem').write_text(payload['policy_public_key'])
        (directory / 'ca.pem').write_text(payload['certificate'])
        (directory / 'tls-key.pem').write_text(payload['certificate_private_key'])
        (directory / 'tls-key.pem').chmod(0o600)
        remote = payload['remote']
        remote['valid_until'] = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
        remote['outbound']['streamSettings']['tlsSettings']['certificates'] = [
            {'certificateFile': str(directory / 'ca.pem'), 'usage': 'verify'}]
        (directory / 'remote.json').write_text(json.dumps(remote))
        # Generate with the real staged policy verifier/config compiler. Paths
        # are rebound only to this fixture, never the running router's state.
        generator = """import json,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import core,engine,pinned_ru
p=Path(sys.argv[1]);pinned_ru.STATE=p/'state.json';pinned_ru.KEYS=p/'keys'
engine.strict_preflight(Path(sys.argv[2]))
value=core.xray_config(json.loads((p/'remote.json').read_text()),['ozon.ru','example.com'])
assert not any(o['protocol']=='freedom' for o in value['outbounds'])
(p/'client.json').write_text(json.dumps(value))
(p/'client-env.json').write_text(json.dumps({k:v for k,v in pinned_ru.runtime_env().items() if k.startswith('TEAVPN_FAKEDNS_')}))
(p/'active.nft').write_text(engine.nft_rules('test-lan',strict=True,lease_seconds=60))
(p/'expired.nft').write_text(engine.nft_rules('test-lan',strict=True,lease_seconds=.5))
"""
        ns('r', ['python3', '-c', generator, str(directory), str(core_root)])
        client_env = json.loads((directory / 'client-env.json').read_text())
        checks.append('real_router_signature_preflight_and_config_have_no_direct_outbound')
        gateway = {'log': {'loglevel': 'warning'}, 'dns': {'hosts': {
            name: '9.9.9.9' for name in payload['domains']}, 'queryStrategy': 'UseIPv4', 'servers': []},
            'inbounds': [{'tag': 'fixture-vless', 'listen': '8.8.8.8', 'port': 4443, 'protocol': 'vless',
                'settings': {'decryption': 'none', 'clients': [{'id': payload['identity']}]},
                'streamSettings': {'network': 'tcp', 'security': 'tls', 'tlsSettings': {'certificates': [
                    {'certificateFile': str(directory / 'ca.pem'), 'keyFile': str(directory / 'tls-key.pem')}]}}}],
            'outbounds': [{'protocol': 'freedom', 'settings': {'domainStrategy': 'ForceIPv4'}}]}
        (directory / 'gateway.json').write_text(json.dumps(gateway))
        for role, config in [('r', 'client'), ('w', 'gateway')]:
            ns(role, ['xray', 'run', '-test', '-config', str(directory / (config + '.json'))],
               environment=client_env if role == 'r' else None)
        start('w', 'endpoint', ['python3', str(directory / 'fixture.py'), 'endpoint',
                               str(directory / 'wan-events.jsonl'), 'WAN'])
        start('r', 'lan-endpoint', ['python3', str(directory / 'fixture.py'), 'endpoint',
                                  str(directory / 'lan-events.jsonl'), 'LAN'])
        time.sleep(1)  # IPv6 DAD completes on the owned veth pair only.
        baseline = action('http', '9.9.9.9', 8080)
        require(baseline.get('body', {}).get('peer') == '10.203.1.2',
                'controlled direct WAN baseline must work: ' + json.dumps(baseline))
        require(action('http', 'fd92:3::9', 8080)['ok'], 'controlled IPv6 baseline must work')
        require(action('http', '10.203.2.2', 8080)['ok'], 'controlled private WAN baseline must work')
        checks.append('isolated_wan_baseline_actually_forwards_ipv4_ipv6_private')
        apply_rules((directory / 'active.nft').read_text())
        ns('r', ['ip', 'route', 'replace', 'local', '0.0.0.0/0', 'dev', 'lo', 'table', '21577'])
        ns('r', ['ip', 'rule', 'add', 'priority', '10066', 'fwmark', '0x5445/0xffff', 'lookup', '21577'])
        gateway_process = start('w', 'gateway', ['xray', 'run', '-config', str(directory / 'gateway.json')])
        router_process = start('r', 'client', ['xray', 'run', '-config', str(directory / 'client.json')], client_env)
        time.sleep(.3)
        dns = action('dns', '1.1.1.1', 53, domain='ozon.ru')
        require(dns.get('ok') and dns.get('address') and ipaddress.ip_address(dns['address']) in ipaddress.ip_network('198.18.0.0/15'),
                'transparent real FakeDNS must answer from fake range')
        fake = dns['address']
        all_dns = action('dns-many', '1.1.1.1', 53, domains=payload['domains'])
        require(all_dns.get('ok') and len(all_dns['addresses']) == 50
                and len(set(all_dns['addresses'].values())) == 50
                and all(ipaddress.ip_address(value) in ipaddress.ip_network('198.18.0.0/15')
                        for value in all_dns['addresses'].values()),
                'all fifty seed domains must receive distinct real FakeDNS addresses')
        require(action('dns', '1.1.1.1', 53, domain='ozon.ru', qtype=28).get('address') is None,
                'strict DNS must not return AAAA')
        checks.append('real_nft_tproxy_dns_all_fifty_domains_and_fakedns_ipv4_only')
        response = action('http', fake, 8080, http_host='conflicting.example')
        require(response.get('body', {}).get('peer') == '9.9.9.9', 'FakeDNS domain must survive conflicting HTTP Host over TLS VLESS')
        require(action('udp', fake, 443)['ok'], 'transparent UDP443 must traverse VLESS')
        require(action('http', '9.9.9.9', 8080).get('body', {}).get('peer') == '9.9.9.9',
                'unknown public IP must traverse gateway rather than WAN forward')
        checks.append('real_encrypted_vless_tcp_udp443_unknown_and_conflicting_host')
        events_before = len(endpoint_events())
        require(not action('http', '198.19.255.254', 8080)['ok'], 'stale FakeIP must block')
        require(not action('http', '10.203.2.2', 8080)['ok'], 'private destination must not bypass strict proxy')
        require(not action('http', 'fd92:3::9', 8080)['ok'], 'IPv6 must block at forward hook')
        require(not action('udp', 'fd92:3::9', 443)['ok'], 'IPv6 UDP443 must block')
        require(len(endpoint_events()) == events_before, 'blocked traffic must not hit controlled WAN endpoint')
        require(action('http', '10.203.1.1', 80).get('body', {}).get('role') == 'LAN', 'local router admin must remain reachable')
        require(not any(e['kind'] == 'udp-53' for e in endpoint_events()), 'client DNS must never reach WAN DNS')
        checks.append('real_ipv6_stale_fake_private_bypass_block_and_narrow_local_admin')
        router_process.kill()
        router_process.wait(timeout=5)
        events_before = len(endpoint_events())
        for kind, address, port in [('http', '9.9.9.9', 8080), ('udp', '9.9.9.9', 443),
                                     ('dns', '1.1.1.1', 53), ('http', 'fd92:3::9', 8080)]:
            require(not action(kind, address, port)['ok'], 'core death must preserve independent guard: ' + kind)
        require(len(endpoint_events()) == events_before, 'core death must not permit WAN fallback')
        ns('r', ['nft', 'list', 'table', 'inet', 'teavpn'])
        checks.append('actual_sigkill_core_preserves_nft_guard_tcp_udp_dns_ipv6')
        router_process = start('r', 'client-after-death', ['xray', 'run', '-config', str(directory / 'client.json')], client_env)
        require(action('dns', '1.1.1.1', 53, domain='ozon.ru').get('address') == fake,
                'FakeIP mapping must persist across actual SIGKILL and restart')
        require(action('http', fake, 8080, http_host='conflicting.example').get('body', {}).get('peer') == '9.9.9.9',
                'cached mandatory FakeIP must retain RU identity after restart')
        checks.append('physical_persistent_fakedns_preserves_cached_ip_after_core_sigkill')
        require(action('http', '9.9.9.9', 8080)['ok'], 'core restart under retained firewall must recover')
        apply_rules((directory / 'expired.nft').read_text())
        time.sleep(.8)
        events_before = len(endpoint_events())
        require(not action('http', '9.9.9.9', 8080)['ok'], 'expired nft lease must block despite live core')
        require(not action('udp', '9.9.9.9', 443)['ok'], 'expired nft lease must block UDP despite live core')
        require(len(endpoint_events()) == events_before, 'expired lease must not hit controlled WAN')
        checks.append('real_kernel_lease_expiry_blocks_with_core_alive')
        result['passed'] = len(checks)
        result['checks'] = checks
        result['source_sha256'] = {name: hashlib.sha256(base64.b64decode(raw)).hexdigest()
                                    for name, raw in payload['files'].items()}
        result['tested_scope'] = 'isolated_physical_router_netns_no_public_internet_or_geography_claim'
    except Exception as error:
        result.update(passed=len(checks), checks=checks, error_type=type(error).__name__, error=str(error))
        result['fixture_logs'] = {p.name: p.read_text(errors='replace')[-1500:]
                                  for p in directory.glob('*.log') if p.is_file()}
        if created:
            result['namespace_diagnostics'] = {role: {
                'addresses': json.loads(ns(role, ['ip', '-j', 'address', 'show']).stdout),
                'routes': ns(role, ['ip', 'route', 'show']).stdout,
                'forwarding': ns(role, ['sysctl', 'net.ipv4.ip_forward']).stdout,
                'nft': ns(role, ['nft', 'list', 'ruleset']).stdout,
                'neighbors': ns(role, ['ip', 'neighbor', 'show']).stdout}
                for role, name in namespaces.items() if name in created}
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
        for stream in logs:
            stream.close()
        cleanup = True
        for name in reversed(created):
            # Never use -all or touch any namespace not created by this run.
            cleanup = command(['ip', 'netns', 'delete', name], check=False).returncode == 0 and cleanup
        result['owned_namespaces_removed'] = cleanup
        if loaded_module:
            removed = command(['rmmod', 'veth'], check=False)
            result['temporary_veth_unloaded'] = removed.returncode == 0
        after = root_snapshot()
        differences = {key: {'before': before[key], 'after': after[key]} for key in before if before[key] != after[key]}
        result['host_network_and_config_unchanged'] = not differences
        if differences:
            result['host_invariant_differences'] = differences
        result['apk_world_unchanged'] = world_before == hashlib.sha256(Path('/etc/apk/world').read_bytes()).hexdigest()
        shutil.rmtree(directory)
        result['fixture_directory_removed'] = not directory.exists()
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == 'endpoint':
        endpoint(sys.argv[2], sys.argv[3])
    elif len(sys.argv) > 1 and sys.argv[1] == 'client':
        print(json.dumps(client_action(json.loads(sys.argv[2]))))
    else:
        main(json.load(sys.stdin))
