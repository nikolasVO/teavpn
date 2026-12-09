"""Persisted invoices, authoritative reconciliation and transactional settlement."""
import json
import os
import re
import uuid
from typing import Literal
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from pymongo import ReturnDocument, IndexModel
from services import xhub
from services.billing import transaction


def now():
    return datetime.now(timezone.utc)


class Buyer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customer_email: EmailStr
    customer_phone: str = Field(min_length=10, max_length=30)
    payment_method: str = "sbp"
    consent_to_payment_data: Literal[True]

    @field_validator("customer_phone")
    @classmethod
    def phone(cls, value):
        value = re.sub(r"[ ()-]", "", value)
        if not re.fullmatch(r"\+[1-9][0-9]{9,14}", value):
            raise ValueError("Телефон должен содержать код страны, например +79001234567")
        return value

    @field_validator("payment_method")
    @classmethod
    def method(cls, value):
        if value not in xhub.METHODS:
            raise ValueError("Неизвестный способ оплаты")
        return value


async def ensure_indexes(db):
    from services.xhub_recurring import ensure_indexes as recurring_indexes
    await recurring_indexes(db)
    await db.xhub_payments.create_indexes([
        IndexModel([("scope", 1), ("order_id", 1)], unique=True),
        IndexModel("provider_id", unique=True, partialFilterExpression={"provider_id": {"$type": "string"}}),
        IndexModel("next_check_at"),
    ], commitQuorum="majority", maxTimeMS=10000)


def client_info(request):
    # Forwarded IP headers are not trusted here: the public TLS fallback may
    # expose a loopback address. Omit it rather than invent a payer's real IP.
    info = {}
    if request:
        agent = request.headers.get("user-agent", "")[:1024]
        if agent:
            info["user_agent"] = agent
        if request.client:
            import ipaddress
            try:
                if ipaddress.ip_address(request.client.host).is_global:
                    info["ip"] = request.client.host
            except ValueError:
                pass
    return info


def registered(user):
    value = user.get("created_at")
    try:
        date = value if isinstance(value, datetime) else datetime.fromisoformat(value.replace("Z", "+00:00"))
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)  # Legacy stored UTC dates.
        if not datetime(2000, 1, 1, tzinfo=timezone.utc) <= date <= now() + timedelta(days=1):
            raise ValueError()
        return date.isoformat()
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(409, "Не удалось подтвердить дату регистрации аккаунта. Обратитесь в поддержку.") from None


def matches(row, payment):
    try:
        valid = (isinstance(payment, dict) and payment.get("id") == row.get("provider_id", payment.get("id"))
            and isinstance(payment.get("id"), str) and bool(re.fullmatch(r"pay_[0-9a-fA-F-]{36}", payment["id"]))
            and payment.get("external_id") == row["external_id"]
            and xhub.amount_minor(payment.get("amount_rub")) == row["amount_minor"]
            and payment.get("payment_method") == row["method"]
            and payment.get("sandbox") is row["sandbox"]
            and (not row.get("shop_id") or payment.get("shop_id") == row["shop_id"]))
    except (HTTPException, KeyError, TypeError):
        valid = False
    if not valid:
        raise HTTPException(409, "Платёж X-Hub не совпадает с заказом")


def invoice_result(row):
    return {"url": row["url"], "payment_url": row["url"], "currency": "RUB",
            "amount": row["amount_minor"] / 100, "payment_id": row["provider_id"],
            "expires_at": row.get("expires_at"), "status": row.get("provider_status", "pending")}


