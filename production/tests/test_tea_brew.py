"""Economy/security tests against an isolated real Mongo replica set.

Run with TEAVPN_BREW_TEST_MONGO_URI pointing at a disposable local replica set.
Each test creates and drops its own random database, never the configured app DB.
"""
import asyncio
import copy
from datetime import datetime, timedelta, timezone
import json
import os
import secrets
from types import SimpleNamespace
import uuid
from urllib.parse import urlsplit

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, HTTPException
from motor.motor_asyncio import AsyncIOMotorClient
import pytest
import pytest_asyncio

from core import dependencies
from routes.tea_brew import router
from routes.tea_brew_console import console
from services import mobile_account as mobile
from services.tea_brew import service as game, auth, models, vpn, league, admin

URI = os.environ.get("TEAVPN_BREW_TEST_MONGO_URI")
pytestmark = pytest.mark.skipif(not URI, reason="Needs isolated Mongo replica set; see docs/TEA_BREW.md")
OWNER = "guest_" + "a" * 64
DEVICE = "synthetic-device"
ADMIN = {"sub": "synthetic-owner", "role": "superadmin"}


@pytest_asyncio.fixture
async def db(monkeypatch):
    if urlsplit(URI).hostname not in {"127.0.0.1", "localhost"}:
        raise ValueError("Tests require a disposable loopback Mongo replica set")
    client = AsyncIOMotorClient(URI, serverSelectionTimeoutMS=5000)
    database = client["teavpn_brew_test_" + uuid.uuid4().hex]
    clock = SimpleNamespace(value=datetime.now(timezone.utc))
    for module in (game, mobile, league, admin):
        monkeypatch.setattr(module, "now", lambda: clock.value)
    monkeypatch.setattr(dependencies, "_db", database)
    await game.ensure_indexes(database)
    await database.users.create_index("id", unique=True)
    await database.users.create_index("identity_key", unique=True, sparse=True)
    await mobile.ensure_indexes(database)
    await game.snapshot(database, OWNER)
    yield database, clock
    await client.drop_database(database.name)
    client.close()


async def batch(db, clock, count=8, *, tap=None, offsets=None, batch_id=None, event_ids=None):
    tap = tap or await game.tap_session(db, OWNER, DEVICE)
    created = datetime.fromisoformat(tap["server_time"])
    base = int((clock.value - created).total_seconds() * 1000)
    offsets = offsets or [base + i * 125 for i in range(count)]
    body = {"session_id": tap["session_id"], "batch_id": batch_id or str(uuid.uuid4()),
        "events": [{"id": (event_ids or [])[i] if event_ids else str(uuid.uuid4()), "offset_ms": ms} for i, ms in enumerate(offsets)]}
    clock.value = max(clock.value, created + timedelta(milliseconds=max(offsets)))
    return await game.taps(db, OWNER, DEVICE, body), body


async def brew(db, clock, count):
    total = 0
    while total < count:
        reply, _ = await batch(db, clock, min(8, count-total))
        total += reply["accepted"]
        clock.value += timedelta(milliseconds=125)
    return await game.snapshot(db, OWNER)


async def credit(db, seconds):
    async def operation(session):
        config, _ = await game.settings(db, session)
        profile = await game.lock_player(db, OWNER, session)
        await game.credit(db, profile, "test-credit:" + str(uuid.uuid4()), seconds, config, session)
        await game.persist(db, profile, session)
    return await game.transaction(db, operation)


def app():
    application = FastAPI()
    application.include_router(router, prefix="/api")
    application.include_router(console, prefix="/api")
    return application


@pytest.mark.asyncio
async def test_one_second_per_tap_and_server_owned_balance(db):
    database, clock = db
    reply, _ = await batch(database, clock, 1)
    assert reply["accepted"] == reply["credited_seconds"] == 1
    assert reply["state"]["balance_seconds"] == 1
    assert reply["state"]["tea_strength"] == pytest.approx(100 / 2700)
    assert await database.brew_ledger.count_documents({"kind": "taps"}) == 1


@pytest.mark.asyncio
async def test_full_daily_economy_and_duplicate_rewards(db):
    database, clock = db
    state = await brew(database, clock, 2700)
    assert state["balance_seconds"] == 2700
    assert state["daily_taps"] == 2700 and state["tea_strength"] == 100
    assert state["points"] == 750  # 300 base + 50 active + 100 full + 50/100/150 tasks
    clock.value += timedelta(seconds=1)
    reply, _ = await batch(database, clock, 1)
    assert reply["accepted"] == reply["credited_seconds"] == 0
    assert reply["state"]["points"] == 750


@pytest.mark.asyncio
async def test_sliding_window_rate_limit_not_per_batch(db):
    database, clock = db
    tap = await game.tap_session(database, OWNER, DEVICE)
    first, _ = await batch(database, clock, 8, tap=tap, offsets=[0]*8)
    second, _ = await batch(database, clock, 8, tap=tap, offsets=[0]*8)
    assert first["accepted"] == 8 and second["accepted"] == 0
    assert second["state"]["balance_seconds"] == 8


@pytest.mark.asyncio
async def test_replay_payload_mismatch_and_event_reuse(db):
    database, clock = db
    reply, body = await batch(database, clock, 8)
    replay = await game.taps(database, OWNER, DEVICE, body)
    assert replay == reply
    altered = copy.deepcopy(body); altered["events"][0]["offset_ms"] = 1
    with pytest.raises(HTTPException) as error:
        await game.taps(database, OWNER, DEVICE, altered)
    assert error.value.status_code == 409
    body["batch_id"] = str(uuid.uuid4())
    reused = await game.taps(database, OWNER, DEVICE, body)
    assert reused["accepted"] == 0 and reused["state"]["balance_seconds"] == 8


@pytest.mark.asyncio
async def test_real_concurrent_transactions_never_double_credit(db):
    database, clock = db
    _, body = await batch(database, clock, 8)
    before = await game.snapshot(database, OWNER)
    replies = await asyncio.gather(*(game.taps(database, OWNER, DEVICE, body) for _ in range(20)))
    after = await game.snapshot(database, OWNER)
    assert all(r == replies[0] for r in replies)
    assert before["balance_seconds"] == after["balance_seconds"] == 8


@pytest.mark.asyncio
async def test_concurrent_distinct_batches_share_rate_window(db):
    database, clock = db
    tap = await game.tap_session(database, OWNER, DEVICE)
    bodies = [{"session_id": tap["session_id"], "batch_id": str(uuid.uuid4()), "events": [
        {"id": str(uuid.uuid4()), "offset_ms": 0} for _ in range(8)]} for _ in range(8)]
    replies = await asyncio.gather(*(game.taps(database, OWNER, DEVICE, body) for body in bodies))
    assert sum(r["accepted"] for r in replies) == 8
    assert (await game.snapshot(database, OWNER))["balance_seconds"] == 8


@pytest.mark.asyncio
async def test_daily_moscow_reset_does_not_spend_existing_balance(db):
    database, clock = db
    clock.value = datetime(2026, 12, 4, 20, 59, 58, tzinfo=timezone.utc)
    await batch(database, clock, 1)
    clock.value = datetime(2026, 12, 4, 21, 0, 0, tzinfo=timezone.utc)
    state = await game.snapshot(database, OWNER)
    assert state["day"] == "2026-12-05" and state["daily_taps"] == 0 and state["balance_seconds"] == 1


