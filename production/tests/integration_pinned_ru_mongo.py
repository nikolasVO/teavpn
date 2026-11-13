"""Opt-in checks on a real replica set; the runner owns and removes one new DB.

Run with TEAVPN_PINNED_RU_MONGO_TEST=1 and TEAVPN_INTEGRATION_URI, or set
TEAVPN_PINNED_RU_MONGO_OPERATOR_FILE to a root-only JSON file containing ``uri``.
The configured application's database is never selected. A fresh random test DB
is created and an ownership marker is verified before every child and cleanup.
No production control commands, customers, enrollment or external sites are used.
Only the Xray stats source is replaced with controlled cumulative samples; the
collector, Motor/PyMongo sessions, writes, commits and CAS are the real code.
"""
import asyncio
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import traceback
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'api'))
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import MongoClient, monitoring
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

import traffic_collector as collector
from services.billing import transaction as real_transaction
from services.pinned_ru.assignments import resolve
from services.pinned_ru.compiler import email
from services.pinned_ru.policy import PolicyError

PREFIX = 'teavpn_pinned_ru_test_'
NAME_PATTERN = re.compile(PREFIX + r'[a-f0-9]{32}')
OWNER = '005b4b35-78db-4e0d-9e57-494275b1c328'
SERVICE = '12345678-12ab-45cd-9e01-123456789abc'
WRITE_CONCERN = WriteConcern('majority', wtimeout=5000)
READ_CONCERN = ReadConcern('majority')


class CheckFailed(AssertionError):
    pass


def require(condition, label):
    if not condition:
        raise CheckFailed(label)


def uri():
    require(os.environ.get('TEAVPN_PINNED_RU_MONGO_TEST') == '1', 'explicit_opt_in_required')
    operator = os.environ.get('TEAVPN_PINNED_RU_MONGO_OPERATOR_FILE')
    if operator:
        source = Path(operator)
        mode = source.stat().st_mode & 0o777
        require(mode & 0o077 == 0 and not source.is_symlink(), 'operator_file_must_be_private_regular_file')
        value = json.loads(source.read_text())['uri']
    else:
        value = os.environ['TEAVPN_INTEGRATION_URI']
    require(isinstance(value, str) and value.startswith(('mongodb://', 'mongodb+srv://')), 'mongo_uri_required')
    return value


def guarded_name(value):
    require(NAME_PATTERN.fullmatch(value) is not None, 'random_disposable_database_name_required')
    return value


def sync_client():
    return MongoClient(uri(), serverSelectionTimeoutMS=10000, connectTimeoutMS=5000,
                       w='majority', wTimeoutMS=5000, readConcernLevel='majority')


def owner_guard(db, token):
    guarded_name(db.name)
    require(db['_integration_owner'].find_one({'_id': 'guard', 'token': token}) is not None,
            'test_database_owner_marker_required')


class TransactionEvidence(monitoring.CommandListener):
    def __init__(self):
        self.lock = threading.Lock()
        self.commits = self.aborts = self.majority_commits = self.starts = 0

    def started(self, event):
        with self.lock:
            if event.command.get('startTransaction') is True:
                self.starts += 1
            if event.command_name == 'commitTransaction':
                self.commits += 1
                if event.command.get('writeConcern', {}).get('w') == 'majority':
                    self.majority_commits += 1
            elif event.command_name == 'abortTransaction':
                self.aborts += 1

    def succeeded(self, event):
        pass

    def failed(self, event):
        pass


def sample(up, down, *, generation='core-1', sampled=1, billable=True, service=False):
    stats = [{'name': 'user>>>' + email(OWNER, 'DE') + '>>>traffic>>>' + direction, 'value': value}
             for direction, value in [('uplink', up), ('downlink', down)]]
    if service:
        stats += [{'name': 'user>>>' + email(SERVICE, 'DE') + '>>>traffic>>>' + direction, 'value': value}
                  for direction, value in [('uplink', 50), ('downlink', 60)]]
    return {'generation': generation, 'sampled_ns': sampled, 'billable': billable,
            'xray': {'stat': stats}}


