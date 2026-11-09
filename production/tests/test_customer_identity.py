"""Explicit customer aliases: real signed auth flows, no network or live data."""
import copy
import hashlib
import hmac
import os
import uuid

import bcrypt
import httpx
import jwt
import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from core import dependencies
from routes import auth
from services import mobile_account as mobile
from services.customer_identity import canonical_customer, find_telegram_customer
from test_mobile_account import (INSTALLATION, PASSWORD, VERIFIER, app, confirmation,
                                 database, login, poll, profile, signed, start)
from test_mobile_bot_auth import bot, callback, message

ALIAS_PASSWORD = "synthetic-alias-password"


def add_alias(db):
    alias = {"id": "owner-alias", "status": "active", "telegram_id": "789",
             "identity_key": "telegram:789", "canonical_user_id": "owner-a",
             "email": "alias@example.test", "username": "synthetic_alias",
             "password_hash": bcrypt.hashpw(ALIAS_PASSWORD.encode(), bcrypt.gensalt(rounds=4)).decode()}
    db.users.documents.append(alias)
    return alias


def signed_widget(db, telegram_id):
    data = {"id": telegram_id, "auth_date": int(db.clock.timestamp()), "first_name": "Synthetic"}
    check = "\n".join(f"{key}={value}" for key, value in sorted(data.items()))
    key = hashlib.sha256(os.environ["TELEGRAM_BOT_TOKEN"].encode()).digest()
    data["hash"] = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()
    return data


def webapp_endpoint():
    return next(route.endpoint for route in auth.router.routes if route.path == "/auth/telegram")


@pytest.mark.asyncio
async def test_both_numeric_telegram_identities_resolve_same_owner_without_mutation(database):
    alias = add_alias(database)
    before = copy.deepcopy(database.users.documents)
    for identity in (123, "123", 789, "789"):
        assert (await find_telegram_customer(database, identity))["id"] == "owner-a"
    alias["telegram_id"] = 789
    assert (await find_telegram_customer(database, "789"))["id"] == "owner-a"
    alias["telegram_id"] = "789"
    assert database.users.documents == before
    assert await find_telegram_customer(database, 999) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("identity", [True, False, "@synthetic_alias", "0789", "789.0", 0, -1, 2**52, [789]])
async def test_lookup_rejects_non_numeric_or_non_canonical_telegram_identity(database, identity):
    add_alias(database)
    with pytest.raises(HTTPException) as error:
        await find_telegram_customer(database, identity)
    assert error.value.status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize("duplicate", [{"telegram_id": 789}, {"identity_key": "telegram:789"}])
async def test_duplicate_telegram_rows_fail_closed_even_when_one_alias_is_valid(database, duplicate):
    add_alias(database)
    database.users.documents.append({"id": "duplicate", "status": "active", **duplicate})
    with pytest.raises(HTTPException) as error:
        await find_telegram_customer(database, 789)
    assert error.value.status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [
    {"telegram_id": ["789"]}, {"telegram_id": "888"},
    {"identity_key": "telegram:888"},
])
async def test_inconsistent_identity_fields_never_authorize_alias(database, changes):
    alias = add_alias(database)
    alias.update(changes)
    with pytest.raises(HTTPException) as error:
        await find_telegram_customer(database, 789)
    assert error.value.status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["disabled_alias", "disabled_owner", "missing_owner", "self", "chain", "cycle", "empty_target"])
async def test_suspended_missing_self_chained_and_cyclic_aliases_fail_closed(database, case):
    alias = add_alias(database)
    owner = database.users.documents[0]
    if case == "disabled_alias":
        alias["status"] = "disabled"
    elif case == "disabled_owner":
        owner["status"] = "disabled"
    elif case == "missing_owner":
        alias["canonical_user_id"] = "missing"
    elif case == "self":
        alias["canonical_user_id"] = alias["id"]
    elif case in {"chain", "cycle"}:
        owner["canonical_user_id"] = "owner-b" if case == "chain" else alias["id"]
    else:
        alias["canonical_user_id"] = None
    with pytest.raises(HTTPException) as error:
        await find_telegram_customer(database, 789)
    assert error.value.status_code == 403


@pytest.mark.asyncio
async def test_signed_webapp_and_widget_alias_logins_return_same_customer_without_creating_accounts(database):
    add_alias(database)
    for identity in (123, 789):
        web = await webapp_endpoint()(auth.TelegramAuthData(init_data=signed(database, {"request_id": "test"}, identity)))
        widget = await auth.telegram_auth(signed_widget(database, identity))
        assert web["user"]["id"] == widget["user"]["id"] == "owner-a"
        for result in (web, widget):
            payload = dependencies.verify_jwt_token(result["token"])
            assert payload["sub"] == "owner-a" and payload["role"] == "user"
    assert len(database.users.documents) == 3
    tampered = signed_widget(database, 789)
    tampered["id"] = 123
    with pytest.raises(HTTPException) as error:
        await auth.telegram_auth(tampered)
    assert error.value.status_code == 401


