"""Customer web sign-in follows the configured official Telegram bot."""
import hashlib
import hmac
import json
from urllib.parse import urlencode

import httpx
import pytest
from fastapi import FastAPI

from core import dependencies
from routes import auth
from test_mobile_account import database


MOBILE_TOKEN = "77777:synthetic-official-bot-key"
LEGACY_TOKEN = "88888:synthetic-legacy-bot-key"


def signed_request(flow, token, auth_date, user_id=123):
    if flow == "webapp":
        values = {"auth_date": str(auth_date), "user": json.dumps({"id": user_id, "first_name": "Synthetic"})}
        key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    else:
        values = {"id": user_id, "auth_date": auth_date, "first_name": "Synthetic"}
        key = hashlib.sha256(token.encode()).digest()
    check = "\n".join(f"{key}={value}" for key, value in sorted(values.items()))
    values["hash"] = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()
    return {"init_data": urlencode(values)} if flow == "webapp" else values


async def sign_in(flow, data):
    application = FastAPI()
    application.include_router(auth.router, prefix="/api")
    endpoint = "/api/auth/telegram" if flow == "webapp" else "/api/auth/telegram-auth"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url="https://example.test") as client:
        return await client.post(endpoint, json=data)


@pytest.mark.asyncio
@pytest.mark.parametrize("flow", ["webapp", "widget"])
@pytest.mark.parametrize("configuration", ["mobile_only", "mobile_preferred", "legacy_fallback"])
async def test_sign_in_uses_effective_customer_bot(database, monkeypatch, flow, configuration):
    mobile = MOBILE_TOKEN if configuration != "legacy_fallback" else ""
    legacy = LEGACY_TOKEN if configuration != "mobile_only" else ""
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", mobile)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", legacy)
    response = await sign_in(flow, signed_request(flow, mobile or legacy, int(database.clock.timestamp())))
    assert response.status_code == 200
    payload = dependencies.verify_jwt_token(response.json()["token"])
    assert payload["sub"] == "owner-a" and payload["role"] == "user"
    assert response.json()["user"]["id"] == "owner-a"
    assert len(database.users.documents) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("flow", ["webapp", "widget"])
@pytest.mark.parametrize("invalid", ["wrong_token", "expired", "future", "tampered", "unconfigured"])
async def test_sign_in_rejects_invalid_official_bot_proofs(database, monkeypatch, flow, invalid):
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", MOBILE_TOKEN if invalid != "unconfigured" else "")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", LEGACY_TOKEN if invalid == "wrong_token" else "")
    timestamp = int(database.clock.timestamp())
    if invalid == "expired":
        timestamp -= 601
    elif invalid == "future":
        timestamp += 60
    data = signed_request(flow, LEGACY_TOKEN if invalid == "wrong_token" else MOBILE_TOKEN, timestamp)
    if invalid == "tampered":
        if flow == "webapp":
            data["init_data"] += "&start_param=unsigned"
        else:
            data["id"] = 456
    response = await sign_in(flow, data)
    assert response.status_code == 401
    assert len(database.users.documents) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("flow", ["webapp", "widget"])
@pytest.mark.parametrize("blocked", [None, "identity", "canonical"])
async def test_official_bot_sign_in_preserves_canonical_owner_checks(database, monkeypatch, flow, blocked):
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", MOBILE_TOKEN)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    alias = {"id": "owner-alias", "status": "active", "telegram_id": "789",
             "identity_key": "telegram:789", "canonical_user_id": "owner-a"}
    database.users.documents.append(alias)
    if blocked == "identity":
        alias["status"] = "disabled"
    elif blocked == "canonical":
        database.users.documents[0]["status"] = "disabled"
    response = await sign_in(flow, signed_request(flow, MOBILE_TOKEN, int(database.clock.timestamp()), user_id=789))
    if blocked:
        assert response.status_code == 403
        assert "token" not in response.json()
    else:
        assert response.status_code == 200
        payload = dependencies.verify_jwt_token(response.json()["token"])
        assert payload["sub"] == "owner-a" and payload["customer_identity_id"] == "owner-alias"
    assert len(database.users.documents) == 3
