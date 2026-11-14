"""Widget transport contract against isolated Telegram responses only."""
import io
import json
import urllib.error
from urllib.parse import parse_qs

import pytest
from fastapi import HTTPException

from services import telegram_widgets as widgets


MOBILE_TOKEN = "12345:synthetic-private-widget-token"
LEGACY_TOKEN = "67890:synthetic-legacy-widget-token"
CHAT_ID = 123
KEYBOARD = {"inline_keyboard": [[{
    "text": "Магазин TeaVPN", "web_app": {"url": "https://example.com/tg/shop"},
}]]}


@pytest.fixture(autouse=True)
def widget_environment(monkeypatch):
    monkeypatch.setenv("TEAVPN_TELEGRAM_HTML_WIDGETS", "true")
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", MOBILE_TOKEN)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", LEGACY_TOKEN)


def install_response(monkeypatch, *, result=None, exception=None, raw=None):
    """No network: record the submitted form and return one Telegram outcome."""
    calls = []
    if result is None:
        result = {"message_id": 456, "chat": {"id": CHAT_ID, "type": "private"},
                  "widget": {"html": widgets.storefront_html()}}
    body = raw if raw is not None else json.dumps({"ok": True, "result": result}).encode()

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size=-1):
            return body if size < 0 else body[:size]

    class Opener:
        def open(self, request, timeout):
            calls.append({"url": request.full_url, "timeout": timeout,
                          "headers": dict(request.header_items()),
                          "form": parse_qs(request.data.decode(), keep_blank_values=True)})
            if exception is not None:
                raise exception
            return Response()

    monkeypatch.setattr(widgets.urllib.request, "build_opener", lambda *args: Opener())
    return calls


def telegram_error(code, description):
    body = json.dumps({"ok": False, "error_code": code, "description": description}).encode()
    return urllib.error.HTTPError(
        "https://api.telegram.org/bot" + MOBILE_TOKEN + "/sendWidget", code,
        "Synthetic Telegram refusal", {}, io.BytesIO(body),
    )


def assert_sanitized_error(error):
    assert error.status_code == 503
    assert MOBILE_TOKEN not in str(error)
    assert LEGACY_TOKEN not in str(error)
    assert "api.telegram.org" not in str(error)
    assert error.__context__ is None


@pytest.mark.parametrize("value,expected", [(None, False), ("false", False), ("0", False),
                                          ("", False), ("TRUE", True), ("true", True)])
