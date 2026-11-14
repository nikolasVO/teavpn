"""Stars transport. Only authenticated Telegram webhooks may call handle_update."""
import os
import secrets
from datetime import timedelta
import httpx
from fastapi import HTTPException
from pymongo import ReturnDocument
from services import commerce
from services.billing import transaction


async def bot_call(method, payload):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not token:
        raise HTTPException(503, "Telegram пока не подключён")
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            response = await client.post(f"https://api.telegram.org/bot{token}/{method}", json=payload)
            response.raise_for_status()
            result = response.json()
        if not result.get("ok"):
            raise ValueError("Telegram rejected request")
        return result["result"]
    except (httpx.HTTPError, ValueError, KeyError):
        raise HTTPException(503, "Telegram временно недоступен") from None


async def invoice(db, user_id, order_id, method):
    order = await commerce.owned_order(db, user_id, order_id)
    option = next(x for x in commerce.payment_methods() if x["id"] == method)
    if not option["available"]:
        raise HTTPException(409, option["reason"])
    if order["kind"] != "vpn":
        raise HTTPException(409, "Stars доступны для цифрового VPN. Оплата роутеров пока не подключена")
    if order["status"] != "awaiting_payment":
        raise HTTPException(409, "Заказ уже оплачен или обрабатывается")
    user = await db.users.find_one({"id": user_id})
    buyer = (user or {}).get("telegram_id")
    if not buyer or not str(buyer).isdigit():
        raise HTTPException(409, "Для Stars свяжите аккаунт с Telegram")
    if order.get("invoice_expires_at") and order["invoice_expires_at"] <= commerce.now().isoformat():
        raise HTTPException(409, "Счёт истёк. Создайте новый заказ")
    if order.get("invoice_url"):
        return {"url": order["invoice_url"], "currency": "XTR", "amount": order["stars_amount"]}
    amount = commerce.star_amount(order)
    payload = "tea:" + secrets.token_urlsafe(32)
    lock = await db.commerce_orders.update_one({"id": order_id, "status": "awaiting_payment", "invoice_payload": {"$exists": False}},
        {"$set": {"invoice_payload": payload, "telegram_buyer_id": str(buyer), "stars_amount": amount,
                  "invoice_expires_at": (commerce.now() + timedelta(minutes=15)).isoformat()}})
    if not lock.modified_count:
        raise HTTPException(409, "Счёт создаётся. Проверьте состояние заказа")
    url = await bot_call("createInvoiceLink", {"title": "TeaVPN", "description": "VPN-подписка: 5 устройств, 500 ГБ в месяц на аккаунт",
        "payload": payload, "provider_token": "", "currency": "XTR", "prices": [{"label": "VPN TeaVPN", "amount": amount}]})
    if not isinstance(url, str) or not url.startswith("https://t.me/$"):
        raise HTTPException(502, "Telegram не подтвердил ссылку счёта")
    await db.commerce_orders.update_one({"id": order_id, "invoice_payload": payload}, {"$set": {"invoice_url": url}})
    return {"url": url, "currency": "XTR", "amount": amount}


def matches(order, payment, telegram_id):
    return bool(order and order.get("kind") == "vpn" and not order["quote"]["physical"]
                and str(telegram_id) == order.get("telegram_buyer_id")
                and payment.get("currency") == "XTR" and type(payment.get("total_amount")) is int
                and payment["total_amount"] == order.get("stars_amount")
                and payment.get("invoice_payload") == order.get("invoice_payload"))


async def pre_checkout(db, query):
    order = await db.commerce_orders.find_one({"invoice_payload": query.get("invoice_payload")})
    good = matches(order, query, query.get("from", {}).get("id"))
    good = good and order.get("invoice_expires_at", "") > commerce.now().isoformat()
    if good:
        lock = await db.commerce_orders.update_one({"id": order["id"], "$or": [
            {"status": "awaiting_payment"}, {"status": "checkout_reserved", "checkout_query_id": query["id"]}]},
            {"$set": {"status": "checkout_reserved", "checkout_query_id": query["id"]}})
        good = bool(lock.matched_count)
    return await bot_call("answerPreCheckoutQuery", {"pre_checkout_query_id": query["id"], "ok": good,
        **({} if good else {"error_message": "Счёт недоступен или уже обрабатывается. Вернитесь в TeaVPN."})})