async def seed_accounting(db):
    for name in ['xray_clients', 'traffic_snapshots', 'xray_traffic_daily', 'node_traffic_daily']:
        await db[name].delete_many({})
    await db.xray_clients.create_index('uuid', unique=True)
    await db.xray_traffic_daily.create_index([('uuid', 1), ('date', 1), ('node', 1)], unique=True)
    await db.node_traffic_daily.create_index([('node', 1), ('date', 1)], unique=True)
    await db.xray_clients.insert_many([
        {'uuid': OWNER, 'name': 'synthetic strict fixture', 'traffic_used_bytes': 0},
        {'uuid': SERVICE, 'name': 'synthetic infrastructure', 'is_service': True, 'traffic_used_bytes': 0}])


async def usage(db):
    return (await db.xray_clients.find_one({'uuid': OWNER}))['traffic_used_bytes']


class InjectedWriteFailure(RuntimeError):
    pass


class FailAfterRealDailyWrite:
    """Raise after a real transactional write, while the real session is open."""
    def __init__(self, collection):
        self.collection = collection

    async def update_one(self, *args, **kwargs):
        require(kwargs.get('session') is not None, 'injection_requires_actual_session')
        await self.collection.update_one(*args, **kwargs)
        raise InjectedWriteFailure('controlled failure after account and daily writes')


class LateFailureDatabase:
    def __init__(self, db):
        self.db = db
        self.xray_traffic_daily = FailAfterRealDailyWrite(db.xray_traffic_daily)

    def __getattr__(self, name):
        return getattr(self.db, name)


async def accounting_checks(db, checks):
    original_control = collector.control
    try:
        for route in ['RU_LOCAL', 'RU_REMOTE', 'SELECTED_FOREIGN']:
            await seed_accounting(db)
            entry = 'entry_' + route
            current = {entry: sample(100, 200, service=True),
                       'infrastructure_transit': sample(100, 200, billable=False)}
            collector.control = lambda _: deepcopy(current)
            await collector.collect_traffic(db)
            await asyncio.gather(*(collector.collect_traffic(db) for _ in range(6)))
            require(await usage(db) == 300, 'duplicate_snapshot_once_' + route)
            current[entry] = sample(9999, 9999, sampled=0)
            await collector.collect_traffic(db)
            require(await usage(db) == 300, 'older_snapshot_ignored_' + route)
            current[entry] = sample(110, 220, sampled=2)
            await collector.collect_traffic(db)
            require(await usage(db) == 330, 'cumulative_delta_' + route)
            current[entry] = sample(9, 11, generation='core-2', sampled=3)
            await collector.collect_traffic(db)
            current['entry_after_failover'] = sample(4, 6, generation='other-process', sampled=4)
            await collector.collect_traffic(db)
            require(await usage(db) == 360, 'process_reset_and_new_ingress_' + route)
            require(await db.traffic_snapshots.count_documents({'node': 'infrastructure_transit'}) == 0,
                    'transit_snapshot_not_charged_' + route)
            require(await db.xray_traffic_daily.count_documents({'node': 'infrastructure_transit'}) == 0,
                    'transit_daily_not_charged_' + route)
            require((await db.xray_clients.find_one({'uuid': SERVICE}))['traffic_used_bytes'] == 0,
                    'service_identity_not_charged_' + route)
            owner = await db.xray_clients.find_one({'uuid': OWNER})
            require(owner['traffic_up_bytes'] == 123 and owner['traffic_down_bytes'] == 237,
                    'exact_direction_totals_' + route)
            checks.append('real_collector_exactly_once_' + route.lower())
        await seed_accounting(db)
        current = {'entry': sample(100, 200)}
        collector.control = lambda _: deepcopy(current)
        try:
            await collector.collect_traffic(LateFailureDatabase(db))
        except InjectedWriteFailure:
            pass
        else:
            raise CheckFailed('injected_late_write_failure_was_hidden')
        require(await usage(db) == 0, 'transaction_rolled_back_account_increment')
        for name in ['traffic_snapshots', 'xray_traffic_daily', 'node_traffic_daily']:
            require(await db[name].count_documents({}) == 0, 'transaction_rolled_back_' + name)
        await collector.collect_traffic(db)
        await collector.collect_traffic(db)
        require(await usage(db) == 300, 'aborted_sample_retried_once')
        checks.append('late_real_write_failure_aborts_all_collections_then_retry_once')
    finally:
        collector.control = original_control