def test_widget_flag_requires_explicit_true(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("TEAVPN_TELEGRAM_HTML_WIDGETS", raising=False)
    else:
        monkeypatch.setenv("TEAVPN_TELEGRAM_HTML_WIDGETS", value)
    assert widgets.enabled() is expected


def test_payload_contains_public_catalog_and_fallback_keyboard_only():
    payload = widgets.send_widget_payload(CHAT_ID, reply_markup=KEYBOARD)
    assert payload["chat_id"] == CHAT_ID
    assert payload["allow_queries"] is False
    assert payload["reply_markup"] == KEYBOARD
    assert payload["html"] == widgets.storefront_html()
    assert isinstance(payload["caption"], str) and 0 < len(payload["caption"]) <= 1024
    assert "450" in payload["caption"]
    public = json.dumps(payload, ensure_ascii=False)
    assert "450" in public and "1200" in public and "7500" in public
    for private in (MOBILE_TOKEN, LEGACY_TOKEN, "sub_token", "sid_hash", "password_hash", "invoice_payload"):
        assert private not in public
    assert not {"public_data", "chat_data", "is_shared"} & payload.keys()


@pytest.mark.parametrize("chat_id", [True, False, 0, -1, "123", None])
def test_payload_rejects_non_private_numeric_recipient(chat_id):
    with pytest.raises(ValueError):
        widgets.send_widget_payload(chat_id)


@pytest.mark.asyncio
async def test_disabled_widgets_never_contact_telegram(monkeypatch):
    monkeypatch.setenv("TEAVPN_TELEGRAM_HTML_WIDGETS", "false")
    calls = install_response(monkeypatch)
    assert await widgets.send_storefront(CHAT_ID, reply_markup=KEYBOARD) is False
    assert calls == []


@pytest.mark.asyncio
async def test_transport_sends_form_and_accepts_static_widget_without_optional_fields(monkeypatch):
    calls = install_response(monkeypatch)
    assert await widgets.send_storefront(CHAT_ID, reply_markup=KEYBOARD) is True
    assert len(calls) == 1
    call = calls[0]
    assert call["url"] == "https://api.telegram.org/bot" + MOBILE_TOKEN + "/sendWidget"
    assert call["timeout"] == 8
    assert call["form"]["chat_id"] == [str(CHAT_ID)]
    assert call["form"]["html"] == [widgets.storefront_html()]
    assert json.loads(call["form"]["reply_markup"][0]) == KEYBOARD
    assert call["form"]["allow_queries"][0].lower() in {"false", "0"}
    assert len(call["form"]["caption"][0]) <= 1024


@pytest.mark.asyncio
async def test_transport_uses_legacy_key_only_when_mobile_key_absent(monkeypatch):
    monkeypatch.delenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", raising=False)
    calls = install_response(monkeypatch)
    assert await widgets.send_storefront(CHAT_ID) is True
    assert calls[0]["url"] == "https://api.telegram.org/bot" + LEGACY_TOKEN + "/sendWidget"


@pytest.mark.asyncio
@pytest.mark.parametrize("code,description", [
    (400, "Bad Request: WIDGETS_DISABLED"),
    (400, "Bad Request: INPUT_MEDIA_WIDGET_NOT_ALLOWED"),
    (400, "Bad Request: widgets are temporarily unavailable"),
    (404, "Not Found"),
])
async def test_confirmed_widget_unavailability_allows_mini_app_fallback(monkeypatch, code, description):
    calls = install_response(monkeypatch, exception=telegram_error(code, description))
    assert await widgets.send_storefront(CHAT_ID, reply_markup=KEYBOARD) is False
    assert len(calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("code,description", [
    (400, "Bad Request: INPUT_MEDIA_WIDGET_TOO_LARGE"),
    (400, "Bad Request: INPUT_MEDIA_WIDGET_HTML_INVALID"),
    (400, "Bad Request: chat not found"),
    (403, "Forbidden: bot was blocked by the user"),
    (429, "Too Many Requests: retry after 10"),
    (500, "Internal Server Error"),
])
async def test_other_telegram_refusals_remain_delivery_errors(monkeypatch, code, description):
    calls = install_response(monkeypatch, exception=telegram_error(code, description))
    with pytest.raises(HTTPException) as error:
        await widgets.send_storefront(CHAT_ID)
    assert_sanitized_error(error.value)
    assert len(calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["timeout", "url_error", "unexpected_transport_error"])
async def test_network_failure_never_becomes_success_or_fallback(monkeypatch, kind):
    secret_url = "https://api.telegram.org/bot" + MOBILE_TOKEN + "/sendWidget"
    exception = {"timeout": TimeoutError(secret_url), "url_error": urllib.error.URLError(secret_url),
                 "unexpected_transport_error": RuntimeError(secret_url)}[kind]
    calls = install_response(monkeypatch, exception=exception)
    with pytest.raises(HTTPException) as error:
        await widgets.send_storefront(CHAT_ID)
    assert_sanitized_error(error.value)
    assert len(calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("result", [
    True,
    {},
    {"message_id": True, "chat": {"id": CHAT_ID, "type": "private"}, "widget": {"html": "wrong"}},
    {"message_id": 0, "chat": {"id": CHAT_ID, "type": "private"}, "widget": {"html": "wrong"}},
    {"message_id": 1, "chat": {"id": CHAT_ID + 1, "type": "private"}, "widget": {"html": "wrong"}},
    {"message_id": 1, "chat": {"id": CHAT_ID, "type": "group"}, "widget": {"html": "wrong"}},
    {"message_id": 1, "chat": {"id": CHAT_ID, "type": "private"}},
    {"message_id": 1, "chat": {"id": CHAT_ID, "type": "private"}, "widget": {"html": "wrong"}},
])
async def test_success_envelope_requires_verified_widget_message(monkeypatch, result):
    calls = install_response(monkeypatch, result=result)
    with pytest.raises(HTTPException) as error:
        await widgets.send_storefront(CHAT_ID)
    assert_sanitized_error(error.value)
    assert len(calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [b"not JSON", b"[]", b'{"ok":false}', b'{"ok":true,"result":null}'])
async def test_malformed_api_response_remains_delivery_error(monkeypatch, body):
    calls = install_response(monkeypatch, raw=body)
    with pytest.raises(HTTPException) as error:
        await widgets.send_storefront(CHAT_ID)
    assert_sanitized_error(error.value)
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_missing_bot_key_and_invalid_recipient_never_contact_telegram(monkeypatch):
    calls = install_response(monkeypatch)
    monkeypatch.delenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    with pytest.raises(HTTPException) as error:
        await widgets.send_storefront(CHAT_ID)
    assert_sanitized_error(error.value)
    assert not calls
    monkeypatch.setenv("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN", MOBILE_TOKEN)
    with pytest.raises(HTTPException) as error:
        await widgets.send_storefront(-100)
    assert_sanitized_error(error.value)
    assert not calls


@pytest.mark.asyncio
async def test_local_renderer_failure_stays_private_and_never_contacts_telegram(monkeypatch):
    calls = install_response(monkeypatch)

    def invalid_html():
        raise ValueError("Invalid HTML: https://api.telegram.org/bot" + MOBILE_TOKEN + "/sendWidget")

    monkeypatch.setattr(widgets, "storefront_html", invalid_html)
    with pytest.raises(HTTPException) as error:
        await widgets.send_storefront(CHAT_ID)
    assert_sanitized_error(error.value)
    assert not calls
