#!/usr/bin/env python3
"""Opt-in one-shot health collector. Timer is shipped disabled by default.

No SSH discovery or user traffic inspection. First-hop diagnostics are separate
from authenticated route checks; stale/missing metrics are explicitly unknown.
"""
import asyncio
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'production' / 'api'))
sys.path.insert(0, '/opt/teavpn/current/api')
from infra_control import root_file
from services.vpn_infrastructure.health import probe_and_store, record_operator_health, validate_metrics


async def import_metrics(db, server_id, observation):
    if not await db.vpn_infra_servers.find_one({'id':server_id},{'id':1}):
        raise ValueError('Registered server not found')
    if set(observation) != {'source','scope','observed_at','metrics','cpu_ticks','generation'} or observation['source']!='server_operator' or observation['scope']!='server':
        raise ValueError('Only root node metric-helper output can be imported')
    values = validate_metrics(observation['metrics'])
    previous = await db.vpn_infra_health.find_one({'scope':'server','target_id':server_id},{'_id':0})
    moment = datetime.fromisoformat(observation['observed_at'].replace('Z','+00:00'))
    if previous and previous.get('generation') == observation['generation']:
        old_time = datetime.fromisoformat(previous['observed_at'].replace('Z','+00:00'))
        seconds = (moment - old_time).total_seconds()
        ticks, old_ticks = observation['cpu_ticks'], previous.get('cpu_ticks') or {}
        total = ticks.get('total',0)-old_ticks.get('total',0)
        idle = ticks.get('idle',0)-old_ticks.get('idle',0)
        if 0 <= idle <= total and total > 0:
            values['cpu_percent'] = round(100*(total-idle)/total,2)
        if seconds > 0:
            for counter,rate in (('rx_bytes','rx_bytes_per_second'),('tx_bytes','tx_bytes_per_second')):
                old = previous.get('metrics',{}).get(counter)
                current = values[counter]
                if old is not None and current is not None and current >= old:
                    values[rate] = round((current-old)/seconds,2)
    result = await record_operator_health(db,scope='server',target_id=server_id,status='unknown',metrics=values,
                                          observed_at=observation['observed_at'])
    await db.vpn_infra_health.update_one({'scope':'server','target_id':server_id},
        {'$set':{'cpu_ticks':observation['cpu_ticks'],'generation':observation['generation']}})
    return {'server_id':server_id,'source':'server_operator','imported':True}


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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--import-metrics')
    parser.add_argument('--server-id')
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise PermissionError('Root operator required')
    credentials = json.loads(root_file('/etc/teavpn/mongo-operator.json').read_text())
    from motor.motor_asyncio import AsyncIOMotorClient
    client = AsyncIOMotorClient(credentials['uri'], serverSelectionTimeoutMS=5000)
    try:
        if args.import_metrics:
            if not args.server_id:
                raise ValueError('Metric import requires the registered server ID')
            result = await import_metrics(client[credentials['database']],args.server_id,
                json.loads(root_file(args.import_metrics).read_text()))
        else:
            result = await collect(client[credentials['database']])
        print(json.dumps(result))
    finally:
        client.close()


if __name__ == '__main__':
    os.umask(0o077)
    try:
        asyncio.run(main())
    except Exception as exc:
        print(json.dumps({'ready': False, 'error': type(exc).__name__}))
        raise SystemExit(1)
