"""Webhook administration uses the active bot and never forwards its updates elsewhere."""
import json

import httpx
import pytest
from fastapi import FastAPI, HTTPException

from routes import admin


MOBILE_TOKEN = "98765:synthetic-mobile-only"
LEGACY_TOKEN = "12345:synthetic-legacy-only"
SECRET = "synthetic_webhook_secret"
SITE = "https://shop.example.test"
MOBILE_PATH = "/api/mobile/v1/auth/telegram/webhook"
LEGACY_PATH = "/api/telegram/webhook"


@pytest.fixture
def telegram(monkeypatch):
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", MOBILE_TOKEN)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", LEGACY_TOKEN)
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("WEBAPP_URL", SITE + "/")
    requests = []
    responses = {}

    def handler(request):
        requests.append(request)
        result = responses.get(request.url.path.rsplit("/", 1)[-1], {"ok": True, "result": True})
        if isinstance(result, Exception):
            raise result
        if isinstance(result, httpx.Response):
            return result
        return httpx.Response(200, json=result)

    original = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: original(
        transport=httpx.MockTransport(handler), **kwargs))
    return requests, responses


@pytest.mark.asyncio
@pytest.mark.parametrize("scoped, token, path", [
    (True, MOBILE_TOKEN, MOBILE_PATH),
    (False, LEGACY_TOKEN, LEGACY_PATH),
])
async def test_setup_targets_matching_handler_with_secret_and_preserves_queue(telegram, monkeypatch, scoped, token, path):
    requests, _ = telegram
    if not scoped:
        monkeypatch.delenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN")
    result = await admin.admin_set_webhook(admin={"role": "superadmin"})
    assert result == {"success": True, "webhook_url": SITE + path}
    assert len(requests) == 1 and requests[0].url.path == "/bot" + token + "/setWebhook"
    assert json.loads(requests[0].content) == {
        "url": SITE + path,
        "secret_token": SECRET,
        "allowed_updates": ["message", "callback_query", "pre_checkout_query"],
        "drop_pending_updates": False,
    }


@pytest.mark.asyncio
async def test_exact_active_handler_override_remains_supported(telegram):
    result = await admin.admin_set_webhook(webhook_url=SITE + MOBILE_PATH, admin={})
    assert result["webhook_url"] == SITE + MOBILE_PATH


@pytest.mark.asyncio
@pytest.mark.parametrize("url", [
    "https://elsewhere.example.test" + MOBILE_PATH,
    SITE + LEGACY_PATH,
    SITE + "/api/web-hook",
    SITE + MOBILE_PATH + "?forward=elsewhere",
    SITE + MOBILE_PATH + "#fragment",
    "http://shop.example.test" + MOBILE_PATH,
    "",
])
async def test_setup_rejects_unrelated_override_before_calling_telegram(telegram, url):
    requests, _ = telegram
    with pytest.raises(HTTPException) as error:
        await admin.admin_set_webhook(webhook_url=url, admin={})
    assert error.value.status_code == 400
    assert not requests


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["secret", "token"])
async def test_setup_missing_configuration_never_registers_unprotected_handler(telegram, monkeypatch, missing):
    requests, _ = telegram
    if missing == "secret":
        monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET")
    else:
        monkeypatch.delenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN")
        monkeypatch.delenv("TELEGRAM_BOT_TOKEN")
    with pytest.raises(HTTPException):
        await admin.admin_set_webhook(admin={})
    assert not requests


@pytest.mark.asyncio
async def test_status_queries_effective_mobile_bot_even_when_legacy_is_unconfigured(telegram, monkeypatch):
    requests, responses = telegram
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN")
    responses.update({
        "getMe": {"ok": True, "result": {"username": "SyntheticOfficialBot"}},
        "getWebhookInfo": {"ok": True, "result": {
            "url": SITE + MOBILE_PATH, "pending_update_count": 17,
            "last_error_message": "Wrong response: 503",
        }},
    })
    assert await admin.admin_get_webhook_info(admin={}) == {
        "configured": True, "webhook_url": SITE + MOBILE_PATH,
        "pending_updates": 17, "bot_username": "SyntheticOfficialBot", "last_error": "Wrong response: 503",
    }
    assert len(requests) == 2 and all("/bot" + MOBILE_TOKEN + "/" in r.url.path for r in requests)


@pytest.mark.asyncio
async def test_unconfigured_status_makes_no_requests(telegram, monkeypatch):
    requests, _ = telegram
    monkeypatch.delenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN")
    assert (await admin.admin_get_webhook_info(admin={}))["configured"] is False
    assert not requests


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["getWebhookInfo", "setWebhook"])
@pytest.mark.parametrize("failure", ["transport", "http", "telegram"])
async def test_upstream_failures_never_expose_token_or_secret(telegram, caplog, operation, failure):
    _, responses = telegram
    private_url = "https://api.telegram.org/bot" + MOBILE_TOKEN + "/" + operation
    responses[operation] = {
        "transport": httpx.RequestError("failed " + private_url + " " + SECRET),
        "http": httpx.Response(401, json={"description": MOBILE_TOKEN}),
        "telegram": {"ok": False, "description": MOBILE_TOKEN + " " + SECRET},
    }[failure]
    if operation == "setWebhook":
        with pytest.raises(HTTPException) as error:
            await admin.admin_set_webhook(admin={})
        result = error.value.detail
    else:
        result = json.dumps(await admin.admin_get_webhook_info(admin={}))
    assert MOBILE_TOKEN not in str(result) and SECRET not in str(result)
    assert MOBILE_TOKEN not in caplog.text and SECRET not in caplog.text


@pytest.mark.asyncio
async def test_webhook_admin_routes_require_authentication():
    application = FastAPI()
    application.include_router(admin.router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url="https://shop.example.test") as client:
        for method, path in [("GET", "/admin/telegram/webhook-info"), ("POST", "/admin/telegram/set-webhook")]:
            response = await client.request(method, path)
            assert response.status_code in {401, 403}
