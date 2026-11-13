"""Native account security; transactional fake Mongo, no network or live users."""
import asyncio
import copy
import hashlib
import hmac
import json
import os
import uuid
from pathlib import Path
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlsplit

import bcrypt
import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from core import dependencies
from services import mobile_account as mobile, router_devices
from test_router_control import OwnerCollection
from test_router_fleet import Collection, Database

PASSWORD = "synthetic-test-password"
INSTALLATION = "bb725c8d-1008-4c27-99b7-19a9dc49857c"
VERIFIER = "v" * 64


@pytest.fixture
def database(monkeypatch):
    db = Database()
    from services import subscriptions
    # Legacy transport assertions use an explicit historical template.
    monkeypatch.setattr(subscriptions, 'TEMPLATE', Path(__file__).with_name('fixtures') / 'legacy_client_template.json')
    for name in ("users", "xray_clients", "orders", "servers", "plans", "router_devices", "router_rate_limits", "router_test_grants", "router_operator_grants"):
        setattr(db, name, OwnerCollection(("id",)))
    db.mobile_sessions = OwnerCollection(("id", "sid_hash", "installation_key"))
    db.mobile_auth_requests = OwnerCollection()
    db.clock = datetime.now(timezone.utc)
    monkeypatch.setattr(mobile, "now", lambda: db.clock)
    monkeypatch.setattr(router_devices, "utcnow", lambda: db.clock)
    monkeypatch.setattr(dependencies, "_db", db)
    monkeypatch.setenv("WEBAPP_URL", "https://vpntea.store")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "12345:synthetic-only-token")
    monkeypatch.delenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TEAVPN_MOBILE_TELEGRAM_BOT_USERNAME", raising=False)
    async def metadata():
        return {"id": 777, "username": "TeaVPNTestBot", "has_main_web_app": True}
    monkeypatch.setattr(mobile, "bot_metadata", metadata)
    async def transaction(database, operation):
        async with database.lock:
            previous = {name: copy.deepcopy(value.documents) for name, value in vars(database).items() if isinstance(value, Collection)}
            try:
                return await operation(None)
            except BaseException:
                for name, rows in previous.items():
                    getattr(database, name).documents = rows
                raise
    monkeypatch.setattr(mobile, "transaction", transaction)
    password_hash = bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt(rounds=4)).decode()
    db.users.documents.extend([
        {"id": "owner-a", "status": "active", "email": "a@example.test", "password_hash": password_hash, "telegram_id": "123", "first_name": "Synthetic", "last_name": "Owner", "username": "test_owner"},
        {"id": "owner-b", "status": "active", "email": "b@example.test", "password_hash": password_hash, "telegram_id": "456"},
    ])
    db.servers.documents.extend([
        {"id": "tea-nl-main", "status": "active", "country_code": "NL", "country": "Нидерланды"},
        {"id": "tea-de", "status": "active", "country_code": "DE", "country": "Германия"},
    ])
    return db


async def login(db, owner="a", installation=INSTALLATION):
    result = await mobile.email_login(db, {"email": owner + "@example.test", "password": PASSWORD,
        "device_name": "Synthetic Android", "platform": "android", "installation_id": installation}, "127.0.0.1")
    return result, dependencies.verify_jwt_token(result["token"])


async def profile(db, owner="a", name="MAX 12 месяцев"):
    client = {"id": "profile-" + owner, "uuid": str(uuid.uuid4()), "sub_token": "private-subscription-secret-" + owner,
        "user_id": "owner-" + owner, "status": "active", "ownership": "purchase", "order_id": "order-" + owner,
        "expires_at": (db.clock + timedelta(days=365)).isoformat(), "name": "Домашний VPN", "traffic_limit_gb": 100,
        "traffic_used_bytes": 1024}
    await db.xray_clients.insert_one(client)
    await db.orders.insert_one({"id": "order-" + owner, "user_id": "owner-" + owner, "status": "delivered", "settled_at": db.clock.isoformat(), "plan_name": name})
    return client


async def start(db):
    return await mobile.telegram_start(db, {"code_challenge": mobile.challenge(VERIFIER), "device_name": "Synthetic Android",
        "installation_id": INSTALLATION, "platform": "android"}, "127.0.0.1")


def signed(db, request, user_id=123, **changes):
    values = {"auth_date": str(int(db.clock.timestamp())), "user": json.dumps({"id": user_id, "first_name": "Synthetic"}),
        "start_param": "mobile_" + request["request_id"], **changes}
    key = hmac.new(b"WebAppData", os.environ["TELEGRAM_BOT_TOKEN"].encode(), hashlib.sha256).digest()
    check = "\n".join(f"{key}={value}" for key, value in sorted(values.items()))
    values["hash"] = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)


