"""Chat fallback authentication with mocked Telegram only, never real messages."""
import copy
import json
import sys
from datetime import timedelta
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException

from core import dependencies
from services import mobile_account as mobile
from test_mobile_account import database, start, poll, confirmation, app

REAL_METADATA = mobile.bot_metadata
REAL_BOT_CALL = mobile.bot_call


@pytest.fixture
def bot(database, monkeypatch):
    calls = []
    monkeypatch.delenv("TEAVPN_TELEGRAM_HTML_WIDGETS", raising=False)
    async def metadata():
        return {"id": 777, "username": "TeaVPNTestBot", "has_main_web_app": False}
    async def call(method, payload):
        calls.append((method, copy.deepcopy(payload)))
        if method == "sendMessage":
            return {"message_id": 900, "chat": {"id": payload["chat_id"], "type": "private"}, "from": {"id": 777, "is_bot": True}}
        return True
    monkeypatch.setattr(mobile, "bot_metadata", metadata)
    monkeypatch.setattr(mobile, "bot_call", call)
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "synthetic-webhook-secret")
    return database, calls


def message(db, request, sender=123, **changes):
    return {"update_id": 1, "message": {"message_id": 10, "date": int(db.clock.timestamp()),
        "chat": {"id": sender, "type": "private"}, "from": {"id": sender, "is_bot": False, "username": "synthetic_owner"},
        "text": "/start mobile_" + request["request_id"], **changes}}


def callback(request, calls, sender=123, reject=False, **changes):
    offer = next(payload for method, payload in calls if method == "sendMessage" and "reply_markup" in payload)
    data = offer["reply_markup"]["inline_keyboard"][0][1 if reject else 0]["callback_data"]
    return {"update_id": 2, "callback_query": {"id": "synthetic-callback-id", "from": {"id": sender, "is_bot": False}, "data": data,
        "message": {"message_id": 900, "chat": {"id": sender, "type": "private"}, "from": {"id": 777, "is_bot": True}}, **changes}}


@pytest.mark.asyncio
async def test_chat_flow_redirect_uses_start_and_never_main_app(bot):
    db, calls = bot
    request = await start(db)
    assert request["auth_flow"] == "bot"
    assert await mobile.telegram_open(db, request["request_id"]) == "https://t.me/TeaVPNTestBot?start=mobile_" + request["request_id"]
    assert not calls
    with pytest.raises(HTTPException) as error:
        await mobile.telegram_confirm(db, confirmation(db, request), "127.0.0.1")
    assert error.value.status_code == 403


@pytest.mark.asyncio
async def test_configured_username_cannot_bypass_getme_and_cache_is_key_scoped(database, monkeypatch):
    calls = []
    async def call(method, payload):
        calls.append(method)
        return {"id": 777, "is_bot": True, "username": "TeaVPNTestBot", "has_main_web_app": False}
    monkeypatch.setattr(mobile, "bot_metadata", REAL_METADATA)
    monkeypatch.setattr(mobile, "bot_call", call)
    monkeypatch.setattr(mobile, "_bot_cache", None)
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", "12345:synthetic-mobile-key")
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_USERNAME", "TeaVPNTestBot")
    assert (await mobile.bot_metadata())["has_main_web_app"] is False
    assert (await mobile.bot_metadata())["id"] == 777 and calls == ["getMe"]
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", "12345:another-synthetic-key")
    assert (await mobile.bot_metadata())["id"] == 777 and calls == ["getMe", "getMe"]
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_USERNAME", "OtherBot")
    monkeypatch.setattr(mobile, "_bot_cache", None)
    with pytest.raises(HTTPException) as error:
        await mobile.bot_metadata()
    assert error.value.status_code == 503


