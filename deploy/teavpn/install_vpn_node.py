#!/usr/bin/env python3
"""Install a fresh REALITY exit from a trusted, previously staged runtime.

Run as root on a new Ubuntu node after verifying owner key access. The staging
directory contains xray, node_control.py, harden_xray.py and controller.pub from
the running control plane. No passwords or client credentials are accepted.
"""
import argparse
import hashlib
import ipaddress
import json
import os
import re
from pathlib import Path
import secrets
import shutil
import subprocess
import sys


JOURNALD_DROPIN = '/etc/systemd/journald.conf.d/teavpn-retention.conf'
JOURNALD_RETENTION = '[Journal]\nMaxRetentionSec=7day\nMaxFileSec=1day\nSystemMaxUse=256M\n'


def run(*args, **kwargs):
    return subprocess.run(args, check=True, capture_output=True, text=True, **kwargs)


def write(path, content, mode=0o644):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)
    target.chmod(mode)


def server_config(private_key, short_id, server_name):
    return {
        'log': {'loglevel': 'none', 'access': 'none', 'error': 'none', 'dnsLog': False},
        'dns': {'servers': ['1.1.1.1', '8.8.8.8'], 'queryStrategy': 'UseIPv4'},
        'api': {'tag': 'api', 'services': ['StatsService']},
        'stats': {},
        'policy': {'levels': {'0': {'statsUserUplink': True, 'statsUserDownlink': True}},
                   'system': {'statsInboundUplink': True, 'statsInboundDownlink': True}},
        'inbounds': [
            {'tag': 'api-in', 'listen': '127.0.0.1', 'port': 10085,
             'protocol': 'dokodemo-door', 'settings': {'address': '127.0.0.1'}},
            {'tag': 'vless-reality', 'listen': '0.0.0.0', 'port': 443,
             'protocol': 'vless', 'settings': {'clients': [], 'decryption': 'none'},
             'streamSettings': {'network': 'tcp', 'security': 'reality',
                                'realitySettings': {'show': False,
                                    'dest': server_name + ':443', 'xver': 0,
                                    'serverNames': [server_name],
                                    'privateKey': private_key, 'shortIds': [short_id]}},
             'sniffing': {'enabled': True, 'destOverride': ['http', 'tls'], 'routeOnly': True}},
        ],
        'outbounds': [{'tag': 'direct', 'protocol': 'freedom', 'settings': {'domainStrategy': 'UseIPv4'}},
                      {'tag': 'block', 'protocol': 'blackhole', 'settings': {}}],
        'routing': {'domainStrategy': 'IPOnDemand', 'rules': [
            {'type': 'field', 'inboundTag': ['api-in'], 'outboundTag': 'api'},
        ]},
    }