async def invoice(db, user_id, order_id, buyer, *, scope="commerce", request=None):
    from services.router_devices import site_url, rate_limit
    from services import commerce
    if buyer.payment_method not in xhub.available_methods():
        raise HTTPException(409, "Этот способ оплаты пока недоступен")
    collection = db.commerce_orders if scope == "commerce" else db.orders
    order = await collection.find_one({"id": order_id, "user_id": user_id})
    if not order:
        raise HTTPException(404, "Заказ не найден")
    payable = "awaiting_payment" if scope == "commerce" else "pending"
    if order["status"] != payable:
        raise HTTPException(409, "Заказ уже оплачен или не ожидает оплаты")
    if scope == "commerce":
        if order["kind"] != "vpn" or order["quote"]["physical"]:
            raise HTTPException(409, "Для роутера сначала согласуйте доставку и активацию с поддержкой")
        if os.environ.get("XHUB_RETAIL_FULFILLMENT_READY", "false").lower() != "true":
            raise HTTPException(409, "Активация покупок пока недоступна")
        if order["quote"]["currency"] != "RUB":
            raise HTTPException(409, "Валюта заказа не поддерживается")
        amount = order["quote"]["amount_minor"]
    else:
        if order.get("type") in ("balance_topup", "gift"):
            raise HTTPException(409, "Для этого типа заказа оплата X-Hub пока не подключена")
        if order.get("payment_token") and order.get("payment_provider") != "xhub":
            raise HTTPException(409, "Заказ уже связан с другой платёжной системой")
        amount = order.get("quote", {}).get("provider_minor")
        if order.get("quote", {}).get("provider_currency") != "RUB":
            raise HTTPException(409, "У заказа нет подтверждённого рублёвого расчёта")
    if type(amount) is not int or not 100 <= amount <= 100000000:
        raise HTTPException(409, "Сумма заказа не поддерживается платёжной системой")
    user = await db.users.find_one({"id": user_id, "status": "active"})
    if not user:
        raise HTTPException(401, "Аккаунт недоступен")
    await rate_limit(db, "xhub-invoice:" + user_id, 10, 60)
    identity = str(uuid.uuid5(uuid.NAMESPACE_URL, "teavpn:xhub:" + scope + ":" + order_id))
    external = scope + ":" + order_id
    payload = {"amount_rub": f"{amount // 100}.{amount % 100:02d}", "external_id": external,
        "payment_method": buyer.payment_method, "description": "VPN TEA · подписка · заказ " + order_id[:36],
        "customer_id": user_id, "customer_registered_at": registered(user),
        "client_email": str(buyer.customer_email), "client_phone": buyer.customer_phone,
        "metadata": {"order_id": order_id, "scope": scope}, "client_info": client_info(request),
        "success_url": site_url() + ("/purchase/" + order_id + "/status" if scope == "commerce" else "/success/" + order_id)}
    shop = os.environ.get("XHUB_SHOP_ID", "")
    if shop:
        payload["shop_id"] = str(uuid.UUID(shop))
    if os.environ.get("XHUB_WEBHOOK_SECRET"):
        payload["webhook_url"] = site_url() + "/api/payment/xhub-webhook"
    row = await db.xhub_payments.find_one_and_update({"_id": identity}, {"$setOnInsert": {
        "scope": scope, "order_id": order_id, "user_id": user_id, "external_id": external,
        "amount_minor": amount, "method": buyer.payment_method, "sandbox": xhub.sandbox(),
        "shop_id": shop or None, "payload": payload, "created_at": now().isoformat(),
        "next_check_at": now().isoformat(), "provider_status": "creating",
        "payment_data_consent_at": now().isoformat(), "privacy_edition": "2026-11-24",
    }}, upsert=True, return_document=ReturnDocument.AFTER)
    if row["amount_minor"] != amount or row["method"] != buyer.payment_method:
        raise HTTPException(409, "Для заказа уже выбран способ оплаты. Продолжите прежний платёж или создайте новый заказ.")
    if row.get("url"):
        await refresh(db, row)
        row = await db.xhub_payments.find_one({"_id": identity})
        if row.get("provider_status") in xhub.CLOSED:
            raise HTTPException(409, "Этот счёт закрыт. Проверьте статус и создайте новый заказ при необходимости.")
        return invoice_result(row)
    return await create_provider_invoice(db, row)