@pytest.mark.asyncio
async def test_webhook_secret_is_checked_before_body_and_all_responses_are_private(bot):
    db, calls = bot
    request = await start(db)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app()), base_url="https://vpntea.store") as client:
        for headers in [{}, {"X-Telegram-Bot-Api-Secret-Token": "wrong"}]:
            response = await client.post("/api/mobile/v1/auth/telegram/webhook", content=b"bad-json", headers=headers)
            assert response.status_code == 403 and response.headers["cache-control"] == "no-store"
        headers = {"X-Telegram-Bot-Api-Secret-Token": "synthetic-webhook-secret"}
        response = await client.post("/api/mobile/v1/auth/telegram/webhook", json=message(db, request), headers=headers)
        assert response.status_code == 200 and response.json() == {"ok": True}
        response = await client.post("/api/mobile/v1/auth/telegram/webhook", content=b"{" * 65537, headers=headers)
        assert response.status_code == 413
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_start_only_offers_consent_and_duplicate_does_not_send_again(bot):
    db, calls = bot
    request = await start(db)
    update = message(db, request)
    assert await mobile.telegram_webhook(db, update) == {"ok": True}
    await mobile.telegram_webhook(db, update)
    assert len(calls) == 1 and calls[0][0] == "sendMessage"
    sent = calls[0][1]
    assert request["user_code"] in sent["text"] and "Synthetic Android" in sent["text"]
    assert "parse_mode" not in sent
    for button in sent["reply_markup"]["inline_keyboard"][0]:
        assert len(button["callback_data"].encode()) <= 64
        assert button["callback_data"] not in json.dumps(db.mobile_auth_requests.documents, default=str)
    row = db.mobile_auth_requests.documents[0]
    assert row["status"] == "pending" and row["offered_tg_id"] == 123 and row["offer_message_id"] == 900
    assert await mobile.telegram_poll(db, poll(request), "127.0.0.1") == {"status": "pending", "interval": 3}
    assert not db.mobile_sessions.documents


@pytest.mark.asyncio
async def test_group_forged_sender_stale_and_unknown_numeric_user_cannot_approve(bot):
    db, calls = bot
    request = await start(db)
    cases = [message(db, request, chat={"id": 123, "type": "group"}),
        message(db, request, chat={"id": 456, "type": "private"}),
        message(db, request, date=int(db.clock.timestamp()) - 60),
        message(db, request, text="/start@OtherBot mobile_" + request["request_id"])]
    for update in cases:
        await mobile.telegram_webhook(db, update)
    assert not calls and "offered_tg_id" not in db.mobile_auth_requests.documents[0]
    await mobile.telegram_webhook(db, message(db, request, sender=999))
    assert len(calls) == 1 and "reply_markup" not in calls[0][1]
    assert "offered_tg_id" not in db.mobile_auth_requests.documents[0]
    assert len(db.users.documents) == 2


@pytest.mark.asyncio
async def test_offer_cannot_be_rebound_to_another_telegram_account(bot):
    db, calls = bot
    request = await start(db)
    await mobile.telegram_webhook(db, message(db, request))
    await mobile.telegram_webhook(db, message(db, request, sender=456))
    assert len(calls) == 1 and db.mobile_auth_requests.documents[0]["offered_tg_id"] == 123


@pytest.mark.asyncio
async def test_callback_requires_nonce_private_chat_sender_bot_and_offered_message(bot):
    db, calls = bot
    request = await start(db)
    await mobile.telegram_webhook(db, message(db, request))
    original = callback(request, calls)
    variations = [callback(request, calls, sender=456), callback(request, calls, data="ma:" + request["request_id"] + ":" + "x" * 24)]
    for key, value in [("message_id", 901), ("chat", {"id": 123, "type": "group"}), ("from", {"id": 888, "is_bot": True})]:
        changed = copy.deepcopy(original)
        changed["callback_query"]["message"][key] = value
        variations.append(changed)
    for update in variations:
        await mobile.telegram_webhook(db, update)
        assert db.mobile_auth_requests.documents[0]["status"] == "pending"
    assert not db.mobile_sessions.documents


@pytest.mark.asyncio
async def test_callback_approval_is_idempotent_and_pkce_exchange_stays_one_use(bot):
    db, calls = bot
    request = await start(db)
    await mobile.telegram_webhook(db, message(db, request))
    update = callback(request, calls)
    await mobile.telegram_webhook(db, update)
    await mobile.telegram_webhook(db, update)
    assert db.mobile_auth_requests.documents[0]["status"] == "approved"
    assert not db.mobile_sessions.documents
    assert sum(method == "editMessageText" for method, _ in calls) == 1
    with pytest.raises(HTTPException) as error:
        await mobile.telegram_poll(db, poll(request, code_verifier="x" * 64), "127.0.0.1")
    assert error.value.status_code == 401
    result = await mobile.telegram_poll(db, poll(request), "127.0.0.1")
    assert dependencies.verify_jwt_token(result["token"])["sub"] == "owner-a"
    with pytest.raises(HTTPException) as error:
        await mobile.telegram_poll(db, poll(request), "127.0.0.1")
    assert error.value.status_code == 410 and len(db.mobile_sessions.documents) == 1


