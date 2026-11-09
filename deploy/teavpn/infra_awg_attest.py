#!/usr/bin/env python3
"""Import root-reviewed external AWG 3.1 runtime/egress evidence.

Native TeaVPN engines are not upgraded by this tool. This is a guarded bridge
for an installed external AmneziaWG client and a dedicated server interface;
it does not claim that an untested kernel/package combination works.
"""
import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import ipaddress
import json
import os

from infra_control import root_file
from services.vpn_infrastructure.protocols import AWG, compile_awg_config, endpoint_for
from services.vpn_infrastructure.registry import route_digest
from services.vpn_infrastructure.secrets import load_secret, unexpired
from services.vpn_infrastructure.health import record_operator_health
from services.subscriptions import eligible


def validate_evidence(evidence, *, route, profile, digest, credential, config, expected_egress_ips, now):
    required = {'protocol_version','route_id','profile_id','config_digest','server_id','client_type','client_engine_version',
                'peer_public_key','handshake_at','egress_ip','configuration_sha256','dns_protection',
                'ipv6_protection','kill_switch','kernel_runtime_verified','observed_at'}
    if not isinstance(evidence, dict) or set(evidence) != required:
        raise ValueError('Complete bounded AWG runtime evidence is required')
    if (evidence['protocol_version'] != '3.1' or evidence['client_type'] != 'third_party'
            or evidence['route_id'] != route['id'] or evidence['profile_id'] != profile['id']
            or evidence['server_id'] != route['entry_node_id'] or evidence['config_digest'] != digest
            or evidence['peer_public_key'] != credential['public_key']
            or evidence['configuration_sha256'] != hashlib.sha256(config.encode()).hexdigest()):
        raise ValueError('AWG evidence does not match the prepared peer and route')
    for name in ('dns_protection','ipv6_protection','kill_switch','kernel_runtime_verified'):
        if evidence[name] is not True:
            raise ValueError('AWG runtime and leak protection checks must pass')
    if not isinstance(evidence['client_engine_version'],str) or len(evidence['client_engine_version']) > 100 or not evidence['client_engine_version'].strip():
        raise ValueError('The external client build must be identified')
    for name in ('handshake_at','observed_at'):
        moment = datetime.fromisoformat(str(evidence[name]).replace('Z','+00:00'))
        if moment.tzinfo is None or not 0 <= (now - moment).total_seconds() <= 120:
            raise ValueError('AWG evidence must include a fresh authenticated peer handshake')
    if str(ipaddress.ip_address(evidence['egress_ip'])) not in expected_egress_ips:
        raise ValueError('AWG measured egress does not match the foreign exit allowlist')
    return True


async def attest(db, evidence):
    route = await db.vpn_infra_routes.find_one({'id': evidence['route_id']}, {'_id':0})
    profile = await db.xray_clients.find_one({'id': evidence['profile_id']}, {'_id':0})
    if not route or route['kind'] != 'direct' or route['entry_protocol'] != AWG or not eligible(profile):
        raise ValueError('Only an entitled direct AWG route can be attested')
    owner = await db.users.find_one({'id':profile['user_id'],'status':'active'},{'id':1})
    if not owner:
        raise ValueError('Profile owner is inactive')
    digest = await route_digest(db, route)
    receipt = await db.vpn_infra_credentials.find_one({'route_id':route['id'],'profile_id':profile['id'],
        'config_digest':digest,'status':{'$in':['pending','verified']}},{'_id':0})
    if not receipt or not unexpired(receipt.get('expires_at')):
        raise ValueError('No fresh prepared AWG peer credential')
    credential = await load_secret(db,receipt['secret_ref'],purpose=f"route:{route['id']}:profile:{profile['id']}:digest:{digest}")
    server = await db.vpn_infra_servers.find_one({'id':route['entry_node_id']},{'_id':0})
    endpoint = endpoint_for(server,AWG)
    parameters = await load_secret(db,endpoint['secret_ref'],purpose=f"awg:{server['id']}:parameters")
    config = compile_awg_config(server,credential,parameters,runtime_verified=True)
    targets = json.loads(root_file('/etc/teavpn/infra-probes.json').read_text())
    expected = [str(ipaddress.ip_address(value)) for value in targets[route['id']]['expected_egress_ips']]
    now = datetime.now(timezone.utc)
    validate_evidence(evidence,route=route,profile=profile,digest=digest,credential=credential,config=config,
                      expected_egress_ips=expected,now=now)
    current = await db.vpn_infra_routes.find_one({'id':route['id']},{'_id':0})
    if not current or current.get('revision') != route.get('revision') or await route_digest(db,current) != digest:
        raise ValueError('Route changed while importing AWG evidence')
    expiry = min(datetime.fromisoformat(receipt['expires_at'].replace('Z','+00:00')),now+timedelta(hours=1)).isoformat()
    evidence_hash = hashlib.sha256(json.dumps(evidence,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    await db.vpn_infra_credentials.update_one({'route_id':route['id'],'profile_id':profile['id'],'config_digest':digest,
        'secret_ref':receipt['secret_ref']},{'$set':{'status':'verified','verified_at':now.isoformat(),'evidence_digest':evidence_hash}})
    await db.vpn_infra_readiness.update_one({'route_id':route['id'],'config_digest':digest},{'$set':{
        'route_id':route['id'],'config_digest':digest,'status':'verified','supported_clients':['third_party'],
        'verified_at':now.isoformat(),'expires_at':expiry,'evidence_kind':'root_reviewed_external_awg_runtime',
        'evidence_digest':evidence_hash}},upsert=True)
    await record_operator_health(db,scope='route',target_id=route['id'],status='healthy',metrics={},
                                 observed_at=now.isoformat(),vpn_handshake=True,transit=True)
    return {'route_id':route['id'],'status':'verified','expires_at':expiry,'supported_clients':['third_party']}


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence_file')
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise PermissionError('Root operator required')
    evidence = json.loads(root_file(args.evidence_file).read_text())
    settings = json.loads(root_file('/etc/teavpn/mongo-operator.json').read_text())
    if 'VPN_INFRA_SECRET_KEY' not in os.environ:
        os.environ['VPN_INFRA_SECRET_KEY'] = root_file('/etc/teavpn/infra-secret.key').read_text().strip()
    from motor.motor_asyncio import AsyncIOMotorClient
    client = AsyncIOMotorClient(settings['uri'],serverSelectionTimeoutMS=5000)
    try:
        print(json.dumps(await attest(client[settings['database']],evidence)))
    finally:
        client.close()


if __name__=='__main__':
    os.umask(0o077)
    try:
        asyncio.run(main())
    except Exception as exc:
        print(json.dumps({'ready':False,'error':type(exc).__name__}))
        raise SystemExit(1)