@pytest.mark.asyncio
async def test_streak_reward_once_and_streak_crosses_month(db):
    database, clock = db
    for day in (datetime(2026, 11, 29, 10, tzinfo=timezone.utc), datetime(2026, 11, 30, 10, tzinfo=timezone.utc), datetime(2026, 12, 1, 10, tzinfo=timezone.utc)):
        clock.value = day
        await brew(database, clock, 270)
    state = await game.snapshot(database, OWNER)
    assert state["streak"] == state["best_streak"] == 3
    assert state["balance_seconds"] == 810 + 600
    await game.snapshot(database, OWNER)
    assert await database.brew_ledger.count_documents({"kind": "reward"}) == 1
    clock.value += timedelta(days=2)
    assert (await game.snapshot(database, OWNER))["streak"] == 0
    state = await brew(database, clock, 270)
    assert state["streak"] == 1 and state["best_streak"] == 3


@pytest.mark.asyncio
async def test_full_wallet_still_scores_and_zero_credit_cannot_be_replayed(db):
    database, clock = db
    await credit(database, 86400)
    reply, body = await batch(database, clock, 8)
    assert reply["accepted"] == 8 and reply["credited_seconds"] == 0
    assert reply["state"]["balance_seconds"] == 86400
    assert (await game.taps(database, OWNER, DEVICE, body)) == reply


@pytest.mark.asyncio
async def test_per_credit_expiry_and_fifo_spending(db):
    database, clock = db
    await credit(database, 100)
    clock.value += timedelta(days=1)
    await credit(database, 200)
    async def operation(session):
        profile = await game.lock_player(database, OWNER, session)
        await game.consume(database, profile, 120, "synthetic-use", session)
        await game.persist(database, profile, session)
    await game.transaction(database, operation)
    lots = await database.brew_lots.find({"owner": OWNER}).sort("expires_at", 1).to_list(2)
    assert [r["remaining"] for r in lots] == [0, 180]
    clock.value += timedelta(days=30)
    assert (await game.snapshot(database, OWNER))["balance_seconds"] == 0
    assert await database.brew_ledger.count_documents({"kind": "expired"}) == 1


@pytest.mark.asyncio
async def test_guest_auth_no_customer_authority_and_installation_id_not_secret(db):
    database, clock = db
    data = {"installation_id": str(uuid.uuid4()), "secret": secrets.token_urlsafe(32), "platform": "ios"}
    first = await auth.guest(database, data, "test-ip")
    again = await auth.guest(database, data, "test-ip")
    assert first["owner"] == again["owner"]
    other = await auth.guest(database, {**data, "secret": secrets.token_urlsafe(32)}, "test-ip")
    assert other["owner"] != first["owner"]
    with pytest.raises(HTTPException):
        dependencies.verify_jwt_token(first["token"])
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app()), base_url="https://test") as client:
        headers = {"Authorization": "Bearer " + first["token"]}
        response = await client.get("/api/tea-brew/v1/state", headers=headers)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        ticket=await client.post("/api/tea-brew/v1/vpn/token",headers=headers,json={})
        vpn_headers={"Authorization":"Bearer "+ticket.json()["token"]}
        forbidden=await client.get("/api/tea-brew/v1/state",headers=vpn_headers)
        assert forbidden.status_code == 401
        invalid = await client.post("/api/tea-brew/v1/vpn/config", headers=vpn_headers, json={"country": "NL"})
        assert invalid.status_code == 422


@pytest.mark.asyncio
async def test_guest_merge_transfers_once_and_invalidates_old_guest(db):
    database, clock = db
    await batch(database, clock, 8)
    user = "real-synthetic-user"
    assert (await game.merge_guest(database, OWNER, user))["merged"]
    assert (await game.merge_guest(database, OWNER, user))["merged"]
    state = await game.snapshot(database, user)
    assert state["balance_seconds"] == 8 and state["daily_taps"] == 8
    assert await database.brew_lots.count_documents({"owner": OWNER}) == 0
    with pytest.raises(HTTPException) as error:
        await game.snapshot(database, OWNER)
    assert error.value.status_code == 401


@pytest.mark.asyncio
async def test_future_taps_and_another_device_are_rejected(db):
    database, clock = db
    tap = await game.tap_session(database, OWNER, DEVICE)
    with pytest.raises(HTTPException) as error:
        await game.tap_session(database, OWNER, "another-device")
    assert error.value.status_code == 409
    body = {"session_id": tap["session_id"], "batch_id": str(uuid.uuid4()), "events": [{"id": str(uuid.uuid4()), "offset_ms": 60000}]}
    with pytest.raises(HTTPException) as error:
        await game.taps(database, OWNER, DEVICE, body)
    assert error.value.status_code == 422


@pytest.mark.asyncio
async def test_email_codes_have_committed_attempt_limit_and_pkce(db, monkeypatch):
    database, clock = db
    delivered = []
    async def send(email, code): delivered.append((email, code))
    monkeypatch.setattr(auth, "send_code", send)
    verifier = "v"*64
    challenge = await auth.email_start(database, auth.EmailStart(email="synthetic@example.com", installation_id=str(uuid.uuid4()),
        platform="ios", code_challenge=mobile.challenge(verifier)), "synthetic-ip")
    for _ in range(5):
        with pytest.raises(HTTPException):
            await auth.email_complete(database, auth.EmailComplete(request_id=challenge["request_id"], code_verifier=verifier, code="000000" if delivered[0][1] != "000000" else "111111"), "synthetic-ip")
    record = await database.brew_auth_requests.find_one({"_id": challenge["request_id"]})
    assert record["attempts"] == 5
    assert delivered[0][1] not in json.dumps(record, default=str)
    with pytest.raises(HTTPException):
        await auth.email_complete(database, auth.EmailComplete(request_id=challenge["request_id"], code_verifier=verifier, code=delivered[0][1]), "synthetic-ip")


@pytest.mark.asyncio
async def test_email_registration_and_single_use_session(db, monkeypatch):
    database, clock = db
    delivered = []
    async def send(email, code): delivered.append(code)
    monkeypatch.setattr(auth, "send_code", send)
    verifier = "v"*64
    challenge = await auth.email_start(database, auth.EmailStart(email="synthetic@example.com", installation_id=str(uuid.uuid4()),
        code_challenge=mobile.challenge(verifier)), "synthetic-ip")
    body = auth.EmailComplete(request_id=challenge["request_id"], code_verifier=verifier, code=delivered[0])
    result = await auth.email_complete(database, body, "synthetic-ip")
    assert result["user"]["email"] == "synthetic@example.com"
    assert dependencies.verify_jwt_token(result["token"])["mobile_sid"]
    with pytest.raises(HTTPException):
        await auth.email_complete(database, body, "synthetic-ip")


@pytest.mark.asyncio
async def test_failed_email_delivery_invalidates_the_challenge(db, monkeypatch):
    database, _ = db
    async def unavailable(email, code):
        raise HTTPException(503, 'Synthetic provider unavailable')
    monkeypatch.setattr(auth, 'send_code', unavailable)
    body = auth.EmailStart(email='delivery-failed@example.com', installation_id=str(uuid.uuid4()),
        code_challenge=mobile.challenge('v' * 64))
    with pytest.raises(HTTPException) as error:
        await auth.email_start(database, body, 'synthetic-ip')
    assert error.value.status_code == 503
    row = await database.brew_auth_requests.find_one({'email': 'delivery-failed@example.com'})
    assert row['status'] == 'delivery_failed' and 'proof' not in row
    assert await database.users.count_documents({'email': 'delivery-failed@example.com'}) == 0