@pytest.mark.asyncio
async def test_reject_is_terminal_and_cannot_later_be_approved(bot):
    db, calls = bot
    request = await start(db)
    await mobile.telegram_webhook(db, message(db, request))
    await mobile.telegram_webhook(db, callback(request, calls, reject=True))
    await mobile.telegram_webhook(db, callback(request, calls))
    row = db.mobile_auth_requests.documents[0]
    assert row["status"] == "denied" and "code_hash" not in row
    with pytest.raises(HTTPException) as error:
        await mobile.telegram_poll(db, poll(request), "127.0.0.1")
    assert error.value.status_code == 410 and not db.mobile_sessions.documents


@pytest.mark.asyncio
async def test_expired_or_disabled_account_cannot_use_offer_button(bot):
    db, calls = bot
    request = await start(db)
    await mobile.telegram_webhook(db, message(db, request))
    update = callback(request, calls)
    db.users.documents[0]["status"] = "disabled"
    await mobile.telegram_webhook(db, update)
    assert db.mobile_auth_requests.documents[0]["status"] == "pending"
    db.users.documents[0]["status"] = "active"
    db.clock += timedelta(minutes=11)
    await mobile.telegram_webhook(db, update)
    assert db.mobile_auth_requests.documents[0]["status"] == "pending" and not db.mobile_sessions.documents


@pytest.mark.asyncio
async def test_mobile_only_key_does_not_enable_legacy_bot_replies(bot, monkeypatch):
    db, calls = bot
    delegated = []
    async def process(update, db):
        delegated.append(update)
    monkeypatch.setitem(sys.modules, "telegram_bot", SimpleNamespace(process_webhook=process))
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", "12345:mobile-key")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    ordinary = message(db, {"request_id": "unused"}, text="/start shop")
    assert await mobile.telegram_webhook(db, ordinary) == {"ok": True}
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "12345:different-legacy-bot")
    await mobile.telegram_webhook(db, ordinary)
    assert not delegated and len(calls) == 2
    assert all(method == "sendMessage" and payload["chat_id"] == 123 for method, payload in calls)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "12345:mobile-key")
    await mobile.telegram_webhook(db, ordinary)
    assert delegated == [ordinary] and len(calls) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("command", ["/help", "/help@TeaVPNTestBot", "/help@teavpntestbot", "/help extra"])
async def test_native_help_explains_code_flow_without_creating_account_or_access(bot, monkeypatch, command):
    db, calls = bot
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", "12345:mobile-only-key")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    before = {name: copy.deepcopy(getattr(db, name).documents) for name in (
        "users", "xray_clients", "orders", "router_devices", "router_test_grants", "router_operator_grants", "mobile_sessions", "mobile_auth_requests")}
    update = message(db, {"request_id": "unused"}, sender=999, text=command,
        **{"from": {"id": 999, "is_bot": False, "first_name": "<b>Untrusted name</b>"}})
    assert await mobile.telegram_webhook(db, update) == {"ok": True}
    assert len(calls) == 1 and calls[0][0] == "sendMessage"
    sent = calls[0][1]
    assert sent["chat_id"] == 999 and "Войти через Telegram" in sent["text"]
    assert "сравните код" in sent["text"] and "email" in sent["text"]
    assert "Untrusted name" not in sent["text"] and "parse_mode" not in sent
    assert [row[0]["web_app"]["url"] for row in sent["reply_markup"]["inline_keyboard"]] == [
        "https://vpntea.store/tg/shop", "https://vpntea.store/tg/subscriptions", "https://vpntea.store/tg/support"]
    assert before == {name: getattr(db, name).documents for name in before}


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["/start", "/start shop", "/start@TeaVPNTestBot shop", "/start auth",
                                  "/unknown", "/shop", "Привет", "Хочу купить роутер"])
