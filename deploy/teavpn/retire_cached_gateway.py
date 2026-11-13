#!/usr/bin/env python3
"""Retire only the temporary old DNS gateway after its cache grace period."""
import datetime
import json
import os
import re
import shlex
import subprocess
from pathlib import Path

ADDRESS = '10.76.0.8/32'
GATEWAY = '201.24.50.167'


def cleaned_config(text, public):
    """Return the changed config and minimal peer updates, preserving other peers."""
    blocks = re.split(r'(?m)(?=^\[Peer\]\s*$)', text)
    kept, updates = [], {}
    for block in blocks:
        if '[Peer]' not in block:
            kept.append(block)
            continue
        key = re.search(r'(?m)^PublicKey\s*=\s*(.+)$', block).group(1).strip()
        match = re.search(r'(?m)^AllowedIPs\s*=\s*(.+)$', block)
        allowed = [value.strip() for value in match.group(1).split(',')]
        if key == public:
            if set(allowed) != {ADDRESS}:
                raise ValueError('Gateway key also owns an unexpected address')
            updates[key] = None
            continue
        filtered = [value for value in allowed if value != ADDRESS]
        if filtered != allowed:
            if not filtered:
                updates[key] = None
                continue
            block = block[:match.start(1)] + ', '.join(filtered) + block[match.end(1):]
            updates[key] = filtered
        kept.append(block)
    return ''.join(kept).rstrip() + '\n', updates


def deadline_reached(config, now):
    deadline = datetime.datetime.fromisoformat(config['not_before'])
    if deadline.tzinfo is None:
        raise ValueError('Retirement deadline must include a timezone')
    return now >= deadline


def checked(args):
    return subprocess.run(args, check=True, capture_output=True, timeout=30)


def atomic_write(path, text, mode):
    temporary = path.with_suffix(path.suffix + '.retired')
    temporary.write_text(text)
    temporary.chmod(mode)
    os.replace(temporary, path)


def main():
    if os.geteuid() != 0:
        raise PermissionError('Root is required')
    os.umask(0o077)
    config = json.loads(Path('/etc/teavpn/cached-gateway-retirement.json').read_text())
    now = datetime.datetime.now(datetime.timezone.utc)
    if not deadline_reached(config, now):
        print(json.dumps({'retired': False, 'reason': 'cache_grace_period'}))
        return
    path = Path('/etc/wireguard/teavpn-mgmt.conf')
    updated, changes = cleaned_config(path.read_text(), config['public_key'])
    atomic_write(path, updated, 0o600)
    # Reconcile runtime too: a previous run may have persisted the config before
    # being interrupted while changing the interface.
    runtime = checked(['wg', 'show', 'teavpn-mgmt', 'allowed-ips']).stdout.decode()
    for line in runtime.splitlines():
        public, values = line.split(None, 1)
        allowed = values.replace(',', ' ').split()
        if public == config['public_key']:
            if any(value not in (ADDRESS, '(none)') for value in allowed):
                raise ValueError('Gateway runtime key also owns another address')
            changes[public] = None
        elif ADDRESS in allowed:
            filtered = [value for value in allowed if value != ADDRESS]
            changes[public] = filtered or None
    for public, allowed in changes.items():
        checked(['wg', 'set', 'teavpn-mgmt', 'peer', public,
                 *(['remove'] if allowed is None else ['allowed-ips', ','.join(allowed)])])
    subprocess.run(['ip', 'route', 'del', ADDRESS, 'dev', 'teavpn-mgmt'], capture_output=True)
    for protocol, port in [('udp', '51879'), ('tcp', '51880')]:
        subprocess.run(['ufw', '--force', 'delete', 'allow', 'proto', protocol,
                        'from', GATEWAY, 'to', 'any', 'port', port], capture_output=True)
    hosts = Path('/etc/hosts')
    lines = [line for line in hosts.read_text().splitlines()
             if not line.split() or line.split()[0] != ADDRESS.split('/')[0]]
    hosts.write_text('\n'.join(lines) + '\n')
    if config.get('transport_server'):
        unit = Path('/etc/systemd/system/teavpn-overlay-transport.service')
        text = unit.read_text()
        match = re.search(r'(?m)^ExecStart=(.+)$', text)
        args = shlex.split(match.group(1))
        if args[:3] != ['/usr/bin/python3', '/usr/local/lib/teavpn/wg_tcp_transport.py', 'server']:
            raise ValueError('Unexpected transport service')
        filtered, index = [], 0
        while index < len(args):
            if args[index:index+2] == ['--allowed-peer', GATEWAY]:
                index += 2
            else:
                filtered.append(args[index])
                index += 1
        if filtered != args:
            text = text[:match.start(1)] + shlex.join(filtered) + text[match.end(1):]
            atomic_write(unit, text, 0o644)
        checked(['systemctl', 'daemon-reload'])
        checked(['systemctl', 'restart', 'teavpn-overlay-transport'])
    result = {'retired': True, 'gateway': GATEWAY, 'changed_peers': len(changes),
              'completed_at': now.isoformat()}
    receipt = Path('/var/lib/teavpn/cached-gateway-retired.json')
    receipt.parent.mkdir(exist_ok=True, mode=0o700)
    atomic_write(receipt, json.dumps(result) + '\n', 0o600)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
