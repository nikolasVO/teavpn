"""Administrator Telegram consent is a separate realm, with no real messages."""
import asyncio
import copy
import json
from datetime import timedelta

import httpx
import pytest
from fastapi import Depends, HTTPException

from core import dependencies
from services import mobile_account as mobile
from test_mobile_account import database, app, confirmation, poll, start, INSTALLATION, VERIFIER
from test_mobile_bot_auth import bot, callback, message


@pytest.fixture
def admin_bot(bot):
    db, calls = bot
    db.admins.documents.append({"id": "admin-a", "telegram_id": "123", "username": "SyntheticAdmin",
        "role": "superadmin", "status": "active"})
    return db, calls


async def admin_start(db, **changes):
    return await mobile.telegram_start(db, {"purpose": "admin", "platform": "web", "device_name": "Synthetic browser",
        "installation_id": INSTALLATION, "code_challenge": mobile.challenge(VERIFIER), **changes}, "127.0.0.1")


async def approve(db, calls):
    request = await admin_start(db)
    await mobile.telegram_webhook(db, message(db, request))
    await mobile.telegram_webhook(db, callback(request, calls))
    return request


@pytest.mark.asyncio
async def test_admin_purpose_forces_explicit_private_bot_consent_even_with_main_web_app(admin_bot, monkeypatch):
    db, calls = admin_bot
    async def metadata():
        return {"id": 777, "username": "TeaVPNTestBot", "has_main_web_app": True}
    monkeypatch.setattr(mobile, "bot_metadata", metadata)
    request = await admin_start(db)
    row = db.mobile_auth_requests.documents[0]
    assert request["purpose"] == row["purpose"] == "admin" and request["auth_flow"] == "bot"
    assert row["device"] == {"platform": "web", "device_name": "Synthetic browser", "installation_id": INSTALLATION}
    assert (await mobile.telegram_request(db, request["request_id"]))["purpose"] == "admin"
    assert await mobile.telegram_open(db, request["request_id"]) == "https://t.me/TeaVPNTestBot?start=mobile_" + request["request_id"]
    with pytest.raises(HTTPException) as error:
        await mobile.telegram_confirm(db, confirmation(db, request), "127.0.0.1")
    assert error.value.status_code == 403
    await mobile.telegram_webhook(db, message(db, request))
    text = calls[0][1]["text"]
    assert "панель администратора" in text and "административный доступ" in text and "superadmin" in text
    assert request["user_code"] in text and "Synthetic browser" in text
    public = json.dumps(await mobile.telegram_request(db, request["request_id"]))
    assert all(value not in public for value in ["admin-a", request["device_code"], VERIFIER, "offered_admin", "telegram_id"])


@pytest.mark.asyncio
async def test_admin_exchange_is_standard_bounded_admin_jwt_without_customer_session(admin_bot):
    db, calls = admin_bot
    users_before = copy.deepcopy(db.users.documents)
    request = await approve(db, calls)
    result = await mobile.telegram_poll(db, poll(request), "127.0.0.1")
    assert result["admin"] == {"id": "admin-a", "username": "SyntheticAdmin", "role": "superadmin"}
    assert result["status"] == "approved" and "user" not in result and "device_id" not in result
    token = dependencies.verify_jwt_token(result["token"])
    assert token["sub"] == "admin-a" and token["role"] == "superadmin" and "mobile_sid" not in token
    assert token["exp"] - token["iat"] == 86400
    credentials = dependencies.HTTPAuthorizationCredentials(scheme="Bearer", credentials=result["token"])
    assert (await dependencies.get_admin_user(credentials))["sub"] == "admin-a"
    assert users_before == db.users.documents and not db.mobile_sessions.documents and not db.xray_clients.documents
    assert db.admins.documents[0]["telegram_auth_generation"] == 1
    with pytest.raises(HTTPException) as error:
        await mobile.telegram_poll(db, poll(request), "127.0.0.1")
    assert error.value.status_code == 410


@pytest.mark.asyncio
async def test_admin_jwt_live_role_and_status_revalidation_remains_active(admin_bot):
    db, calls = admin_bot
    result = await mobile.telegram_poll(db, poll(await approve(db, calls)), "127.0.0.1")
    credentials = dependencies.HTTPAuthorizationCredentials(scheme="Bearer", credentials=result["token"])
    for changes in [{"status": "disabled"}, {"role": "support"}]:
        saved = dict(db.admins.documents[0])
        db.admins.documents[0].update(changes)
        with pytest.raises(HTTPException) as error:
            await dependencies.get_admin_user(credentials)
        assert error.value.status_code == 401
        db.admins.documents[0] = saved


