"""Durable installation survives slow controllers, retries and worker restarts."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from services import manual_profiles as service
from test_profile_operator import database

NOW = datetime(2026, 11, 16, 10, tzinfo=timezone.utc)
ADMIN = {'sub': 'sales-a', 'role': 'sales'}


async def grant(db, **changes):
    return await service.enqueue(db, {'name': 'Synthetic grant', 'expires_days': 30, **changes}, ADMIN)


def ready(db, acknowledged=True):
    def sync(action):
        assert action == 'sync'
        if acknowledged:
            for row in db.xray_clients.documents:
                row['relay_ingress_ready'] = ['RU3']
        return {'RU3': {'ready': True}, 'route_quorum': {'ready': True, 'ingress_ready': ['RU3']}}
    return sync


@pytest.mark.asyncio
async def test_one_sync_installs_batch_and_requires_per_profile_receipt(database, monkeypatch):
    first, second = await grant(database), await grant(database)
    monkeypatch.setattr(service, 'control', ready(database))
    assert await service.run_pending(database)
    for row in database.xray_clients.documents:
        assert row['status'] == 'active' and row['provisioning_state'] == 'ready'
        assert row['provisioning_attempts'] == 1 and 'provisioning_lease' not in row
    assert first['id'] != second['id']
    assert not await service.run_pending(database)


@pytest.mark.asyncio
async def test_failure_retries_same_grant_then_recovers(database, monkeypatch):
    monkeypatch.setattr(service, 'utcnow', lambda: NOW)
    original = await grant(database)
    def broken(action):
        raise TimeoutError('Synthetic controller outage')
    monkeypatch.setattr(service, 'control', broken)
    assert await service.run_pending(database)
    row = database.xray_clients.documents[0]
    assert row['status'] == 'provisioning' and row['provisioning_state'] == 'retrying'
    assert 'provisioning_lease' not in row and row['provisioning_error'] == 'TimeoutError'
    assert row['diagnostic_events'] == [{'at': NOW.isoformat(), 'phase': 'provisioning', 'code': 'TimeoutError'}]
    assert not await service.run_pending(database)
    monkeypatch.setattr(service, 'utcnow', lambda: NOW + timedelta(seconds=16))
    monkeypatch.setattr(service, 'control', ready(database))
    assert await service.run_pending(database)
    assert row['status'] == 'active' and row['uuid'] == original['uuid']
    assert row['sub_token'] == original['sub_token'] and row['expires_at'] == original['expires_at']
    assert row['provisioning_attempts'] == 2 and 'provisioning_error' not in row
    assert row['diagnostic_event_count'] == 1 and row['diagnostic_events'][0]['code'] == 'TimeoutError'


@pytest.mark.asyncio
async def test_stale_worker_lease_is_reclaimed_after_restart(database, monkeypatch):
    monkeypatch.setattr(service, 'utcnow', lambda: NOW)
    await grant(database)
    row = database.xray_clients.documents[0]
    row.update(provisioning_lease='old-worker', provisioning_lease_until=(NOW + timedelta(seconds=1)).isoformat())
    assert not await service.run_pending(database)
    monkeypatch.setattr(service, 'utcnow', lambda: NOW + timedelta(seconds=2))
    monkeypatch.setattr(service, 'control', ready(database))
    assert await service.run_pending(database)
    assert row['status'] == 'active'


@pytest.mark.asyncio
async def test_missing_ack_is_not_published_as_active(database, monkeypatch):
    await grant(database)
    monkeypatch.setattr(service, 'control', ready(database, acknowledged=False))
    await service.run_pending(database)
    assert database.xray_clients.documents[0]['status'] == 'provisioning'


@pytest.mark.asyncio
async def test_revoked_profile_is_never_reactivated_by_inflight_installation(database, monkeypatch):
    await grant(database)
    normal = ready(database)
    def revoked(action):
        database.xray_clients.documents[0]['status'] = 'disabled'
        return normal(action)
    monkeypatch.setattr(service, 'control', revoked)
    await service.run_pending(database)
    assert database.xray_clients.documents[0]['status'] == 'disabled'


@pytest.mark.asyncio
async def test_legacy_pending_grant_without_job_metadata_is_recovered(database, monkeypatch):
    row = await grant(database)
    for key in list(database.xray_clients.documents[0]):
        if key.startswith('provisioning_'):
            database.xray_clients.documents[0].pop(key)
    monkeypatch.setattr(service, 'control', ready(database))
    await service.run_pending(database)
    assert database.xray_clients.documents[0]['status'] == 'active'


@pytest.mark.asyncio
async def test_expired_queue_item_is_not_installed(database, monkeypatch):
    monkeypatch.setattr(service, 'utcnow', lambda: NOW)
    await grant(database)
    monkeypatch.setattr(service, 'utcnow', lambda: NOW + timedelta(days=31))
    monkeypatch.setattr(service, 'control', lambda action: pytest.fail('Expired grant was synchronized'))
    await service.run_pending(database)
    assert database.xray_clients.documents[0]['status'] == 'expired'


@pytest.mark.asyncio
async def test_worker_cancellation_retains_lease_while_root_command_can_still_run(database, monkeypatch):
    import threading
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()
    await grant(database)
    def slow(action):
        entered.set()
        try:
            release.wait(3)
            return ready(database)(action)
        finally:
            finished.set()
    monkeypatch.setattr(service, 'control', slow)
    task = asyncio.create_task(service.run_pending(database))
    try:
        assert await asyncio.to_thread(entered.wait, 2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        row = database.xray_clients.documents[0]
        assert row['status'] == 'provisioning' and row['provisioning_lease_until']
        assert not await service.run_pending(database)
    finally:
        release.set()
        await asyncio.to_thread(finished.wait, 2)


@pytest.mark.asyncio
async def test_deletion_retries_until_every_published_ingress_acknowledges(database, monkeypatch):
    monkeypatch.setattr(service, 'utcnow', lambda: NOW)
    original = await grant(database)
    row = database.xray_clients.documents[0]
    row.update(status='active', relay_ingress_ready=['RU3', 'RU4'])
    await service.enqueue_deletion(database, row['id'], ADMIN)
    # A quorum sufficient for creation cannot prove revocation on the other node.
    monkeypatch.setattr(service, 'control', ready(database))
    assert await service.run_deletions(database)
    assert row['status'] == 'deleting' and row['deletion_state'] == 'retrying'
    assert row['diagnostic_events'][0]['phase'] == 'deletion'
    assert row['deletion_targets'] == ['RU3', 'RU4']
    assert not await service.run_deletions(database)
    monkeypatch.setattr(service, 'utcnow', lambda: NOW + timedelta(seconds=16))
    monkeypatch.setattr(service, 'control', lambda action: {'route_quorum': {'ingress_ready': ['RU3', 'RU4']}})
    assert await service.run_deletions(database)
    assert row['status'] == 'deleted' and row['deletion_state'] == 'done'
    assert row['diagnostic_events'][0]['code'] == 'MissingIngressAcknowledgement'
    assert row['uuid'] == original['uuid'] and row['manual_request_key'] == original['manual_request_key']
    assert 'deletion_lease' not in row and not await service.run_deletions(database)


@pytest.mark.asyncio
async def test_delete_pending_profile_survives_worker_restart_and_controller_failure(database, monkeypatch):
    monkeypatch.setattr(service, 'utcnow', lambda: NOW)
    await grant(database)
    row = database.xray_clients.documents[0]
    await service.enqueue_deletion(database, row['id'], ADMIN)
    row.update(deletion_lease='dead-worker', deletion_lease_until=(NOW + timedelta(seconds=1)).isoformat())
    assert not await service.run_deletions(database)
    monkeypatch.setattr(service, 'utcnow', lambda: NOW + timedelta(seconds=2))
    def broken(action):
        raise TimeoutError('Synthetic failure')
    monkeypatch.setattr(service, 'control', broken)
    assert await service.run_deletions(database)
    assert row['status'] == 'deleting' and row['deletion_error'] == 'TimeoutError'
    assert not await service.run_pending(database)


@pytest.mark.asyncio
async def test_delete_during_installation_prevents_publication(database, monkeypatch):
    import threading
    entered, release = threading.Event(), threading.Event()
    await grant(database)
    row = database.xray_clients.documents[0]
    def slow(action):
        entered.set()
        release.wait(3)
        return ready(database)(action)
    monkeypatch.setattr(service, 'control', slow)
    task = asyncio.create_task(service.run_pending(database))
    try:
        assert await asyncio.to_thread(entered.wait, 2)
        await service.enqueue_deletion(database, row['id'], ADMIN)
        release.set()
        await task
        assert row['status'] == 'deleting' and row['deletion_targets'] == ['RU3', 'RU4']
    finally:
        release.set()
        await task


@pytest.mark.asyncio
async def test_new_grants_and_revocations_share_one_fresh_root_manifest(database, monkeypatch):
    first, removed = await grant(database), await grant(database)
    await service.enqueue_deletion(database, removed['id'], ADMIN)
    calls = []
    normal = ready(database)
    def sync(action):
        calls.append(action)
        rows = {r['id']: r for r in database.xray_clients.documents}
        assert rows[first['id']]['status'] == 'provisioning'
        assert rows[removed['id']]['status'] == 'deleting'
        normal(action)
        return {'route_quorum': {'ingress_ready': ['RU3', 'RU4']}}
    monkeypatch.setattr(service, 'control', sync)
    assert await service.run_jobs(database)
    assert calls == ['sync']
    rows = {r['id']: r for r in database.xray_clients.documents}
    assert rows[first['id']]['status'] == 'active'
    assert rows[removed['id']]['status'] == 'deleted'
    assert not await service.run_jobs(database)