@pytest.mark.asyncio
async def test_email_relogin_reuses_account_and_rejects_another_verifier(db, monkeypatch):
    database, _ = db
    codes = []
    async def send(email, code): codes.append(code)
    monkeypatch.setattr(auth, 'send_code', send)
    users = []
    for i in range(2):
        verifier = ('a' if i == 0 else 'b') * 64
        challenge = await auth.email_start(database, auth.EmailStart(email='same-owner@example.com',
            installation_id=str(uuid.uuid4()), platform='ios', code_challenge=mobile.challenge(verifier)), 'synthetic-ip')
        complete = dict(request_id=challenge['request_id'], code_verifier=verifier, code=codes[-1])
        with pytest.raises(HTTPException) as error:
            await auth.email_complete(database, auth.EmailComplete(**{**complete, 'code_verifier': 'c' * 64}), 'synthetic-ip')
        assert error.value.status_code == 401
        result = await auth.email_complete(database, auth.EmailComplete(**complete), 'synthetic-ip')
        users.append(result['user']['id'])
    assert users[0] == users[1]
    assert await database.users.count_documents({'email': 'same-owner@example.com'}) == 1


def apple_key(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(auth.JWKS, "get_signing_key_from_jwt", lambda _: SimpleNamespace(key=key.public_key()))
    return key


@pytest.mark.asyncio
async def test_apple_signature_nonce_audience_and_subject(db, monkeypatch):
    key = apple_key(monkeypatch)
    stamp = datetime.now(timezone.utc)
    claims = {"iss": "https://appleid.apple.com", "aud": "app.teavpn.ios", "sub": "synthetic.apple.subject", "nonce": "n"*43,
        "iat": stamp, "exp": stamp+timedelta(minutes=5)}
    token = jwt.encode(claims, key, algorithm="RS256", headers={"kid": "test"})
    assert auth.verify_apple(token, claims["nonce"])["sub"] == claims["sub"]
    for fields, nonce in [({"aud": "attacker.app"}, claims["nonce"]), ({}, "wrong"), ({"iss": "attacker"}, claims["nonce"])]:
        invalid = jwt.encode({**claims, **fields}, key, algorithm="RS256")
        with pytest.raises(HTTPException): auth.verify_apple(invalid, nonce)


async def provision_free(db, clock):
    secret = "synthetic-node-secret"
    await db.brew_nodes.insert_one({"_id": "kg-free-test", "country": "KG", "status": "active", "protocol_version": 1,
        "secret_hash": mobile.digest(secret), "last_seen_at": clock.value.isoformat(), "host": "kg.example.test", "server_name": "kg.example.test",
        "port_start": 20000, "port_end": 20010})
    config = models.Settings(new_connections=True, node_pool=["kg-free-test"]).model_dump()
    await db.brew_settings.insert_one({"_id": "current", "settings": config, "revision": 0})
    await credit(db, 100)
    payload = {"sub": OWNER, "device": DEVICE, "exp": (clock.value+timedelta(days=1)).timestamp()}
    assert (await vpn.config(db, payload, models.VPNRequest()))["pending"]
    row = await db.brew_leases.find_one({"owner": OWNER})
    return payload, row, secret


@pytest.mark.asyncio
async def test_free_lease_node_scoping_no_failed_connection_charge_and_one_device(db):
    database, clock = db
    payload, row, secret = await provision_free(database, clock)
    receipt = models.Receipt(lease_id=row["_id"], sequence=0, active_ms=0, bytes=0, state="ready")
    with pytest.raises(HTTPException):
        await vpn.node_sync(database, "kg-free-test", "wrong", models.NodeSync(receipts=[receipt]))
    await vpn.node_sync(database, "kg-free-test", secret, models.NodeSync(receipts=[receipt]))
    reply = await vpn.config(database, payload, models.VPNRequest())
    assert reply["country"] == "KG"
    assert reply["config"]["outbounds"][0]["settings"]["vnext"][0]["address"] == "kg.example.test"
    assert (await game.snapshot(database, OWNER))["balance_seconds"] == 100
    with pytest.raises(HTTPException) as error:
        await vpn.config(database, {**payload, "device": "other"}, models.VPNRequest())
    assert error.value.status_code == 409


@pytest.mark.asyncio
async def test_node_usage_is_idempotent_and_disconnect_stops_spending(db):
    database, clock = db
    payload, row, secret = await provision_free(database, clock)
    clock.value += timedelta(seconds=5)
    receipt = models.Receipt(lease_id=row["_id"], sequence=1, active_ms=4000, bytes=1024, state="active")
    await vpn.node_sync(database, "kg-free-test", secret, models.NodeSync(receipts=[receipt]))
    await vpn.node_sync(database, "kg-free-test", secret, models.NodeSync(receipts=[receipt]))
    assert (await game.snapshot(database, OWNER))["balance_seconds"] == 96
    await vpn.disconnect(database, OWNER)
    final = models.Receipt(lease_id=row["_id"], sequence=2, active_ms=4000, bytes=1024, state="closed")
    await vpn.node_sync(database, "kg-free-test", secret, models.NodeSync(receipts=[final]))
    clock.value += timedelta(seconds=20)
    assert (await game.snapshot(database, OWNER))["balance_seconds"] == 96


@pytest.mark.asyncio
async def test_unavailable_kg_never_falls_back_and_emergency_stop(db):
    database, clock = db
    await credit(database, 100)
    payload = {"sub": OWNER, "device": DEVICE, "exp": (clock.value+timedelta(days=1)).timestamp()}
    with pytest.raises(HTTPException) as error:
        await vpn.config(database, payload, models.VPNRequest())
    assert error.value.status_code == 503
    await database.brew_settings.insert_one({"_id": "current", "settings": models.Settings(new_connections=True, node_pool=["missing-kg"]).model_dump()})
    with pytest.raises(HTTPException) as error:
        await vpn.config(database, payload, models.VPNRequest())
    assert error.value.status_code == 503
    assert await database.brew_leases.count_documents({}) == 0


@pytest.mark.asyncio
async def test_balance_zero_closes_node_lease(db):
    database, clock = db
    payload, row, secret = await provision_free(database, clock)
    async def reduce(session):
        profile = await game.lock_player(database, OWNER, session)
        await game.consume(database, profile, 99, "synthetic-spend", session)
        await game.persist(database, profile, session)
    await game.transaction(database, reduce)
    clock.value += timedelta(seconds=2)
    result = await vpn.node_sync(database, "kg-free-test", secret, models.NodeSync(receipts=[
        models.Receipt(lease_id=row["_id"], sequence=1, active_ms=1000, bytes=100, state="active")]))
    assert result["grants"][0]["status"] == "closing"
    assert (await game.snapshot(database, OWNER))["balance_seconds"] == 0


@pytest.mark.asyncio
async def test_league_rules_not_published_by_default(db):
    database, clock = db
    result = await league.current(database, OWNER)
    assert result["enabled"] is False and "prizes" not in result
    with pytest.raises(ValueError):
        models.Settings(league_enabled=True)


@pytest.mark.asyncio
async def test_season_deterministic_ties_review_and_approval(db):
    database, clock = db
    clock.value = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
    config = models.Settings(rules_approved=True, league_enabled=True, official_rules="Synthetic owner-approved rules for an isolated test. "*5).model_dump()
    await database.brew_settings.insert_one({"_id": "current", "settings": config})
    await league.season(database, "2026-11", config)
    for owner, active in [("participant-a", 2), ("participant-b", 3)]:
        await game.snapshot(database, owner)
        await database.brew_scores.insert_one({"_id": "2026-11:"+owner, "season": "2026-11", "owner": owner,
            "status": "eligible", "points": 100, "active_days": active, "full_cups": 1, "reached_at": clock.value.isoformat()})
    await league.review(database, "2026-11", ADMIN, models.SeasonAction(action="review", reason="Synthetic review"), str(uuid.uuid4()))
    await league.review(database, "2026-11", ADMIN, models.SeasonAction(action="approve", reason="Synthetic approval"), str(uuid.uuid4()))
    row = await database.brew_seasons.find_one({"_id": "2026-11"})
    participant=await database.brew_profiles.find_one({"_id":"participant-b"})
    assert row["status"] == "approved" and row["winners"][0]["participant"] == participant["public_id"]
    assert "owner" not in row["winners"][0]
    assert "TEA LEGEND" in (await game.snapshot(database, "participant-b"))["cups"]


@pytest.mark.asyncio
async def test_admin_requires_owner_and_settings_compare_revision(db):
    database, clock = db
    body = models.SettingsChange(settings=models.Settings(), reason="Synthetic update", revision=0)
    with pytest.raises(HTTPException) as error:
        await admin.save_settings(database, {"sub": "support", "role": "support"}, body, str(uuid.uuid4()))
    assert error.value.status_code == 403
    key = str(uuid.uuid4())
    first = await admin.save_settings(database, ADMIN, body, key)
    assert await admin.save_settings(database, ADMIN, body, key) == first
    with pytest.raises(HTTPException) as error:
        await admin.save_settings(database, ADMIN, body, str(uuid.uuid4()))
    assert error.value.status_code == 409


@pytest.mark.asyncio
async def test_guest_merge_after_empty_signed_calendar_visit(db):
    database, clock = db
    await batch(database, clock, 8)
    await game.snapshot(database, "signed-empty-user")
    await game.merge_guest(database, OWNER, "signed-empty-user")
    assert (await game.snapshot(database, "signed-empty-user"))["daily_taps"] == 8


@pytest.mark.asyncio
async def test_guest_merge_cannot_duplicate_an_unacknowledged_vpn_lease(db):
    database, clock = db
    await provision_free(database, clock)
    with pytest.raises(HTTPException) as error:
        await game.merge_guest(database, OWNER, "signed-empty-user")
    assert error.value.status_code == 409
    assert (await game.snapshot(database, OWNER))["balance_seconds"] == 100


@pytest.mark.asyncio
async def test_guest_merge_preserves_both_progress_when_existing_account_is_not_empty(db):
    database, clock = db
    await batch(database, clock, 8)
    await database.brew_profiles.insert_one({"_id": "existing-user", "balance": 500, "streak": 0, "best_streak": 0,
        "cups": ["TEA BASIC"], "selected_cup": "TEA BASIC", "nickname": "Existing"})
    assert (await game.merge_guest(database, OWNER, "existing-user"))["merged"]
    assert (await game.merge_guest(database, OWNER, "existing-user"))["merged"]
    assert (await game.snapshot(database, "existing-user"))["balance_seconds"] == 508
    assert (await database.brew_profiles.find_one({"_id": OWNER}))["balance"] == 0


@pytest.mark.asyncio
async def test_short_lease_expiry_cannot_be_extended_by_hiding_receipt(db):
    database, clock = db
    payload, row, secret = await provision_free(database, clock)
    clock.value += timedelta(seconds=31)
    assert (await vpn.config(database, payload, models.VPNRequest()))["pending"]
    current = await database.brew_leases.find_one({"_id": row["_id"]})
    assert current["expires_at"] == row["expires_at"] and current["status"] == "closing"
    assert await database.brew_leases.count_documents({"owner": OWNER}) == 1


@pytest.mark.asyncio
async def test_traffic_ceiling_closes_lease_without_foreign_fallback(db):
    database, clock = db
    payload, row, secret = await provision_free(database, clock)
    result = await vpn.node_sync(database, "kg-free-test", secret, models.NodeSync(receipts=[models.Receipt(
        lease_id=row["_id"], sequence=0, active_ms=0, bytes=5*1024**3, state="active")]))
    assert result["grants"][0]["status"] == "closing"
    with pytest.raises(HTTPException) as error:
        await vpn.config(database, payload, models.VPNRequest())
    assert error.value.status_code == 403


@pytest.mark.asyncio
async def test_paid_subscription_uses_existing_config_and_does_not_spend_wallet(db, monkeypatch):
    database, clock = db
    await credit(database, 100)
    async def has_paid(*_): return True
    expected = {"country": "KG", "config": {"synthetic_paid": True}}
    async def existing(*_): return expected
    monkeypatch.setattr(vpn, "paid", has_paid)
    monkeypatch.setattr(mobile, "vpn_config", existing)
    result = await vpn.config(database, {"sub": OWNER}, models.VPNRequest())
    assert result == expected and await database.brew_leases.count_documents({}) == 0
    assert (await game.snapshot(database, OWNER))["balance_seconds"] == 100


@pytest.mark.asyncio
async def test_purchase_during_free_connection_stops_free_debits(db, monkeypatch):
    database, clock = db
    payload, row, secret = await provision_free(database, clock)
    clock.value += timedelta(seconds=3)
    async def has_paid(*_): return True
    monkeypatch.setattr(vpn, "paid", has_paid)
    result = await vpn.node_sync(database, "kg-free-test", secret, models.NodeSync(receipts=[models.Receipt(
        lease_id=row["_id"], sequence=1, active_ms=2000, bytes=500, state="active")]))
    assert result["grants"][0]["status"] == "closing"
    assert (await game.snapshot(database, OWNER))["balance_seconds"] == 100


@pytest.mark.asyncio
async def test_apple_code_exchange_single_use_and_no_email_auto_link(db, monkeypatch):
    from cryptography.fernet import Fernet
    database, clock = db
    key = apple_key(monkeypatch)
    monkeypatch.setattr(auth, "apple_configured", lambda: True)
    monkeypatch.setattr(auth, "cipher", lambda: Fernet(Fernet.generate_key()))
    verifier = "v"*64
    challenge = await auth.apple_start(database, auth.AppleStart(installation_id=str(uuid.uuid4()), platform="ios",
        code_challenge=mobile.challenge(verifier)), "synthetic-ip")
    claims = {"iss": "https://appleid.apple.com", "aud": "app.teavpn.ios", "sub": "synthetic-apple-user",
        "nonce": challenge["nonce"], "iat": clock.value, "exp": clock.value+timedelta(minutes=5),
        "email": "synthetic-apple@example.com", "email_verified": True}
    token = jwt.encode(claims, key, algorithm="RS256")
    monkeypatch.setattr(auth, "apple_request", lambda *_: {"id_token": token, "refresh_token": "synthetic-refresh"})
    body = auth.AppleComplete(request_id=challenge["request_id"], code_verifier=verifier, identity_token=token, authorization_code="synthetic-authorization-code")
    result = await auth.apple_complete(database, body, "synthetic-ip")
    user = await database.users.find_one({"id": result["user"]["id"]})
    assert user["apple_sub"] == claims["sub"] and user["apple_refresh_encrypted"] != "synthetic-refresh"
    with pytest.raises(HTTPException): await auth.apple_complete(database, body, "synthetic-ip")


@pytest.fixture
def native_apple(monkeypatch):
    from cryptography.fernet import Fernet
    key = apple_key(monkeypatch)
    crypt = Fernet(Fernet.generate_key())
    monkeypatch.setattr(auth, "apple_configured", lambda: True)
    monkeypatch.setattr(auth, "cipher", lambda: crypt)
    async def request(database, clock, subject, *, owner=None, email=None, exchange_subject=None):
        verifier = "v" * 64
        start = await auth.apple_start(database, auth.AppleStart(installation_id=str(uuid.uuid4()), platform="ios",
            code_challenge=mobile.challenge(verifier)), "synthetic-ip", owner=owner)
        claims = {"iss": "https://appleid.apple.com", "aud": auth.APPLE_CLIENT_ID, "sub": subject,
            "nonce": start["nonce"], "iat": clock.value, "exp": clock.value + timedelta(minutes=5)}
        if email:
            claims.update(email=email, email_verified="true", is_private_email="true")
        token = jwt.encode(claims, key, algorithm="RS256")
        exchanged = jwt.encode({**claims, "sub": exchange_subject or subject}, key, algorithm="RS256")
        refresh = "synthetic-refresh-" + str(uuid.uuid4())
        monkeypatch.setattr(auth, "apple_request", lambda *_: {"id_token": exchanged, "refresh_token": refresh})
        body = auth.AppleComplete(request_id=start["request_id"], code_verifier=verifier, identity_token=token,
                                 authorization_code="synthetic-authorization-code")
        return body, refresh
    return request, crypt


@pytest.mark.asyncio
async def test_hide_my_email_and_repeat_login_without_email_use_same_account(db, native_apple):
    database, clock = db
    request, crypt = native_apple
    body, first_refresh = await request(database, clock, "relay-user", email="synthetic@privaterelay.appleid.com")
    first = await auth.apple_complete(database, body, "synthetic-ip")
    user = await database.users.find_one({"id": first["user"]["id"]})
    assert user["email"] == "synthetic@privaterelay.appleid.com" and user["email_verified"]
    assert crypt.decrypt(user["apple_refresh_encrypted"].encode()).decode() == first_refresh
    body, next_refresh = await request(database, clock, "relay-user")
    again = await auth.apple_complete(database, body, "synthetic-ip")
    assert again["user"]["id"] == first["user"]["id"]
    assert await database.users.count_documents({"apple_sub": "relay-user"}) == 1
    user = await database.users.find_one({"id": first["user"]["id"]})
    assert user["email"] == "synthetic@privaterelay.appleid.com"
    assert crypt.decrypt(user["apple_refresh_encrypted"].encode()).decode() == next_refresh


@pytest.mark.asyncio
async def test_apple_email_conflict_requires_explicit_owner_link(db, native_apple):
    database, clock = db
    request, _ = native_apple
    existing = await auth.create_customer(database, "email:existing@example.com", None, email="existing@example.com")
    body, _ = await request(database, clock, "link-apple", email="existing@example.com")
    with pytest.raises(HTTPException) as error:
        await auth.apple_complete(database, body, "synthetic-ip")
    assert error.value.status_code == 409 and await database.users.count_documents({"apple_sub": "link-apple"}) == 0
    body, _ = await request(database, clock, "link-apple", owner=existing["id"], email="existing@example.com")
    with pytest.raises(HTTPException) as error:
        await auth.apple_complete(database, body, "synthetic-ip")
    assert error.value.status_code == 401  # An anonymous completion cannot use an owner's challenge.
    linked = await auth.apple_complete(database, body, "synthetic-ip", owner=existing["id"])
    assert linked["user"]["id"] == existing["id"]
    other = await auth.create_customer(database, "email:other@example.com", None, email="other@example.com")
    body, _ = await request(database, clock, "link-apple", owner=other["id"])
    with pytest.raises(HTTPException) as error:
        await auth.apple_complete(database, body, "synthetic-ip", owner=other["id"])
    assert error.value.status_code == 409
    body, _ = await request(database, clock, "another-apple", owner=existing["id"])
    with pytest.raises(HTTPException) as error:
        await auth.apple_complete(database, body, "synthetic-ip", owner=existing["id"])
    assert error.value.status_code == 409


@pytest.mark.asyncio
async def test_apple_code_subject_and_pkce_must_match_before_creating_session(db, native_apple):
    database, clock = db
    request, _ = native_apple
    body, _ = await request(database, clock, "original-apple", exchange_subject="other-apple")
    with pytest.raises(HTTPException) as error:
        await auth.apple_complete(database, body, "synthetic-ip")
    assert error.value.status_code == 401
    wrong = body.model_copy(update={"code_verifier": "x" * 64})
    with pytest.raises(HTTPException) as error:
        await auth.apple_complete(database, wrong, "synthetic-ip")
    assert error.value.status_code == 401
    assert await database.mobile_sessions.count_documents({}) == 0
    assert await database.users.count_documents({}) == 0


@pytest.mark.asyncio
async def test_apple_revocation_retries_then_erases_token_and_is_idempotent(db, native_apple, monkeypatch):
    database, _ = db
    _, crypt = native_apple
    await database.brew_identity_revocations.insert_one({"_id": "synthetic-delete", "status": "pending",
        "refresh_encrypted": crypt.encrypt(b"synthetic-refresh").decode()})
    def unavailable(*_): raise RuntimeError("synthetic outage")
    monkeypatch.setattr(auth, "apple_request", unavailable)
    await auth.revoke_pending(database)
    row = await database.brew_identity_revocations.find_one({"_id": "synthetic-delete"})
    assert row["status"] == "pending" and "refresh_encrypted" in row
    calls = []
    monkeypatch.setattr(auth, "apple_request", lambda path, fields: calls.append((path, fields)))
    await auth.revoke_pending(database)
    await auth.revoke_pending(database)
    row = await database.brew_identity_revocations.find_one({"_id": "synthetic-delete"})
    assert row["status"] == "revoked" and "refresh_encrypted" not in row
    assert len(calls) == 1 and calls[0] == ("revoke", {"token": "synthetic-refresh", "token_type_hint": "refresh_token"})


@pytest.mark.asyncio
async def test_telegram_can_register_only_after_signed_explicit_consent(db, monkeypatch):
    import hashlib
    import hmac
    from urllib.parse import urlencode
    database, clock = db
    async def metadata(): return {"id": 777, "username": "TeaVPNTestBot", "has_main_web_app": True}
    monkeypatch.setattr(mobile, "bot_metadata", metadata)
    verifier="v"*64
    start = await mobile.telegram_start(database, {"installation_id":str(uuid.uuid4()),"code_challenge":mobile.challenge(verifier),
        "platform":"ios","allow_registration":True}, "synthetic-ip")
    assert await database.users.count_documents({}) == 0
    values = {"auth_date":str(int(clock.value.timestamp())),"query_id":"test-query", "user":json.dumps({"id":445566,"first_name":"Synthetic"}),
        "start_param":"mobile_"+start["request_id"]}
    key=hmac.new(b"WebAppData",mobile._bot_token().encode(),hashlib.sha256).digest()
    values["hash"]=hmac.new(key,"\n".join(f"{k}={values[k]}" for k in sorted(values)).encode(),hashlib.sha256).hexdigest()
    await mobile.telegram_confirm(database, {"request_id":start["request_id"],"init_data":urlencode(values),"user_code":start["user_code"],"consent":True}, "synthetic-ip")
    result=await mobile.telegram_poll(database, {"request_id":start["request_id"],"device_code":start["device_code"],"code_verifier":verifier}, "synthetic-ip")
    assert result["status"] == "approved" and await database.users.count_documents({"telegram_id":"445566"}) == 1


@pytest.mark.asyncio
async def test_account_deletion_revokes_sessions_erases_login_and_queues_apple_revocation(db, monkeypatch):
    from cryptography.fernet import Fernet
    database, clock = db
    crypt=Fernet(Fernet.generate_key())
    monkeypatch.setattr(auth,"cipher",lambda:crypt)
    user=await auth.create_customer(database,"apple:delete-test",None,apple_sub="delete-test",email="delete@example.com",
        apple_refresh_encrypted=crypt.encrypt(b"synthetic-refresh").decode())
    info={"installation_id":str(uuid.uuid4()),"platform":"ios","device_name":"Synthetic"}
    result=await mobile.transaction(database,lambda session:mobile.new_session(database,user,info,session))
    payload=dependencies.verify_jwt_token(result["token"])
    for collection in ("brew_events", "brew_batches", "brew_tap_sessions", "brew_days",
                       "brew_risks", "brew_notifications", "brew_awards"):
        await database[collection].insert_one({"_id": "delete-owned", "owner": user["id"]})
        await database[collection].insert_one({"_id": "retain-other", "owner": "another-user"})
    await database.brew_profiles.update_one({"_id": user["id"]}, {"$set": {
        "signup_network": "synthetic-network", "devices": ["synthetic-installation"],
        "recent_taps": [1], "tap_intervals": [125], "risk": 10}})
    await database.brew_prize_claims.insert_one({"_id": "delete-contact", "owner": user["id"],
        "contact_encrypted": "synthetic-encrypted-contact", "tracking_encrypted": "synthetic-shipment", "status": "pending"})
    assert (await auth.delete_account(database,payload))["deleted"]
    row=await database.users.find_one({"id":user["id"]})
    assert row["status"] == "deleted" and "email" not in row and "apple_refresh_encrypted" not in row
    assert (await database.mobile_sessions.find_one({"id":result["device_id"]}))["status"] == "revoked"
    for collection in ("brew_events", "brew_batches", "brew_tap_sessions", "brew_days",
                       "brew_risks", "brew_notifications", "brew_awards"):
        assert await database[collection].count_documents({"owner": user["id"]}) == 0
        assert await database[collection].count_documents({"owner": "another-user"}) == 1
    erased = await database.brew_profiles.find_one({"_id": user["id"]})
    assert "signup_network" not in erased and erased["devices"] == [] and erased["tap_intervals"] == []
    claim = await database.brew_prize_claims.find_one({"_id": "delete-contact"})
    assert "contact_encrypted" not in claim and "tracking_encrypted" not in claim
    revoked=[]
    monkeypatch.setattr(auth,"apple_request",lambda path,fields:revoked.append((path,fields)))
    await auth.revoke_pending(database)
    assert revoked[0][0] == "revoke" and revoked[0][1]["token"] == "synthetic-refresh"


@pytest.mark.asyncio
async def test_deletion_covers_linked_alias_and_merged_guest_without_touching_other_accounts(db):
    database, clock = db
    user = await auth.create_customer(database, "email:delete-linked", None, email="linked@example.test")
    alias = await auth.create_customer(database, "email:delete-alias", None, email="alias@example.test")
    await game.snapshot(database, alias["id"])
    await database.users.update_one({"id": alias["id"]}, {"$set": {"canonical_user_id": user["id"]}})
    guest = "guest_merged_delete"
    await database.brew_profiles.insert_one({"_id": guest, "merged_into": alias["id"], "public_id": "old-guest",
        "balance": 0, "devices": ["old-device"], "signup_network": "old-network"})
    await database.brew_profiles.update_one({"_id": alias["id"]}, {"$set": {
        "balance": 8, "devices": ["old-alias-device"], "public_id": "old-alias"}})
    owned = [user["id"], alias["id"], guest]
    for identity in [*owned, "unrelated"]:
        await database.brew_batches.insert_one({"_id": identity, "owner": identity})
        await database.brew_leases.insert_one({"_id": identity, "owner": identity, "status": "active"})
        await database.brew_lots.insert_one({"_id": identity, "owner": identity, "remaining": 8})
        await database.brew_scores.insert_one({"_id": identity, "owner": identity, "status": "active"})
    await database.brew_seasons.insert_one({"_id": "delete-season", "revision": 1, "winners": [
        {"participant": "old-guest", "nickname": "private"},
        {"participant": "old-alias", "nickname": "private"},
        {"participant": "unrelated", "nickname": "keep"}]})
    assert (await auth.delete_account(database, {"sub": user["id"], "iat": clock.value.timestamp()}))["deleted"]
    assert await database.brew_batches.count_documents({"owner": {"$in": owned}}) == 0
    assert await database.brew_batches.count_documents({"owner": "unrelated"}) == 1
    for identity in owned:
        assert (await database.brew_leases.find_one({"_id": identity}))["status"] == "closing"
        assert (await database.brew_lots.find_one({"_id": identity}))["remaining"] == 0
        assert (await database.brew_scores.find_one({"_id": identity}))["status"] == "disqualified"
        row = await database.brew_profiles.find_one({"_id": identity})
        assert row["balance"] == 0 and row["devices"] == [] and "signup_network" not in row
    assert (await database.brew_leases.find_one({"_id": "unrelated"}))["status"] == "active"
    assert (await database.brew_lots.find_one({"_id": "unrelated"}))["remaining"] == 8
    assert (await database.brew_ledger.find_one({"_id": "deleted:"+alias["id"]}))["seconds"] == -8
    winners = (await database.brew_seasons.find_one({"_id": "delete-season"}))["winners"]
    assert winners[-1]["nickname"] == "keep" and all(row["nickname"] != "private" for row in winners)


@pytest.mark.asyncio
async def test_referral_uses_existing_invitation_once_and_caps_five_per_season(db):
    database, clock = db
    inviter="synthetic-inviter"
    for i in range(7):
        owner="synthetic-invitee-"+str(i)
        await database.users.insert_one({"id":owner,"status":"active","invited_by_id":inviter})
        await database.invitations.insert_one({"inviter_id":inviter,"invitee_id":owner,"status":"accepted"})
        await game.snapshot(database,owner)
        for day in ("2026-11-01","2026-11-02","2026-11-03"):
            await database.brew_days.insert_one({"owner":owner,"day":day,"active":True})
    await league.referral_rewards(database)
    await league.referral_rewards(database)
    assert await database.brew_awards.count_documents({"source":"referral"}) == 5
    assert (await game.snapshot(database,inviter))["points"] == 2500


@pytest.mark.asyncio
async def test_validation_never_echoes_auth_secrets(db):
    database, clock=db
    secret="SYNTHETIC-SENSITIVE-CREDENTIAL"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app()),base_url="https://test") as client:
        response=await client.post("/api/tea-brew/v1/auth/apple/complete",json={"identity_token":secret,"authorization_code":secret})
    assert response.status_code == 422 and secret not in response.text


