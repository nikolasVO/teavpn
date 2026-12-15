"""Deletion approval and restore suppression against an isolated real replica set."""
import copy
import json
import os
import uuid
import httpx
from fastapi import FastAPI
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import pytest_asyncio
from motor.motor_asyncio import AsyncIOMotorClient
from pymongo import MongoClient

from services.erasure_registry import Registry, suppress_restored_accounts, check_restore_gate
from services.tea_brew import auth, service
from services import mobile_account as mobile
from core import dependencies
from routes.tea_brew import router
from privacy_history_purge import plan, apply
from cryptography.fernet import Fernet


@pytest.fixture
def registry(tmp_path):
    tmp_path.chmod(0o700)
    key = tmp_path / "key"
    key.write_bytes(os.urandom(32)); key.chmod(0o600)
    return Registry(tmp_path)


def test_registry_is_private_idempotent_authenticated_and_contains_no_raw_identity(registry):
    row, digest = registry.record(["synthetic-private-account", "guest_private"])
    assert registry.record(["guest_private", "synthetic-private-account"])[1] == digest
    raw = (registry.directory / "erasures.jsonl").read_bytes()
    assert b"synthetic-private-account" not in raw and b"guest_private" not in raw
    assert row["sequence"] == 1
    assert (registry.directory / "erasures.jsonl").stat().st_mode & 0o077 == 0
    damaged = json.loads(raw)
    damaged["subjects"] = []
    (registry.directory / "erasures.jsonl").write_text(json.dumps(damaged) + "\n")
    with pytest.raises(ValueError, match="corrupt"):
        registry.read()


def test_registry_rejects_symlink_key(tmp_path):
    tmp_path.chmod(0o700)
    (tmp_path / "outside").write_bytes(b"a" * 32)
    (tmp_path / "key").symlink_to(tmp_path / "outside")
    with pytest.raises(OSError):
        Registry(tmp_path)


URI = os.environ.get("TEAVPN_BREW_TEST_MONGO_URI")


@pytest_asyncio.fixture
async def database():
    if not URI:
        pytest.skip("Needs isolated local Mongo replica set")
    assert urlsplit(URI).hostname in {"localhost", "127.0.0.1"}
    client = AsyncIOMotorClient(URI, serverSelectionTimeoutMS=5000)
    db = client["teavpn_restore_" + uuid.uuid4().hex]
    await service.ensure_indexes(db)
    await mobile.ensure_indexes(db)
    yield db
    await client.drop_database(db.name)
    client.close()


@pytest.mark.asyncio
async def test_lost_delete_response_can_be_retried_without_reopening_guest(database, monkeypatch):
    monkeypatch.setattr(dependencies, "_db", database)
    app = FastAPI(); app.include_router(router, prefix="/api")
    data = {"installation_id": str(uuid.uuid4()), "platform": "ios", "device_name": "Disposable erasure QA", "secret": "synthetic-secret-" + uuid.uuid4().hex}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/tea-brew/v1/auth/guest", json=data)
        assert response.status_code == 200
        token = response.json()["token"]
        headers = {"Authorization": "Bearer " + token}
        for _ in range(2):
            reply = await client.request("DELETE", "/api/tea-brew/v1/auth/account", headers=headers, json={"confirmation": "DELETE"})
            assert reply.status_code == 200 and reply.json()["deleted"]
        assert (await client.get("/api/tea-brew/v1/state", headers=headers)).status_code == 401
        assert (await client.post("/api/tea-brew/v1/auth/guest", json=data)).status_code == 401


@pytest.mark.asyncio
async def test_registered_delete_retry_works_only_for_its_deleted_identity(database, monkeypatch):
    monkeypatch.setattr(dependencies, "_db", database)
    user = await auth.create_customer(database, "email:retry@example.test", None, email="retry@example.test")
    session = await mobile.transaction(database, lambda s: mobile.new_session(database, user,
        {"installation_id": str(uuid.uuid4()), "platform": "ios", "device_name": "Disposable retry QA"}, s))
    app = FastAPI(); app.include_router(router, prefix="/api")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        headers = {"Authorization": "Bearer " + session["token"]}
        for _ in range(2):
            reply = await client.request("DELETE", "/api/tea-brew/v1/auth/account", headers=headers, json={"confirmation": "DELETE"})
            assert reply.status_code == 200 and reply.json()["deleted"]
        # A scoped VPN token must never authorize account erasure, even on a tombstone.
        vpn = auth.vpn_token({"sub": user["id"], "device": "synthetic", "exp": int(mobile.now().timestamp()) + 600})
        reply = await client.request("DELETE", "/api/tea-brew/v1/auth/account", headers={"Authorization": "Bearer " + vpn["token"]}, json={"confirmation": "DELETE"})
        assert reply.status_code == 401


