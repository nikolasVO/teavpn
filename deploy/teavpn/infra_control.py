#!/usr/bin/env python3
"""Operator preparation of dedicated credentials and private, additive node plans.

No SSH, package installation, server replacement or automatic production switch.
The existing root helper performs validated installation separately. Provisioning
receipts remain pending until an authenticated end-to-end check succeeds.
"""
import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'production' / 'api'))
sys.path.insert(0, '/opt/teavpn/current/api')
from infra_bindings import validate_binding
from services.vpn_infrastructure.protocols import AWG, compile_awg_config, compile_outbound, generate_awg_peer, endpoint_for, validate_awg_parameters
from services.vpn_infrastructure.registry import route_digest
from services.vpn_infrastructure.secrets import put_secret, load_secret
from services.subscriptions import eligible


def check_template_pin(server, protocol):
    endpoint = endpoint_for(server,protocol)
    if endpoint.get('template_tag'):
        from services.vpn_infrastructure.registry import canonical_template_digest
        expected = server.get('canonical_template_digests',{}).get(protocol)
        if not expected or expected != canonical_template_digest(protocol,endpoint):
            raise ValueError('Canonical endpoint changed; review and resave the server before provisioning')


def root_file(path):
    path = Path(path)
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o077 or st.st_size > 4194304:
        raise ValueError('Operator inputs must be root-owned private regular files')
    return path


def private_json(path, value):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(value, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())


def private_text(path, value):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd,'w') as stream:
        stream.write(value)
        stream.flush()
        os.fsync(stream.fileno())


def xray_binding(route, profile, client_uuid, inbound_tag, outbound, digest, expires_at):
    return validate_binding({'id': str(uuid4()), 'route_id': route['id'], 'profile_id': profile['id'],
                             'owner_uuid': profile['uuid'], 'client_uuid': client_uuid,
                             'inbound_tag': inbound_tag, 'protocol': route['entry_protocol'],
                             'outbound': outbound, 'config_digest': digest, 'expires_at': expires_at,
                             'revoked': False})