@pytest.mark.asyncio
async def test_free_lease_only_accepts_receipts_from_its_own_node(db):
    database,clock=db
    payload,row,secret=await provision_free(database,clock)
    await database.brew_nodes.insert_one({"_id":"kg-other","country":"KG","status":"active","secret_hash":mobile.digest("other-secret")})
    with pytest.raises(HTTPException) as error:
        await vpn.node_sync(database,"kg-other","other-secret",models.NodeSync(receipts=[models.Receipt(
            lease_id=row["_id"],sequence=1,active_ms=0,bytes=0,state="closed")]))
    assert error.value.status_code == 404


@pytest.mark.asyncio
async def test_calendar_returns_strength_points_rewards_and_month_scope(db):
    database,clock=db
    await brew(database,clock,270)
    month=game.game_day(clock.value,models.Settings().model_dump())[:7]
    result=await game.calendar(database,OWNER,month)
    day=result["days"][0]
    assert day["tea_strength"] == 10 and day["points"] == 130
    assert day["task_history"][0]["title"] == "Первый глоток"
    past=await game.calendar(database,OWNER,"2020-01")
    assert past["days"] == [] and past["rewards"] == []


@pytest.mark.asyncio
async def test_ninety_day_status_does_not_unlock_winners_cup(db):
    database,clock=db
    yesterday=(clock.value.astimezone(game.MSK)-timedelta(days=1)).date().isoformat()
    await database.brew_profiles.update_one({"_id":OWNER},{"$set":{"streak":89,"best_streak":89,"last_active_day":yesterday,"streak_anchor":"synthetic-anchor"}})
    state=await brew(database,clock,270)
    assert state["streak"] == 90 and state["balance_seconds"] == 86400
    assert "TEA LEGEND" in state["badges"] and "TEA LEGEND" not in state["cups"]


