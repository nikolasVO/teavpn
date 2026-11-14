"""Exact-IP service monitoring with a virtual clock and disposable Mongo.

No production server, customer, browser, external website or credential is used.
"""
import copy
import hashlib
import json
from pathlib import Path
import sys

from fastapi import FastAPI, HTTPException
import httpx
import mongomock
import pytest

from services.pinned_ru import monitor_state as state, service_monitor as monitor
from services.pinned_ru.policy import PolicyError, canonical_bytes, choose_egress

ROOT = Path(__file__).resolve().parents[2]


class Cursor:
    def __init__(self, cursor): self.cursor = cursor
    def sort(self, *args): self.cursor.sort(*args); return self
    def limit(self, count): self.cursor.limit(count); return self
    async def to_list(self, length): return list(self.cursor.limit(length))


class Collection:
    def __init__(self, collection): self.collection = collection
    def find(self, *args, **kwargs): return Cursor(self.collection.find(*args, **kwargs))
    async def find_one(self, *args, **kwargs): return self.collection.find_one(*args, **kwargs)
    async def insert_one(self, doc): return self.collection.insert_one(copy.deepcopy(doc))
    async def update_one(self, *args, **kwargs): return self.collection.update_one(*args, **kwargs)
    async def update_many(self, *args, **kwargs): return self.collection.update_many(*args, **kwargs)
    async def replace_one(self, *args, **kwargs): return self.collection.replace_one(*args, **kwargs)
    async def find_one_and_update(self, *args, **kwargs): return self.collection.find_one_and_update(*args, **kwargs)
    async def count_documents(self, *args, **kwargs): return self.collection.count_documents(*args, **kwargs)
    async def create_index(self, *args, **kwargs):
        # Mongo's TTL thread has its own real clock; this fixture uses epoch0.
        kwargs.pop('expireAfterSeconds', None)
        return self.collection.create_index(*args, **kwargs)


class Database:
    def __init__(self): self.raw = mongomock.MongoClient().monitor_test
    def __getattr__(self, name): return Collection(self.raw[name])


def profile(service='ozon-ru', verified=True):
    return {'service_id': service, 'scenario_id': 'public-catalog', 'revision': 1,
            'profile_status': 'VERIFIED' if verified else 'UNVERIFIED', 'enabled': True}


def node(identity='RU3', address='8.8.8.8', role='RU'):
    return {'_id': identity, 'id': identity, 'approved': True, 'country_code': 'RU' if role == 'RU' else 'DE',
            'approved_exit_ips': [address], 'role': role}


def job(request='one', address='8.8.8.8', egress='RU3', at=0):
    return {'service_id': 'ozon-ru', 'scenario_id': 'public-catalog', 'profile_revision': 1,
            'egress_id': egress, 'expected_exit_ip': address, 'request_id': request,
            'requested_at': at, 'egress_country': 'RU', 'egress_role': 'RU'}


def result(at=0, status='AVAILABLE', request='one', address='8.8.8.8', egress='RU3', **changes):
    row = {**job(request, address, egress, at), 'exit_ip': address, 'egress_verified': True,
           'profile_verified': True, 'scenario_completed': status == 'AVAILABLE',
           'visible_blocking_message': status == 'EXPLICIT_VPN_RESTRICTION', 'verified_api_denial': False,
           'evidence_sha256': 'a'*64, 'environment_sha256': 'b'*64, 'checked_at': at,
           'reason': status.lower(), 'status': status}
    row.update(changes)
    return row


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setattr(monitor, 'profiles', lambda: {'ozon-ru': profile(), 'wildberries-ru': profile('wildberries-ru')})
    return Database()


def test_fresh_stale_and_alert_are_advisory_not_service_bans():
    healthy = state.transition(None, result(0), 0)
    assert state.projection(healthy, 28800)['status'] == 'FRESH_AVAILABLE'
    assert state.projection(healthy, 28801)['status'] == 'STALE_AVAILABLE'
    assert not state.projection(healthy, 86400)['stale_alert']
    assert state.projection(healthy, 86401)['stale_alert']
    unknown = state.transition(None, result(0, 'INCONCLUSIVE'), 0)
    assert unknown['status'] == 'UNKNOWN' and not unknown.get('deny_until')


@pytest.mark.parametrize('outcome', ['CAPTCHA_OR_BOT_CHALLENGE', 'RATE_LIMITED', 'AUTH_REQUIRED',
    'PARTIAL_FAILURE', 'NETWORK_ERROR', 'INCONCLUSIVE', 'ACCESS_DENIED_UNCLASSIFIED', 'GEO_RESTRICTION_SUSPECTED'])
