"""Pinned pilot migration: preserve credentials, cleanup isolation and readiness."""
import copy
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import stat
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
import uuid

import pytest

from test_telegram_admin_operator import Collection

ROOT = Path(__file__).resolve().parents[2]
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

pilot = load("pilot_lifetime_operator", ROOT / "deploy/teavpn/grant_pilot_lifetime.py")
old_operator = load("pilot_old_test_operator", ROOT / "deploy/teavpn/router_test_access.py")
NOW = datetime(2026, 11, 7, 0, 10, tzinfo=timezone.utc)
REASON = "Owner explicitly authorized permanent MAX on existing pilot"
READY = {name: {"ready": True} for name in ("TW", "NL", "DE", "RU1", "RU2")}


class Database:
    def __init__(self):
        for name in ("users", "admins", "xray_clients", "router_devices", "router_test_grants", "router_operator_grants", "router_fleet_audit"):
            setattr(self, name, Collection())
    def __getattr__(self, name):
        raise AssertionError("Migration must not access unrelated collection " + name)


def snapshot(db):
    return {name: copy.deepcopy(col.documents) for name, col in vars(db).items()}


@pytest.fixture
def database(monkeypatch):
    db = Database()
    db.users.documents = [{"id": pilot.USER, "email": pilot.EMAIL, "status": "active", "password_hash": "historical-private-password", "subscription": {"status": "old-summary"}},
                          {"id": "investor-user", "telegram_id": "316629757", "status": "active"}]
    db.admins.documents = [{"id": pilot.ACTOR, "telegram_id": pilot.ACTOR_TG, "role": "superadmin", "status": "active"},
                           {"id": "investor-admin", "telegram_id": "316629757", "role": "superadmin", "status": "active"}]
    db.xray_clients.documents = [{"id": pilot.CLIENT, "user_id": pilot.USER, "ownership": "router_test",
        "router_test_grant_id": pilot.TEST_GRANT, "status": "expired", "uuid": str(uuid.uuid4()),
        "sub_token": "private-existing-subscription-token-unchanged", "expires_at": pilot.OLD_EXPIRY,
        "traffic_limit_gb": 10, "traffic_used_bytes": 6028954197, "name": "Тестовый MAX · роутер"},
        {"id": "investor-profile", "user_id": "investor-user", "ownership": "router_operator", "status": "active",
         "uuid": str(uuid.uuid4()), "sub_token": "private-investor-sub-token", "expires_at": None}]
    db.router_devices.documents = [{"id": pilot.DEVICE, "user_id": pilot.USER, "xray_client_id": pilot.CLIENT,
        "status": "active", "active_client_key": pilot.CLIENT, "token_hash": "existing-device-secret-hash",
        "token_expires_at": "2027-05-05T09:35:35.995800+00:00", "fleet_agent_id": "existing-pilot-agent"},
        {"id": "investor-device", "user_id": "investor-user", "xray_client_id": "investor-profile", "status": "active", "token_hash": "private-investor-token"}]
    db.router_test_grants.documents = [{"id": pilot.TEST_GRANT, "user_id": pilot.USER, "xray_client_id": pilot.CLIENT,
        "status": "active", "purpose": "router_firmware_test", "active_user_key": pilot.USER,
        "expires_at": pilot.OLD_EXPIRY, "created_at": "2026-11-05T22:11:28.199211+00:00",
        "purge_at": "2026-12-06T22:11:28Z", "reason": "Original bounded firmware test"}]
    db.router_operator_grants.documents = [{"id": "investor-grant", "user_id": "investor-user", "xray_client_id": "investor-profile", "subscription": "max_forever", "status": "active"}]
    def transaction(db, operation):
        before = snapshot(db)
        try:
            return operation(None)
        except BaseException:
            for name, rows in before.items():
                getattr(db, name).documents = rows
            raise
    monkeypatch.setattr(pilot, "transaction", transaction)
    monkeypatch.setattr(old_operator, "transaction", transaction)
    monkeypatch.setattr(pilot, "now_utc", lambda: NOW)
    return db