def confirmation(db, request, user_id=123, **changes):
    return {"request_id": request["request_id"], "init_data": signed(db, request, user_id), "user_code": request["user_code"], "consent": True, **changes}


def poll(request, **changes):
    return {"request_id": request["request_id"], "device_code": request["device_code"], "code_verifier": VERIFIER, **changes}


def app():
    from routes.mobile_account import router
    application = FastAPI()
    application.include_router(router, prefix="/api")
    @application.get("/existing-customer-api")
    async def existing(payload=__import__("fastapi").Depends(dependencies.get_current_user)):
        return {"user_id": payload["sub"]}
    return application


@pytest.mark.asyncio
async def test_email_creates_hashed_revocable_shared_session_without_creating_access(database):
    result, payload = await login(database)
    stored = database.mobile_sessions.documents[0]
    assert payload["sub"] == "owner-a" and payload["role"] == "user"
    assert payload["mobile_sid"] not in json.dumps(stored, default=str)
    assert stored["sid_hash"] == mobile.digest(payload["mobile_sid"])
    assert result["device_id"] == stored["id"]
    assert len(database.users.documents) == 2
    assert not database.xray_clients.documents and not database.orders.documents
    assert PASSWORD not in json.dumps(stored, default=str)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app()), base_url="https://vpntea.store") as client:
        response = await client.get("/existing-customer-api", headers={"Authorization": "Bearer " + result["token"]})
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_wrong_password_and_disabled_user_do_not_issue_sessions(database):
    for email, password in [("a@example.test", "wrong"), ("missing@example.test", PASSWORD)]:
        with pytest.raises(HTTPException) as error:
            await mobile.email_login(database, {"email": email, "password": password, "installation_id": INSTALLATION}, "127.0.0.1")
        assert error.value.status_code == 401
    database.users.documents[0]["status"] = "disabled"
    with pytest.raises(HTTPException) as error:
        await login(database)
    assert error.value.status_code == 401 and not database.mobile_sessions.documents


@pytest.mark.asyncio
async def test_relogin_same_installation_revokes_old_session_but_not_another_device(database):
    old, old_payload = await login(database)
    other, other_payload = await login(database, installation=str(uuid.uuid4()))
    fresh, fresh_payload = await login(database)
    with pytest.raises(HTTPException) as error:
        await mobile.validate_session(database, old_payload)
    assert error.value.status_code == 401
    assert await mobile.validate_session(database, other_payload)
    assert await mobile.validate_session(database, fresh_payload)
    assert fresh["device_id"] != old["device_id"]


@pytest.mark.asyncio
async def test_account_is_real_owner_data_sanitized_and_uses_actual_order_plan(database):
    own = await profile(database, name="Премиум 12 месяцев")
    foreign = await profile(database, owner="b", name="Не чужой тариф")
    result, payload = await login(database)
    await login(database, owner="b")
    response = await mobile.account(database, payload)
    assert response["subscription"] == {"status": "active", "plan_name": "Премиум 12 месяцев", "expires_at": own["expires_at"],
        "lifetime": False, "device_limit": 1, "traffic_used_bytes": 1024, "traffic_limit_bytes": 100 * 1073741824}
    assert [row["id"] for row in response["profiles"]] == [own["id"]]
    assert response["devices"][0]["id"] == result["device_id"] and response["devices"][0]["current"]
    assert {row["id"] for row in response["servers"]} == {"DE", "NL"}
    assert all(row["available"] for row in response["servers"])
    public = json.dumps(response, ensure_ascii=False)
    assert all(secret not in public for secret in [PASSWORD, own["uuid"], own["sub_token"], foreign["id"], "sid_hash", "installation_key", "password_hash"])
    assert response["requires_session_upgrade"] is False
    # Actual service output consumed by Android contract tests; synthetic data.
    from pathlib import Path
    Path("/tmp/teavpn-native-account-fixture.json").write_text(json.dumps(response, ensure_ascii=False))


@pytest.mark.asyncio
async def test_plan_lookup_and_unknown_plan_fallback_never_assume_max(database):
    await profile(database, name=None)
    database.orders.documents[0]["plan_id"] = "plan-a"
    database.plans.documents.append({"id": "plan-a", "name": "Реальный тариф"})
    payload = {"sub": "owner-a", "role": "user"}
    assert (await mobile.account(database, payload))["subscription"]["plan_name"] == "Реальный тариф"
    database.plans.documents.clear()
    assert (await mobile.account(database, payload))["subscription"]["plan_name"] == "VPN-доступ"