def test_ambiguous_outcomes_retain_available_with_bounded_backoff(outcome):
    healthy = state.transition(None, result(0), 0)
    for index in range(1, 15):
        healthy = state.transition(healthy, result(index*60, outcome, str(index)), index*60)
        assert healthy['status'] == 'FRESH_AVAILABLE'
        assert not healthy.get('deny_until') and not healthy['denial_observations']
        assert healthy['next_check_at'] <= index*60+state.DEFAULTS['max_backoff_seconds']


def test_suspicion_plus_two_confirmations_at_60s_changes_only_exact_pair_within_32min():
    healthy = state.transition(None, result(0), 0)
    comparison = result(1790, address='8.8.4.4', egress='RU4')
    for index, at in enumerate([1800, 1860, 1920]):
        healthy = state.transition(healthy, result(at, 'EXPLICIT_VPN_RESTRICTION', str(index)), at, comparison=comparison)
        assert (healthy['status'] == 'CONFIRMED_SERVICE_DENY') == (index == 2)
    assert healthy['confirmed_at'] == 1920 < 35*60
    nodes = [{'id': 'RU3', 'country_code': 'RU', 'role': 'RU_LOCAL_EGRESS', 'approved': True,
              'approved_exit_ips': ['8.8.8.8'], 'observed_exit_ip': '8.8.8.8',
              'health': {'last_success_at': 100, 'status': 'UP'},
              'services': {'ozon-ru': {'status': healthy['status'], 'exit_ip': '8.8.8.8', 'deny_until': healthy['deny_until']}}},
             {'id': 'RU4', 'country_code': 'RU', 'role': 'RU_REMOTE_EGRESS', 'approved': True,
              'approved_exit_ips': ['8.8.4.4'], 'observed_exit_ip': '8.8.4.4',
              'health': {'last_success_at': 100, 'status': 'UP'}}]
    sticky = {'key': ['s', 'ozon-ru'], 'egress_id': 'RU3', 'exit_ip': '8.8.8.8'}
    assert choose_egress(nodes, 's', 'ozon-ru', sticky, now=1920)['egress_id'] == 'RU4'
    assert choose_egress(nodes, 's', 'wildberries-ru', now=1920, local_id='RU3')['egress_id'] == 'RU3'
    nodes[1]['services'] = copy.deepcopy(nodes[0]['services'])
    nodes[1]['services']['ozon-ru']['exit_ip'] = '8.8.4.4'
    assert choose_egress(nodes, 's', 'ozon-ru', sticky, now=1920)['action'] == 'BLOCK'
    assert choose_egress(nodes, 's', 'ozon-ru', sticky, now=healthy['deny_until']+1)['action'] != 'BLOCK'


def test_duplicate_fast_or_environment_changed_checks_do_not_count_as_confirmations():
    health = None
    control = result(0, address='8.8.4.4', egress='RU4')
    for at, request in [(0, 'a'), (60, 'a'), (60, 'b'), (61, 'c')]:
        health = state.transition(health, result(at, 'EXPLICIT_VPN_RESTRICTION', request), at, comparison=control)
    assert len(health['denial_observations']) == 2
    assert health['status'] != 'CONFIRMED_SERVICE_DENY'
    health = state.transition(health, result(120, 'EXPLICIT_VPN_RESTRICTION', 'd', environment_sha256='c'*64), 120, comparison=control)
    assert len(health['denial_observations']) == 1 and not health['comparison_available']


def test_all_points_fail_or_no_verified_control_never_confirm_denial():
    for control in [None, result(0, 'NETWORK_ERROR', address='8.8.4.4'),
                    result(0, address='8.8.4.4', profile_verified=False), result(0)]:
        health = None
        for at in (0, 60, 120):
            health = state.transition(health, result(at, 'EXPLICIT_VPN_RESTRICTION', str(at)), at, comparison=control)
        assert health['status'] == 'UNKNOWN' and not health.get('deny_until')
        assert health['reason'] == 'restriction_without_comparable_working_control'