def grant(db, synchronize=lambda: READY, **kwargs):
    return pilot.grant_lifetime(db, REASON, actor_telegram_id=pilot.ACTOR_TG,
                               actor_admin_id=pilot.ACTOR, synchronize=synchronize, **kwargs)


def test_expired_active_test_grant_becomes_normal_lifetime_without_repair_or_secret_rotation(database):
    before = snapshot(database)
    def synchronize():
        assert database.xray_clients.documents[0]["status"] == "provisioning"
        assert database.router_operator_grants.documents[-1]["status"] == "provisioning"
        return READY
    result = grant(database, synchronize)
    client, old, new = database.xray_clients.documents[0], database.router_test_grants.documents[0], database.router_operator_grants.documents[-1]
    assert result["status"] == "active" and result["subscription"] == "max_forever"
    assert result["re_pair_required"] is False and result["creates_payment"] is False
    assert client["ownership"] == "router_operator" and client["status"] == "active"
    assert client["expires_at"] is client["traffic_limit_gb"] is None
    for key in ("id", "uuid", "sub_token", "user_id", "traffic_used_bytes"):
        assert client[key] == before["xray_clients"][0][key]
    assert "router_test_grant_id" not in client and client["operator_grant_id"] == new["id"]
    assert old["status"] == "superseded" and old["purpose"] == pilot.RETIRED_PURPOSE
    assert old["original_purpose"] == "router_firmware_test" and old["reason"] == before["router_test_grants"][0]["reason"]
    assert not any(key in old for key in ("active_user_key", "purge_at", "node_cleanup_pending"))
    assert database.users.documents == before["users"] and database.admins.documents == before["admins"]
    assert database.router_devices.documents == before["router_devices"]
    assert database.xray_clients.documents[1] == before["xray_clients"][1]
    assert database.router_operator_grants.documents[0] == before["router_operator_grants"][0]
    assert new["issued_by"] == pilot.ACTOR and new["source_test_grant_id"] == pilot.TEST_GRANT
    assert len(database.router_fleet_audit.documents) == 2
    output = json.dumps(result)
    assert all(secret not in output for secret in (client["uuid"], client["sub_token"], before["router_devices"][0]["token_hash"]))


def test_prefetched_old_cleanup_or_manual_revoke_cannot_revoke_converted_pilot(database):
    prefetched_id = database.router_test_grants.documents[0]["id"]
    grant(database)
    before = snapshot(database)
    with pytest.raises(ValueError, match="Router test grant not found"):
        old_operator.retire_records(database, prefetched_id, "expired", "prefetched_old_cleanup")
    assert snapshot(database) == before


@pytest.mark.parametrize("readiness", [{}, None, {"NL": {"ready": False}}, {"NL": {}}, "bad"])
def test_failed_readiness_is_pending_and_retry_reuses_identical_credentials_and_grant(database, readiness):
    first = grant(database, lambda: readiness)
    assert first["status"] == "provisioning" and first["retryable"] is True
    assert database.xray_clients.documents[0]["status"] == "provisioning"
    assert len(database.router_fleet_audit.documents) == 1
    client, devices = copy.deepcopy(database.xray_clients.documents[0]), copy.deepcopy(database.router_devices.documents)
    second = grant(database)
    assert second["status"] == "active" and second["grant_id"] == first["grant_id"]
    assert database.xray_clients.documents[0]["uuid"] == client["uuid"]
    assert database.xray_clients.documents[0]["sub_token"] == client["sub_token"]
    assert database.router_devices.documents == devices
    assert len(database.router_operator_grants.documents) == 2


def test_successful_replay_is_immutable_and_does_not_restart_nodes(database):
    first = grant(database); before = snapshot(database)
    second = grant(database, Mock(side_effect=AssertionError("No repeated node sync")))
    assert second == first and snapshot(database) == before
    with pytest.raises(ValueError, match="differs"):
        pilot.grant_lifetime(database, "Changed authorization reason", actor_telegram_id=pilot.ACTOR_TG,
                             actor_admin_id=pilot.ACTOR, synchronize=lambda: READY)
    assert snapshot(database) == before


