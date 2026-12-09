#!/usr/bin/env python3
"""Real MongoDB transaction checks in a named disposable database.

MONGO_URL must point to a test replica set. Set TEAVPN_ADMIN_TEST_DB to a new
name starting with teavpn_admin_console_test_. No server/provider is contacted.
The named test database is deleted in finally, including on assertion failure.
"""
import asyncio
import os
from pathlib import Path
import re
import sys
import uuid

from fastapi import HTTPException
from motor.motor_asyncio import AsyncIOMotorClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'api'))
os.environ.setdefault('JWT_SECRET', 'disposable-admin-console-integration-only-0000000000')
from services.admin_console import common, models, operations as ops, subscriptions as subs

ACTOR = {'sub': 'integration-owner', 'role': 'superadmin'}


def key(): return str(uuid.uuid4())


async def main():
    database_name = os.environ.get('TEAVPN_ADMIN_TEST_DB', '')
    if (not re.fullmatch(r'teavpn_admin_console_test_[a-z0-9_]{8,80}', database_name)
            or database_name == os.environ.get('DB_NAME')):
        raise RuntimeError('Set a unique disposable TEAVPN_ADMIN_TEST_DB name')
    mongo_url = os.environ.get('MONGO_URL')
    if not mongo_url:
        raise RuntimeError('Set MONGO_URL for a disposable test replica set')
    client = AsyncIOMotorClient(mongo_url, serverSelectionTimeoutMS=5000)
    existing = await client.list_database_names()
    if database_name in existing:
        client.close()
        raise RuntimeError('The disposable database name must not already exist')
    db = client[database_name]
    try:
        hello = await client.admin.command('hello')
        if not hello.get('setName'):
            raise RuntimeError('MongoDB replica set is required')
        for name in ('users', 'admins', 'admin_requests', 'admin_grants', 'admin_money', 'admin_audit',
                     'xray_clients', 'admin_jobs', 'certificates', 'retail_entitlements', 'provisioning_jobs',
                     'wallet_ledger', 'orders', 'commerce_orders'):
            await db.create_collection(name)
        await common.ensure_indexes(db)
        await db.users.insert_one({'id': 'customer', 'status': 'active'})
        await db.admins.insert_one({'id': ACTOR['sub'], 'role': 'superadmin', 'status': 'active'})
        body = models.Money(kind='sale', amount_minor=45000, currency='RUB', category='subscription',
            user_id='customer', occurred_at=common.now().isoformat(), reference='fixture-receipt', reason='Integration fixture')
        request_id = key()
        replies = await asyncio.gather(*(ops.record_money(db, ACTOR, body, request_id) for _ in range(8)))
        assert len({r['id'] for r in replies}) == 1
        assert await db.admin_money.count_documents({}) == 1
        assert await db.admin_audit.count_documents({'action': 'finance.sale'}) == 1

        payment_id = replies[0]['id']
        grant = models.Grant(user_id='customer', name='Disposable fixture', basis='external_payment',
                            payment_id=payment_id, devices=2, reason='Integration fixture')
        issued = await asyncio.gather(*(subs.create(db, ACTOR, grant, key()) for _ in range(2)), return_exceptions=True)
        good = [r for r in issued if isinstance(r, dict)]
        denied = [r for r in issued if isinstance(r, HTTPException)]
        assert len(good) == len(denied) == 1 and denied[0].status_code == 409, issued
        assert await db.xray_clients.count_documents({}) == 2

        await db.xray_clients.update_many({}, {'$set': {'status': 'active'}})
        original = (await db.xray_clients.find_one())['expires_at']
        bulk = models.Bulk(subscription_ids=[good[0]['id'], 'missing'], reason='Atomicity fixture',
            change=models.SubscriptionChange(action='extend', days=7, reason='Atomicity fixture'))
        try:
            await subs.bulk(db, ACTOR, bulk, key())
            raise AssertionError('Invalid batch was accepted')
        except HTTPException as error:
            assert error.status_code == 404
        assert (await db.xray_clients.find_one())['expires_at'] == original
        assert await db.admin_jobs.count_documents({}) == 0

        def refund():
            return models.Money(kind='refund', amount_minor=30000, currency='RUB', category='subscription',
                user_id='customer', original_id=payment_id, occurred_at=common.now().isoformat(),
                reference=key(), reason='Concurrent partial refund fixture')
        refunded = await asyncio.gather(*(ops.record_money(db, ACTOR, refund(), key()) for _ in range(2)), return_exceptions=True)
        assert sum(isinstance(r, dict) for r in refunded) == 1
        assert sum(isinstance(r, HTTPException) and r.status_code == 409 for r in refunded) == 1
        assert (await db.admin_money.find_one({'_id': payment_id}))['refunded_minor'] == 30000
        print('PASS: retry-safe settlement, one payment per grant, atomic batch rollback, concurrent refund ceiling')
    finally:
        await client.drop_database(database_name)
        client.close()


if __name__ == '__main__':
    asyncio.run(main())