def test_confirmed_deny_recovery_requires_two_spaced_successes_and_admin_survives():
    health = None
    for at in (0, 60, 120):
        health = state.transition(health, result(at, 'EXPLICIT_VPN_RESTRICTION', str(at)), at,
                                  comparison=result(0, address='8.8.4.4'))
    health = state.transition(health, result(180, request='recovery1'), 180)
    assert health['status'] == 'CONFIRMED_SERVICE_DENY'
    health = state.transition(health, result(240, request='recovery2'), 240)
    assert health['status'] == 'FRESH_AVAILABLE' and health['deny_until'] == 0
    health['admin_denied'] = True
    assert state.transition(health, result(300, request='admin'), 300)['status'] == 'ADMIN_DENY'


@pytest.mark.parametrize('change', [{'exit_ip': '8.8.4.4'}, {'egress_verified': 1},
    {'checked_at': 100}, {'checked_at': float('nan')}, {'evidence_sha256': 'bad'},
    {'profile_revision': 2}, {'reason': 'https://secret.example/?token=unsafe'}])
def test_ingestion_rejects_unbound_evidence(change):
    with pytest.raises(PolicyError): state.normalize_result(result(**change), job(), 0)


def test_homepage_200_cannot_promote_unverified_or_incomplete_profile():
    assert state.normalize_result(result(scenario_completed=False), job(), 0)['status'] == 'INCONCLUSIVE'
    assert state.normalize_result(result(profile_verified=False), job(), 0)['status'] == 'INCONCLUSIVE'
    with pytest.raises(PolicyError):
        state.transition(state.transition(None, result(), 0), result(address='8.8.4.4'), 0)
    assert state.pair_id(job()) != state.pair_id(job(address='8.8.4.4'))


@pytest.mark.asyncio
async def test_global_lease_dedupe_expiry_and_unverified_profile_cannot_be_promoted(db, monkeypatch):
    await monitor.ensure_indexes(db)
    monkeypatch.setattr(monitor, 'profiles', lambda: {'ozon-ru': profile(verified=False)})
    await monitor.worker_heartbeat(db, 'worker', egresses=[node(), node('RU4', '8.8.4.4')], now=0)
    assert (await monitor.request_check(db, 'ozon-ru', now=0))['queued'] == 2
    assert (await monitor.request_check(db, 'ozon-ru', now=0))['queued'] == 0
    claimed = await monitor.claim_job(db, 'worker', now=0)
    assert claimed and await monitor.claim_job(db, 'other', now=0) is None
    assert not await monitor.heartbeat_job(db, claimed['_id'], 'other', claimed['lease_token'], now=1)
    assert await monitor.heartbeat_job(db, claimed['_id'], 'worker', claimed['lease_token'], now=20)
    raw = result(20, address=claimed['expected_exit_ip'], egress=claimed['egress_id'])
    health = await monitor.complete_job(db, claimed, raw, now=20)
    assert health['status'] == 'UNVERIFIED' and health['last_outcome'] == 'INCONCLUSIVE'
    duplicate = await monitor.complete_job(db, claimed, raw, now=21)
    assert duplicate['recent_requests'] == health['recent_requests']
    assert db.raw.pinned_ru_probe_results.count_documents({}) == 1
    assert await monitor.claim_job(db, 'worker', now=21) is None  # per-service gap
    next_job = await monitor.claim_job(db, 'worker', now=30)
    assert next_job
    with pytest.raises(PolicyError, match='expired'):
        await monitor.complete_job(db, next_job, result(151), now=151)
    reclaimed = await monitor.claim_job(db, 'other', now=151)
    assert reclaimed and reclaimed['lease_token'] != next_job['lease_token']
    with pytest.raises(PolicyError, match='lost'):
        await monitor.complete_job(db, next_job, result(151), now=151)


@pytest.mark.asyncio
async def test_challenge_backoff_cannot_be_bypassed_by_admin_check(db):
    await monitor.worker_heartbeat(db, 'worker', egresses=[node()], now=0)
    await monitor.request_check(db, 'ozon-ru', now=0)
    claimed = await monitor.claim_job(db, 'worker', now=0)
    health = await monitor.complete_job(db, claimed, result(1, 'RATE_LIMITED'), now=1)
    assert (await monitor.request_check(db, 'ozon-ru', now=100, force=True))['queued'] == 0
    assert (await monitor.request_check(db, 'ozon-ru', now=health['next_check_at']))['queued'] == 1