@pytest.mark.asyncio
async def test_sealed_season_cannot_receive_late_or_replayed_points(db):
    database,clock=db
    await database.brew_seasons.insert_one({"_id":"2026-01","status":"approved"})
    async def operation(session):
        profile=await game.lock_player(database,OWNER,session)
        config,_=await game.settings(database,session)
        await game.award_points(database,profile,"synthetic-late",50,config,session,target_season="2026-01")
    await game.transaction(database,operation)
    assert await database.brew_scores.count_documents({"season":"2026-01"}) == 0
    row=await database.brew_awards.find_one({"_id":"synthetic-late"})
    assert row["sealed"] and row["points"] == 0 and row["requested_points"] == 50


@pytest.mark.asyncio
async def test_guest_winner_claim_follows_account_binding_and_public_identity_stays_stable(db):
    database,clock=db
    before=await database.brew_profiles.find_one({"_id":OWNER})
    await database.brew_prize_claims.insert_one({"_id":"synthetic-prize","owner":OWNER,"status":"awaiting_claim"})
    await game.merge_guest(database,OWNER,"signed-winner")
    claim=await database.brew_prize_claims.find_one({"_id":"synthetic-prize"})
    after=await database.brew_profiles.find_one({"_id":"signed-winner"})
    assert claim["owner"] == "signed-winner" and before["public_id"] == after["public_id"]


