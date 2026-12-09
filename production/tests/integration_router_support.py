"""Real Mongo transactions in disposable prefixed collections; no real routers.

Run with the API virtualenv and --mongo-operator /path/to/private/operator.json.
Only generated collection names are touched and they are dropped in finally.
"""
import argparse
import asyncio
import json
from pathlib import Path
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'api'))
from motor.motor_asyncio import AsyncIOMotorClient
from services import router_fleet as fleet, router_support as support, router_installation


class ScopedDatabase:
    def __init__(self, db, prefix):
        self.database, self.prefix, self.client = db, prefix, db.client
        self.collections = set()

    def __getattr__(self, name):
        if not name.replace('_', '').isalnum():
            raise ValueError('Unexpected test collection')
        self.collections.add(self.prefix + name)
        return self.database[self.prefix + name]


async def run(credentials):
    client = AsyncIOMotorClient(credentials['uri'], serverSelectionTimeoutMS=10000)
    db = ScopedDatabase(client[credentials['database']], 'management_test_' + uuid.uuid4().hex + '_')
    try:
        # Make every collection/index before opening cross-collection transactions.
        await fleet.ensure_indexes(db)
        await db.admins.create_index('id', unique=True)
        await db.router_fleet_requests.create_index('created_at')
        admin = {'sub': 'fixture-admin', 'role': 'superadmin'}
        await db.admins.insert_one({'id': admin['sub'], 'role': 'superadmin', 'status': 'active'})
        prepared = await router_installation.prepare(db, admin, {'asset_tag': 'FIXTURE-ROUTER', 'identity': {'mac': '02:12:34:56:78:90', 'model': 'xiaomi-rd23', 'platform': 'openwrt'}})
        enrolled = await fleet.enroll(db, {'enrollment_code': prepared['enrollment_code'], 'kind': 'router', 'identity': {'mac': '02:12:34:56:78:90', 'model': 'xiaomi-rd23', 'platform': 'openwrt'}})
        agent = await fleet.authenticate_agent(db, enrolled['agent_token'])
        await fleet.heartbeat(db, agent, {'capabilities': [support.CAPABILITY, 'diagnostics'], 'boot_id': str(uuid.uuid4()), 'telemetry': {'internet_online': True}})
        agent = await fleet.authenticate_agent(db, enrolled['agent_token'])
        body = {'reason': 'Изолированная проверка транзакций', 'idempotency_key': str(uuid.uuid4())}
        a, b = await asyncio.gather(*[support.open_session(db, admin, prepared['router_id'], body) for _ in range(2)])
        assert a['id'] == b['id']
        body = {'command': 'printf fixture', 'idempotency_key': str(uuid.uuid4())}
        a_command, b_command = await asyncio.gather(*[support.create_command(db, admin, prepared['router_id'], a['id'], body) for _ in range(2)])
        assert a_command['id'] == b_command['id']
        claims = await asyncio.gather(*[support.claim_command(db, agent) for _ in range(2)])
        actual = [c['command'] for c in claims if c['command']]
        assert len(actual) == 1
        command = actual[0]
        result = {'lease_token': command['lease_token'], 'output': 'fixture', 'exit_code': 0}
        await support.report_command(db, agent, command['id'], result)
        await support.report_command(db, agent, command['id'], result)
        state = await support.get_session(db, admin, prepared['router_id'], a['id'])
        assert state['commands'][0]['output'] == 'fixture'
        await support.close_session(db, admin, prepared['router_id'], a['id'])
        assert (await support.claim_command(db, agent))['command'] is None
        return {'passed': True, 'real_mongo_transactions': True, 'concurrent_session_creation': True, 'concurrent_command_creation': True, 'single_command_claim': True, 'result_replay': True, 'closed_session': True, 'customer_collections_touched': False}
    finally:
        for name in db.collections:
            await db.database.drop_collection(name)
        client.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('--mongo-operator', required=True)
    args = parser.parse_args()
    print(json.dumps(asyncio.run(run(json.loads(Path(args.mongo_operator).read_text())))))
