"""TTL retention indexes are created with configurable durations and safe updates."""
import pytest
from pymongo.errors import OperationFailure

from services import retention


class Collection:
    def __init__(self, parent, name, fail=None):
        self.parent, self.name, self.fail = parent, name, fail

    async def create_index(self, field, **kwargs):
        if self.fail:
            raise OperationFailure("conflict", code=self.fail)
        self.parent.indexes[self.name] = (field, kwargs)


class Database:
    def __init__(self, fail=None):
        self.indexes, self.commands, self.fail = {}, [], fail

    def __getitem__(self, name):
        return Collection(self, name, self.fail)

    async def command(self, *args, **kwargs):
        self.commands.append((args, kwargs))


@pytest.mark.asyncio
async def test_default_durations(monkeypatch):
    for name in ("TEAVPN_TTL_SESSION_DAYS", "TEAVPN_TTL_EVENT_DAYS", "TEAVPN_TTL_COUNTER_DAYS"):
        monkeypatch.delenv(name, raising=False)
    db = Database()
    await retention.ensure_indexes(db)
    day = 86400
    assert db.indexes["vpn_sessions"] == ("retention_at", {"expireAfterSeconds": 30 * day, "name": "retention_at_ttl"})
    assert db.indexes["brew_tap_sessions"][1]["expireAfterSeconds"] == 30 * day
    assert db.indexes["brew_events"][1]["expireAfterSeconds"] == 180 * day
    assert db.indexes["xray_traffic_daily"][1]["expireAfterSeconds"] == 365 * day
    assert db.indexes["node_traffic_daily"][1]["expireAfterSeconds"] == 365 * day


@pytest.mark.asyncio
async def test_configured_durations_update_existing_index(monkeypatch):
    monkeypatch.setenv("TEAVPN_TTL_EVENT_DAYS", "90")
    db = Database(fail=85)
    await retention.ensure_indexes(db)
    assert (("collMod", "brew_events"), {"index": {"name": "retention_at_ttl", "expireAfterSeconds": 90 * 86400}}) in db.commands


@pytest.mark.asyncio
async def test_unexpected_index_errors_are_not_hidden():
    with pytest.raises(OperationFailure):
        await retention.ensure_indexes(Database(fail=13))


@pytest.mark.parametrize("value", ["0", "-5"])
def test_invalid_duration_is_rejected(monkeypatch, value):
    monkeypatch.setenv("TEAVPN_TTL_SESSION_DAYS", value)
    with pytest.raises(ValueError):
        retention.session_days()