async def prepare(db, args):
    route = await db.vpn_infra_routes.find_one({'id': args.route_id}, {'_id': 0})
    profile = await db.xray_clients.find_one({'id': args.profile_id}, {'_id': 0})
    if not route or not eligible(profile):
        raise ValueError('Route or eligible profile not found')
    if not await db.users.find_one({'id': profile['user_id'], 'status': 'active'}, {'id': 1}):
        raise ValueError('Profile owner is inactive')
    entry = await db.vpn_infra_servers.find_one({'id': route['entry_node_id']}, {'_id': 0})
    exit_node = await db.vpn_infra_servers.find_one({'id': route['exit_node_id']}, {'_id': 0})
    check_template_pin(entry,route['entry_protocol'])
    if route.get('transit_protocol'):
        check_template_pin(exit_node,route['transit_protocol'])
    if route['kind']=='direct' and endpoint_for(entry,route['entry_protocol']).get('template_tag'):
        raise ValueError('Canonical direct routes reuse legacy credentials and do not require new provisioning')
    digest = await route_digest(db, route)
    now = datetime.now(timezone.utc)
    expiry = now + timedelta(hours=args.hours)
    if profile.get('expires_at'):
        expiry = min(expiry, datetime.fromisoformat(profile['expires_at'].replace('Z', '+00:00')))
    expires_at = expiry.isoformat()
    existing = await db.vpn_infra_credentials.find_one({'route_id': route['id'], 'profile_id': profile['id'], 'config_digest': digest})
    if existing and existing.get('status') in ('pending','verified'):
        raise ValueError('Credential already exists; revoke it before preparing a replacement')
    if route['entry_protocol'] == AWG:
        if route['kind'] != 'direct':
            raise ValueError('AWG relay is not implemented')
        endpoint = endpoint_for(entry, AWG)
        parameters = await load_secret(db, endpoint['secret_ref'], purpose=f"awg:{entry['id']}:parameters")
        validate_awg_parameters(parameters)
        if not args.awg_address or not args.awg_dns:
            raise ValueError('AWG requires reserved peer addresses and tunnel DNS')
        import ipaddress
        peer = generate_awg_peer()
        peer['addresses'] = [str(ipaddress.ip_interface(value)) for value in args.awg_address]
        peer['dns'] = [str(ipaddress.ip_address(value)) for value in args.awg_dns]
        credential = peer
        # No arbitrary shell snippets or interface replacement. The dedicated
        # native peer fragment is applied by a root operator to an isolated AWG interface.
        plan = {'server_id': entry['id'], 'protocol': AWG, 'route_id': route['id'],
                'peer_public_key': peer['public_key'], 'peer_preshared_key': peer['preshared_key'],
                'allowed_ips': [str(ipaddress.ip_interface(value).ip) + ('/128' if ':' in value else '/32') for value in peer['addresses']],
                'expires_at': expires_at, 'owner_uuid': profile['uuid'], 'required_runtime': '3.1',
                'profile_id': profile['id'], 'config_digest': digest,
                'header_key_digest': hashlib.sha256(__import__('base64').b64decode(parameters['HeaderProtectionKey'])).hexdigest(),
                'requirements': ['dedicated interface', 'peer expiry timer', 'kill switch', 'DNS/IPv6 firewall', 'kernel ABI attestation']}
        private_json(args.output_dir / 'awg-peer.json', {'action':'install','peer':plan})
        # Experimental private operator artifact for the required external
        # handshake/egress trial. Pending credentials cannot be issued by API.
        private_text(args.output_dir / 'client-awaiting-verification.conf',
                     compile_awg_config(entry,peer,parameters,runtime_verified=True))
        files = ['awg-peer.json','client-awaiting-verification.conf']
    else:
        credential = {'uuid': str(uuid4()), 'transit_uuid': str(uuid4())}
        if not args.entry_config or not args.entry_inbound_tag:
            raise ValueError('Entry configuration snapshot and inbound tag are required')
        if route['kind'] == 'ru_relay':
            if not args.exit_config or not args.exit_inbound_tag:
                raise ValueError('Relay exit configuration snapshot and inbound tag are required')
            outbound = compile_outbound(exit_node, route['transit_protocol'], credential['transit_uuid'])
            exit_route = {**route, 'entry_protocol': route['transit_protocol']}
            exit_binding = xray_binding(exit_route, profile, credential['transit_uuid'], args.exit_inbound_tag,
                                        {'protocol': 'freedom', 'settings': {}}, digest, expires_at)
            private_json(args.output_dir / 'exit-install.json', {
                'action': 'install', 'binding': exit_binding,
                'expected_config_sha256': hashlib.sha256(root_file(args.exit_config).read_bytes()).hexdigest()})
            files = ['exit-install.json']
        else:
            outbound = {'protocol': 'freedom', 'settings': {}}
            files = []
        binding = xray_binding(route, profile, credential['uuid'], args.entry_inbound_tag, outbound, digest, expires_at)
        private_json(args.output_dir / 'entry-install.json', {
            'action': 'install', 'binding': binding,
            'expected_config_sha256': hashlib.sha256(root_file(args.entry_config).read_bytes()).hexdigest()})
        files += ['entry-install.json']
    purpose = f"route:{route['id']}:profile:{profile['id']}:digest:{digest}"
    secret_ref = await put_secret(db, credential, purpose=purpose)
    await db.vpn_infra_credentials.update_one({'route_id': route['id'], 'profile_id': profile['id'], 'config_digest': digest},
        {'$set': {'route_id': route['id'], 'profile_id': profile['id'], 'config_digest': digest,
                  'status': 'pending', 'secret_ref': secret_ref, 'expires_at': expires_at, 'created_at': now.isoformat()}}, upsert=True)
    return {'status': 'pending', 'route_id': route['id'], 'plans': files, 'expires_at': expires_at,
            'next_step': 'Install exit then entry using the node helper; verify authenticated egress before activation'}


