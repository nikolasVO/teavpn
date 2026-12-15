"""X-Hub's authenticated API transport. Credentials and raw responses never log."""
import hashlib
import hmac
import ipaddress
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException

API_BASES = tuple(f"https://{host}/api/v1" for host in (
    "api.x-hub.online", "api2.x-hub.online", "api3.x-hub.online"))
METHODS = {"sbp": "СБП", "card": "Банковская карта", "sberpay": "SberPay"}
SUCCESS = {"paid", "settled"}
CLOSED = {"expired", "failed", "cancelled", "refunded"}


def credentials():
    return (os.environ.get("XHUB_API_KEY") or os.environ.get("xhub_API_Key", ""),
            os.environ.get("XHUB_API_SECRET") or os.environ.get("xhub_API_Secret", ""))


def configured():
    key, secret = credentials()
    return bool(key.startswith(("xh_live_", "xh_test_")) and secret)


def enabled():
    return configured() and os.environ.get("XHUB_ENABLED", "false").lower() == "true"


def sandbox():
    return credentials()[0].startswith("xh_test_")


def available_methods():
    selected = os.environ.get("XHUB_PAYMENT_METHODS", "sbp").split(",")
    return [method for method in METHODS if method in selected] if enabled() else []


def amount_minor(value):
    try:
        if isinstance(value, bool):
            raise ValueError()
        value = Decimal(str(value))
        cents = value * 100
        if not value.is_finite() or value < 0 or cents != cents.to_integral_value():
            raise ValueError()
        return int(cents)
    except (InvalidOperation, ValueError, TypeError):
        raise HTTPException(502, "X-Hub вернул некорректную сумму") from None


def paid_amount_minor(payment):
    """Amount from an authenticated success already matched to a frozen invoice.

    Live SBP responses can contain paid + paid_at with actual_amount_rub=null.
    X-Hub reports a different received total as amount_mismatch. Keep checking
    explicit actual amounts, including zero; only fall back for a dated success.
    Net merchant proceeds must never be treated as the customer's payment.
    """
    if payment.get("status") not in SUCCESS:
        raise HTTPException(502, "X-Hub не подтвердил оплату")
    actual = payment.get("actual_amount_rub")
    if actual is not None:
        return amount_minor(actual)
    try:
        paid_at = datetime.fromisoformat(payment["paid_at"].replace("Z", "+00:00"))
        if (paid_at.tzinfo is None or paid_at.year < 2000
                or paid_at > datetime.now(timezone.utc) + timedelta(minutes=5)):
            raise ValueError()
    except (KeyError, ValueError, TypeError, AttributeError):
        raise HTTPException(502, "X-Hub не подтвердил дату и сумму оплаты") from None
    return amount_minor(payment.get("amount_rub"))


def payment_url(value):
    try:
        url = urlsplit(value)
        if url.scheme != "https" or not url.hostname or url.username or url.password or url.port not in (None, 443):
            raise ValueError()
        if url.hostname in ("localhost",) or url.hostname.endswith((".local", ".localhost")):
            raise ValueError()
        try:
            if not ipaddress.ip_address(url.hostname).is_global:
                raise ValueError()
        except ValueError as error:
            if re.fullmatch(r"[0-9a-fA-F:.]+", url.hostname):
                raise error
        return value
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(502, "X-Hub не подтвердил безопасную ссылку оплаты") from None


class ProviderError(HTTPException):
    def __init__(self, code, status=503, details=None):
        messages = {
            "AMOUNT_BELOW_MINIMUM": "Сумма заказа ниже минимальной для этого способа оплаты",
            "AMOUNT_ABOVE_MAXIMUM": "Сумма заказа выше допустимой для этого способа оплаты",
            "CARD_NOT_SUPPORTED": "Оплата картой не подключена к магазину",
            "SBERPAY_NOT_SUPPORTED": "SberPay не подключён к магазину",
            "PAYER_DATA_REQUIRED": "Платёжной системе нужны дополнительные данные плательщика",
            "CLIENT_DATA_REQUIRED": "Проверьте телефон и email плательщика",
            "PAYMENT_ROUTE_UNAVAILABLE": "Приём платежей временно недоступен",
            "PAYMENT_UNAVAILABLE": "Этот способ оплаты временно недоступен",
            "SHOP_DISABLED": "Приём платежей магазина отключён",
            "RECURRING_NOT_SUPPORTED": "X-Hub пока не разрешил автоплатежи для магазина",
            "PROVIDER_NOT_CONFIGURED": "Автоплатежи временно недоступны у платёжного оператора",
            "CHARGE_BEFORE_WINDOW": "Время следующего списания ещё не наступило",
            "RECURRING_CHARGE_EXHAUSTED": "Автоплатёж требует проверки; новые попытки остановлены",
        }
        safe = {k: v for k, v in (details or {}).items() if k in {"min_rub", "max_rub", "missing_fields", "next_allowed_at"}} if isinstance(details, dict) else {}
        super().__init__(status, {"code": code, "message": messages.get(code, "Не удалось получить подтверждение X-Hub. Повторите запрос позже."), **safe})
        self.code = code


async def request(method, path, *, payload=None, idempotency_key=None):
    if not configured():
        raise HTTPException(503, "X-Hub пока не настроен")
    key, secret = credentials()
    headers = {"X-Api-Key": key, "X-Api-Secret": secret, "Accept": "application/json"}
    if idempotency_key:
        headers["Idempotency-Key"] = str(uuid.UUID(idempotency_key))
    async with httpx.AsyncClient(timeout=httpx.Timeout(25, connect=6), follow_redirects=False) as client:
        for base in API_BASES:
            try:
                response = await client.request(method, base + path, headers=headers, json=payload)
            except httpx.TransportError:
                continue  # The same persisted UUID is used on every host and retry.
            try:
                if len(response.content) > 1048576:
                    raise ValueError()
                data = response.json()
                if not isinstance(data, dict):
                    raise ValueError()
            except ValueError:
                raise ProviderError("INVALID_RESPONSE", 502) from None
            if response.status_code not in (200, 201):
                error = data.get("error") or {}
                code = str(error.get("code", "PROVIDER_UNAVAILABLE")) if isinstance(error, dict) else "PROVIDER_UNAVAILABLE"
                status = 429 if response.status_code == 429 else 409 if response.status_code in (400, 403, 409, 422) else 503
                raise ProviderError(code, status, error.get("details") if isinstance(error, dict) else None)
            return data
    raise ProviderError("NETWORK_UNAVAILABLE")


def verify_webhook(raw, headers, *, now=None):
    secret = os.environ.get("XHUB_WEBHOOK_SECRET", "")
    if not secret:
        raise HTTPException(503, "Webhook verification is not configured; API reconciliation remains active")
    timestamp = headers.get("x-webhook-timestamp", "")
    signature = headers.get("x-webhook-signature", "")
    delivery = headers.get("x-webhook-id", "")
    try:
        uuid.UUID(delivery)
        date = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if date.tzinfo is None:
            raise ValueError()
        age = ((now or datetime.now(timezone.utc)) - date).total_seconds()
        if not -60 <= age <= 300:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(401, "Invalid webhook timestamp or delivery") from None
    expected = "sha256=" + hmac.new(secret.encode(), timestamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(401, "Invalid webhook signature")
    return delivery