async def settle_stars(db, payment, telegram_id):
    charge = payment.get("telegram_payment_charge_id")
    if not isinstance(charge, str) or not 1 <= len(charge) <= 512:
        raise HTTPException(409, "Неизвестная квитанция Telegram")
    async def apply(session):
        order = await db.commerce_orders.find_one({"invoice_payload": payment.get("invoice_payload")}, session=session)
        if not matches(order, payment, telegram_id):
            raise HTTPException(409, "Оплата не совпадает с заказом")
        receipt = await db.commerce_receipts.find_one({"_id": charge}, session=session)
        if receipt:
            if receipt["order_id"] != order["id"]:
                raise HTTPException(409, "Квитанция уже относится к другому заказу")
            return commerce.public_order(order)
        if order["status"] != "checkout_reserved":
            raise HTTPException(409, "Заказ не ожидает эту оплату; требуется проверка платежа")
        paid = commerce.now().isoformat()
        await db.commerce_receipts.insert_one({"_id": charge, "order_id": order["id"], "currency": "XTR",
            "total_amount": payment["total_amount"], "created_at": paid}, session=session)
        await db.commerce_orders.update_one({"id": order["id"]}, {"$set": {"status": "paid", "paid_at": paid,
            "fulfillment_status": "pending_activation", "payment_method": "stars"}}, session=session)
        # Dedicated queue: generic legacy provisioning does not enforce shared,
        # monthly quotas. Enabling acceptance requires the fulfillment adapter.
        await db.commerce_fulfillment_jobs.update_one({"_id": order["id"]}, {"$setOnInsert": {
            "order_id": order["id"], "status": "pending_activation", "created_at": paid}}, upsert=True, session=session)
        await db.commerce_notifications.update_one({"_id": order["id"]}, {"$setOnInsert": {
            "order_id": order["id"], "telegram_id": str(telegram_id), "status": "pending", "created_at": paid}}, upsert=True, session=session)
        return commerce.public_order({**order, "status": "paid", "paid_at": paid, "fulfillment_status": "pending_activation"})
    return await transaction(db, apply)


async def handle_update(db, update):
    query = update.get("pre_checkout_query")
    if isinstance(query, dict) and str(query.get("invoice_payload", "")).startswith("tea:"):
        await pre_checkout(db, query)
        return True
    message = update.get("message", {})
    payment = message.get("successful_payment") if isinstance(message, dict) else None
    if isinstance(payment, dict) and str(payment.get("invoice_payload", "")).startswith("tea:"):
        await settle_stars(db, payment, message.get("from", {}).get("id"))
        return True
    return False


async def deliver_notifications(db):
    current = commerce.now()
    row = await db.commerce_notifications.find_one_and_update({"$or": [{"status": "pending"},
        {"status": "sending", "lease_until": {"$lt": current.isoformat()}}]},
        {"$set": {"status": "sending", "lease_until": (current + timedelta(minutes=2)).isoformat()}}, return_document=ReturnDocument.AFTER)
    if not row:
        return
    try:
        from services.router_devices import site_url
        order = await db.commerce_orders.find_one({"id": row["order_id"]})
        if not order or order["status"] not in commerce.PAID_STATUSES:
            raise ValueError("Unpaid instruction notification")
        await bot_call("sendMessage", {"chat_id": row["telegram_id"], "text": "Оплата TeaVPN подтверждена. Инструкция по вашей покупке:",
            "reply_markup": {"inline_keyboard": [[{"text": "Открыть инструкцию", "web_app": {
                "url": site_url() + f"/tg/purchase/{order['id']}/instructions"}}]]}})
        await db.commerce_notifications.update_one({"_id": row["_id"]}, {"$set": {"status": "sent"}, "$unset": {"lease_until": ""}})
    except Exception:
        await db.commerce_notifications.update_one({"_id": row["_id"]}, {"$set": {"status": "pending"}, "$unset": {"lease_until": ""}})