@pytest.mark.asyncio
async def test_shared_network_is_only_a_signal_and_never_automatically_blocks_play(db):
    database,clock=db
    for i in range(5):
        owner="guest_network_"+str(i)
        await game.snapshot(database,owner)
        await game.assess_signup_network(database,owner,"synthetic-network-group")
    profile=await database.brew_profiles.find_one({"_id":"guest_network_4"})
    assert profile["risk"] == 10 and profile.get("moderation") is None
    assert (await game.snapshot(database,"guest_network_4"))["enabled"]


@pytest.mark.asyncio
async def test_zero_point_task_does_not_change_ranking_tiebreak_time(db):
    database,clock=db
    async def award(identity,points):
        async def operation(session):
            profile=await game.lock_player(database,OWNER,session)
            config,_=await game.settings(database,session)
            await game.award_points(database,profile,identity,points,config,session)
        await game.transaction(database,operation)
    await award("synthetic-points",10)
    before=await database.brew_scores.find_one({"owner":OWNER})
    clock.value+=timedelta(seconds=30)
    await award("synthetic-zero-task",0)
    after=await database.brew_scores.find_one({"owner":OWNER})
    assert before["reached_at"] == after["reached_at"] and after["points"] == 10


@pytest.mark.asyncio
async def test_referral_accepts_existing_multiuse_invitation_receipt(db):
    database,clock=db
    inviter,friend="synthetic-multi-inviter","synthetic-multi-friend"
    await database.users.insert_one({"id":friend,"status":"active","invited_by_id":inviter})
    await game.snapshot(database,friend)
    await database.invitations.insert_one({"creator_id":inviter,"status":"pending","max_uses":10,
        "used_by":[{"user_id":friend,"used_at":clock.value.isoformat()}]})
    for day in ("2026-11-01","2026-11-02","2026-11-03"):
        await database.brew_days.insert_one({"owner":friend,"day":day,"active":True})
    await league.referral_rewards(database)
    await league.referral_rewards(database)
    assert (await game.snapshot(database,inviter))["points"] == 500