@pytest.mark.asyncio
async def test_restore_cannot_reopen_deleted_guest_and_preserves_unrelated_balance(database, registry, monkeypatch):
    owner = "guest_" + "c" * 64
    survivor = "guest_" + "d" * 64
    await service.snapshot(database, owner)
    await service.snapshot(database, survivor)
    await database.brew_profiles.update_one({"_id": survivor}, {"$set": {"balance": 71}})
    before = await database.brew_profiles.find_one({"_id": owner})
    monkeypatch.setenv("TEAVPN_ERASURE_REGISTRY", str(registry.directory))
    reply = await auth.delete_account(database, {"sub": owner, "role": "brew_guest"})
    assert reply["restore_registry_recorded"] and reply["completion_deadline"] is None
    digest = registry.read()[1]
    # Simulate the account coming back from an older DB backup; ledger is external.
    await database.brew_profiles.replace_one({"_id": owner}, before)
    await database.privacy_restore_gate.delete_many({})
    with pytest.raises(ValueError, match="gate closed"):
        await check_restore_gate(database, registry, digest)
    with pytest.raises(ValueError, match="digest"):
        await suppress_restored_accounts(database, registry, "0" * 64)
    result = await suppress_restored_accounts(database, registry, digest)
    assert result["suppressed_identities"] == 1 and not result["all_data_erased"]
    assert (await database.brew_profiles.find_one({"_id": owner}))["deleted_at"]
    assert (await database.brew_profiles.find_one({"_id": survivor}))["balance"] == 71
    assert (await check_restore_gate(database, registry, digest))["restore_gate"] == "pass"
    await suppress_restored_accounts(database, registry, digest)  # replay is idempotent
    registry.record(["later-account"])
    with pytest.raises(ValueError, match="gate closed"):
        await check_restore_gate(database, registry, digest)


@pytest.mark.asyncio
async def test_registry_failure_does_not_report_success_or_erase_account(database, registry, monkeypatch):
    owner = "guest_" + "e" * 64
    await service.snapshot(database, owner)
    monkeypatch.setenv("TEAVPN_ERASURE_REGISTRY", str(registry.directory))
    (registry.directory / "key").chmod(0o644)
    with pytest.raises(ValueError):
        await auth.delete_account(database, {"sub": owner, "role": "brew_guest"})
    assert "deleted_at" not in await database.brew_profiles.find_one({"_id": owner})


@pytest.mark.asyncio
async def test_registered_restore_revokes_sessions_and_waits_for_apple_and_node_reconciliation(database, registry, monkeypatch):
    monkeypatch.setenv("TEAVPN_ERASURE_REGISTRY", str(registry.directory))
    monkeypatch.setenv("TEAVPN_IDENTITY_ENCRYPTION_KEY", Fernet.generate_key().decode())
    user = await auth.create_customer(database, "email:erasure@example.test", None,
        email="erasure@example.test", apple_sub="synthetic-apple",
        apple_refresh_encrypted=auth.cipher().encrypt(b"synthetic-refresh").decode())
    owner = user["id"]
    await service.snapshot(database, owner)
    original_user = await database.users.find_one({"id": owner})
    original_profile = await database.brew_profiles.find_one({"_id": owner})
    await database.xray_clients.insert_one({"id": "synthetic-client", "uuid": str(uuid.uuid4()), "user_id": owner, "status": "active"})
    await database.mobile_sessions.insert_one({"user_id": owner, "status": "active", "sid_hash": "synthetic-session"})
    await auth.delete_account(database, {"sub": owner, "role": "user", "iat": mobile.now().timestamp()})
    assert (await database.mobile_sessions.find_one({"user_id": owner}))["status"] == "revoked"
    assert (await database.xray_clients.find_one({"user_id": owner}))["status"] == "disabled"
    digest = registry.read()[1]
    await database.users.replace_one({"id": owner}, original_user)
    await database.brew_profiles.replace_one({"_id": owner}, original_profile)
    await suppress_restored_accounts(database, registry, digest)
    assert "email" not in await database.users.find_one({"id": owner})
    with pytest.raises(ValueError, match="reconciliation"):
        await check_restore_gate(database, registry, digest)
    revocations = []
    def fake_apple(path, payload):
        revocations.append(path)
        assert payload["token"] == "synthetic-refresh"
    monkeypatch.setattr(auth, "apple_request", fake_apple)
    await auth.revoke_pending(database)
    assert revocations == ["revoke"]
    await database.admin_jobs.update_one({"_id": "brew-account-delete:" + owner}, {"$set": {"status": "done"}})
    assert (await check_restore_gate(database, registry, digest))["restore_gate"] == "pass"


@pytest.mark.skipif(not URI, reason="Needs isolated Mongo replica set")
def test_history_manifest_rejects_stale_approval_and_never_mutates_profiles():
    assert urlsplit(URI).hostname in {"localhost", "127.0.0.1"}
    with MongoClient(URI) as client:
        db = client["teavpn_restore_" + uuid.uuid4().hex]
        try:
            protected = {"_id": "profile", "uuid": "synthetic-uuid", "status": "active", "balance": 123}
            db.xray_clients.insert_one(copy.deepcopy(protected))
            db.client_domains.insert_one({"_id": "history", "uid": "profile", "domain": "example.test"})
            manifest = plan(db)
            with pytest.raises(ValueError, match="approval"):
                apply(db, manifest)
            db.client_domains.insert_one({"_id": "new-history", "domain": "new.test"})
            with pytest.raises(ValueError, match="History changed"):
                apply(db, manifest, legal_hold_reviewed=True)
            assert db.client_domains.count_documents({}) == 2
            manifest = plan(db)
            result = apply(db, manifest, legal_hold_reviewed=True)
            assert result["removed"]["client_domains"] == 2
            assert db.xray_clients.find_one({"_id": "profile"}) == protected
            assert result["protected_unchanged"] and not result["files_and_backups_erased"]
        finally:
            client.drop_database(db.name)