@pytest.mark.asyncio
async def test_current_subscription_traffic_excludes_expired_profile_history(database):
    own = await profile(database)
    expired = {**own, "id": "expired-profile", "uuid": str(uuid.uuid4()), "sub_token": "synthetic-expired-secret",
        "expires_at": (database.clock - timedelta(days=1)).isoformat(), "traffic_limit_gb": 1000,
        "traffic_used_bytes": 107374182400}
    await database.xray_clients.insert_one(expired)
    response = await mobile.account(database, {"sub": "owner-a", "role": "user"})
    assert response["subscription"]["traffic_used_bytes"] == own["traffic_used_bytes"]
    assert response["subscription"]["traffic_limit_bytes"] == 100 * 1073741824
    assert response["subscription"]["device_limit"] == 1
    history = next(row for row in response["profiles"] if row["id"] == "expired-profile")
    assert history["status"] == "expired" and history["traffic_used_bytes"] == expired["traffic_used_bytes"]


@pytest.mark.asyncio
async def test_new_estonia_country_builds_a_mobile_reality_profile(database):
    own = await profile(database)
    await database.servers.insert_one({"id": "tea-ee", "status": "active", "country_code": "EE", "country": "Estonia"})
    _, payload = await login(database)
    response = await mobile.vpn_config(database, payload, {"country": "EE", "profile_id": own["id"]})
    outbound = response["config"]["outbounds"][0]
    assert response["country"] == "EE"
    assert outbound["settings"]["vnext"][0]["address"] == "144.31.178.194"
    assert outbound["settings"]["vnext"][0]["users"][0]["id"] == own["uuid"]
    assert outbound["streamSettings"]["security"] == "reality"


@pytest.mark.asyncio
async def test_vpn_config_selects_only_paid_owned_profile_and_one_country(database):
    own = await profile(database)
    foreign = await profile(database, owner="b")
    _, payload = await login(database)
    response = await mobile.vpn_config(database, payload, {"country": "NL", "profile_id": own["id"]})
    outbounds = response["config"]["outbounds"]
    assert response["country"] == "NL" and response["profile_id"] == own["id"]
    assert len([row for row in outbounds if row["protocol"] == "vless"]) == 1
    assert outbounds[0]["settings"]["vnext"][0]["users"][0]["id"] == own["uuid"]
    assert response["config"]["inbounds"] == [] and "geoip:" not in json.dumps(response) and "geosite:" not in json.dumps(response)
    assert response["refresh_after"] == 300 and datetime.fromisoformat(response["expires_at"]) <= database.clock + timedelta(minutes=15)
    for body, code in [({"country": "NL", "profile_id": foreign["id"]}, 403), ({"country": "US"}, 422)]:
        with pytest.raises(HTTPException) as error:
            await mobile.vpn_config(database, payload, body)
        assert error.value.status_code == code
    database.orders.documents[0]["status"] = "refunded"
    with pytest.raises(HTTPException) as error:
        await mobile.vpn_config(database, payload, {"country": "NL"})
    assert error.value.status_code == 403


@pytest.mark.asyncio
async def test_legacy_jwt_reads_account_but_cannot_create_native_vpn_config(database):
    await profile(database)
    payload = {"sub": "owner-a", "role": "user"}
    assert (await mobile.account(database, payload))["requires_session_upgrade"] is True
    with pytest.raises(HTTPException) as error:
        await mobile.vpn_config(database, payload, {"country": "NL"})
    assert error.value.status_code == 401


@pytest.mark.asyncio
async def test_vpn_config_lease_never_outlives_mobile_session_or_jwt(database):
    await profile(database)
    _, payload = await login(database)
    expiry = database.clock + timedelta(seconds=30)
    database.mobile_sessions.documents[0]["expires_at"] = expiry.isoformat()
    response = await mobile.vpn_config(database, payload, {"country": "NL"})
    assert datetime.fromisoformat(response["expires_at"]) == expiry
    payload["exp"] = int((database.clock + timedelta(seconds=10)).timestamp())
    response = await mobile.vpn_config(database, payload, {"country": "NL"})
    assert datetime.fromisoformat(response["expires_at"]).timestamp() == payload["exp"]


