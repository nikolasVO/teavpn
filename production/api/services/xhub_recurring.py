"""Opt-in bank mandates and durable, merchant-initiated retail renewals.

The initial order is paid normally (including one-off traffic). Only then is a
non-charging mandate bound. Neither activation nor a browser return buys access.
"""
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict
from pymongo import IndexModel, ReturnDocument
from pymongo.errors import DuplicateKeyError
from services import xhub
from services.billing import transaction

EDITION = "2026-11-24"
TERMINAL = {"cancelled", "expired"}
STATES = {"pending_binding", "active", "paused", *TERMINAL}


def now():
    return datetime.now(timezone.utc)


def date(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Timezone required")
    return parsed


def money(minor):
    return f"{minor // 100}.{minor % 100:02d}"


def enabled():
    return (xhub.enabled() and os.environ.get("XHUB_RECURRING_ENABLED", "false").lower() == "true"
            and os.environ.get("XHUB_RETAIL_FULFILLMENT_READY", "false").lower() == "true")


class Consent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    idempotency_key: uuid.UUID
    consent_to_recurring: Literal[True]
    consent_to_payment_data: Literal[True]


async def ensure_indexes(db):
    await db.xhub_subscriptions.create_indexes([
        IndexModel("provider_id", unique=True, partialFilterExpression={"provider_id": {"$type": "string"}}),
        # One live mandate per customer, including pending/uncertain creations.
        IndexModel("user_id", unique=True, partialFilterExpression={"live": True}),
        IndexModel("external_id", unique=True), IndexModel("next_check_at"),
    ])
    await db.xhub_recurring_charges.create_indexes([
        IndexModel("external_id", unique=True),
        IndexModel([("subscription_id", 1), ("cycle", 1)], unique=True),
        IndexModel("provider_id", unique=True, partialFilterExpression={"provider_id": {"$type": "string"}}),
    ])
    await db.xhub_recurring_receipts.create_index([("subscription_id", 1), ("cycle", 1)], unique=True)


def terms(order):
    if order.get("kind") != "vpn" or order["quote"].get("physical") or order["quote"]["currency"] != "RUB":
        raise HTTPException(409, "Автопродление доступно для отдельной VPN-подписки")
    lines = order["quote"]["lines"]
    vpn = next((line for line in lines if line["code"].startswith("vpn_")), None)
    if not vpn or vpn.get("months") not in (1, 3):
        raise HTTPException(409, "У заказа нет подходящего срока подписки")
    total = sum(line["amount_minor"] for line in lines if line["code"].startswith("vpn_") or line["code"] == "extra_device_month")
    if type(total) is not int or not 100 <= total <= 100000000:
        raise HTTPException(409, "Сумма автопродления не поддерживается")
    return {"amount_minor": total, "months": vpn["months"], "interval_days": 30 * vpn["months"]}


def public(row):
    keys = ("id", "order_id", "status", "amount_minor", "interval_days", "next_charge_at",
            "cancel_requested", "past_due", "rebind_required", "requires_attention", "last_payment_status")
    result = {k: row[k] for k in keys if k in row}
    result["id"] = row["_id"]
    result["binding_url"] = row.get("binding_url") if row.get("status") == "pending_binding" and not row.get("cancel_requested") else None
    return result


async def overview(db, user_id, order_id):
    from services.commerce import owned_order
    order = await owned_order(db, user_id, order_id)
    frozen = terms(order) if order.get("kind") == "vpn" else None
    row = await db.xhub_subscriptions.find_one({"user_id": user_id, "order_id": order_id}, sort=[("created_at", -1)])
    if row:
        await sync(db, row)
        row = await db.xhub_subscriptions.find_one({"_id": row["_id"]})
    return {"available": enabled(), "eligible": order.get("fulfillment_status") == "fulfilled" and order.get("status") == "fulfilled",
            "terms": frozen, "subscription": public(row) if row else None}


async def create(db, user_id, order_id, consent, request=None):
    from services.commerce import owned_order
    from services.xhub_payments import client_info
    from services.router_devices import site_url, rate_limit
    if not enabled():
        raise HTTPException(409, "Подключение автопродления временно недоступно")
    order = await owned_order(db, user_id, order_id)
    frozen = terms(order)
    if order.get("status") != "fulfilled" or order.get("fulfillment_status") != "fulfilled" or order.get("payment_state") in {"refund_pending", "refunded", "amount_mismatch"}:
        raise HTTPException(409, "Сначала оплатите заказ и дождитесь активации VPN")
    group = await db.retail_entitlements.find_one({"_id": "retail:" + order_id, "user_id": user_id})
    if not group or group.get("status") in {"refunded", "provisioning"} or date(group["expires_at"]) <= now():
        raise HTTPException(409, "Автопродление подключается к действующей оплаченной подписке")
    payer = await db.xhub_payments.find_one({"scope": "commerce", "order_id": order_id, "user_id": user_id})
    if not payer or not payer.get("payload", {}).get("client_phone"):
        raise HTTPException(409, "Для подключения нужны подтверждённые данные первой оплаты X-Hub")
    await rate_limit(db, "xhub-subscription:" + user_id, 10, 3600)
    identity = str(uuid.uuid5(uuid.NAMESPACE_URL, "teavpn:recurring:" + user_id + ":" + str(consent.idempotency_key)))
    existing = await db.xhub_subscriptions.find_one({"_id": identity})
    if existing and existing["order_id"] != order_id:
        raise HTTPException(409, "Этот запрос уже использован для другого заказа")
    active = await db.xhub_subscriptions.find_one({"user_id": user_id, "live": True})
    if active and active["order_id"] != order_id:
        raise HTTPException(409, "У аккаунта уже есть автопродление другого заказа. Сначала отмените его.")
    if active:
        identity = active["_id"]
    payload = {"amount_rub": money(frozen["amount_minor"]), "interval": "day", "interval_count": frozen["interval_days"],
               "description": f"VPN TEA: {frozen['interval_days']} дней", "external_id": "teavpn-sub:" + identity,
               "client_ref": user_id, "client_phone": payer["payload"]["client_phone"], "binding_charge": "none",
               "success_url": site_url() + "/purchase/" + order_id + "/status"}
    if payer.get("shop_id"):
        payload["shop_id"] = payer["shop_id"]
    timestamp = now().isoformat()
    try:
        row = await db.xhub_subscriptions.find_one_and_update({"_id": identity}, {"$setOnInsert": {
            "user_id": user_id, "order_id": order_id, **frozen, "status": "creating", "live": True,
            "created_at": timestamp, "external_id": payload["external_id"], "payload": payload,
            "sandbox": xhub.sandbox(), "shop_id": payer.get("shop_id"), "cycle": 0,
            "next_charge_at": group["expires_at"], "next_check_at": timestamp,
            "consent": {"at": timestamp, "edition": EDITION, "amount_minor": frozen["amount_minor"],
                        "interval_days": frozen["interval_days"], "payment_data": True, **client_info(request)},
        }}, upsert=True, return_document=ReturnDocument.AFTER)
    except DuplicateKeyError:
        row = await db.xhub_subscriptions.find_one({"user_id": user_id, "live": True})
        if not row or row["order_id"] != order_id:
            raise HTTPException(409, "У аккаунта уже есть подключение автопродления") from None
    if not row.get("provider_id") and row["status"] == "creating":
        await create_provider(db, row)
    else:
        await sync(db, row)
    return public(await db.xhub_subscriptions.find_one({"_id": row["_id"]}))


def match_subscription(row, data):
    valid = (isinstance(data, dict) and isinstance(data.get("id"), str)
        and bool(re.fullmatch(r"sub_[0-9a-fA-F-]{36}", data["id"]))
        and (not row.get("provider_id") or data["id"] == row["provider_id"])
        and data.get("external_id") == row["external_id"] and data.get("status") in STATES
        and xhub.amount_minor(data.get("amount_rub")) == row["amount_minor"]
        and xhub.amount_minor(data.get("cap_amount_rub")) == row["amount_minor"]
        and data.get("interval") == "day" and type(data.get("interval_count")) is int
        and data["interval_count"] == row["interval_days"] and data.get("binding_charge") == "none"
        and (data.get("sandbox") is True if row["sandbox"] else data.get("sandbox") is None or data.get("sandbox") is False)
        and (not row.get("shop_id") or data.get("shop_id") == row["shop_id"]))
    if not valid:
        raise HTTPException(409, "Условия мандата X-Hub не совпадают с вашим согласием")


async def store_subscription(db, row, data):
    match_subscription(row, data)
    changes = {"provider_id": data["id"], "status": data["status"], "past_due": data.get("past_due") is True,
               "rebind_required": data.get("rebind_required") is True}
    if data.get("binding_url"):
        changes["binding_url"] = xhub.payment_url(data["binding_url"])
    if data["status"] in TERMINAL:
        changes["live"] = False
    await db.xhub_subscriptions.update_one({"_id": row["_id"]}, {"$set": changes, "$unset": {"last_error": ""}})
    return {**row, **changes}


async def create_provider(db, row):
    # Body and key were persisted before any external call.
    try:
        data = await xhub.request("POST", "/subscriptions", payload=row["payload"], idempotency_key=row["_id"])
        return await store_subscription(db, row, data)
    except xhub.ProviderError as error:
        changes = {"last_error": error.code}
        if error.status_code == 409 or error.code in {"RECURRING_NOT_SUPPORTED", "PROVIDER_NOT_CONFIGURED"}:
            changes.update(status="create_rejected", live=False)
        await db.xhub_subscriptions.update_one({"_id": row["_id"]}, {"$set": changes})
        raise


async def cancel(db, user_id, identity):
    row = await db.xhub_subscriptions.find_one({"_id": identity, "user_id": user_id})
    if not row:
        raise HTTPException(404, "Автопродление не найдено")
    # Persist before touching the bank; failures never re-enable our scheduler.
    await db.xhub_subscriptions.update_one({"_id": identity}, {"$set": {
        "cancel_requested": True, "live": False, "cancel_requested_at": now().isoformat(), "next_check_at": now().isoformat()}})
    await sync(db, {**row, "cancel_requested": True}, force=True)
    return public(await db.xhub_subscriptions.find_one({"_id": identity}))


def match_charge(subscription, charge, payment):
    valid = (isinstance(payment, dict) and isinstance(payment.get("id"), str)
        and bool(re.fullmatch(r"pay_[0-9a-fA-F-]{36}", payment["id"]))
        and (not charge.get("provider_id") or charge["provider_id"] == payment["id"])
        and payment.get("subscription_id") == subscription["provider_id"]
        and payment.get("external_id") == charge["external_id"] and payment.get("payment_method") == "recurring"
        and isinstance(payment.get("period_ref"), str) and bool(payment["period_ref"])
        and (not charge.get("period_ref") or charge["period_ref"] == payment["period_ref"])
        and xhub.amount_minor(payment.get("amount_rub")) == charge["amount_minor"]
        and (payment.get("sandbox") is True if subscription["sandbox"] else payment.get("sandbox") is None or payment.get("sandbox") is False)
        and (not subscription.get("shop_id") or payment.get("shop_id") == subscription["shop_id"]))
    if not valid:
        raise HTTPException(409, "Рекуррентный платёж не совпадает с продлением")


async def apply_charge(db, subscription, charge, payment):
    match_charge(subscription, charge, payment)
    status = payment.get("status")
    if status in xhub.SUCCESS:
        if xhub.amount_minor(payment.get("actual_amount_rub")) != charge["amount_minor"]:
            status = "amount_mismatch"
        elif payment.get("refund_pending") is True:
            status = "refund_pending"
        else:
            await grant(db, subscription, charge, payment)
    if status == "refunded":
        await refund(db, subscription, payment)
    changes = {"provider_id": payment["id"], "period_ref": payment["period_ref"], "status": status,
               "failure_reason": payment.get("failure_reason"), "checked_at": now().isoformat()}
    await db.xhub_recurring_charges.update_one({"_id": charge["_id"]}, {"$set": changes})
    if status not in xhub.SUCCESS:
        attention = status in {"failed", "expired", "cancelled", "refunded", "amount_mismatch", "refund_pending"}
        await db.xhub_subscriptions.update_one({"_id": subscription["_id"]}, {"$set": {
            "last_payment_status": status, **({"requires_attention": True} if attention else {})}})


async def grant(db, subscription, charge, payment):
    """Exactly once, preserving existing device UUIDs and their lifetime counters."""
    from services.retail_fulfillment import GIB
    async def apply(session):
        receipt_id = "xhub:" + payment["id"]
        if await db.xhub_recurring_receipts.find_one({"_id": receipt_id}, session=session):
            return
        current = await db.xhub_subscriptions.find_one({"_id": subscription["_id"]}, session=session)
        if not current or current["cycle"] != charge["cycle"]:
            raise HTTPException(409, "Повторная оплата периода требует сверки")
        group_id = "retail:" + subscription["order_id"]
        group = await db.retail_entitlements.find_one({"_id": group_id}, session=session)
        order = await db.commerce_orders.find_one({"id": subscription["order_id"]}, session=session)
        if not group or not order or order["status"] != "fulfilled" or group["status"] in {"refunded", "provisioning"}:
            raise HTTPException(409, "Продление оплачено, но доступ требует проверки поддержки")
        start = max(date(group["expires_at"]), now())
        expiry = (start + timedelta(days=subscription["interval_days"])).isoformat()
        snapshot = {k: group[k] for k in ("started_at", "expires_at", "months", "period", "used_bytes", "extra_gb", "status")}
        await db.xhub_recurring_receipts.insert_one({"_id": receipt_id, "subscription_id": subscription["_id"],
            "order_id": subscription["order_id"], "cycle": charge["cycle"], "amount_minor": charge["amount_minor"],
            "created_at": now().isoformat(), "previous_entitlement": snapshot, "expires_at": expiry}, session=session)
        await db.retail_entitlements.update_one({"_id": group_id}, {"$set": {
            "started_at": start.isoformat(), "expires_at": expiry, "months": subscription["months"],
            "extra_gb": 0, "period": 0, "used_bytes": 0, "limit_bytes": group["monthly_gb"] * GIB, "status": "active"}}, session=session)
        clients = await db.xray_clients.find({"order_id": group_id}, session=session).to_list(10)
        for client in clients:
            if client.get("status") not in {"active", "quota_exceeded", "expired"}:
                continue
            ceiling = client.get("traffic_used_bytes", 0) + group["monthly_gb"] * GIB
            await db.xray_clients.update_one({"id": client["id"]}, {"$set": {
                "status": "active", "expires_at": expiry, "traffic_limit_gb": ceiling / GIB,
                "retail_period": 0, "retail_group_used_bytes": 0, "retail_group_limit_bytes": group["monthly_gb"] * GIB}}, session=session)
            await db.certificates.update_many({"xray_client_id": client["id"]}, {"$set": {
                "status": "active", "expires_at": expiry}}, session=session)
        await db.users.update_one({"id": subscription["user_id"]}, {"$set": {"subscription.status": "active"},
            "$max": {"subscription.expires_at": expiry}}, session=session)
        await db.xhub_subscriptions.update_one({"_id": subscription["_id"]}, {"$set": {
            "cycle": charge["cycle"] + 1, "next_charge_at": expiry, "requires_attention": False,
            "last_payment_status": payment["status"]}}, session=session)
    await transaction(db, apply)


async def refund(db, subscription, payment):
    async def apply(session):
        receipt = await db.xhub_recurring_receipts.find_one({"_id": "xhub:" + payment["id"]}, session=session)
        if not receipt or receipt.get("refunded_at"):
            return
        group_id = "retail:" + subscription["order_id"]
        group = await db.retail_entitlements.find_one({"_id": group_id}, session=session)
        # A historical refund cannot silently wipe later paid periods.
        if group and group["expires_at"] == receipt["expires_at"]:
            previous = receipt["previous_entitlement"]
            expired = date(previous["expires_at"]) <= now()
            await db.retail_entitlements.update_one({"_id": group_id}, {"$set": {
                **previous, "status": "expired" if expired else previous["status"]}}, session=session)
            for collection in (db.xray_clients, db.certificates):
                await collection.update_many({"order_id": group_id, "status": {"$in": ["active", "expired", "quota_exceeded"]}},
                    {"$set": {"expires_at": previous["expires_at"], **({"status": "expired"} if expired else {})}}, session=session)
        await db.xhub_recurring_receipts.update_one({"_id": receipt["_id"]}, {"$set": {
            "refunded_at": now().isoformat(), "manual_review": not group or group["expires_at"] != receipt["expires_at"]}}, session=session)
        await db.xhub_subscriptions.update_one({"_id": subscription["_id"]}, {"$set": {
            "cancel_requested": True, "requires_attention": True}}, session=session)
    await transaction(db, apply)


async def reconcile_charges(db, row):
    # Read every known payment, including old successes, so late refunds survive
    # pagination of the provider's most-recent list.
    known = await db.xhub_recurring_charges.find({"subscription_id": row["_id"]}).to_list(1000)
    for charge in known:
        if charge.get("provider_id") and charge.get("status") != "refunded":
            payment = await xhub.request("GET", "/payments/" + charge["provider_id"])
            await apply_charge(db, row, charge, payment)
    unknown = [item for item in known if not item.get("provider_id")]
    # A timeout can occur after the provider committed the debit. Recover by our
    # persisted external_id before ever reissuing the same request/key.
    for page in range(1, 101):
        result = await xhub.request("GET", f"/subscriptions/{row['provider_id']}/charges?per_page=100&page={page}")
        payments = result.get("data")
        if not isinstance(payments, list):
            raise HTTPException(502, "X-Hub не подтвердил список списаний")
        for payment in payments:
            if not any(item["external_id"] == payment.get("external_id") for item in known):
                # binding_charge=none must never buy the already-paid first
                # period. Unexpected money needs review, never another debit.
                if payment.get("status") in xhub.SUCCESS and xhub.amount_minor(payment.get("actual_amount_rub") or 0) > 0:
                    await db.xhub_subscriptions.update_one({"_id": row["_id"]}, {"$set": {"requires_attention": True}})
                    await db.xhub_recurring_alerts.update_one({"_id": payment["id"]}, {"$setOnInsert": {
                        "subscription_id": row["_id"], "reason": "unexpected_charge", "created_at": now().isoformat()}}, upsert=True)
        for charge in unknown:
            match = next((item for item in payments if item.get("external_id") == charge["external_id"]), None)
            if match:
                await apply_charge(db, row, charge, match)
        if not unknown or page >= result.get("pagination", {}).get("total_pages", 1):
            break
    else:
        raise HTTPException(409, "История списаний требует сверки поддержки")


async def charge_due(db, row):
    if not enabled() or row["status"] != "active" or row.get("cancel_requested") or row.get("rebind_required") or row.get("requires_attention"):
        return
    if date(row["next_charge_at"]) > now():
        return
    user = await db.users.find_one({"id": row["user_id"], "status": "active"})
    group = await db.retail_entitlements.find_one({"_id": "retail:" + row["order_id"]})
    order = await db.commerce_orders.find_one({"id": row["order_id"], "status": "fulfilled"})
    if not user or not group or not order or group["status"] in {"refunded", "provisioning"} or order.get("payment_state") in {"refund_pending", "refunded", "amount_mismatch"}:
        await db.xhub_subscriptions.update_one({"_id": row["_id"]}, {"$set": {"cancel_requested": True}})
        return
    if date(group["expires_at"]) > now():
        await db.xhub_subscriptions.update_one({"_id": row["_id"]}, {"$set": {"next_charge_at": group["expires_at"]}})
        return
    identity = str(uuid.uuid5(uuid.NAMESPACE_URL, f"teavpn:recurring-charge:{row['_id']}:{row['cycle']}"))
    charge = await db.xhub_recurring_charges.find_one_and_update({"_id": identity}, {"$setOnInsert": {
        "subscription_id": row["_id"], "cycle": row["cycle"], "external_id": "teavpn-renew:" + identity,
        "amount_minor": row["amount_minor"], "status": "creating", "created_at": now().isoformat(),
    }}, upsert=True, return_document=ReturnDocument.AFTER)
    if charge.get("provider_id") or charge["status"] != "creating":
        return  # No automatic new bank attempt after a definite refusal.
    latest = await db.xhub_subscriptions.find_one({"_id": row["_id"]})
    if latest.get("cancel_requested") or latest.get("requires_attention"):
        return
    try:
        payment = await xhub.request("POST", "/subscriptions/" + row["provider_id"] + "/charges",
            payload={"amount_rub": money(charge["amount_minor"]), "external_id": charge["external_id"]}, idempotency_key=identity)
        await apply_charge(db, row, charge, payment)
    except xhub.ProviderError as error:
        changes = {"last_error": error.code}
        if error.code in {"CHARGE_BEFORE_WINDOW", "RECURRING_CHARGE_EXHAUSTED"}:
            allowed = error.detail.get("next_allowed_at")
            try:
                if date(allowed) <= now():
                    raise ValueError()
                changes["next_charge_at"] = date(allowed).isoformat()
            except (ValueError, TypeError, AttributeError):
                changes["requires_attention"] = True
        elif error.code in {"PROVIDER_ERROR", "CHARGE_PERIOD_OCCUPIED", "CAP_EXCEEDED", "RECURRING_NOT_SUPPORTED", "PROVIDER_NOT_CONFIGURED"} or error.status_code == 409:
            changes["requires_attention"] = True
        await db.xhub_subscriptions.update_one({"_id": row["_id"]}, {"$set": changes})
        raise


async def sync(db, row, *, allow_charge=False, force=False):
    if not xhub.configured():
        return
    timestamp = now()
    query = {"_id": row["_id"], "$or": [{"lease_until": {"$exists": False}}, {"lease_until": {"$lte": timestamp.isoformat()}}]}
    if not force:
        query["next_check_at"] = {"$lte": timestamp.isoformat()}
    claimed = await db.xhub_subscriptions.find_one_and_update(query, {"$set": {
        "lease_until": (timestamp + timedelta(minutes=10)).isoformat(),
        "next_check_at": (timestamp + timedelta(minutes=5)).isoformat()}}, return_document=ReturnDocument.AFTER)
    if not claimed:
        return
    try:
        if not claimed.get("provider_id"):
            if claimed["status"] != "creating":
                return
            claimed = await create_provider(db, claimed)
        else:
            data = await xhub.request("GET", "/subscriptions/" + claimed["provider_id"])
            claimed = await store_subscription(db, claimed, data)
        # A concurrent local cancellation always wins over an old GET snapshot.
        latest = await db.xhub_subscriptions.find_one({"_id": row["_id"]})
        if latest.get("cancel_requested") and claimed["status"] in {"active", "paused"}:
            data = await xhub.request("POST", "/subscriptions/" + claimed["provider_id"] + "/cancel")
            claimed = await store_subscription(db, latest, data)
        await reconcile_charges(db, claimed)
        if allow_charge:
            latest = await db.xhub_subscriptions.find_one({"_id": row["_id"]})
            await charge_due(db, latest)
    except Exception as error:
        await db.xhub_subscriptions.update_one({"_id": row["_id"]}, {"$set": {
            "last_error": getattr(error, "code", type(error).__name__),
            **({"requires_attention": True} if isinstance(error, HTTPException) and not isinstance(error, xhub.ProviderError) and error.status_code == 409 else {})}})
        if force:
            raise
    finally:
        latest = await db.xhub_subscriptions.find_one({"_id": row["_id"]})
        current = now()
        due = date(latest["next_charge_at"])
        delay = 30 if latest["status"] in {"creating", "pending_binding"} or latest.get("cancel_requested") and latest["status"] not in TERMINAL or latest["status"] == "active" and due <= current else 300
        next_check = current + timedelta(seconds=delay)
        if latest["status"] == "active" and due > current:
            next_check = min(next_check, due)
        await db.xhub_subscriptions.update_one({"_id": row["_id"]}, {"$set": {"next_check_at": next_check.isoformat()}, "$unset": {"lease_until": ""}})


async def reconcile(db):
    if not xhub.configured():
        return
    rows = await db.xhub_subscriptions.find({"next_check_at": {"$lte": now().isoformat()},
        "$or": [{"provider_id": {"$exists": True}}, {"status": "creating"}]}).sort("next_check_at", 1).limit(20).to_list(20)
    for row in rows:
        await sync(db, row, allow_charge=True)


async def webhook(db, payload):
    """Called only after the shared endpoint has verified the raw-body HMAC."""
    row = await db.xhub_subscriptions.find_one({"provider_id": payload.get("subscription_id")}) if payload.get("subscription_id") else None
    if not row and payload.get("payment_id"):
        charge = await db.xhub_recurring_charges.find_one({"provider_id": payload["payment_id"]})
        if charge:
            row = await db.xhub_subscriptions.find_one({"_id": charge["subscription_id"]})
    if not row and payload.get("event", "").startswith("subscription.") and payload.get("external_id"):
        row = await db.xhub_subscriptions.find_one({"external_id": payload["external_id"]})
    if not row:
        return {"status": "ignored"}
    # No financial or lifecycle state is trusted from the notification itself.
    await sync(db, row, force=True)
    return {"status": "ok"}