@pytest.mark.asyncio
async def test_reminders_are_opt_in_and_idempotent(db):
    from services.tea_brew.worker import reminders
    database,clock=db
    clock.value=clock.value.astimezone(game.MSK).replace(hour=19).astimezone(timezone.utc)
    yesterday=(clock.value.astimezone(game.MSK)-timedelta(days=1)).date().isoformat()
    await database.brew_profiles.update_one({"_id":OWNER},{"$set":{"streak":6,"last_active_day":yesterday}})
    await reminders(database)
    assert await database.brew_notifications.count_documents({"owner":OWNER}) == 0
    await database.brew_profiles.update_one({"_id":OWNER},{"$set":{"marketing_notifications":True}})
    await reminders(database)
    await reminders(database)
    assert await database.brew_notifications.count_documents({"owner":OWNER}) == 3
    await database.brew_profiles.update_one({"_id":OWNER},{"$set":{"marketing_notifications":False}})
    clock.value+=timedelta(hours=1)
    await reminders(database)
    assert await database.brew_notifications.count_documents({"owner":OWNER}) == 3


@pytest.mark.asyncio
async def test_hardware_prize_preserves_delivery_and_subscription_independently(db,monkeypatch):
    from cryptography.fernet import Fernet
    database,clock=db
    monkeypatch.setenv("TEAVPN_IDENTITY_ENCRYPTION_KEY",Fernet.generate_key().decode())
    identity="synthetic-bundle-prize"
    await database.brew_prize_claims.insert_one({"_id":identity,"owner":OWNER,"status":"claimed",
        "prize":{"product":"TEAVPN_ULTRA","months":3,"title":"Synthetic router bundle","place":1}})
    async def change(status,**details):
        return await league.fulfill(database,identity,ADMIN,models.Fulfillment(status=status,reason="Synthetic fulfillment",**details),str(uuid.uuid4()))
    await change("verified")
    with pytest.raises(HTTPException):
        await change("subscription_activated",entitlement_id="missing-real-profile")
    await database.xray_clients.insert_one({"id":"synthetic-real-profile","user_id":OWNER})
    async def allowed(*args,**kwargs):return True
    monkeypatch.setattr(mobile,"allowed_profile",allowed)
    await change("subscription_activated",entitlement_id="synthetic-real-profile")
    activated=await database.brew_prize_claims.find_one({"_id":identity})
    assert activated["status"] == "verified" and activated["subscription_activated_at"]
    await change("shipping",tracking="synthetic-shipment")
    await change("delivered")
    delivered=await database.brew_prize_claims.find_one({"_id":identity})
    assert delivered["status"] == "delivered" and delivered["entitlement_id"] == "synthetic-real-profile"
    assert auth.cipher().decrypt(delivered["tracking_encrypted"].encode()).decode() == "synthetic-shipment"
    with pytest.raises(HTTPException):
        await change("subscription_activated",entitlement_id="synthetic-real-profile")