async def create_provider_invoice(db, row):
    identity = row["_id"]
    await db.xhub_payments.update_one({"_id": identity}, {"$set": {
        "next_check_at": (now() + timedelta(seconds=60)).isoformat()}})
    try:
        payment = await xhub.request("POST", "/payments", payload=row["payload"], idempotency_key=identity)
    except xhub.ProviderError as error:
        await db.xhub_payments.update_one({"_id": identity}, {"$set": {
            "last_error": error.code, "provider_status": "create_rejected" if error.status_code == 409 else "creating"}})
        raise
    matches(row, payment)
    url = xhub.payment_url(payment.get("payment_url"))
    changes = {"provider_id": payment["id"], "url": url, "expires_at": payment.get("expires_at"),
        "provider_status": payment.get("status", "pending"), "next_check_at": now().isoformat()}
    await db.xhub_payments.update_one({"_id": identity}, {"$set": changes})
    if row["scope"] != "commerce":
        await db.orders.update_one({"id": row["order_id"], "status": "pending"}, {"$set": {
            "payment_provider": "xhub", "payment_token": payment["id"], "payment_state": "pending"}})
    return invoice_result({**row, **changes})


async def settle_commerce(db, row, payment):
    from services import commerce, retail_fulfillment
    async def apply(session):
        order = await db.commerce_orders.find_one({"id": row["order_id"], "user_id": row["user_id"]}, session=session)
        if not order or order["quote"]["amount_minor"] != row["amount_minor"] or order["quote"]["currency"] != "RUB":
            raise HTTPException(409, "Оплата не совпадает с заказом")
        receipt_id = "xhub:" + payment["id"]
        receipt = await db.commerce_receipts.find_one({"_id": receipt_id}, session=session)
        if receipt:
            if receipt["order_id"] != order["id"]:
                raise HTTPException(409, "Квитанция относится к другому заказу")
            return
        if order["status"] != "awaiting_payment":
            raise HTTPException(409, "Заказ уже оплачен; требуется сверка второго платежа")
        paid = now().isoformat()
        await db.commerce_receipts.insert_one({"_id": receipt_id, "order_id": order["id"],
            "provider": "xhub", "amount_minor": row["amount_minor"], "currency": "RUB", "created_at": paid}, session=session)
        await retail_fulfillment.enqueue(db, order, paid, session)
        await db.commerce_orders.update_one({"id": order["id"]}, {"$set": {
            "status": "paid", "paid_at": paid, "payment_method": row["method"], "payment_provider": "xhub",
            "fulfillment_status": "pending_activation"}}, session=session)
        user = await db.users.find_one({"id": row["user_id"]}, session=session)
        if (user or {}).get("telegram_id"):
            await db.commerce_notifications.update_one({"_id": order["id"]}, {"$setOnInsert": {
                "order_id": order["id"], "telegram_id": str(user["telegram_id"]), "status": "pending", "created_at": paid}}, upsert=True, session=session)
    await transaction(db, apply)


async def apply_status(db, row, payment):
    matches(row, payment)
    status = payment.get("status")
    if status in xhub.SUCCESS:
        # An administrator resolving amount_mismatch must still resolve the
        # actual order total. Never grant a full order for a short payment.
        if xhub.amount_minor(payment.get("actual_amount_rub")) != row["amount_minor"]:
            status = "amount_mismatch"
        elif payment.get("refund_pending") is True:
            status = "refund_pending"
        elif row["scope"] == "commerce":
            await settle_commerce(db, row, payment)
        else:
            from services.billing import settle
            await settle(db, row["order_id"], "xhub", provider_token=row["provider_id"])
    if status == "refunded":
        from services.retail_fulfillment import revoke
        async def refund(session):
            if row["scope"] == "commerce":
                order = await db.commerce_orders.find_one({"id": row["order_id"]}, session=session)
                if order and order.get("payment_provider") == "xhub":
                    await db.commerce_orders.update_one({"id": order["id"]}, {"$set": {"status": "refunded", "fulfillment_status": "refunded"}}, session=session)
                    await revoke(db, order, session)
            else:
                await db.orders.update_one({"id": row["order_id"], "payment_token": row["provider_id"]}, {"$set": {"status": "refunded"}}, session=session)
                await db.xray_clients.update_many({"order_id": row["order_id"]}, {"$set": {"status": "refunded"}}, session=session)
                await db.certificates.update_many({"order_id": row["order_id"]}, {"$set": {"status": "refunded"}}, session=session)
                await db.provisioning_jobs.update_one({"_id": row["order_id"]}, {"$set": {"status": "cancelled"}}, session=session)
        await transaction(db, refund)
    delay = 60 if status in ("pending", "processing", "amount_mismatch") else 900
    await db.xhub_payments.update_one({"_id": row["_id"]}, {"$set": {
        "provider_status": status, "last_checked_at": now().isoformat(),
        "next_check_at": (now() + timedelta(seconds=delay)).isoformat()}, "$unset": {"last_error": ""}})
    if status == 'refunded':
        await db.xhub_payments.update_one({'_id': row['_id'], 'refunded_at': {'$exists': False}},
            {'$set': {'refunded_at': now().isoformat()}})
    collection = db.commerce_orders if row["scope"] == "commerce" else db.orders
    await collection.update_one({"id": row["order_id"]}, {"$set": {"payment_state": status}})