async def test_scoped_bot_opens_real_mini_app_storefront_for_private_messages(bot, monkeypatch, text):
    db, calls = bot
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", "12345:mobile-only-key")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    await mobile.telegram_webhook(db, message(db, {"request_id": "unused"}, sender=999, text=text))
    assert len(calls) == 1 and calls[0][0] == "sendMessage"
    sent = calls[0][1]
    assert sent["chat_id"] == 999 and "Mini App" in sent["text"]
    assert "подписки" in sent["text"] and "parse_mode" not in sent
    buttons = [row[0] for row in sent["reply_markup"]["inline_keyboard"]]
    assert [button["web_app"]["url"] for button in buttons] == [
        "https://vpntea.store/tg/shop", "https://vpntea.store/tg/subscriptions", "https://vpntea.store/tg/support"]
    assert all(set(button) == {"text", "web_app"} for button in buttons)
    assert len(db.users.documents) == 2
    assert not db.mobile_auth_requests.documents and not db.mobile_sessions.documents
    assert not db.orders.documents and not db.xray_clients.documents and not db.router_devices.documents


@pytest.mark.asyncio
async def test_scoped_bot_paysupport_explains_where_to_get_order_help(bot, monkeypatch):
    db, calls = bot
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", "12345:mobile-only-key")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    await mobile.telegram_webhook(db, message(db, {"request_id": "unused"}, text="/paysupport"))
    sent = calls[0][1]
    assert "оплатой" in sent["text"] and "номер заказа" in sent["text"]
    assert sent["reply_markup"]["inline_keyboard"][-1][0]["web_app"]["url"] == "https://vpntea.store/tg/support"


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [
    {"text": "/start@OtherBot"}, {"text": "/help@OtherBot"}, {"text": "/shop@OtherBot"},
    {"text": "/help\n"}, {"text": "/START"}, {"text": "/help@"},
    {"text": " "}, {"text": ""}, {"text": None},
    {"chat": {"id": 123, "type": "group"}}, {"chat": {"id": 123, "type": "supergroup"}},
    {"chat": {"id": 456, "type": "private"}}, {"chat": None},
    {"from": {"id": 123, "is_bot": True}}, {"from": {"id": True, "is_bot": False}},
    {"from": {"id": 123, "is_bot": False}, "message_id": True}, {"message_id": -1}, {"date": "invalid"},
])
async def test_native_help_ignores_wrong_bot_group_forged_or_malformed_messages(bot, monkeypatch, changes):
    db, calls = bot
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", "12345:mobile-only-key")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    update = message(db, {"request_id": "unused"}, text="/help")
    update["message"].update(changes)
    assert await mobile.telegram_webhook(db, update) == {"ok": True}
    assert not calls and not db.mobile_auth_requests.documents and not db.mobile_sessions.documents


@pytest.mark.asyncio
@pytest.mark.parametrize("update", [
    {"update_id": 1}, {"update_id": 1, "message": None},
    {"update_id": 1, "callback_query": {"id": "unsupported", "data": "shop"}},
    {"update_id": 1, "inline_query": {"id": "unsupported"}},
])
async def test_scoped_bot_ignores_unsupported_updates_without_crashing(bot, monkeypatch, update):
    db, calls = bot
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", "12345:mobile-only-key")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    assert await mobile.telegram_webhook(db, update) == {"ok": True}
    assert not calls


@pytest.mark.asyncio
async def test_unknown_native_start_never_falls_back_to_storefront(bot, monkeypatch):
    db, calls = bot
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", "12345:mobile-only-key")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    await mobile.telegram_webhook(db, message(db, {"request_id": "mra_" + "x" * 24}))
    assert not calls and not db.mobile_auth_requests.documents and not db.mobile_sessions.documents


@pytest.mark.asyncio
async def test_scoped_storefront_send_failure_returns_retry_and_next_attempt_succeeds(bot, monkeypatch):
    db, calls = bot
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", "12345:mobile-only-key")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    original = mobile.bot_call
    async def unavailable(method, payload):
        raise HTTPException(503, "Synthetic Telegram failure")
    monkeypatch.setattr(mobile, "bot_call", unavailable)
    update = message(db, {"request_id": "unused"}, text="/start shop")
    headers = {"X-Telegram-Bot-Api-Secret-Token": "synthetic-webhook-secret"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app()), base_url="https://vpntea.store") as client:
        response = await client.post("/api/mobile/v1/auth/telegram/webhook", json=update, headers=headers)
        assert response.status_code == 503
        monkeypatch.setattr(mobile, "bot_call", original)
        response = await client.post("/api/mobile/v1/auth/telegram/webhook", json=update, headers=headers)
        assert response.status_code == 200 and response.json() == {"ok": True}
    assert len(calls) == 1 and calls[0][0] == "sendMessage"
    assert not db.orders.documents and not db.mobile_auth_requests.documents and not db.mobile_sessions.documents