@pytest.mark.asyncio
async def test_latest_control_failure_overrides_older_available_and_changed_ip(db):
    await monitor.worker_heartbeat(db, 'worker', egresses=[node(), node('RU4', '8.8.4.4')], now=0)
    control = state.normalize_result(result(0, address='8.8.4.4', egress='RU4'), job('control', '8.8.4.4', 'RU4'), 0)
    control.update(_id='control', pair_id=state.pair_id(control))
    await db.pinned_ru_probe_results.insert_one(control)
    failed = {**control, '_id': 'failed', 'status': 'NETWORK_ERROR', 'checked_at': 10}
    await db.pinned_ru_probe_results.insert_one(failed)
    for at in (20, 80, 140):
        await monitor.request_check(db, 'ozon-ru', ['RU3'], now=at, force=True)
        claimed = await monitor.claim_job(db, 'worker', now=at)
        health = await monitor.complete_job(db, claimed, result(at, 'EXPLICIT_VPN_RESTRICTION'), now=at)
    assert not health['comparison_available'] and health['status'] == 'UNKNOWN'
    db.raw.pinned_ru_probe_results.delete_one({'_id': 'failed'})
    db.raw.pinned_ru_egress_nodes.update_one({'_id': 'RU4'}, {'$set': {'approved_exit_ips': ['1.1.1.1']}})
    await monitor.request_check(db, 'ozon-ru', ['RU3'], now=200, force=True)
    claimed = await monitor.claim_job(db, 'worker', now=200)
    health = await monitor.complete_job(db, claimed, result(200, 'EXPLICIT_VPN_RESTRICTION'), now=200)
    assert not health['comparison_available'] and health['status'] == 'UNKNOWN'


@pytest.mark.asyncio
async def test_snapshot_is_atomic_revision_stable_over_ttl_and_ip_change_removes_ban(db):
    await monitor.worker_heartbeat(db, 'worker', egresses=[node()], now=1)
    await monitor.admin_pair(db, 'ozon-ru', 'RU3', '8.8.8.8', True, 'admin', 'controlled', now=2)
    first = db.raw.pinned_ru_monitor_state.find_one({'_id': 'routing_revision'})
    assert first['pairs'][0]['status'] == 'ADMIN_DENY'
    assert first['sha256'] == hashlib.sha256(canonical_bytes(first['pairs'])).hexdigest()
    assert await monitor.routing_changed(db) == first['revision']
    await monitor.admin_pair(db, 'ozon-ru', 'RU3', '8.8.8.8', False, 'admin', 'release', now=3)
    released = db.raw.pinned_ru_monitor_state.find_one({'_id': 'routing_revision'})
    assert released['revision'] > first['revision'] and released['pairs'][0]['status'] == 'UNKNOWN'
    await monitor.worker_heartbeat(db, 'worker', egresses=[node(address='1.1.1.1')], now=4)
    changed = db.raw.pinned_ru_monitor_state.find_one({'_id': 'routing_revision'})
    assert changed['pairs'] == [] and changed['revision'] > released['revision']


@pytest.mark.asyncio
async def test_scheduler_publication_failure_remains_pending_and_settings_cannot_disable_floor(db):
    await monitor.worker_heartbeat(db, 'worker', egresses=[node()], now=0)
    def fail(): raise RuntimeError('do not disclose private controller text')
    tick = await monitor.tick(db, now=0, publisher=fail)
    assert tick['published'] is False and tick['error'] == 'RuntimeError'
    assert db.raw.pinned_ru_monitor_state.find_one({'_id': 'published_revision'}).get('revision', 0) == 0
    result_tick = await monitor.tick(db, now=15, publisher=lambda: {'RU3': {'ready': True}})
    assert result_tick['published'] is True
    with pytest.raises(PolicyError): await monitor.change_settings(db, {'mandatory_enabled': False}, 'admin')
    with pytest.raises(PolicyError, match='signed_additional_rule'):
        await monitor.change_settings(db, {'auto_ru_mode': 'enforce'}, 'admin')
    updated = await monitor.change_settings(db, {'browser_enabled': False}, 'admin', now=20)
    assert updated['mandatory_policy_changed'] is False
    assert (await monitor.tick(db, now=30, publisher=lambda: {}))['browser_enabled'] is False


@pytest.mark.asyncio
async def test_candidates_require_bound_verified_dependency_and_signed_policy_receipt(db):
    candidate = await monitor.create_candidate(db, 'static.example.org', 'operator review', 'admin', 'ozon-ru', now=0)
    with pytest.raises(PolicyError, match='verified_dependency'):
        await monitor.approve_dependency(db, candidate['id'], 'admin', 'reviewed', now=1)
    db.raw.pinned_ru_monitor_candidates.update_one({'_id': candidate['id']}, {'$set': {
        'evidence_verified': True, 'evidence_sha256': 'a'*64}})
    with pytest.raises(PolicyError, match='signed_policy'):
        await monitor.approve_dependency(db, candidate['id'], 'admin', 'reviewed', now=2)
    assert db.raw.pinned_ru_monitor_candidates.find_one({})['status'] == 'CANDIDATE'