@pytest.mark.parametrize("collection,index,changes", [
    ("users", 0, {"status": "blocked"}), ("users", 0, {"email": "someone@example.test"}),
    ("admins", 0, {"role": "support"}), ("admins", 0, {"telegram_id": "316629757"}),
    ("router_devices", 0, {"status": "revoked"}), ("router_devices", 0, {"user_id": "investor-user"}),
    ("xray_clients", 0, {"ownership": "purchase"}), ("xray_clients", 0, {"expires_at": "2030-01-01T00:00:00Z"}),
    ("router_test_grants", 0, {"xray_client_id": "investor-profile"})])
def test_wrong_or_inactive_scope_never_resurrects_or_rebinds_records(database, collection, index, changes):
    getattr(database, collection).documents[index].update(changes)
    before = snapshot(database)
    with pytest.raises(ValueError):
        grant(database)
    assert snapshot(database) == before


def test_other_active_binding_is_never_replaced(database):
    database.router_devices.documents.append({"id": "other", "xray_client_id": pilot.CLIENT, "status": "pending"})
    before = snapshot(database)
    with pytest.raises(ValueError, match="Another live binding"):
        grant(database)
    assert snapshot(database) == before


@pytest.mark.parametrize("change", ["actor", "secret", "device"])
def test_authority_or_credential_changes_during_sync_never_activate(database, change):
    def sync():
        if change == "actor": database.admins.documents[0]["status"] = "suspended"
        elif change == "secret": database.xray_clients.documents[0]["sub_token"] = "new-private-token-changed-during-sync"
        else: database.router_devices.documents[0]["token_hash"] = "different-private-token"
        return READY
    with pytest.raises(ValueError):
        grant(database, sync)
    assert database.xray_clients.documents[0]["status"] == "provisioning"
    assert database.router_operator_grants.documents[-1]["status"] == "provisioning"


@pytest.mark.asyncio
async def test_real_canonical_router_policy_and_node_policy_accept_only_after_readiness(database, monkeypatch):
    from services import router_devices
    from services.subscriptions import eligible
    monkeypatch.syspath_prepend(str(ROOT / "deploy/teavpn"))
    node = load("pilot_node_policy", ROOT / "deploy/teavpn/node_control.py")
    grant(database, lambda: {})
    client = database.xray_clients.documents[0]
    assert not eligible(client, NOW)
    adb = SimpleNamespace(users=SimpleNamespace(find_one=AsyncMock(side_effect=database.users.find_one)),
                          router_operator_grants=SimpleNamespace(find_one=AsyncMock(side_effect=database.router_operator_grants.find_one)))
    assert await router_devices.operator_router_access(adb, client, pilot.USER, NOW) is None
    # Node controller provisions the same UUID while access remains denied by API.
    assert node.active([client], NOW)[0]["uuid"] == client["uuid"]
    grant(database)
    assert eligible(client, NOW)
    access = await router_devices.operator_router_access(adb, client, pilot.USER, NOW)
    assert access["kind"] == "operator_customer" and access["grant"]["subscription"] == "max_forever"
    assert node.active([client], NOW)[0]["expires_at"] is None


def test_audit_failure_rolls_back_profile_old_grant_and_new_grant(database, monkeypatch):
    before = snapshot(database)
    monkeypatch.setattr(database.router_fleet_audit, "insert_one", Mock(side_effect=RuntimeError("audit unavailable")))
    with pytest.raises(RuntimeError):
        grant(database)
    assert snapshot(database) == before


def test_backup_is_private_scoped_and_never_contains_investor(database, monkeypatch, tmp_path):
    monkeypatch.setattr(pilot, "BACKUPS", tmp_path / "private")
    path = pilot.backup_before(database)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    data = json.loads(path.read_text())
    assert len(data["users"]) == len(data["xray_clients"]) == len(data["router_devices"]) == len(data["admins"]) == 1
    assert "investor" not in path.read_text()


def test_explicit_actor_pins_are_required_before_database_access():
    with pytest.raises(ValueError, match="pinned"):
        pilot.grant_lifetime(object(), REASON, actor_telegram_id="316629757", actor_admin_id=pilot.ACTOR)