def install(stage, expected_sha256, controller_host, server_name):
    os.umask(0o077)
    ipaddress.ip_address(controller_host)
    if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?', server_name):
        raise ValueError('Invalid TLS server name')
    config = Path('/usr/local/etc/xray/config.json')
    if config.exists():
        raise RuntimeError('Refusing to replace an existing VPN configuration')
    binary = stage / 'xray'
    if hashlib.sha256(binary.read_bytes()).hexdigest() != expected_sha256:
        raise RuntimeError('Staged Xray checksum mismatch')
    public = (stage / 'controller.pub').read_text().strip()
    if len(public.split()) < 2 or public.split()[0] != 'ssh-ed25519':
        raise RuntimeError('Invalid controller public key')
    # Verify the SSH key already used by the operator remains installed.
    authorized = Path('/root/.ssh/authorized_keys')
    if not authorized.exists() or 'ssh-ed25519 ' not in authorized.read_text():
        raise RuntimeError('Install and verify the owner SSH key first')
    run('apt-get', 'update', timeout=180)
    run('apt-get', 'install', '-y', 'python3-yaml', 'nginx', 'curl', 'ca-certificates', 'ufw', timeout=240,
        env={**os.environ, 'DEBIAN_FRONTEND': 'noninteractive'})
    Path('/usr/local/bin').mkdir(parents=True, exist_ok=True)
    shutil.copyfile(binary, '/usr/local/bin/xray')
    Path('/usr/local/bin/xray').chmod(0o755)
    helpers = Path('/usr/local/lib/teavpn')
    helpers.mkdir(parents=True, exist_ok=True)
    for name in ('node_control.py', 'harden_xray.py'):
        shutil.copyfile(stage / name, helpers / name)
        (helpers / name).chmod(0o644)
    sys.path.insert(0, str(helpers))
    from harden_xray import harden
    keys = dict(line.split(':', 1) for line in run('/usr/local/bin/xray', 'x25519').stdout.splitlines() if ':' in line)
    keys = {key.strip(): value.strip() for key, value in keys.items()}
    private = keys.get('PrivateKey') or keys.get('Private key')
    public_key = (keys.get('Password (PublicKey)') or keys.get('Password')
                  or keys.get('PublicKey') or keys.get('Public key'))
    if not private or not public_key:
        raise RuntimeError('Unrecognized Xray key generator output')
    short_id = secrets.token_hex(8)
    write(config, json.dumps(harden(server_config(private, short_id, server_name)), indent=2), 0o600)
    write('/etc/teavpn/xray-public.json', json.dumps({'PUBLIC_KEY': public_key, 'SHORT_ID': short_id}), 0o644)
    write('/etc/teavpn/clients.json', '[]\n', 0o600)
    Path('/var/log/xray').mkdir(mode=0o750, parents=True, exist_ok=True)
    run('/usr/local/bin/xray', 'run', '-test', '-config', str(config), timeout=20)
    write('/usr/local/sbin/teavpn-node-control', '#!/usr/bin/python3\nimport sys\nsys.path.insert(0,"/usr/local/lib/teavpn")\nfrom node_control import main\nmain()\n', 0o755)
    current = authorized.read_text()
    if public.split()[1] not in current:
        authorized.write_text(current.rstrip() + '\nrestrict,from="' + controller_host + '",command="/usr/local/sbin/teavpn-node-control" ' + public + '\n')
    authorized.chmod(0o600)
    write('/etc/systemd/system/xray.service', '''[Unit]
Description=TEA VPN Xray exit
After=network-online.target
Wants=network-online.target
[Service]
ExecStart=/usr/local/bin/xray run -config /usr/local/etc/xray/config.json
Restart=on-failure
RestartSec=3
LimitNOFILE=1048576
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
ProtectSystem=strict
ReadWritePaths=/var/log/xray
CapabilityBoundingSet=CAP_NET_BIND_SERVICE
[Install]
WantedBy=multi-user.target
''')
    write('/etc/systemd/system/teavpn-expiry.service', '''[Unit]
Description=Enforce TEA VPN access deadlines
After=xray.service
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/teavpn-node-control --expire
''')
    write('/etc/systemd/system/teavpn-expiry.timer', '''[Unit]
Description=Enforce TEA VPN local access deadlines
[Timer]
OnBootSec=90
OnUnitActiveSec=60
RandomizedDelaySec=5
[Install]
WantedBy=timers.target
''')
    write('/etc/logrotate.d/teavpn-xray', '''/var/log/xray/*.log {
 daily
 rotate 7
 maxsize 20M
 missingok
 notifempty
 compress
 copytruncate
}
''')
    write('/etc/ssh/sshd_config.d/00-teavpn-key-auth.conf', 'PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin prohibit-password\n')
    run('/usr/sbin/sshd', '-t')
    run('systemctl', 'daemon-reload')
    run('systemctl', 'enable', '--now', 'xray', 'nginx', 'teavpn-expiry.timer')
    run('ufw', 'default', 'deny', 'incoming')
    run('ufw', 'default', 'allow', 'outgoing')
    for port in ('22/tcp', '80/tcp', '443/tcp'):
        run('ufw', 'allow', port)
    run('ufw', '--force', 'enable')
    # No per-packet firewall logs (they would contain client source/destination addresses).
    run('ufw', 'logging', 'off')
    write(JOURNALD_DROPIN, JOURNALD_RETENTION)
    run('systemctl', 'restart', 'systemd-journald')
    run('systemctl', 'reload', 'ssh')
    for unit in ('xray', 'nginx', 'teavpn-expiry.timer'):
        run('systemctl', 'is-active', '--quiet', unit)
    return {'ready': True, 'PUBLIC_KEY': public_key, 'SHORT_ID': short_id,
            'server_name': server_name, 'xray_sha256': expected_sha256}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', type=Path, required=True)
    parser.add_argument('--xray-sha256', required=True)
    parser.add_argument('--controller-host', default='193.106.175.36')
    parser.add_argument('--server-name', default='www.cloudflare.com')
    args = parser.parse_args()
    try:
        result = install(args.stage, args.xray_sha256, args.controller_host, args.server_name)
    except Exception as error:
        # Runtime output can contain generated private keys or client records.
        result = {'ready': False, 'error': type(error).__name__}
        if type(error) is RuntimeError:
            result['detail'] = str(error)
        print(json.dumps(result), file=sys.stderr)
        raise SystemExit(1) from None
    print(json.dumps(result))


if __name__ == '__main__':
    main()