@pytest.mark.asyncio
async def test_device_revocation_is_owner_scoped_and_invalidates_existing_customer_apis(database):
    own, payload = await login(database)
    foreign, _ = await login(database, owner="b")
    with pytest.raises(HTTPException) as error:
        await mobile.revoke_device(database, payload, foreign["device_id"])
    assert error.value.status_code == 404
    assert await mobile.revoke_device(database, payload, own["device_id"]) == {"revoked": True}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app()), base_url="https://vpntea.store") as client:
        headers = {"Authorization": "Bearer " + own["token"]}
        assert (await client.get("/existing-customer-api", headers=headers)).status_code == 401
        assert (await client.get("/api/mobile/v1/account", headers=headers)).status_code == 401
    assert database.mobile_sessions.documents[0]["status"] == "revoked"


@pytest.mark.asyncio
async def test_heartbeat_reports_only_authenticated_phone_session(database):
    _, payload = await login(database)
    assert await mobile.device_heartbeat(database, payload, {"vpn_connected": True}) == {"accepted": True}
    assert database.mobile_sessions.documents[0]["vpn_connected_reported"] is True
    database.mobile_sessions.documents[0]["expires_at"] = (database.clock - timedelta(seconds=1)).isoformat()
    with pytest.raises(HTTPException) as error:
        await mobile.device_heartbeat(database, payload, {"vpn_connected": True})
    assert error.value.status_code == 401


@pytest.mark.asyncio
async def test_telegram_pkce_start_has_no_secrets_in_urls_or_public_status(database):
    request = await start(database)
    row = database.mobile_auth_requests.documents[0]
    assert request["device_code"] not in json.dumps(row, default=str) and VERIFIER not in json.dumps(row, default=str)
    assert row["code_hash"] == mobile.digest(request["device_code"])
    assert urlsplit(request["verification_url"]).netloc == "vpntea.store"
    public = await mobile.telegram_request(database, request["request_id"])
    assert "device_code" not in public and "challenge" not in public
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app()), base_url="https://vpntea.store") as client:
        response = await client.get(request["verification_url"])
    assert response.status_code == 302 and response.headers["location"] == "https://t.me/TeaVPNTestBot?startapp=mobile_" + request["request_id"]
    assert response.headers["cache-control"] == "no-store" and response.headers["referrer-policy"] == "no-referrer"


@pytest.mark.asyncio
async def test_telegram_requires_private_code_pkce_and_rate_bounded_poll(database):
    request = await start(database)
    for body in [poll(request, code_verifier="x" * 64), poll(request, device_code="mdd_" + "x" * 43)]:
        with pytest.raises(HTTPException) as error:
            await mobile.telegram_poll(database, body, "127.0.0.1")
        assert error.value.status_code == 401
    assert await mobile.telegram_poll(database, poll(request), "127.0.0.1") == {"status": "pending", "interval": 3}
    with pytest.raises(HTTPException) as error:
        await mobile.telegram_poll(database, poll(request), "127.0.0.1")
    assert error.value.status_code == 429
    database.clock += timedelta(minutes=11)
    with pytest.raises(HTTPException) as error:
        await mobile.telegram_poll(database, poll(request), "127.0.0.1")
    assert error.value.status_code == 410


@pytest.mark.asyncio
async def test_signed_telegram_confirmation_requires_matching_request_and_existing_numeric_identity(database):
    request = await start(database)
    for body, code in [
        (confirmation(database, request, user_id=999), 403),
        (confirmation(database, request, init_data=signed(database, request, start_param="mobile_mra_" + "a" * 24)), 403),
        (confirmation(database, request, user_code="AAAA-BBBB"), 403),
        (confirmation(database, request, init_data="unsigned-nickname-TeaFather"), 401),
        (confirmation(database, request, init_data=signed(database, request, auth_date=str(int(database.clock.timestamp()) - 60))), 403),
    ]:
        with pytest.raises(HTTPException) as error:
            await mobile.telegram_confirm(database, body, "127.0.0.1")
        assert error.value.status_code == code
    assert len(database.users.documents) == 2 and not database.mobile_sessions.documents
    assert await mobile.telegram_confirm(database, confirmation(database, request), "127.0.0.1") == {"confirmed": True}
    assert await mobile.telegram_confirm(database, confirmation(database, request), "127.0.0.1") == {"confirmed": True}
    with pytest.raises(HTTPException) as error:
        await mobile.telegram_confirm(database, confirmation(database, request, user_id=456), "127.0.0.1")
    assert error.value.status_code == 409