@pytest.mark.asyncio
async def test_customer_role_or_same_nickname_cannot_authorize_administrator(bot):
    db, calls = bot
    db.users.documents[0]["role"] = "superadmin"
    db.admins.documents.append({"id": "other-admin", "telegram_id": "456", "username": "synthetic_owner",
        "role": "superadmin", "status": "active"})
    request = await admin_start(db)
    await mobile.telegram_webhook(db, message(db, request))
    assert len(calls) == 1 and "reply_markup" not in calls[0][1]
    assert "администратора" in calls[0][1]["text"]
    assert "offered_admin_id" not in db.mobile_auth_requests.documents[0]
    assert not db.mobile_sessions.documents


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [{"status": "disabled"}, {"role": "user"}, {"telegram_id": "456"}])
async def test_unavailable_admin_is_not_offered_consent(admin_bot, changes):
    db, calls = admin_bot
    db.admins.documents[0].update(changes)
    request = await admin_start(db)
    await mobile.telegram_webhook(db, message(db, request))
    assert len(calls) == 1 and "reply_markup" not in calls[0][1]
    assert "offered_admin_id" not in db.mobile_auth_requests.documents[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [{"status": "disabled"}, {"role": "support"}, {"telegram_id": "456"}, {"id": "replaced-admin"}])
async def test_admin_grant_is_revalidated_before_bot_approval(admin_bot, changes):
    db, calls = admin_bot
    request = await admin_start(db)
    await mobile.telegram_webhook(db, message(db, request))
    db.admins.documents[0].update(changes)
    await mobile.telegram_webhook(db, callback(request, calls))
    assert db.mobile_auth_requests.documents[0]["status"] == "pending"
    assert not db.mobile_sessions.documents


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [{"status": "disabled"}, {"role": "support"}, {"telegram_id": "456"}, {"id": "replaced-admin"}])
async def test_admin_grant_is_revalidated_after_approval_before_exchange(admin_bot, changes):
    db, calls = admin_bot
    request = await approve(db, calls)
    db.admins.documents[0].update(changes)
    with pytest.raises(HTTPException) as error:
        await mobile.telegram_poll(db, poll(request), "127.0.0.1")
    assert error.value.status_code == 403
    assert db.mobile_auth_requests.documents[0]["status"] == "approved"
    assert not db.mobile_sessions.documents


@pytest.mark.asyncio
@pytest.mark.parametrize("phase", ["offer", "approval", "exchange"])
async def test_ambiguous_telegram_admin_bindings_fail_closed(admin_bot, phase):
    db, calls = admin_bot
    request = await admin_start(db)
    if phase in {"approval", "exchange"}:
        await mobile.telegram_webhook(db, message(db, request))
    if phase == "exchange":
        await mobile.telegram_webhook(db, callback(request, calls))
    db.admins.documents.append({**db.admins.documents[0], "id": "duplicate-admin"})
    if phase == "offer":
        await mobile.telegram_webhook(db, message(db, request))
        assert "offered_admin_id" not in db.mobile_auth_requests.documents[0]
    elif phase == "approval":
        await mobile.telegram_webhook(db, callback(request, calls))
        assert db.mobile_auth_requests.documents[0]["status"] == "pending"
    else:
        with pytest.raises(HTTPException) as error:
            await mobile.telegram_poll(db, poll(request), "127.0.0.1")
        assert error.value.status_code == 403


@pytest.mark.asyncio
async def test_user_purpose_stays_customer_even_for_existing_admin_with_elevated_user_field(admin_bot):
    db, calls = admin_bot
    db.users.documents[0]["role"] = "superadmin"
    request = await start(db)
    assert request["purpose"] == "user"
    await mobile.telegram_webhook(db, message(db, request))
    await mobile.telegram_webhook(db, callback(request, calls))
    result = await mobile.telegram_poll(db, poll(request), "127.0.0.1")
    payload = dependencies.verify_jwt_token(result["token"])
    assert payload["role"] == "user" and payload["sub"] == "owner-a" and payload["mobile_sid"]
    assert "admin" not in result
    credentials = dependencies.HTTPAuthorizationCredentials(scheme="Bearer", credentials=result["token"])
    with pytest.raises(HTTPException) as error:
        await dependencies.get_admin_user(credentials)
    assert error.value.status_code == 403


@pytest.mark.asyncio
async def test_admin_support_role_cannot_be_promoted_by_start_or_user_data(admin_bot):
    db, calls = admin_bot
    db.admins.documents[0]["role"] = "support"
    db.users.documents[0]["role"] = "superadmin"
    result = await mobile.telegram_poll(db, poll(await approve(db, calls)), "127.0.0.1")
    assert dependencies.verify_jwt_token(result["token"])["role"] == result["admin"]["role"] == "support"