@pytest.mark.asyncio
async def test_native_help_preserves_shared_bot_delegation_and_is_rate_limited(bot, monkeypatch):
    db, calls = bot
    delegated = []
    async def process(update, db):
        delegated.append(update)
    monkeypatch.setitem(sys.modules, "telegram_bot", SimpleNamespace(process_webhook=process))
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", "12345:mobile-key")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "12345:mobile-key")
    ordinary = message(db, {"request_id": "unused"}, text="/help")
    await mobile.telegram_webhook(db, ordinary)
    assert delegated == [ordinary] and not calls
    # A different legacy bot remains untouched while the scoped bot can help.
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "12345:different-legacy-bot")
    for _ in range(10):
        await mobile.telegram_webhook(db, ordinary)
    with pytest.raises(HTTPException) as error:
        await mobile.telegram_webhook(db, ordinary)
    assert error.value.status_code == 429 and len(calls) == 10
    assert delegated == [ordinary] and not db.mobile_sessions.documents


@pytest.mark.asyncio
async def test_failed_offer_can_retry_without_accepting_previous_nonce(bot, monkeypatch):
    db, calls = bot
    request = await start(db)
    original = mobile.bot_call
    async def unavailable(method, payload):
        calls.append((method, copy.deepcopy(payload)))
        raise HTTPException(503, "Synthetic Telegram failure")
    monkeypatch.setattr(mobile, "bot_call", unavailable)
    with pytest.raises(HTTPException):
        await mobile.telegram_webhook(db, message(db, request))
    old_button = callback(request, calls)
    assert db.mobile_auth_requests.documents[0]["offer_state"] == "failed"
    monkeypatch.setattr(mobile, "bot_call", original)
    await mobile.telegram_webhook(db, message(db, request))
    assert db.mobile_auth_requests.documents[0]["offer_state"] == "sent"
    await mobile.telegram_webhook(db, old_button)
    assert db.mobile_auth_requests.documents[0]["status"] == "pending"


@pytest.mark.asyncio
async def test_bot_http_errors_never_expose_credentials_or_url_context(monkeypatch):
    token = "12345:synthetic-never-print-bot-secret"
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", token)
    def unavailable(*args, **kwargs):
        raise RuntimeError("https://api.telegram.org/bot" + token + "/sendMessage")
    monkeypatch.setattr(mobile.urllib.request, "build_opener", unavailable)
    with pytest.raises(HTTPException) as error:
        await REAL_BOT_CALL("sendMessage", {"chat_id": 123, "text": "Synthetic"})
    assert error.value.status_code == 503
    assert token not in str(error.value) and "api.telegram.org" not in str(error.value)
    assert error.value.__context__ is None


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["/widget", "/shop", "/start", "/start shop"])
@pytest.mark.parametrize("delivered", [True, False])
async def test_enabled_widgets_replace_menu_only_after_confirmed_delivery(bot, monkeypatch, text, delivered):
    from services import telegram_widgets
    db, calls = bot
    widget_calls = []
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", "12345:mobile-only-key")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.setenv("TEAVPN_TELEGRAM_HTML_WIDGETS", "true")

    async def send_widget(chat_id, reply_markup=None):
        widget_calls.append((chat_id, copy.deepcopy(reply_markup)))
        return delivered

    monkeypatch.setattr(telegram_widgets, "send_storefront", send_widget)
    update = message(db, {"request_id": "unused"}, text=text)
    assert await mobile.telegram_webhook(db, update) == {"ok": True}
    assert len(widget_calls) == 1 and widget_calls[0][0] == 123
    assert [row[0]["web_app"]["url"] for row in widget_calls[0][1]["inline_keyboard"]] == [
        "https://vpntea.store/tg/shop", "https://vpntea.store/tg/subscriptions", "https://vpntea.store/tg/support"]
    if delivered:
        assert calls == []
    else:
        assert len(calls) == 1 and calls[0][0] == "sendMessage"
        assert calls[0][1]["reply_markup"] == widget_calls[0][1]
        if text == "/widget":
            assert "HTML Widgets пока недоступны" in calls[0][1]["text"]
    assert not db.orders.documents and not db.xray_clients.documents and not db.router_devices.documents
    assert not db.mobile_auth_requests.documents and not db.mobile_sessions.documents


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["/widget", "/shop", "/start", "/start shop"])
async def test_widget_delivery_error_propagates_retry_without_duplicate_menu(bot, monkeypatch, text):
    from services import telegram_widgets
    db, calls = bot
    widget_calls = []
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", "12345:mobile-only-key")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.setenv("TEAVPN_TELEGRAM_HTML_WIDGETS", "true")

    async def failed_widget(chat_id, reply_markup=None):
        widget_calls.append(chat_id)
        raise HTTPException(503, "Synthetic widget delivery failure")

    monkeypatch.setattr(telegram_widgets, "send_storefront", failed_widget)
    headers = {"X-Telegram-Bot-Api-Secret-Token": "synthetic-webhook-secret"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app()), base_url="https://vpntea.store") as client:
        response = await client.post("/api/mobile/v1/auth/telegram/webhook",
            json=message(db, {"request_id": "unused"}, text=text), headers=headers)
    assert response.status_code == 503
    assert widget_calls == [123] and calls == []
    assert not db.orders.documents and not db.mobile_auth_requests.documents and not db.mobile_sessions.documents


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["/help", "/paysupport", "/start mobile_mra_" + "x" * 24,
                                   "/widget@OtherTestBot", "/shop@OtherTestBot", "/start@OtherTestBot shop"])