@pytest.mark.asyncio
async def test_guest_http_deletion_erases_game_data_and_revokes_old_credentials(db):
    database, clock = db
    info = {"installation_id": str(uuid.uuid4()), "platform": "ios", "device_name": "Deletion fixture",
            "secret": secrets.token_urlsafe(32)}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app()), base_url="http://local.invalid") as http:
        created = await http.post("/api/tea-brew/v1/auth/guest", json=info)
        assert created.status_code == 200
        guest = created.json(); headers = {"Authorization": "Bearer " + guest["token"]}
        claims = auth.guest_payload(guest["token"])
        vpn_headers = {"Authorization": "Bearer " + auth.vpn_token(claims)["token"]}
        for collection in ("brew_events", "brew_batches", "brew_tap_sessions", "brew_days", "brew_risks", "brew_notifications", "brew_awards"):
            await database[collection].insert_one({"_id": "guest-owned", "owner": guest["owner"]})
            await database[collection].insert_one({"_id": "unrelated", "owner": "other"})
        # An acknowledgement is still mandatory, and guests cannot use customer APIs.
        assert (await http.request("DELETE", "/api/tea-brew/v1/auth/account", headers=headers, json={"confirmation": "NO"})).status_code == 422
        assert (await http.request("DELETE", "/api/tea-brew/v1/auth/account", headers=vpn_headers, json={"confirmation": "DELETE"})).status_code in (401, 403)
        removed = await http.request("DELETE", "/api/tea-brew/v1/auth/account", headers=headers, json={"confirmation": "DELETE"})
        assert removed.status_code == 200 and removed.json()["deleted"] is True
        assert (await http.get("/api/tea-brew/v1/state", headers=headers)).status_code == 401
        assert (await http.post("/api/tea-brew/v1/auth/guest", json=info)).status_code == 401
        assert (await database.brew_profiles.find_one({"_id": guest["owner"]}))["deleted_at"]
        for collection in ("brew_events", "brew_batches", "brew_tap_sessions", "brew_days", "brew_risks", "brew_notifications", "brew_awards"):
            assert await database[collection].count_documents({"owner": guest["owner"]}) == 0
            assert await database[collection].count_documents({"owner": "other"}) == 1
        with pytest.raises(HTTPException) as error:
            await auth.vpn_player(SimpleNamespace(credentials=vpn_headers["Authorization"][7:]))
        assert error.value.status_code == 401
        with pytest.raises(HTTPException) as error:
            await game.tap_session(database, guest["owner"], claims["device"])
        assert error.value.status_code == 401
        # Rotating the installation secret creates an independent empty guest.
        fresh = await http.post("/api/tea-brew/v1/auth/guest", json={**info, "secret": secrets.token_urlsafe(32)})
        assert fresh.status_code == 200 and fresh.json()["owner"] != guest["owner"]


@pytest.mark.asyncio
async def test_registered_http_deletion_requires_fresh_login_and_revokes_token(db):
    database, clock = db
    user = await auth.create_customer(database, "email:http-delete", None, email="delete-http@example.test")
    info = {"installation_id": str(uuid.uuid4()), "platform": "ios", "device_name": "Deletion fixture"}
    login = await mobile.transaction(database, lambda session: mobile.new_session(database, user, info, session))
    headers = {"Authorization": "Bearer " + login["token"]}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app()), base_url="http://local.invalid") as http:
        claims = dependencies.verify_jwt_token(login["token"])
        old = jwt.encode({**claims, "iat": clock.value.timestamp()-601}, dependencies.JWT_SECRET, algorithm="HS256")
        assert (await http.request("DELETE", "/api/tea-brew/v1/auth/account", headers={"Authorization": "Bearer "+old}, json={"confirmation": "DELETE"})).status_code == 403
        removed = await http.request("DELETE", "/api/tea-brew/v1/auth/account", headers=headers, json={"confirmation": "DELETE"})
        assert removed.status_code == 200 and removed.json()["deleted"] is True
        assert (await http.get("/api/tea-brew/v1/state", headers=headers)).status_code == 401
        assert (await database.users.find_one({"id": user["id"]}))["status"] == "deleted"


@pytest.mark.asyncio
async def test_deleted_guest_lease_closes_without_recreating_erased_records(db):
    database, clock = db
    payload, row, secret = await provision_free(database, clock)
    assert (await auth.delete_account(database, {**payload, "role": "brew_guest"}))["deleted"]
    clock.value += timedelta(seconds=2)
    for sequence, state, expected in [(1, "active", "closing"), (2, "closed", "closed")]:
        reply = await vpn.node_sync(database, "kg-free-test", secret, models.NodeSync(receipts=[models.Receipt(
            lease_id=row["_id"], sequence=sequence, active_ms=1000, bytes=100, state=state)]))
        assert (await database.brew_leases.find_one({"_id": row["_id"]}))["status"] == expected
        assert not await database.brew_days.count_documents({"owner": OWNER})
        assert not await database.brew_notifications.count_documents({"owner": OWNER})
    assert not reply["grants"]


@pytest.mark.asyncio
async def test_merge_combines_overlapping_days_without_duplicate_milestones(db):
    database, clock = db
    # Both identities earned a real active-day milestone, plus distinct taps.
    await brew(database, clock, 270)
    other = "existing-merge-user"
    await game.snapshot(database, other)
    source_day = await database.brew_days.find_one({"owner": OWNER})
    await database.brew_days.replace_one({"_id": other+":"+source_day["day"]}, {**source_day, "_id": other+":"+source_day["day"], "owner": other})
    await database.brew_profiles.update_one({"_id": other}, {"$set": {"balance": 270, "nickname": "Keep my name"}})
    await database.brew_lots.insert_one({"_id": "other-lot", "owner": other, "remaining": 270,
        "expires_at": (clock.value+timedelta(days=30)).isoformat()})
    award = await database.brew_awards.find_one({"_id": "active:"+OWNER+":"+source_day["day"]})
    await database.brew_awards.insert_one({**award,"_id":award["_id"].replace(OWNER,other),"owner":other})
    score = await database.brew_scores.find_one({"owner": OWNER})
    await database.brew_scores.insert_one({**score, "_id": score["season"]+":"+other,"owner":other,"points":50})
    assert (await game.merge_guest(database, OWNER, other))["merged"]
    merged = await game.snapshot(database, other)
    assert merged["daily_taps"] == 540 and merged["balance_seconds"] == 540
    assert (await database.brew_profiles.find_one({"_id":other}))["nickname"] == "Keep my name"
    assert await database.brew_days.count_documents({"owner":other,"day":source_day["day"]}) == 1
    merged_score = await database.brew_scores.find_one({"owner":other})
    assert merged_score["active_days"] == 1
    assert merged_score["points"] == score["points"]  # duplicate active milestone adds no points
    assert (await database.brew_awards.find_one({"_id":award["_id"]}))["points"] == 0
    before = merged["balance_seconds"]
    assert (await game.merge_guest(database, OWNER, other))["merged"]
    assert (await game.snapshot(database, other))["balance_seconds"] == before


@pytest.mark.asyncio
async def test_merge_caps_preserve_both_wallets_and_retry_after_lost_reply(db):
    database, clock = db
    data={"installation_id":str(uuid.uuid4()),"secret":secrets.token_urlsafe(32),"platform":"ios"}
    guest=await auth.guest(database,data,"test-ip")
    user="merge-retry-user"
    await game.snapshot(database,user)
    assert (await game.merge_guest(database,guest["owner"],user))["merged"]
    # The client renews the guest token before retrying a lost merge response.
    renewed=await auth.guest(database,data,"test-ip")
    assert auth.guest_payload(renewed["token"])["sub"]==guest["owner"]
    assert (await game.merge_guest(database,guest["owner"],user))["merged"]
    with pytest.raises(HTTPException):await game.snapshot(database,guest["owner"])
    await database.brew_profiles.update_one({"_id":OWNER},{"$set":{"balance":86400}})
    await database.brew_profiles.update_one({"_id":user},{"$set":{"balance":1}})
    with pytest.raises(HTTPException) as error:await game.merge_guest(database,OWNER,user)
    assert error.value.status_code==409
    assert (await database.brew_profiles.find_one({"_id":OWNER}))["balance"]==86400
    assert (await database.brew_profiles.find_one({"_id":user}))["balance"]==1
