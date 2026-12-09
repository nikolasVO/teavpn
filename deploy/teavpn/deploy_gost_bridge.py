#!/usr/bin/env python3
"""Install an isolated GOST envelope in front of an existing VLESS/REALITY node.

Run as root on the selected node. Does not publish mobile profiles. Existing
Xray configuration, identities, accounting and expiry services remain authoritative.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

BASE = Path('/opt/teavpn/gost-bridge')
PRIVATE = Path('/etc/teavpn/gost-bridge')
UNIT = Path('/etc/systemd/system/teavpn-gost-bridge.service')
CONFIG = Path('/usr/local/etc/xray/config.json')
MANIFEST = Path('/etc/teavpn/clients.json')
FILES = {'tea-gost', 'build.json', 'server.key', 'server.pem'}
OPENSSL_COMMIT = '938b2b47eb2a7c2d12fd0f23aa14b560249883ca'


def run(args, **kwargs):
    result = subprocess.run(args, capture_output=True, timeout=30, **kwargs)
    if result.returncode:
        raise RuntimeError('GOST deployment command failed: ' + Path(str(args[0])).name)
    return result.stdout


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot():
    return {'xray_config_sha256': digest(CONFIG), 'clients_sha256': digest(MANIFEST),
            'xray_active': subprocess.run(['systemctl', 'is-active', '--quiet', 'xray']).returncode == 0,
            'expiry_active': subprocess.run(['systemctl', 'is-active', '--quiet', 'teavpn-expiry.timer']).returncode == 0}


def private_json(path, value):
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix='.gost-')
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream, indent=2); stream.write('\n'); stream.flush(); os.fsync(stream.fileno())
        os.chmod(temporary, 0o600); os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def validate_payload(payload):
    with tarfile.open(payload, 'r:gz') as archive:
        members = archive.getmembers()
        if (len(members) != len(FILES) or {item.name for item in members} != FILES
                or any(not item.isfile() or not 0 < item.size <= 32 * 1024 * 1024 for item in members)):
            raise ValueError('Unexpected GOST runtime payload')
        files = {item.name: archive.extractfile(item).read() for item in members}
    build = json.loads(files['build.json'])
    if (build.get('target') != 'linux' or build.get('provider_builtin') is not True
            or build.get('openssl', {}).get('version') != '3.5.10'
            or build.get('openssl', {}).get('commit') != OPENSSL_COMMIT
            or build.get('executable_sha256') != hashlib.sha256(files['tea-gost']).hexdigest()
            or any(build.get('identity_sha256', {}).get(name) != hashlib.sha256(files[name]).hexdigest()
                   for name in ('server.key', 'server.pem'))):
        raise ValueError('Pinned LTS runtime and matching identity checksums required')
    header = files['tea-gost'][:20]
    if header[:6] != b'\x7fELF\x02\x01' or header[18:20] != b'\x3e\x00':
        raise ValueError('Linux amd64 runtime required')
    return files


def install(payload, port, resume_failed=False):
    if UNIT.exists() or (PRIVATE.exists() and not resume_failed):
        raise ValueError('Existing GOST installation requires explicit inspection; refusing replacement')
    files = validate_payload(payload)
    if PRIVATE.exists():
        if ((PRIVATE / 'receipt.json').exists() or any(not (PRIVATE / name).is_file()
                or (PRIVATE / name).read_bytes() != files[name] for name in ('server.pem', 'server.key'))):
            raise ValueError('Failed-install recovery requires the exact original private identity and no active receipt')
    before = snapshot()
    if not before['xray_active']:
        raise ValueError('Existing Xray must be running')
    config = json.loads(CONFIG.read_text())
    entries = [item for item in config.get('inbounds', []) if item.get('port') == 443
               and item.get('protocol') == 'vless' and item.get('streamSettings', {}).get('security') == 'reality']
    if len(entries) != 1:
        raise ValueError('Expected the existing VLESS/REALITY listener on port 443')
    release_hash = digest(payload)
    target = BASE / release_hash
    target.mkdir(mode=0o755, parents=True, exist_ok=False)
    PRIVATE.mkdir(mode=0o700, parents=True, exist_ok=resume_failed)
    for name in FILES:
        path = (PRIVATE if name.startswith('server.') else target) / name
        path.write_bytes(files[name]); path.chmod(0o755 if name == 'tea-gost' else 0o600)
    unit = f'''[Unit]
Description=TeaVPN GOST TLS envelope for existing VLESS/REALITY
After=network-online.target xray.service
Wants=network-online.target
[Service]
Type=simple
DynamicUser=yes
LoadCredential=server.pem:{PRIVATE}/server.pem
LoadCredential=server.key:{PRIVATE}/server.key
ExecStart={target}/tea-gost server 0.0.0.0 {port} 127.0.0.1 443 gost.teavpn.cc - ${{CREDENTIALS_DIRECTORY}}/server.pem ${{CREDENTIALS_DIRECTORY}}/server.key - 86400
Restart=always
RestartSec=3
TimeoutStopSec=5
NoNewPrivileges=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectHome=yes
ProtectSystem=strict
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
RestrictAddressFamilies=AF_INET AF_INET6
CapabilityBoundingSet=
AmbientCapabilities=
MemoryMax=128M
TasksMax=40
LimitNOFILE=256
UMask=0077
[Install]
WantedBy=multi-user.target
'''
    UNIT.write_text(unit); UNIT.chmod(0o644)
    activated = False
    try:
        run(['systemctl', 'daemon-reload'])
        run(['systemctl', 'start', UNIT.name])
        import time
        time.sleep(1)
        run(['systemctl', 'is-active', '--quiet', UNIT.name])
        if snapshot() != before:
            raise RuntimeError('Existing production state changed during GOST activation')
        # A reboot does not expose a pilot without an explicit later promotion.
        activated = True
        receipt = {'schema_version': 1, 'role': 'unpublished-pilot', 'port': port,
                   'server_name': 'gost.teavpn.cc', 'runtime_sha256': release_hash,
                   'files_sha256': {name: hashlib.sha256(files[name]).hexdigest() for name in sorted(FILES) if name != 'server.key'},
                   'activated_at': datetime.now(timezone.utc).isoformat(),
                   'server_certificate_pem': (PRIVATE / 'server.pem').read_text(),
                   'previous_state': before, 'mobile_profiles_published': False,
                   'isp_bypass_verified': False}
        private_json(PRIVATE / 'receipt.json', receipt)
        return {key: value for key, value in receipt.items() if key != 'server_certificate_pem'}
    finally:
        if not activated:
            subprocess.run(['systemctl', 'stop', UNIT.name], capture_output=True, timeout=10)
            UNIT.unlink(missing_ok=True)
            subprocess.run(['systemctl', 'daemon-reload'], capture_output=True, timeout=10)


def status():
    receipt = json.loads((PRIVATE / 'receipt.json').read_text())
    current = snapshot()
    previous = receipt['previous_state']
    return {'installed': True, 'active': subprocess.run(['systemctl', 'is-active', '--quiet', UNIT.name]).returncode == 0,
            'port': receipt['port'], 'existing_xray_unchanged': current['xray_config_sha256'] == previous['xray_config_sha256'],
            'existing_services_unchanged': all(current[key] == previous[key] for key in ('xray_active', 'expiry_active')),
            # Node-control legitimately rewrites the manifest as counters and
            # entitlements change. Report that observation without rolling back it.
            'clients_manifest_same_snapshot': current['clients_sha256'] == previous['clients_sha256'],
            'pilot_firewall_rule_added': receipt.get('pilot_firewall_rule_added', False),
            'mobile_profiles_published': False, 'isp_bypass_verified': False}


def open_port():
    receipt = json.loads((PRIVATE / 'receipt.json').read_text())
    current = status()
    if not current['active'] or not current['existing_xray_unchanged'] or not current['existing_services_unchanged']:
        raise ValueError('A healthy isolated pilot is required before opening its port')
    rules = run(['ufw', 'status']).decode()
    if 'Status: active' not in rules:
        raise ValueError('Expected the existing active UFW firewall')
    pattern = r'^' + str(receipt['port']) + r'/tcp\s+ALLOW\s+Anywhere\s*(?:#.*)?$'
    if not re.search(pattern, rules, re.M):
        private_json(PRIVATE / 'firewall-before.json', {'ufw_status': rules})
        run(['ufw', 'allow', str(receipt['port']) + '/tcp', 'comment', 'TeaVPN GOST pilot'])
        receipt['pilot_firewall_rule_added'] = True
        private_json(PRIVATE / 'receipt.json', receipt)
    return status()


def update_runtime(payload, expected):
    receipt = json.loads((PRIVATE / 'receipt.json').read_text())
    if receipt['runtime_sha256'] != expected:
        raise ValueError('The running pilot changed; inspect it before updating')
    with tarfile.open(payload, 'r:gz') as archive:
        members = archive.getmembers()
        if (len(members) != 2 or {item.name for item in members} != {'tea-gost', 'build.json'}
                or any(not item.isfile() or not 0 < item.size <= 32 * 1024 * 1024 for item in members)):
            raise ValueError('Expected only the reviewed runtime and build metadata')
        files = {item.name: archive.extractfile(item).read() for item in members}
    metadata = json.loads(files['build.json'])
    if (metadata.get('target') != 'linux' or metadata.get('provider_builtin') is not True
            or metadata.get('openssl', {}).get('version') != '3.5.10'
            or metadata.get('openssl', {}).get('commit') != OPENSSL_COMMIT
            or metadata.get('executable_sha256') != hashlib.sha256(files['tea-gost']).hexdigest()):
        raise ValueError('Reviewed LTS runtime metadata required')
    before = snapshot()
    if not status()['existing_xray_unchanged']:
        raise ValueError('Existing Xray changed; inspect the node before updating')
    release_hash = digest(payload); target = BASE / release_hash
    target.mkdir(mode=0o755, exist_ok=False)
    for name, body in files.items():
        (target / name).write_bytes(body); (target / name).chmod(0o755 if name == 'tea-gost' else 0o600)
    old_unit = UNIT.read_text()
    old_directory = str(BASE / expected)
    if old_unit.count(old_directory) != 1:
        raise ValueError('Unexpected current pilot unit')
    private_json(PRIVATE / 'runtime-upgrade-backup.json', {'unit': old_unit, 'receipt': receipt})
    try:
        UNIT.write_text(old_unit.replace(old_directory, str(target)))
        run(['systemctl', 'daemon-reload']); run(['systemctl', 'restart', UNIT.name])
        import time
        time.sleep(1)
        run(['systemctl', 'is-active', '--quiet', UNIT.name])
        after = snapshot()
        if any(before[key] != after[key] for key in ('xray_config_sha256', 'xray_active', 'expiry_active')):
            raise RuntimeError('Existing Xray/service state changed during pilot update')
        receipt.update(runtime_sha256=release_hash,
                       files_sha256={**receipt['files_sha256'], **{name: hashlib.sha256(body).hexdigest() for name, body in files.items()}},
                       updated_at=datetime.now(timezone.utc).isoformat())
        private_json(PRIVATE / 'receipt.json', receipt)
        return {**status(), 'runtime_sha256': release_hash}
    except Exception:
        UNIT.write_text(old_unit)
        backup = json.loads((PRIVATE / 'runtime-upgrade-backup.json').read_text())
        private_json(PRIVATE / 'receipt.json', backup['receipt'])
        run(['systemctl', 'daemon-reload']); run(['systemctl', 'restart', UNIT.name])
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    preparation = commands.add_parser('install')
    preparation.add_argument('--payload', type=Path, required=True)
    preparation.add_argument('--port', type=int, default=24443)
    preparation.add_argument('--resume-failed', action='store_true')
    updating = commands.add_parser('update-runtime')
    updating.add_argument('--payload', type=Path, required=True)
    updating.add_argument('--expected-runtime', required=True)
    commands.add_parser('status'); commands.add_parser('stop'); commands.add_parser('open-port')
    args = parser.parse_args()
    if os.getuid() != 0:
        parser.error('Root is required on the selected VPN node')
    if args.command == 'install' and not 1024 <= args.port <= 65535:
        parser.error('A dedicated unprivileged port is required')
    try:
        with os.fdopen(os.open('/run/lock/teavpn-gost.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), 'r+') as guard:
            fcntl.flock(guard, fcntl.LOCK_EX)
            if args.command == 'install': result = install(args.payload, args.port, args.resume_failed)
            elif args.command == 'status': result = status()
            elif args.command == 'open-port': result = open_port()
            elif args.command == 'update-runtime': result = update_runtime(args.payload, args.expected_runtime)
            else:
                run(['systemctl', 'stop', UNIT.name])
                receipt = json.loads((PRIVATE / 'receipt.json').read_text())
                if receipt.get('pilot_firewall_rule_added'):
                    run(['ufw', '--force', 'delete', 'allow', str(receipt['port']) + '/tcp', 'comment', 'TeaVPN GOST pilot'])
                    receipt['pilot_firewall_rule_added'] = False; private_json(PRIVATE / 'receipt.json', receipt)
                result = status()
        print(json.dumps(result, indent=2)); return 0
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(json.dumps({'error': str(exc) if isinstance(exc, (ValueError, RuntimeError)) else type(exc).__name__}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