async def test_enabled_widgets_preserve_help_pay_support_native_consent_and_bot_addressing(bot, monkeypatch, text):
    from services import telegram_widgets
    db, calls = bot
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", "12345:mobile-only-key")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.setenv("TEAVPN_TELEGRAM_HTML_WIDGETS", "true")

    async def forbidden_widget(*args, **kwargs):
        pytest.fail("This message must not enter the storefront widget flow")

    monkeypatch.setattr(telegram_widgets, "send_storefront", forbidden_widget)
    assert await mobile.telegram_webhook(db, message(db, {"request_id": "unused"}, text=text)) == {"ok": True}
    if text in {"/help", "/paysupport"}:
        assert len(calls) == 1 and calls[0][0] == "sendMessage"
    else:
        assert calls == []
    assert not db.mobile_auth_requests.documents and not db.mobile_sessions.documents


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["/widget", "/shop", "/start shop"])
async def test_widgets_never_send_to_groups(bot, monkeypatch, text):
    from services import telegram_widgets
    db, calls = bot
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", "12345:mobile-only-key")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.setenv("TEAVPN_TELEGRAM_HTML_WIDGETS", "true")

    async def forbidden_widget(*args, **kwargs):
        pytest.fail("Production storefront widgets are private-chat only")

    monkeypatch.setattr(telegram_widgets, "send_storefront", forbidden_widget)
    update = message(db, {"request_id": "unused"}, text=text, chat={"id": -100123, "type": "supergroup"})
    assert await mobile.telegram_webhook(db, update) == {"ok": True}
    assert calls == []


@pytest.mark.asyncio
async def test_enabled_widgets_do_not_replace_existing_native_login_consent(bot, monkeypatch):
    from services import telegram_widgets
    db, calls = bot
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", "12345:mobile-only-key")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.setenv("TEAVPN_TELEGRAM_HTML_WIDGETS", "true")

    async def forbidden_widget(*args, **kwargs):
        pytest.fail("Native authentication must retain explicit consent")

    monkeypatch.setattr(telegram_widgets, "send_storefront", forbidden_widget)
    request = await start(db)
    assert await mobile.telegram_webhook(db, message(db, request)) == {"ok": True}
    assert len(calls) == 1 and calls[0][0] == "sendMessage"
    assert calls[0][1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"].startswith("ma:")
    assert "Подтверждайте только запрос" in calls[0][1]["text"]
    assert db.mobile_auth_requests.documents[0]["status"] == "pending"
    assert not db.mobile_sessions.documents


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["/widget", "/shop", "/start", "/start shop"])
async def test_default_widget_flag_keeps_mini_app_menu_without_network(bot, monkeypatch, text):
    from services import telegram_widgets
    db, calls = bot
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", "12345:mobile-only-key")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    assert not telegram_widgets.enabled()

    def forbidden_network(*args, **kwargs):
        pytest.fail("Widgets must not contact Telegram unless explicitly enabled")

    monkeypatch.setattr(telegram_widgets.urllib.request, "build_opener", forbidden_network)
    assert await mobile.telegram_webhook(db, message(db, {"request_id": "unused"}, text=text)) == {"ok": True}
    assert len(calls) == 1 and calls[0][0] == "sendMessage"
    assert calls[0][1]["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"] == "https://vpntea.store/tg/shop"
