"""Experimental private-chat widgets, with a Mini App fallback on API refusal."""
import asyncio
import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request

from fastapi import HTTPException

from services.telegram_widget_view import storefront_html

logger = logging.getLogger(__name__)


def enabled():
    return os.environ.get("TEAVPN_TELEGRAM_HTML_WIDGETS", "false").lower() == "true"


def send_widget_payload(chat_id, reply_markup=None):
    if type(chat_id) is not int or not 0 < chat_id < 2 ** 52:
        raise ValueError("Widgets require a positive private chat ID")
    from services.commerce import VPN_PRICES, ROUTER_PRICES
    caption = (f"TeaVPN — VPN: {VPN_PRICES[1]} ₽ / месяц, {VPN_PRICES[3]} ₽ / 3 месяца. "
               "До 5 устройств, 500 ГБ/мес. на аккаунт.\n"
               + "\n".join(f"Роутер {speed} + VPN: " + ", ".join(
                   f"{price} ₽ / {months} мес." for months, price in ROUTER_PRICES[model].items())
                   for model, speed in (("max", "350"), ("ultra", "1000")))
               + "\nОформление и адрес доставки — в Mini App. Выберите тариф там ещё раз. "
               "Оплата пока недоступна. Если виджет не отображается, воспользуйтесь кнопками ниже.")
    payload = {"chat_id": chat_id, "html": storefront_html(), "caption": caption,
               "allow_queries": False, "protect_content": True}
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    return payload


def _unavailable(status, result):
    if not isinstance(result, dict) or result.get("ok") is not False:
        return False
    description = str(result.get("description", "")).lower()
    if status == 404 and result.get("error_code") == 404:
        return True
    if status != 400 or result.get("error_code") != 400:
        return False
    if "input_media_widget_not_allowed" in description:
        return True
    # Size/HTML validation failures need a fix, rather than silently hiding it.
    if any(x in description for x in ("html", "too_large", "too large", "parse")):
        return False
    return (("widget" in description or "method" in description)
            and any(x in description for x in ("disabled", "unavailable", "not available", "not supported", "unsupported")))


async def send_storefront(chat_id, reply_markup=None):
    """True when sent, False on disabled/unsupported; transient errors need retry."""
    if not enabled():
        return False
    payload = None
    try:
        payload = send_widget_payload(chat_id, reply_markup)
    except Exception:
        pass
    if payload is None:
        raise HTTPException(503, "Не удалось подготовить виджет Telegram")
    token = os.environ.get("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not token:
        raise HTTPException(503, "Telegram пока не подключён")

    def fetch():
        fields = {key: json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list, bool)) else value
                  for key, value in payload.items()}
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        request = urllib.request.Request("https://api.telegram.org/bot" + token + "/sendWidget",
            data=urllib.parse.urlencode(fields).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
        try:
            with opener.open(request, timeout=8) as response:
                return response.status, json.loads(response.read(131072))
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read(65536))

    status, result = 0, None
    try:
        status, result = await asyncio.to_thread(fetch)
    except Exception:
        pass
    # Leave credential-bearing urllib exceptions behind before any raise/log.
    if _unavailable(status, result):
        logger.warning("Telegram refused HTML Widgets; using the Mini App menu")
        return False
    message = result.get("result") if isinstance(result, dict) else None
    if (status == 200 and isinstance(result, dict) and result.get("ok") is True and isinstance(message, dict)
            and type(message.get("message_id")) is int and message["message_id"] > 0
            and isinstance(message.get("chat"), dict)
            and type(message["chat"].get("id")) is int and message["chat"]["id"] == chat_id
            and message["chat"].get("type") == "private"
            and isinstance(message.get("widget"), dict)
            and message["widget"].get("html") == payload["html"]):
        return True
    raise HTTPException(503, "Не удалось подтвердить отправку виджета Telegram; попробуйте ещё раз",
                        headers={"Cache-Control": "no-store"})