async def dedicated_drain_checks(db, checks):
    """Actual committed watermarks outlive both legacy and dedicated cores."""
    await seed_accounting(db)
    original_control = collector.control
    current = {'entry': sample(100, 200, generation='legacy-1', sampled=1)}
    collector.control = lambda _: deepcopy(current)
    try:
        await collector.collect_traffic(db)
        require(await usage(db) == 300, 'legacy_sample_before_dedicated_process')
        current['entry']['pinned_ru'] = sample(100, 200, generation='strict-1', sampled=1)
        # A whole infrastructure node and a dedicated nonbillable process both
        # remain excluded, even while their controlled counters increase.
        current['transit_node'] = {**sample(10000, 20000, billable=False),
                                  'pinned_ru': sample(10000, 20000)}
        current['transit_core'] = {'pinned_ru': sample(10000, 20000, billable=False)}
        await collector.collect_traffic(db)
        require(await usage(db) == 600, 'legacy_and_dedicated_generations_are_separate')
        drained = sample(110, 220, generation='strict-1', sampled=2)
        current['entry']['pinned_ru'] = {**sample(9, 11, generation='strict-2', sampled=3), 'drained': [drained]}
        await collector.collect_traffic(db)
        await collector.collect_traffic(db)
        require(await usage(db) == 650, 'final_drain_delta_and_new_generation_once')
        older = sample(9999, 9999, generation='strict-1', sampled=1)
        current['entry']['pinned_ru']['drained'] = [drained, older]
        await collector.collect_traffic(db)
        require(await usage(db) == 650, 'older_and_repeated_drains_do_not_double_charge')
        # No legacy xray and no current strict core remain. The durable final
        # drain must still be consumed rather than filtered with live samples.
        final = sample(120, 240, generation='strict-1', sampled=4)
        current = {'entry': {'pinned_ru': {'drained': [final]}}}
        await asyncio.gather(*(collector.collect_traffic(db) for _ in range(4)))
        require(await usage(db) == 680, 'drained_only_sample_is_processed_without_live_core')
        persisted = {value['_id']: value async for value in db.traffic_snapshots.find({})}
        require(set(persisted) == {'entry:legacy-1', 'entry-PINNED:strict-1', 'entry-PINNED:strict-2'},
                'only_billable_legacy_and_dedicated_snapshots_are_persisted')
        require(persisted['entry:legacy-1']['sampled_ns'] == 1
                and persisted['entry-PINNED:strict-1']['sampled_ns'] == 4
                and persisted['entry-PINNED:strict-2']['sampled_ns'] == 3,
                'mongo_watermarks_preserve_latest_committed_drains')
        require(persisted['entry-PINNED:strict-1']['counters'][OWNER[:8]] == {'up': 120, 'down': 240},
                'drained_only_counters_are_durable')
        owner = await db.xray_clients.find_one({'uuid': OWNER})
        require(owner['traffic_by_node'] == {'entry': 300, 'entry-PINNED': 380},
                'legacy_and_dedicated_node_totals_are_exact')
        checks.append('real_dedicated_current_final_and_drained_only_samples_are_durable_once')
    finally:
        collector.control = original_control


async def crash_worker():
    client = AsyncIOMotorClient(uri(), w='majority', wTimeoutMS=5000, readConcernLevel='majority')
    db = client[guarded_name(os.environ['TEAVPN_INTEGRATION_DB'])]
    marker = await db['_integration_owner'].find_one({'_id': 'guard', 'token': os.environ['TEAVPN_TEST_OWNER_TOKEN']})
    require(marker is not None, 'child_database_owner_marker_required')
    collector.control = lambda _: {'entry': sample(100, 200)}

    async def commit_then_exit(database, operation):
        await real_transaction(database, operation)
        # Simulate loss of the caller's acknowledgement after the actual commit.
        os._exit(86)

    collector.transaction = commit_then_exit
    await collector.collect_traffic(db)
    raise CheckFailed('crash_worker_did_not_exit')