@pytest.mark.asyncio
async def test_admin_exchange_requires_private_code_and_pkce_and_concurrent_exchange_is_one_use(admin_bot):
    db, calls = admin_bot
    request = await approve(db, calls)
    for changes in [{"device_code": "mdd_" + "x" * 43}, {"code_verifier": "x" * 64}]:
        with pytest.raises(HTTPException) as error:
            await mobile.telegram_poll(db, poll(request, **changes), "127.0.0.1")
        assert error.value.status_code == 401
    results = await asyncio.gather(*(mobile.telegram_poll(db, poll(request), "127.0.0.1") for _ in range(2)), return_exceptions=True)
    assert sum(isinstance(value, dict) for value in results) == 1
    assert sum(isinstance(value, HTTPException) and value.status_code == 410 for value in results) == 1
    assert db.admins.documents[0]["telegram_auth_generation"] == 1


@pytest.mark.asyncio
async def test_admin_exchange_rollback_preserves_challenge_if_issuance_fails(admin_bot, monkeypatch):
    db, calls = admin_bot
    request = await approve(db, calls)
    original = mobile.new_admin_session
    async def unavailable(*args):
        raise RuntimeError("Synthetic storage failure")
    monkeypatch.setattr(mobile, "new_admin_session", unavailable)
    with pytest.raises(RuntimeError):
        await mobile.telegram_poll(db, poll(request), "127.0.0.1")
    assert db.mobile_auth_requests.documents[0]["status"] == "approved"
    assert db.mobile_auth_requests.documents[0]["code_hash"] == mobile.digest(request["device_code"])
    monkeypatch.setattr(mobile, "new_admin_session", original)
    assert (await mobile.telegram_poll(db, poll(request), "127.0.0.1"))["admin"]["id"] == "admin-a"


@pytest.mark.asyncio
@pytest.mark.parametrize("phase", ["expired", "denied"])
async def test_expired_or_rejected_admin_consent_never_issues_jwt(admin_bot, phase):
    db, calls = admin_bot
    request = await admin_start(db)
    await mobile.telegram_webhook(db, message(db, request))
    if phase == "expired":
        db.clock += timedelta(minutes=11)
    await mobile.telegram_webhook(db, callback(request, calls, reject=phase == "denied"))
    with pytest.raises(HTTPException) as error:
        await mobile.telegram_poll(db, poll(request), "127.0.0.1")
    assert error.value.status_code == 410
    assert "telegram_auth_generation" not in db.admins.documents[0]


@pytest.mark.asyncio
async def test_admin_http_contract_rejects_client_role_unsigned_identity_and_purpose_switch(admin_bot):
    db, calls = admin_bot
    application = app()
    @application.get("/synthetic-admin-only")
    async def admin_only(payload=Depends(dependencies.get_admin_user)):
        return {"id": payload["sub"], "role": payload["role"]}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url="https://vpntea.store") as client:
        body = {"purpose": "admin", "platform": "web", "device_name": "Synthetic browser", "installation_id": INSTALLATION,
            "code_challenge": mobile.challenge(VERIFIER)}
        for changes in [{"role": "superadmin"}, {"telegram_id": "123"}, {"purpose": "superadmin"}]:
            response = await client.post("/api/mobile/v1/auth/telegram/start", json={**body, **changes})
            assert response.status_code == 422 and response.headers["cache-control"] == "no-store"
        request = (await client.post("/api/mobile/v1/auth/telegram/start", json=body)).json()
        assert request["purpose"] == "admin" and request["auth_flow"] == "bot"
        headers = {"X-Telegram-Bot-Api-Secret-Token": "synthetic-webhook-secret"}
        assert (await client.post("/api/mobile/v1/auth/telegram/webhook", json=message(db, request), headers=headers)).status_code == 200
        assert (await client.post("/api/mobile/v1/auth/telegram/webhook", json=callback(request, calls), headers=headers)).status_code == 200
        response = await client.post("/api/mobile/v1/auth/telegram/poll", json={**poll(request), "purpose": "user"})
        assert response.status_code == 422
        response = await client.post("/api/mobile/v1/auth/telegram/poll", json=poll(request))
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        token = response.json()["token"]
        response = await client.get("/synthetic-admin-only", headers={"Authorization": "Bearer " + token})
        assert response.status_code == 200 and response.json() == {"id": "admin-a", "role": "superadmin"}
        assert (await client.get("/api/mobile/v1/account", headers={"Authorization": "Bearer " + token})).status_code in {401, 403}