async def refresh(db, row, *, force=False):
    if not row.get("provider_id"):
        return
    current = now()
    query = {"_id": row["_id"]}
    if not force:
        query["next_check_at"] = {"$lte": current.isoformat()}
    claimed = await db.xhub_payments.find_one_and_update(query,
        {"$set": {"next_check_at": (current + timedelta(seconds=60)).isoformat()}}, return_document=ReturnDocument.AFTER)
    if not claimed:
        return
    try:
        payment = await xhub.request("GET", "/payments/" + row["provider_id"])
        await apply_status(db, claimed, payment)
    except Exception as error:
        await db.xhub_payments.update_one({"_id": row["_id"]}, {"$set": {"last_error": type(error).__name__}})
        raise


async def refresh_order(db, user_id, order_id, scope="commerce"):
    row = await db.xhub_payments.find_one({"scope": scope, "order_id": order_id, "user_id": user_id})
    if row:
        await refresh(db, row)


async def reconcile(db):
    if not xhub.configured():
        return
    rows = await db.xhub_payments.find({"$or": [{"provider_id": {"$exists": True}}, {"provider_status": "creating"}],
        "next_check_at": {"$lte": now().isoformat()}, "provider_status": {"$ne": "refunded"}}).sort("next_check_at", 1).limit(10).to_list(10)
    for row in rows:
        try:
            if row.get("provider_id"):
                await refresh(db, row)
            else:
                await create_provider_invoice(db, row)
        except Exception:
            pass  # The durable row retains the bounded retry and error class.


async def webhook(db, request):
    raw = bytearray()
    async for part in request.stream():
        raw.extend(part)
        if len(raw) > 65536:
            raise HTTPException(413, "Notification too large")
    delivery = xhub.verify_webhook(bytes(raw), request.headers)
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError()
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(400, "Invalid notification") from None
    if payload.get("event", "").startswith("subscription.") or payload.get("subscription_id"):
        from services.xhub_recurring import webhook as recurring_webhook
        return await recurring_webhook(db, payload)
    if payload.get("event") not in ("payment.status_changed", "refund.completed", "refund.reversed", "refund.failed", "refund.rejected"):
        return {"status": "ignored"}
    row = await db.xhub_payments.find_one({"provider_id": payload.get("payment_id")})
    if not row:
        from services.xhub_recurring import webhook as recurring_webhook
        recurring_result = await recurring_webhook(db, payload)
        if recurring_result["status"] == "ok":
            return recurring_result
        # A very fast webhook may race the create response. Retry after storage.
        raise HTTPException(503, "Payment is not yet associated with a local invoice")
    if await db.xhub_webhooks.find_one({"_id": delivery}):
        return {"status": "ok"}
    await refresh(db, row, force=True)  # Also verify via merchant-authenticated GET.
    await db.xhub_webhooks.update_one({"_id": delivery}, {"$setOnInsert": {
        "payment_id": row["provider_id"], "processed_at": now().isoformat()}}, upsert=True)
    return {"status": "ok"}