async def post_commit_crash(db, token, checks):
    await seed_accounting(db)
    env = dict(os.environ, TEAVPN_INTEGRATION_DB=db.name, TEAVPN_TEST_OWNER_TOKEN=token)
    process = await asyncio.create_subprocess_exec(sys.executable, str(Path(__file__).resolve()), 'crash-worker',
                                                 env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        await asyncio.wait_for(process.communicate(), timeout=45)
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    require(process.returncode == 86, 'separate_process_crashed_after_real_commit')
    require(await usage(db) == 300, 'acknowledgement_lost_commit_was_persisted')
    previous = collector.control
    try:
        collector.control = lambda _: {'entry': sample(100, 200)}
        await collector.collect_traffic(db)
        require(await usage(db) == 300, 'replayed_committed_sample_is_not_double_charged')
    finally:
        collector.control = previous
    checks.append('process_exit_after_majority_commit_replayed_exactly_once')


def nodes(now):
    return [{'id': identity, 'country_code': 'RU', 'approved': True,
             'role': 'RU_LOCAL_EGRESS' if identity == 'a' else 'RU_REMOTE_EGRESS',
             'approved_exit_ips': [ip], 'observed_exit_ip': ip,
             'health': {'last_success_at': now - 1, 'status': 'UP'}}
            for identity, ip in [('a', '8.8.8.8'), ('b', '8.8.4.4')]]


def assignment_worker():
    client = sync_client()
    try:
        db = client[guarded_name(os.environ['TEAVPN_INTEGRATION_DB'])]
        owner_guard(db, os.environ['TEAVPN_TEST_OWNER_TOKEN'])
        start = float(os.environ['TEAVPN_TEST_BARRIER_TIME'])
        time.sleep(max(0, min(start - time.time(), 5)))
        now = int(start)
        for retry in range(10):
            try:
                result = resolve(db.pinned_ru_assignments, nodes(now), 'synthetic-subscription', 'ozon-ru',
                                 now=now, local_id=os.environ['TEAVPN_TEST_LOCAL_ID'])
                print(json.dumps({'egress_id': result['egress_id'], 'exit_ip': result['exit_ip'], 'retries': retry}))
                return
            except PolicyError as error:
                if str(error) != 'concurrent_assignment_changed_retry':
                    raise
        raise CheckFailed('assignment_contention_did_not_converge')
    finally:
        client.close()


def assignments_checks(name, token, checks):
    client = sync_client()
    try:
        db = client[guarded_name(name)]
        owner_guard(db, token)
        collection = db.pinned_ru_assignments.with_options(write_concern=WRITE_CONCERN, read_concern=READ_CONCERN)
        start = time.time() + 3
        processes = []
        try:
            for index in range(6):
                env = dict(os.environ, TEAVPN_INTEGRATION_DB=name, TEAVPN_TEST_OWNER_TOKEN=token,
                           TEAVPN_TEST_BARRIER_TIME=str(start), TEAVPN_TEST_LOCAL_ID='a' if index % 2 else 'b')
                processes.append(subprocess.Popen([sys.executable, str(Path(__file__).resolve()), 'assignment-worker'],
                                                  env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE))
            choices = []
            for process in processes:
                stdout, _ = process.communicate(timeout=45)
                require(process.returncode == 0, 'assignment_process_completed')
                choices.append(json.loads(stdout))
        finally:
            # Cleanup waits for every owned writer before the owning DB can drop.
            for process in processes:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=10)
        require(len({(c['egress_id'], c['exit_ip']) for c in choices}) == 1,
                'concurrent_physical_ingresses_share_one_assignment')
        require(collection.count_documents({}) == 1, 'unique_subscription_group_assignment_document')
        checks.append('six_process_mongo_cas_ingress_race_converges')
        now = int(start)
        first = choices[0]
        future = resolve(collection, nodes(now), 'synthetic-subscription', 'ozon-ru', now=now + 90000,
                         local_id='b' if first['egress_id'] == 'a' else 'a')
        require(future['egress_id'] == first['egress_id'], 'healthy_sticky_survives_ttl_and_ingress_change')
        checks.append('majority_persisted_sticky_survives_ttl_and_ingress_change')
        collection.delete_many({})
        egresses = nodes(now)
        for group in ['ozon-ru', 'wildberries-ru']:
            require(resolve(collection, egresses, 'synthetic-subscription', group, now=now, local_id='a')['egress_id'] == 'a',
                    'independent_groups_initialized')
        egresses[0]['services'] = {'ozon-ru': {'exit_ip': '8.8.8.8', 'status': 'CONFIRMED_SERVICE_DENY',
                                            'deny_until': now + 500}}
        ozon = resolve(collection, egresses, 'synthetic-subscription', 'ozon-ru', now=now + 1, local_id='a')
        wb = resolve(collection, egresses, 'synthetic-subscription', 'wildberries-ru', now=now + 1, local_id='b')
        require(ozon['egress_id'] == 'b' and wb['egress_id'] == 'a', 'service_denial_does_not_reassign_other_group')
        require(collection.count_documents({}) == 2, 'service_groups_have_independent_keys')
        checks.append('service_ip_denial_changes_only_affected_group')
        egresses[0]['approved_exit_ips'] = ['1.1.1.1']
        egresses[0]['observed_exit_ip'] = '1.1.1.1'
        replacement = resolve(collection, egresses, 'synthetic-other-subscription', 'ozon-ru', now=now + 2, local_id='a')
        require(replacement['egress_id'] == 'a' and replacement['exit_ip'] == '1.1.1.1',
                'old_service_denial_does_not_apply_to_replacement_ip')
        checks.append('service_denial_is_exact_ip_scoped')
    finally:
        client.close()