@pytest.mark.asyncio
async def test_first_signed_webapp_login_still_registers_exact_identity(database):
    result = await webapp_endpoint()(auth.TelegramAuthData(init_data=signed(database, {"request_id": "test"}, 999)))
    record = next(row for row in database.users.documents if row.get("telegram_id") == "999")
    assert result["user"]["id"] == record["id"] and record["identity_key"] == "telegram:999"
    assert "canonical_user_id" not in record


@pytest.mark.asyncio
async def test_email_auth_verifies_original_alias_password_before_issuing_canonical_session(database):
    add_alias(database)
    for password in (PASSWORD, "wrong"):
        with pytest.raises(HTTPException) as error:
            await mobile.email_login(database, {"email": "alias@example.test", "password": password,
                                    "installation_id": INSTALLATION}, "127.0.0.1")
        assert error.value.status_code == 401
    assert not database.mobile_sessions.documents
    result = await mobile.email_login(database, {"email": "alias@example.test", "password": ALIAS_PASSWORD,
                                     "installation_id": INSTALLATION}, "127.0.0.1")
    assert result["user"]["id"] == "owner-a"
    assert dependencies.verify_jwt_token(result["token"])["sub"] == "owner-a"
    web = await auth.user_login_email(auth.UserRegister(email="alias@example.test", password=ALIAS_PASSWORD))
    assert web["user"]["id"] == "owner-a"
    assert all(row["user_id"] == "owner-a" for row in database.mobile_sessions.documents)


@pytest.mark.asyncio
async def test_alias_legacy_and_native_tokens_share_owned_resources_and_revocation(database):
    add_alias(database)
    own = await profile(database)
    await profile(database, owner="b")
    result, payload = await login(database)
    alias_token = jwt.encode({**payload, "sub": "owner-alias"}, dependencies.JWT_SECRET, algorithm="HS256")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app()), base_url="https://vpntea.store") as client:
        headers = {"Authorization": "Bearer " + alias_token}
        response = await client.get("/api/mobile/v1/account", headers=headers)
        assert response.status_code == 200
        assert response.json()["user"]["id"] == "owner-a"
        assert [row["id"] for row in response.json()["profiles"]] == [own["id"]]
        legacy = dependencies.create_jwt_token("owner-alias")
        response = await client.get("/existing-customer-api", headers={"Authorization": "Bearer " + legacy})
        assert response.status_code == 200 and response.json()["user_id"] == "owner-a"
        database.mobile_sessions.documents[0]["status"] = "revoked"
        response = await client.get("/api/mobile/v1/account", headers=headers)
        assert response.status_code == 401


@pytest.mark.asyncio
async def test_relogin_revokes_old_alias_installation_key_but_not_other_device(database):
    add_alias(database)
    old, old_payload = await login(database)
    database.mobile_sessions.documents[0]["installation_key"] = mobile.digest("owner-alias:" + INSTALLATION)
    other, other_payload = await login(database, installation=str(uuid.uuid4()))
    fresh = await mobile.email_login(database, {"email": "alias@example.test", "password": ALIAS_PASSWORD,
                                    "installation_id": INSTALLATION}, "127.0.0.1")
    with pytest.raises(HTTPException):
        await mobile.validate_session(database, old_payload)
    assert await mobile.validate_session(database, other_payload)
    assert await mobile.validate_session(database, dependencies.verify_jwt_token(fresh["token"]))


@pytest.mark.asyncio
async def test_webapp_mobile_consent_uses_alias_owner_and_pins_signed_sender(database):
    add_alias(database)
    request = await start(database)
    await mobile.telegram_confirm(database, confirmation(database, request, 789), "127.0.0.1")
    with pytest.raises(HTTPException) as error:
        await mobile.telegram_confirm(database, confirmation(database, request, 123), "127.0.0.1")
    assert error.value.status_code == 409
    result = await mobile.telegram_poll(database, poll(request), "127.0.0.1")
    assert result["user"]["id"] == "owner-a"
    assert dependencies.verify_jwt_token(result["token"])["sub"] == "owner-a"