@pytest.mark.asyncio
async def test_all_monitor_routes_are_admin_only_and_arbitrary_url_is_rejected(db, monkeypatch):
    from routes import pinned_ru_monitor as routes
    from core.dependencies import get_admin_user
    app = FastAPI(); app.include_router(routes.router, prefix='/api')
    async def unauthenticated(): raise HTTPException(401)
    app.dependency_overrides[get_admin_user] = unauthenticated
    monkeypatch.setattr(routes, 'get_db', lambda: db)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url='http://test') as client:
        for method, path, body in [('GET', '/overview', None), ('GET', '/services', None),
            ('GET', '/health', None), ('GET', '/results', None), ('GET', '/audit', None),
            ('GET', '/candidates', None), ('POST', '/services/ozon-ru/check', {}),
            ('POST', '/candidates', {'domain': 'example.org', 'reason': 'review'}),
            ('PATCH', '/settings', {}), ('POST', '/rollback', {'revision': 1, 'reason': 'review'}),
            ('POST', '/dependencies/a/approve', {'reason': 'review'}),
            ('POST', '/health/admin', {'service_id': 'ozon-ru', 'egress_id': 'RU3', 'exit_ip': '8.8.8.8', 'denied': True, 'reason': 'review'})]:
            assert (await client.request(method, '/api/admin/pinned-ru-monitor'+path, json=body)).status_code == 401
        app.dependency_overrides[get_admin_user] = lambda: {'id': 'admin', 'role': 'superadmin'}
        response = await client.post('/api/admin/pinned-ru-monitor/services/ozon-ru/check',
                                     json={'url': 'http://127.0.0.1/credentials'})
        assert response.status_code == 422
        response = await client.patch('/api/admin/pinned-ru-monitor/settings', json={'auto_ru_mode': 'enforce'})
        assert response.status_code == 409
        assert (await client.get('/api/admin/pinned-ru-monitor/overview')).json()['counts']['services'] == 50
        catalog = (await client.get('/api/admin/pinned-ru-monitor/services')).json()['services']
        assert next(row for row in catalog if row['id'] == 'ozon-ru')['profile']['enabled'] is True
        assert next(row for row in catalog if row['id'] == 'dns-shop-ru')['profile']['enabled'] is False


@pytest.mark.asyncio
async def test_support_read_only_live_jwt_role_disabled_admin_and_no_store(db, monkeypatch):
    from routes import pinned_ru_monitor as routes
    from core import dependencies
    monkeypatch.setattr(dependencies, 'get_db', lambda: db)
    monkeypatch.setattr(routes, 'get_db', lambda: db)
    await db.admins.insert_one({'id': 'support', 'role': 'support', 'status': 'active'})
    app = FastAPI(); app.include_router(routes.router, prefix='/api')
    headers = {'Authorization': 'Bearer '+dependencies.create_jwt_token('support', 'support')}
    prefix = '/api/admin/pinned-ru-monitor'
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test', headers=headers) as client:
        for path in ('/overview', '/services', '/health', '/results', '/audit', '/candidates'):
            response = await client.get(prefix+path)
            assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
            if path == '/overview': assert response.json()['permissions'] == {'read': True, 'write': False}
        for method, path, body in [
            ('POST', '/services/ozon-ru/check', {}),
            ('POST', '/candidates', {'domain': 'example.org', 'reason': 'review'}),
            ('POST', '/dependencies/a/approve', {'reason': 'review'}),
            ('POST', '/health/admin', {'service_id': 'ozon-ru', 'egress_id': 'RU3', 'exit_ip': '8.8.8.8', 'denied': True, 'reason': 'review'}),
            ('PATCH', '/settings', {'browser_enabled': False}),
            ('POST', '/rollback', {'revision': 1, 'reason': 'review'})]:
            response = await client.request(method, prefix+path, json=body)
            assert response.status_code == 403 and response.headers['cache-control'] == 'no-store'
        assert db.raw.pinned_ru_monitor_audit.count_documents({}) == 0
        await db.admins.update_one({'id': 'support'}, {'$set': {'status': 'disabled'}})
        assert (await client.get(prefix+'/overview')).status_code == 401
        await db.admins.update_one({'id': 'support'}, {'$set': {'status': 'active', 'role': 'superadmin'}})
        assert (await client.get(prefix+'/overview')).status_code == 401  # old JWT role
        client.headers['Authorization'] = 'Bearer '+dependencies.create_jwt_token('support', 'superadmin')
        assert (await client.get(prefix+'/overview')).json()['permissions']['write'] is True
        assert (await client.patch(prefix+'/settings', json={'browser_enabled': False})).status_code == 200
        assert db.raw.pinned_ru_monitor_audit.find_one({})['actor'] == 'support'