@pytest.mark.asyncio
async def test_telegram_exchange_is_transactional_single_use_and_duplicate_is_410(database):
    request = await start(database)
    await mobile.telegram_confirm(database, confirmation(database, request), "127.0.0.1")
    results = await asyncio.gather(*(mobile.telegram_poll(database, poll(request), "127.0.0.1") for _ in range(2)), return_exceptions=True)
    approved = [row for row in results if isinstance(row, dict)]
    errors = [row for row in results if isinstance(row, HTTPException)]
    assert len(approved) == 1 and len(errors) == 1 and errors[0].status_code == 410
    assert approved[0]["status"] == "approved" and dependencies.verify_jwt_token(approved[0]["token"])["sub"] == "owner-a"
    assert len(database.mobile_sessions.documents) == 1
    assert "code_hash" not in database.mobile_auth_requests.documents[0]
    with pytest.raises(HTTPException) as error:
        await mobile.telegram_poll(database, poll(request), "127.0.0.1")
    assert error.value.status_code == 410


@pytest.mark.asyncio
async def test_telegram_session_insert_failure_rolls_back_consumption(database, monkeypatch):
    request = await start(database)
    await mobile.telegram_confirm(database, confirmation(database, request), "127.0.0.1")
    original = database.mobile_sessions.insert_one
    async def unavailable(*args, **kwargs):
        raise RuntimeError("Synthetic storage failure")
    monkeypatch.setattr(database.mobile_sessions, "insert_one", unavailable)
    with pytest.raises(RuntimeError):
        await mobile.telegram_poll(database, poll(request), "127.0.0.1")
    row = database.mobile_auth_requests.documents[0]
    assert row["status"] == "approved" and row["code_hash"] == mobile.digest(request["device_code"])
    assert not database.mobile_sessions.documents
    monkeypatch.setattr(database.mobile_sessions, "insert_one", original)
    assert (await mobile.telegram_poll(database, poll(request), "127.0.0.1"))["status"] == "approved"


@pytest.mark.asyncio
async def test_telegram_disabled_account_cannot_exchange_or_create_a_user(database):
    request = await start(database)
    await mobile.telegram_confirm(database, confirmation(database, request), "127.0.0.1")
    database.users.documents[0]["status"] = "disabled"
    with pytest.raises(HTTPException) as error:
        await mobile.telegram_poll(database, poll(request), "127.0.0.1")
    assert error.value.status_code == 403
    assert not database.mobile_sessions.documents and len(database.users.documents) == 2


@pytest.mark.asyncio
async def test_email_bruteforce_is_rate_bounded_without_storing_address_or_password(database):
    for _ in range(20):
        with pytest.raises(HTTPException) as error:
            await mobile.email_login(database, {"email": "a@example.test", "password": "wrong", "installation_id": INSTALLATION}, "127.0.0.1")
        assert error.value.status_code == 401
    with pytest.raises(HTTPException) as error:
        await mobile.email_login(database, {"email": "a@example.test", "password": PASSWORD, "installation_id": INSTALLATION}, "127.0.0.1")
    assert error.value.status_code == 429
    assert "a@example.test" not in json.dumps(database.router_rate_limits.documents, default=str)


@pytest.mark.asyncio
async def test_missing_telegram_service_key_is_honest_503(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", raising=False)
    with pytest.raises(HTTPException) as error:
        await mobile.bot_username()
    assert error.value.status_code == 503


@pytest.mark.asyncio
async def test_routes_role_origin_input_redaction_and_private_cache_policy(database):
    application = app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url="https://vpntea.store") as client:
        response = await client.get("/api/mobile/v1/account")
        assert response.status_code == 401 and response.headers["cache-control"] == "no-store"
        admin_token = dependencies.create_jwt_token("owner-a", "superadmin")
        response = await client.get("/api/mobile/v1/account", headers={"Authorization": "Bearer " + admin_token})
        assert response.status_code == 403
        secret = "MUST_NOT_ECHO_THE_SECRET"
        response = await client.post("/api/mobile/v1/auth/email", json={"email": "a@example.test", "password": secret, "installation_id": secret})
        assert response.status_code == 422 and secret not in response.text and response.headers["cache-control"] == "no-store"
        request = await start(database)
        response = await client.post("/api/mobile/v1/auth/telegram/confirm", json=confirmation(database, request), headers={"Origin": "https://evil.example"})
        assert response.status_code == 403
        response = await client.post("/api/mobile/v1/auth/telegram/confirm", json=confirmation(database, request), headers={"Origin": "https://vpntea.store"})
        assert response.status_code == 200
        body = confirmation(database, request, consent=False)
        response = await client.post("/api/mobile/v1/auth/telegram/confirm", json=body, headers={"Origin": "https://vpntea.store"})
        assert response.status_code == 422
