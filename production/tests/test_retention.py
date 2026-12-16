"""Opt-in index policy must fail closed; active VPN sessions cannot expire."""
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from services import retention


class Database:
    def __init__(self, indexes=None):
        self.collections = {name: SimpleNamespace(
            index_information=AsyncMock(return_value=(indexes or {}).get(name, {})),
            create_index=AsyncMock()) for name in retention.POLICIES}
    def __getitem__(self, name):
        return self.collections[name]


def enable(monkeypatch):
    monkeypatch.setenv('TEAVPN_RETENTION_POLICY_ENABLED', 'true')
    for key, days in [('TEAVPN_TTL_SESSION_DAYS', '30'), ('TEAVPN_TTL_EVENT_DAYS', '180'), ('TEAVPN_TTL_COUNTER_DAYS', '365')]:
        monkeypatch.setenv(key, days)


@pytest.mark.asyncio
async def test_default_does_not_install_or_change_any_retention_index(monkeypatch):
    monkeypatch.delenv('TEAVPN_RETENTION_POLICY_ENABLED', raising=False)
    db = Database()
    assert await retention.ensure_indexes(db) == {'enabled': False, 'ttl_seconds': {}}
    assert all(not c.create_index.called for c in db.collections.values())


@pytest.mark.asyncio
async def test_disabled_flag_does_not_hide_existing_ttl(monkeypatch):
    monkeypatch.setenv('TEAVPN_RETENTION_POLICY_ENABLED', 'false')
    db = Database({'vpn_sessions': {retention.INDEX: {'key': [('retention_at', 1)], 'expireAfterSeconds': 1}}})
    with pytest.raises(RuntimeError, match='disabled'):
        await retention.ensure_indexes(db)
    assert all(not c.create_index.called for c in db.collections.values())


@pytest.mark.asyncio
async def test_explicit_policy_only_targets_terminal_vpn_sessions(monkeypatch):
    enable(monkeypatch);db = Database()
    await retention.ensure_indexes(db)
    options = db['vpn_sessions'].create_index.call_args.kwargs
    assert options['expireAfterSeconds'] == 30 * 86400
    assert options['partialFilterExpression']['status']['$in'] == ['disconnected', 'force_disconnected', 'stale_disconnected']
    assert 'active' not in options['partialFilterExpression']['status']['$in']


@pytest.mark.asyncio
async def test_drift_is_detected_before_any_new_index_is_created(monkeypatch):
    enable(monkeypatch)
    db = Database({'node_traffic_daily': {retention.INDEX: {'key': [('retention_at', 1)], 'expireAfterSeconds': 1}}})
    with pytest.raises(RuntimeError, match='migration'):
        await retention.ensure_indexes(db)
    assert all(not c.create_index.called for c in db.collections.values())


@pytest.mark.parametrize('value', ['', '0', '-1', '3651', 'garbage'])
def test_enabled_policy_requires_all_explicit_reviewed_durations(monkeypatch, value):
    enable(monkeypatch);monkeypatch.setenv('TEAVPN_TTL_EVENT_DAYS', value)
    with pytest.raises(ValueError):retention.ttl_seconds()


@pytest.mark.asyncio
async def test_active_heartbeat_and_admin_sync_clear_legacy_expiry_markers(monkeypatch):
    import aiofiles
    from routes import vpn, admin
    collection = SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(modified_count=1)))
    db = SimpleNamespace(vpn_sessions=collection)
    monkeypatch.setattr(vpn, 'get_db', lambda: db)
    monkeypatch.setattr(admin, 'get_db', lambda: db)
    await vpn.vpn_session_heartbeat('synthetic', '192.0.2.10')
    assert collection.update_one.call_args.args[1]['$unset'] == {'retention_at': ''}
    class StatusFile:
        async def __aenter__(self):return self
        async def __aexit__(self, *args):return None
        async def read(self):return 'CLIENT_LIST,synthetic,192.0.2.10,unused,2026-12-16T00:00:00Z\n'
    monkeypatch.setattr(aiofiles, 'open', lambda *args: StatusFile())
    result = await admin.admin_sync_vpn_sessions({})
    assert result['synced'] == 1
    update = collection.update_one.call_args
    assert update.kwargs['upsert'] is True
    assert update.args[1]['$set']['status'] == 'active'
    assert update.args[1]['$unset'] == {'retention_at': ''}


@pytest.mark.asyncio
async def test_disconnect_marks_only_terminal_session_with_server_bson_date(monkeypatch):
    from datetime import datetime, timezone
    from routes import vpn
    collection = SimpleNamespace(find_one=AsyncMock(return_value={
        'id': 'synthetic', 'connected_at': datetime.now(timezone.utc).isoformat()}),
        update_one=AsyncMock())
    db = SimpleNamespace(vpn_sessions=collection, connection_logs=SimpleNamespace(insert_one=AsyncMock()))
    monkeypatch.setattr(vpn, 'get_db', lambda: db)
    await vpn.vpn_client_disconnect(vpn.VPNDisconnectRequest(common_name='synthetic', client_ip='192.0.2.10'))
    record = collection.update_one.call_args.args[1]['$set']
    assert record['status'] == 'disconnected'
    assert isinstance(record['retention_at'], datetime)
    assert record['retention_at'].tzinfo is not None


@pytest.mark.asyncio
async def test_policy_indexes_are_accepted_by_real_disposable_mongo(monkeypatch):
    import os,uuid
    from urllib.parse import urlparse
    from motor.motor_asyncio import AsyncIOMotorClient
    uri = os.environ.get('TEAVPN_BREW_TEST_MONGO_URI')
    if not uri:pytest.skip('Disposable Mongo URI required')
    parsed = urlparse(uri)
    assert parsed.hostname in ('127.0.0.1', 'localhost') and parsed.port == 27049
    enable(monkeypatch)
    client = AsyncIOMotorClient(uri, serverSelectionTimeoutMS=5000)
    db = client['teavpn_release_test_retention_' + uuid.uuid4().hex]
    try:
        result = await retention.ensure_indexes(db)
        assert result['enabled'] is True
        index = (await db.vpn_sessions.index_information())[retention.INDEX]
        assert index['partialFilterExpression']['status']['$in'] == ['disconnected', 'force_disconnected', 'stale_disconnected']
        assert await retention.ensure_indexes(db) == result
    finally:
        await client.drop_database(db.name);client.close()