async def main():
    name = guarded_name(os.environ.get('TEAVPN_INTEGRATION_DB', PREFIX + uuid.uuid4().hex))
    token = uuid.uuid4().hex
    evidence = TransactionEvidence()
    client = AsyncIOMotorClient(uri(), serverSelectionTimeoutMS=10000, connectTimeoutMS=5000,
                               w='majority', wTimeoutMS=5000, readConcernLevel='majority',
                               event_listeners=[evidence])
    db = client[name]
    created = removed = False
    checks = []
    outcome = None
    try:
        hello = await client.admin.command('hello')
        version = (await client.admin.command('buildInfo'))['version']
        require(bool(hello.get('setName')) and hello.get('logicalSessionTimeoutMinutes') is not None,
                'actual_replica_set_with_sessions_required')
        require(not await db.list_collection_names(), 'test_database_must_not_preexist')
        await db['_integration_owner'].insert_one({'_id': 'guard', 'token': token, 'created_at': time.time()})
        created = True
        await accounting_checks(db, checks)
        await dedicated_drain_checks(db, checks)
        await post_commit_crash(db, token, checks)
        await asyncio.to_thread(assignments_checks, name, token, checks)
        require(evidence.starts > 0 and evidence.commits > 0 and evidence.aborts > 0,
                'real_transaction_start_commit_abort_observed')
        require(evidence.majority_commits == evidence.commits, 'all_observed_commits_use_majority')
        checks.append('wire_observed_real_transactions_all_commits_majority')
        outcome = {'passed': len(checks), 'checks': checks, 'replica_set': True,
                   'mongodb_version': version, 'replica_members': len(hello.get('hosts', [])),
                   'transaction_evidence': {'starts': evidence.starts, 'commits': evidence.commits,
                                            'aborts': evidence.aborts, 'majority_commits': evidence.majority_commits}}
    except Exception as error:
        outcome = {'passed': len(checks), 'checks': checks, 'error_type': type(error).__name__,
                   'failed_check': str(error) if isinstance(error, CheckFailed) else 'inspect_private_runner_error'}
        # No URI, server exception details, customers or credentials enter the report.
        private_log = os.environ.get('TEAVPN_PINNED_RU_PRIVATE_ERROR_LOG')
        if private_log:
            descriptor = os.open(private_log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(descriptor, 'w') as stream:
                stream.write(traceback.format_exc())
    finally:
        if created:
            marker = await db['_integration_owner'].find_one({'_id': 'guard', 'token': token})
            require(marker is not None, 'cleanup_owner_marker_required')
            guarded_name(name)
            await client.drop_database(name)
            removed = not await db.list_collection_names()
        client.close()
    outcome['database_removed_on_exit'] = removed
    outcome['production_database_selected'] = False
    print(json.dumps(outcome, sort_keys=True))
    require(removed, 'disposable_database_cleanup_required')
    return 1 if 'error_type' in outcome else 0


if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else 'main'
    if mode == 'crash-worker':
        asyncio.run(crash_worker())
    elif mode == 'assignment-worker':
        assignment_worker()
    elif mode == 'main':
        sys.exit(asyncio.run(main()))
    else:
        raise SystemExit('Unknown mode')
