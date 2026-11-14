"""Real loopback replica-set test: owns and drops ONE random fixture database.

TEAVPN_SERVICE_MONITOR_TEST_URI must be a non-default loopback Mongo URI with
replicaSet. No application .env, production DB or node control is consulted.
"""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from urllib.parse import urlparse, parse_qs
import uuid

sys.path[:0] = [str(Path(__file__).resolve().parents[1]/'api'), str(Path(__file__).resolve().parent)]
from motor.motor_asyncio import AsyncIOMotorClient
from services.pinned_ru import service_monitor as monitor
from services.pinned_ru.policy import PolicyError, canonical_bytes
from test_pinned_ru_service_monitor import profile, node, result


async def run():
    uri = os.environ['TEAVPN_SERVICE_MONITOR_TEST_URI']
    parsed = urlparse(uri)
    assert (parsed.scheme == 'mongodb' and parsed.hostname in ('127.0.0.1', 'localhost', '::1')
            and parsed.port not in (None, 27017) and not parsed.username
            and ',' not in parsed.netloc and parse_qs(parsed.query).get('replicaSet'))
    client = AsyncIOMotorClient(uri, serverSelectionTimeoutMS=5000, w='majority', readConcernLevel='majority')
    hello = await client.admin.command('hello')
    assert hello['setName'] and hello['logicalSessionTimeoutMinutes']
    identity = 'teavpn_service_monitor_test_'+uuid.uuid4().hex
    token = uuid.uuid4().hex
    db = client[identity]
    await db.integration_owner.insert_one({'_id': 'guard', 'token': token})
    original = monitor.profiles
    monitor.profiles = lambda: {'ozon-ru': profile(), 'wildberries-ru': profile('wildberries-ru')}
    now = time.time()
    checks = []
    try:
        await monitor.ensure_indexes(db)
        await monitor.worker_heartbeat(db, 'fixture-worker', egresses=[node(), node('RU4', '8.8.4.4')], now=now)
        queued = await asyncio.gather(*[monitor.request_check(db, 'ozon-ru', ['RU3'], now=now) for _ in range(12)])
        assert sum(row['queued'] for row in queued) == 1
        checks.append('real_duplicate_key_enqueue_deduplicated')
        claims = await asyncio.gather(*[monitor.claim_job(db, 'worker-'+str(i), now=now) for i in range(8)])
        claimed = [j for j in claims if j]
        assert len(claimed) == 1
        old = claimed[0]
        checks.append('global_parallelism_one_atomic_lease')
        assert await monitor.heartbeat_job(db, old['_id'], old['worker_id'], old['lease_token'], now=now+20)
        replacement = await monitor.claim_job(db, 'replacement', now=now+141)
        assert replacement and replacement['lease_token'] != old['lease_token']
        try:
            await monitor.complete_job(db, old, result(now+141), now=now+141)
            raise AssertionError('stale lease accepted')
        except PolicyError:
            pass
        checks.append('expired_worker_token_cannot_commit')
        try:
            await monitor.complete_job(db, replacement, result(now+141, exit_ip='1.1.1.1'), now=now+141)
            raise AssertionError('wrong exit accepted')
        except PolicyError:
            pass
        checks.append('actual_exit_ip_must_match_approved_job')
        health = await monitor.complete_job(db, replacement, result(now+141), now=now+141)
        duplicate = await monitor.complete_job(db, replacement, result(now+141), now=now+142)
        assert health['last_success_at'] == duplicate['last_success_at']
        assert await db.pinned_ru_probe_results.count_documents({}) == 1
        checks.append('result_commit_idempotent')
        # Concurrent exact-pair writes race through real revision CAS; every
        # exported revision contains its own complete hash-bound pair set.
        await asyncio.gather(*[monitor.admin_pair(db, service, egress, address, True,
            'fixture', 'controlled', now=now+150) for service, egress, address in [
                ('ozon-ru', 'RU3', '8.8.8.8'), ('ozon-ru', 'RU4', '8.8.4.4'),
                ('wildberries-ru', 'RU3', '8.8.8.8'), ('wildberries-ru', 'RU4', '8.8.4.4')]])
        publication = await db.pinned_ru_monitor_state.find_one({'_id': 'routing_revision'})
        assert len(publication['pairs']) == 4 and all(r['status'] == 'ADMIN_DENY' for r in publication['pairs'])
        assert publication['sha256'] == hashlib.sha256(canonical_bytes(publication['pairs'])).hexdigest()
        assert await monitor.routing_changed(db) == publication['revision']
        checks.append('concurrent_revision_and_snapshot_cas_atomic')
        await monitor.worker_heartbeat(db, 'fixture-worker', egresses=[node(address='1.1.1.1')], now=now+151)
        changed = await db.pinned_ru_monitor_state.find_one({'_id': 'routing_revision'})
        assert changed['revision'] > publication['revision'] and changed['pairs'] == []
        assert (await db.pinned_ru_egress_nodes.find_one({'_id': 'RU4'}))['approved'] is False
        checks.append('changed_or_removed_egress_cannot_reuse_old_deny')
        # A changed renderer environment interrupts evidence accumulation.
        from services.pinned_ru.monitor_state import transition
        sample = result(now+200, 'EXPLICIT_VPN_RESTRICTION', 'env1')
        sample2 = result(now+260, 'EXPLICIT_VPN_RESTRICTION', 'env2', environment_sha256='c'*64)
        health = transition(transition(None, sample, now+200), sample2, now+260)
        await db.pinned_ru_service_health.insert_one({'_id': 'environment-fixture', **health})
        persisted = await db.pinned_ru_service_health.find_one({'_id': 'environment-fixture'})
        assert len(persisted['denial_observations']) == 1 and persisted['status'] != 'CONFIRMED_SERVICE_DENY'
        checks.append('environment_evidence_chain_reset_persisted')
        print(json.dumps({'passed': True, 'replica_set': hello['setName'], 'checks': checks,
                          'count': len(checks), 'production_database_selected': False}))
    finally:
        monitor.profiles = original
        assert await db.integration_owner.find_one({'_id': 'guard', 'token': token})
        await client.drop_database(identity)
        assert identity not in await client.list_database_names()
        client.close()


if __name__ == '__main__':
    asyncio.run(run())