@pytest.mark.asyncio
async def test_bot_alias_consent_pins_original_sender_and_exchanges_canonical_session(bot):
    db, calls = bot
    add_alias(db)
    request = await start(db)
    await mobile.telegram_webhook(db, message(db, request, sender=789))
    row = db.mobile_auth_requests.documents[0]
    assert row["offered_tg_id"] == 789 and row["offered_user_id"] == "owner-a"
    await mobile.telegram_webhook(db, callback(request, calls, sender=123))
    assert db.mobile_auth_requests.documents[0]["status"] == "pending"
    await mobile.telegram_webhook(db, callback(request, calls, sender=789))
    result = await mobile.telegram_poll(db, poll(request), "127.0.0.1")
    assert result["user"]["id"] == "owner-a" and len(db.users.documents) == 3
    assert db.users.documents[2]["mobile_auth_generation"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("flow", ["webapp", "bot"])
async def test_disabled_alias_after_consent_cannot_exchange_mobile_session(bot, monkeypatch, flow):
    db, calls = bot
    alias = add_alias(db)
    if flow == "webapp":
        async def metadata():
            return {"id": 777, "username": "TeaVPNTestBot", "has_main_web_app": True}
        monkeypatch.setattr(mobile, "bot_metadata", metadata)
    request = await start(db)
    if flow == "webapp":
        await mobile.telegram_confirm(db, confirmation(db, request, 789), "127.0.0.1")
    else:
        await mobile.telegram_webhook(db, message(db, request, sender=789))
        await mobile.telegram_webhook(db, callback(request, calls, sender=789))
    alias["status"] = "disabled"
    with pytest.raises(HTTPException) as error:
        await mobile.telegram_poll(db, poll(request), "127.0.0.1")
    assert error.value.status_code == 403 and not db.mobile_sessions.documents


@pytest.mark.asyncio
async def test_customer_alias_does_not_transfer_admin_grant_or_user_role(bot):
    db, calls = bot
    alias = add_alias(db)
    alias["role"] = db.users.documents[0]["role"] = "superadmin"
    db.admins.documents.append({"id": "admin-a", "telegram_id": "123", "role": "superadmin", "status": "active"})
    request = await mobile.telegram_start(db, {"purpose": "admin", "platform": "web", "code_challenge": mobile.challenge(VERIFIER),
                                              "installation_id": INSTALLATION}, "127.0.0.1")
    await mobile.telegram_webhook(db, message(db, request, sender=789))
    assert "offered_admin_id" not in db.mobile_auth_requests.documents[0]
    assert not db.mobile_sessions.documents
    user_login = await auth.telegram_auth(signed_widget(db, 789))
    assert dependencies.verify_jwt_token(user_login["token"])["role"] == "user"
    credential = HTTPAuthorizationCredentials(scheme="Bearer", credentials=dependencies.create_jwt_token("owner-alias", "superadmin"))
    with pytest.raises(HTTPException) as error:
        await dependencies.get_current_user(credential)
    assert error.value.status_code == 403
    credential = HTTPAuthorizationCredentials(scheme="Bearer", credentials=user_login["token"])
    with pytest.raises(HTTPException) as error:
        await dependencies.get_admin_user(credential)
    assert error.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["disabled", "unlinked", "repointed", "removed"])
async def test_revoking_alias_invalidates_its_existing_web_and_native_tokens_only(database, change):
    alias = add_alias(database)
    webapp = await webapp_endpoint()(auth.TelegramAuthData(init_data=signed(database, {"request_id": "test"}, 789)))
    widget = await auth.telegram_auth(signed_widget(database, 789))
    email = await auth.user_login_email(auth.UserRegister(email="alias@example.test", password=ALIAS_PASSWORD))
    native = await mobile.email_login(database, {"email": "alias@example.test", "password": ALIAS_PASSWORD,
                                      "installation_id": INSTALLATION}, "127.0.0.1")
    canonical, _ = await login(database, installation=str(uuid.uuid4()))
    tokens = [result["token"] for result in (webapp, widget, email, native)]
    assert database.mobile_sessions.documents[0]["customer_identity_id"] == alias["id"]
    for token in tokens:
        assert dependencies.verify_jwt_token(token)["customer_identity_id"] == alias["id"]
        result = await dependencies.get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))
        assert result["sub"] == "owner-a"
    if change == "disabled":
        alias["status"] = "disabled"
    elif change == "unlinked":
        alias.pop("canonical_user_id")
    elif change == "repointed":
        alias["canonical_user_id"] = "owner-b"
    else:
        database.users.documents.remove(alias)
    for token in tokens:
        with pytest.raises(HTTPException) as error:
            await dependencies.get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))
        assert error.value.status_code == 401
    result = await dependencies.get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=canonical["token"]))
    assert result["sub"] == "owner-a" and "customer_identity_id" not in result


@pytest.mark.asyncio
@pytest.mark.parametrize("identity_claim", ["owner-b", "owner-a", "", True, {"id": "owner-alias"}])
async def test_invalid_or_unrelated_signed_identity_claim_is_rejected(database, identity_claim):
    add_alias(database)
    payload = dependencies.verify_jwt_token(dependencies.create_jwt_token("owner-a"))
    token = jwt.encode({**payload, "customer_identity_id": identity_claim}, dependencies.JWT_SECRET, algorithm="HS256")
    with pytest.raises(HTTPException) as error:
        await dependencies.get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))
    assert error.value.status_code == 401


@pytest.mark.asyncio
async def test_mobile_identity_claim_must_match_session_binding(database):
    add_alias(database)
    result = await mobile.email_login(database, {"email": "alias@example.test", "password": ALIAS_PASSWORD,
                                      "installation_id": INSTALLATION}, "127.0.0.1")
    payload = dependencies.verify_jwt_token(result["token"])
    assert await mobile.validate_session(database, payload)
    payload.pop("customer_identity_id")
    with pytest.raises(HTTPException) as error:
        await mobile.validate_session(database, payload)
    assert error.value.status_code == 401
