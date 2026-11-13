#!/usr/bin/env python3
"""Authenticated isolated Xray egress verification and time-limited receipts.

Probe targets and expected egress IPs come from a root-only allowlist, never API
parameters. TCP/TLS reachability alone cannot produce a verified receipt.
"""
import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import ipaddress
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import time
from urllib.parse import urlsplit
from uuid import UUID

from infra_control import root_file, check_template_pin
from services.vpn_infrastructure.health import record_operator_health
from services.vpn_infrastructure.protocols import compile_outbound, XRAY_PROTOCOLS
from services.vpn_infrastructure.registry import route_digest
from services.vpn_infrastructure.secrets import load_secret, unexpired
from services.vpn_infrastructure.diagnostics import public_addresses
from services.subscriptions import eligible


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


def probe_xray(outbound, target, *, binary='/usr/local/bin/xray', timeout_seconds=15):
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
    with tempfile.TemporaryDirectory(prefix='teavpn-infra-probe-') as directory:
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


async def verify(db, args):
    route = await db.vpn_infra_routes.find_one({'id': args.route_id}, {'_id': 0})
    profile = await db.xray_clients.find_one({'id': args.profile_id}, {'_id': 0})
    if not route or route['entry_protocol'] not in XRAY_PROTOCOLS or not eligible(profile):
        raise ValueError('Verification requires an eligible Xray route/profile')
    digest = await route_digest(db, route)
    receipt = await db.vpn_infra_credentials.find_one({'route_id': route['id'], 'profile_id': profile['id'],
                                                     'config_digest': digest, 'status': {'$in': ['pending','verified']}}, {'_id': 0})
    if not receipt or not unexpired(receipt.get('expires_at')):
        raise ValueError('No fresh prepared route credentials')
    credential = await load_secret(db, receipt['secret_ref'], purpose=f"route:{route['id']}:profile:{profile['id']}:digest:{digest}")
    server = await db.vpn_infra_servers.find_one({'id': route['entry_node_id']}, {'_id': 0})
    check_template_pin(server,route['entry_protocol'])
    if route.get('transit_protocol'):
        exit_node = await db.vpn_infra_servers.find_one({'id':route['exit_node_id']},{'_id':0})
        check_template_pin(exit_node,route['transit_protocol'])
    outbound = compile_outbound(server, route['entry_protocol'], credential['uuid'])
    allowlist = json.loads(root_file('/etc/teavpn/infra-probes.json').read_text())
    target = allowlist[route['id']]
    moment = datetime.now(timezone.utc)
    try:
        measurement = await asyncio.to_thread(probe_xray, outbound, target)
    except Exception:
        await record_operator_health(db, scope='route', target_id=route['id'], status='unhealthy', metrics={},
                                     observed_at=moment.isoformat(), error_stage=None)
        raise
    latest_route = await db.vpn_infra_routes.find_one({'id': args.route_id}, {'_id': 0})
    if (not latest_route or latest_route.get('revision') != route.get('revision')
            or digest != await route_digest(db, latest_route)):
        raise ValueError('Infrastructure changed during verification')
    expires_at = min(datetime.fromisoformat(receipt['expires_at'].replace('Z','+00:00')),
                     moment + timedelta(hours=1)).isoformat()
    await db.vpn_infra_credentials.update_one({'route_id': route['id'], 'profile_id': profile['id'], 'config_digest': digest,
                                              'secret_ref': receipt['secret_ref']},
                                             {'$set': {'status': 'verified', 'verified_at': moment.isoformat()}})
    await db.vpn_infra_readiness.update_one({'route_id': route['id'], 'config_digest': digest},
        {'$set': {'route_id': route['id'], 'config_digest': digest, 'status': 'verified',
                  'supported_clients': ['android','openwrt','third_party'], 'verified_at': moment.isoformat(),
                  'expires_at': expires_at, 'evidence_kind': 'isolated_xray_expected_egress'}}, upsert=True)
    await record_operator_health(db, scope='route', target_id=route['id'], status='healthy',
                                 metrics={'route_probe_duration_ms': measurement['route_probe_duration_ms']}, observed_at=moment.isoformat(),
                                 vpn_handshake=True, transit=True)
    return {'route_id': route['id'], 'status': 'verified', 'expires_at': expires_at,
            'evidence_kind': 'isolated_xray_expected_egress', 'native_hardware_tested': False}


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('route_id', type=lambda value: str(UUID(value)))
    parser.add_argument('profile_id')
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise PermissionError('Root operator required')
    credentials = json.loads(root_file('/etc/teavpn/mongo-operator.json').read_text())
    if 'VPN_INFRA_SECRET_KEY' not in os.environ:
        os.environ['VPN_INFRA_SECRET_KEY'] = root_file('/etc/teavpn/infra-secret.key').read_text().strip()
    from motor.motor_asyncio import AsyncIOMotorClient
    client = AsyncIOMotorClient(credentials['uri'], serverSelectionTimeoutMS=5000)
    try:
        print(json.dumps(await verify(client[credentials['database']], args)))
    finally:
        client.close()


if __name__ == '__main__':
    os.umask(0o077)
    try:
        asyncio.run(main())
    except Exception as exc:
        print(json.dumps({'ready': False, 'error': type(exc).__name__}))
        raise SystemExit(1)