async def revoke(db, args):
    if not args.previous_plan_dir:
        raise ValueError('Previous private plan directory is required to revoke node credentials')
    route = await db.vpn_infra_routes.find_one({'id':args.route_id},{'_id':0})
    if not route:
        raise ValueError('Route not found')
    outputs = []
    if route['entry_protocol'] == AWG:
        original = json.loads(root_file(args.previous_plan_dir/'awg-peer.json').read_text())['peer']
        if original['route_id'] != args.route_id or original['profile_id'] != args.profile_id:
            raise ValueError('Previous AWG plan does not match the requested route/profile')
        private_json(args.output_dir/'awg-revoke.json',{'action':'revoke','public_key':original['peer_public_key']})
        outputs.append('awg-revoke.json')
    else:
        for role, snapshot in (('entry',args.entry_config),('exit',args.exit_config)):
            original_path = args.previous_plan_dir/(role+'-install.json')
            if not original_path.exists() and role == 'exit' and route['kind']=='direct':
                continue
            original = json.loads(root_file(original_path).read_text())['binding']
            if original['route_id'] != args.route_id or original['profile_id'] != args.profile_id or not snapshot:
                raise ValueError('Matching node plan and current configuration snapshot are required')
            name = role+'-revoke.json'
            private_json(args.output_dir/name,{'action':'revoke','binding_id':original['id'],
                'expected_config_sha256':hashlib.sha256(root_file(snapshot).read_bytes()).hexdigest()})
            outputs.append(name)
    receipts = await db.vpn_infra_credentials.find({'route_id':args.route_id,'profile_id':args.profile_id},{'_id':0}).to_list(1000)
    for receipt in receipts:
        await db.vpn_infra_credentials.update_one({'route_id':receipt['route_id'],'profile_id':receipt['profile_id'],
            'config_digest':receipt['config_digest']},{'$set':{'status':'revoked','revoked_at':datetime.now(timezone.utc).isoformat()}})
        await db.vpn_infra_secrets.update_one({'id':receipt['secret_ref']},{'$set':{'revoked':True}})
    return {'status':'distribution_revoked','node_revocation_pending':True,'plans':outputs,
            'next_step':'Apply each revocation plan on the corresponding node; cached keys remain valid until removed or expired'}


async def main_async():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['prepare','revoke'])
    parser.add_argument('route_id')
    parser.add_argument('profile_id')
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--entry-config')
    parser.add_argument('--exit-config')
    parser.add_argument('--entry-inbound-tag')
    parser.add_argument('--exit-inbound-tag')
    parser.add_argument('--previous-plan-dir',type=Path)
    parser.add_argument('--awg-address', action='append')
    parser.add_argument('--awg-dns', action='append')
    parser.add_argument('--hours', type=int, choices=range(1,25), default=24)
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise PermissionError('Root operator required')
    args.output_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    st = args.output_dir.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o077:
        raise ValueError('Plan directory must be private and root owned')
    credentials = json.loads(root_file('/etc/teavpn/mongo-operator.json').read_text())
    if 'VPN_INFRA_SECRET_KEY' not in os.environ:
        os.environ['VPN_INFRA_SECRET_KEY'] = root_file('/etc/teavpn/infra-secret.key').read_text().strip()
    from motor.motor_asyncio import AsyncIOMotorClient
    client = AsyncIOMotorClient(credentials['uri'], serverSelectionTimeoutMS=5000)
    try:
        operation = prepare if args.action == 'prepare' else revoke
        print(json.dumps(await operation(client[credentials['database']], args)))
    finally:
        client.close()


if __name__ == '__main__':
    os.umask(0o077)
    try:
        asyncio.run(main_async())
    except Exception as exc:
        print(json.dumps({'ready': False, 'error': type(exc).__name__}))
        raise SystemExit(1)
