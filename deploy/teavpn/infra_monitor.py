#!/usr/bin/env python3
"""Opt-in one-shot health collector. Timer is shipped disabled by default.

No SSH discovery or user traffic inspection. First-hop diagnostics are separate
from authenticated route checks; stale/missing metrics are explicitly unknown.
"""
import asyncio
import json
import os
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'production' / 'api'))
sys.path.insert(0, '/opt/teavpn/current/api')
from infra_control import root_file
from services.vpn_infrastructure.health import probe_and_store


async def collect(db):
    if os.environ.get('VPN_INFRA_MONITOR_ENABLED', '').lower() not in ('1','true','yes'):
        return {'enabled': False, 'servers_probed': 0}
    servers = await db.vpn_infra_servers.find({'status': 'active', 'maintenance': False}, {'_id': 0}).to_list(1001)
    if len(servers) > 1000:
        raise ValueError('Server registry exceeds collection limit')
    semaphore = asyncio.Semaphore(4)
    async def one(server, protocol):
        async with semaphore:
            try:
                await probe_and_store(db, server, protocol)
                return True
            except Exception:
                return False
    jobs = [one(server, protocol) for server in servers for protocol in server['protocols']]
    results = await asyncio.gather(*jobs)
    route_checks, route_errors = 0, 0
    if os.environ.get('VPN_INFRA_E2E_MONITOR_ENABLED', '').lower() in ('1','true','yes'):
        from types import SimpleNamespace
        from infra_verify import verify
        prepared = await db.vpn_infra_credentials.find({'status': 'verified'}, {'_id': 0}).to_list(1001)
        if len(prepared) > 1000:
            raise ValueError('Credential registry exceeds collection bound')
        for receipt in prepared:
            route_checks += 1
            try:
                await verify(db, SimpleNamespace(route_id=receipt['route_id'], profile_id=receipt['profile_id']))
            except Exception:
                route_errors += 1
    return {'enabled': True, 'servers_probed': len(servers), 'endpoint_checks': len(results),
            'collector_errors': results.count(False), 'route_checks': route_checks, 'route_errors': route_errors}


async def main():
    if os.geteuid() != 0:
        raise PermissionError('Root operator required')
    credentials = json.loads(root_file('/etc/teavpn/mongo-operator.json').read_text())
    from motor.motor_asyncio import AsyncIOMotorClient
    client = AsyncIOMotorClient(credentials['uri'], serverSelectionTimeoutMS=5000)
    try:
        print(json.dumps(await collect(client[credentials['database']])))
    finally:
        client.close()


if __name__ == '__main__':
    os.umask(0o077)
    try:
        asyncio.run(main())
    except Exception as exc:
        print(json.dumps({'ready': False, 'error': type(exc).__name__}))
        raise SystemExit(1)