@pytest.mark.asyncio
async def test_registered_auto_ru_is_observe_only_and_requires_repeated_foreign_deny_with_ru_control(db, monkeypatch):
    automatic = {**profile('auto-controlled'), 'policy': 'AUTO_RU', 'domains': ['controlled.example.org']}
    monkeypatch.setattr(monitor, 'profiles', lambda: {'auto-controlled': automatic})
    control = {**result(0, address='8.8.4.4', egress='RU4'), 'service_id': 'auto-controlled', 'egress_role': 'RU'}
    observed = None
    for at in (0, 60, 120):
        probe = {**result(at, 'EXPLICIT_VPN_RESTRICTION', str(at)), 'service_id': 'auto-controlled',
                 'egress_role': 'FOREIGN', 'monitor_policy': 'AUTO_RU'}
        observed = state.transition(observed, probe, at, comparison=control)
    await db.pinned_ru_service_health.insert_one({'_id': 'controlled-observe', **observed})
    catalog = await monitor.catalog(db, now=120)
    auto = next(r for r in catalog if r['id'] == 'auto-controlled')
    assert len(catalog) == 51 and auto['auto_ru'] == {'mode': 'observe', 'eligible': True}
    assert auto['policy'] == 'AUTO_RU'
    assert db.raw.pinned_ru_enrollments.count_documents({}) == 0
    assert db.raw.pinned_ru_monitor_state.find_one({'_id': 'routing_revision'}) is None
    with pytest.raises(PolicyError): await monitor.change_settings(db, {'auto_ru_mode': 'enforce'}, 'admin')


@pytest.mark.asyncio
async def test_subresource_observation_is_only_a_candidate_not_ru_evidence(db):
    await monitor.worker_heartbeat(db, 'worker', egresses=[node()], now=0)
    await monitor.request_check(db, 'ozon-ru', now=0)
    claimed = await monitor.claim_job(db, 'worker', now=0)
    observation = {'domain': 'static.example.org', 'kind': 'blocked_subresource', 'evidence_sha256': 'c'*64}
    await monitor.complete_job(db, claimed, result(1, dependency_observations=[observation]), now=1)
    candidate = db.raw.pinned_ru_monitor_candidates.find_one({})
    assert candidate['service_id'] == 'ozon-ru' and candidate['evidence_verified'] is False
    assert candidate['status'] == 'CANDIDATE'
    with pytest.raises(PolicyError, match='verified_dependency'):
        await monitor.approve_dependency(db, candidate['id'], 'admin', 'observed', now=2)
    with pytest.raises(PolicyError):
        state.normalize_result(result(dependency_observations=[{**observation, 'domain': 'https://private/secret'}]), job(), 0)


def test_auto_registry_requires_explicit_root_entry_and_real_verification_receipt(tmp_path, monkeypatch):
    original = monitor.profiles
    # Restore the production loader, rather than the Database fixture override.
    source = tmp_path/'profiles.json'
    monkeypatch.setenv('TEAVPN_SERVICE_PROFILES_FILE', str(source))
    auto = {**profile('auto-controlled'), 'policy': 'AUTO_RU', 'domains': ['controlled.example.org']}
    source.write_text(json.dumps({'schema_version': 1, 'profiles': [auto]}))
    with pytest.raises(PolicyError, match='actual_profile_verification'):
        original()
    auto['verification_evidence_sha256'] = 'a'*64
    source.write_text(json.dumps({'schema_version': 1, 'profiles': [auto]}))
    assert original()['auto-controlled']['policy'] == 'AUTO_RU'
    auto['domains'] = ['ozon.ru']
    source.write_text(json.dumps({'schema_version': 1, 'profiles': [auto]}))
    with pytest.raises(PolicyError): original()
