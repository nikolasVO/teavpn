"""Authoritative retail catalog and owned, immutable purchase drafts.

No exchange rate, payment credentials, shipping price or router quota is guessed.
Legacy subscriptions and balances are deliberately not migrated by this module.
"""
import hashlib
import json
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pymongo.errors import DuplicateKeyError

CATALOG_VERSION = "2026-11-14"
VPN_PRICES = {1: 450, 3: 1200}
ROUTER_PRICES = {"max": {3: 6750, 6: 12150, 12: 16650}, "ultra": {3: 7500, 6: 13500, 12: 18500}}
PAID_STATUSES = {"paid", "fulfilling", "fulfilled"}


def now():
    return datetime.now(timezone.utc)


class Delivery(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    recipient: str = Field(min_length=3, max_length=120)
    phone: str = Field(min_length=7, max_length=30)
    email: str = Field(min_length=5, max_length=254)
    country: str = Field(min_length=2, max_length=80)
    city: str = Field(min_length=2, max_length=100)
    postal_code: str = Field(min_length=3, max_length=12)
    address: str = Field(min_length=5, max_length=250)
    note: str = Field(default="", max_length=500)

    @field_validator("email")
    @classmethod
    def email_valid(cls, value):
        from pydantic import EmailStr, TypeAdapter
        return str(TypeAdapter(EmailStr).validate_python(value))

    @field_validator("phone")
    @classmethod
    def phone_valid(cls, value):
        if len([c for c in value if c.isdigit()]) < 7 or any(c not in "+()- 0123456789" for c in value):
            raise ValueError("Укажите телефон получателя")
        return value


class Purchase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    idempotency_key: str = Field(min_length=36, max_length=36)
    kind: Literal["vpn", "router", "combined", "router_renewal"]
    vpn_months: Literal[1, 3] = 1
    router_model: Literal["max", "ultra"] = "ultra"
    router_months: Literal[1, 3, 6, 12] = 3
    extra_devices: int = Field(default=0, ge=0, le=5)
    traffic_packs: int = Field(default=0, ge=0, le=20)
    router_id: str | None = Field(default=None, min_length=1, max_length=100)
    delivery: Delivery | None = None

    @field_validator("idempotency_key")
    @classmethod
    def key_valid(cls, value):
        if str(uuid.UUID(value)) != value:
            raise ValueError("Укажите UUID запроса")
        return value


def build_quote(body: Purchase, offers=None):
    has_router = body.kind in {"router", "combined"}
    has_vpn = body.kind in {"vpn", "combined"}
    if has_router and not body.delivery:
        raise HTTPException(422, "Для роутера обязателен адрес доставки")
    if not has_router and body.delivery:
        raise HTTPException(422, "Для цифрового заказа адрес доставки не требуется")
    if not has_vpn and (body.extra_devices or body.traffic_packs):
        raise HTTPException(422, "Дополнительные устройства и трафик относятся к отдельной VPN-подписке")
    if has_router and body.router_months == 1:
        raise HTTPException(422, "Роутер продаётся с доступом на 3, 6 или 12 месяцев")
    if body.kind == "router_renewal" and not body.router_id:
        raise HTTPException(422, "Выберите принадлежащий вам роутер для продления")
    if body.kind != "router_renewal" and body.router_id:
        raise HTTPException(422, "Роутер для продления не относится к новому заказу")
    lines = []
    def add(code, title, rub, **terms):
        lines.append({"code": code, "title": title, "amount_minor": rub * 100, **terms})
    if has_router or body.kind == "router_renewal":
        months = body.router_months
        rub = 2500 if months == 1 else ROUTER_PRICES[body.router_model][months]
        add(f"router_{body.router_model}_{months}m", ("Продление " if not has_router else "Роутер + VPN ") + body.router_model.upper(), rub,
            months=months, physical=has_router, monthly_traffic_gb=None, shipping_included=False)
    if has_vpn:
        months = body.vpn_months
        add(f"vpn_{months}m", f"VPN · {months} мес.", VPN_PRICES[months], months=months, devices=5,
            monthly_traffic_gb=500, quota_scope="account", physical=False)
        if body.extra_devices:
            add("extra_device_month", "Дополнительные устройства", 200 * body.extra_devices * months,
                quantity=body.extra_devices, months=months, physical=False)
        if body.traffic_packs:
            add("extra_100gb", "Дополнительный трафик на первый месяц", 100 * body.traffic_packs,
                quantity=body.traffic_packs, traffic_gb=body.traffic_packs * 100, valid_months=1, physical=False)
    overrides = {offer['code']: offer for offer in offers or []}
    for line in lines:
        override = overrides.get(line['code'])
        if override:
            if not override.get('active', True):
                raise HTTPException(409, 'Выбранное предложение временно недоступно')
            price = override['price_minor']
            if type(price) is not int or not 1 <= price <= 100000000:
                raise HTTPException(409, 'Цена предложения требует проверки')
            multiplier = line.get('quantity', 1) * (line['months'] if line['code'] == 'extra_device_month' else 1)
            line['amount_minor'] = price * multiplier
    return {"version": CATALOG_VERSION, "currency": "RUB", "amount_minor": sum(x["amount_minor"] for x in lines),
            "lines": lines, "physical": has_router, "instructions_kind": "router" if body.kind == "router_renewal" else body.kind,
            "delivery_price_confirmed": not has_router}


def stars_prices():
    try:
        prices = json.loads(os.environ.get("TEAVPN_STARS_PRICES_JSON", "{}"))
        if not isinstance(prices, dict) or any(type(v) is not int or not 1 <= v <= 1000000 for v in prices.values()):
            return {}
        return prices
    except (ValueError, TypeError):
        return {}


def payment_methods():
    from services import xhub
    configured = bool(os.environ.get("TELEGRAM_BOT_TOKEN")) and all(k in stars_prices() for k in ("vpn_1m", "vpn_3m"))
    # Shared 500 GB monthly metering and purchase provisioning need production
    # acceptance before accepting money. No generic legacy worker can guarantee it.
    fulfillment_ready = os.environ.get("TEAVPN_COMMERCE_FULFILLMENT_READY", "false").lower() == "true"
    xhub_ready = os.environ.get("XHUB_RETAIL_FULFILLMENT_READY", "false").lower() == "true"
    return [
        *[{"id": method, "title": title, "available": method in xhub.available_methods() and xhub_ready,
           "reason": "Оплата в рублях через X-Hub" if method in xhub.available_methods() and xhub_ready else "Способ оплаты пока не подключён"}
          for method, title in xhub.METHODS.items()],
        {"id": "crypto", "title": "Криптовалюта", "available": False, "reason": "Оплата криптовалютой скоро появится"},
        {"id": "stars", "title": "Telegram Stars", "available": configured and fulfillment_ready,
         "digital_only": True, "reason": "Через Telegram; подключение оплаты готовится" if not (configured and fulfillment_ready) else "Для цифровой VPN-подписки в Telegram"},
    ]


def catalog():
    from services.xhub_recurring import enabled as recurring_enabled
    from services.telegram_widgets import enabled as widgets_enabled
    return {"version": CATALOG_VERSION, "currency": "RUB", "recurring": {"available": recurring_enabled(), "activation": "after_first_payment"},
            "vpn": {"plans": [{"months": m, "price": p} for m, p in VPN_PRICES.items()], "devices": 5,
                    "monthly_traffic_gb": 500, "extra_device_monthly_price": 200, "extra_100gb_price": 100,
                    "extra_traffic_validity": "first_billing_month"},
            "routers": [{"model": model, "name": "Router " + model.upper(), "speed_mbps": 350 if model == "max" else 1000,
                         "plans": [{"months": m, "price": p} for m, p in prices.items()], "monthly_traffic_gb": None,
                         "renewal_monthly_price": 2500, "shipping": "Стоимость и срок доставки уточняются до оплаты"}
                        for model, prices in ROUTER_PRICES.items()],
            "payments": payment_methods(), "features": {"telegram_html_widgets": widgets_enabled(),
                "telegram_html_widgets_mode": "experimental" if widgets_enabled() else "disabled", "telegram_primary": "mini_app"},
            "app_store": {"available": False, "url": None}}


def legacy_plans():
    return [{"id": f"vpn_{m}m", "name": f"VPN · {m} мес.", "duration_days": 30 * m, "price": p,
             "currency": "RUB", "devices_included": 5, "extra_device_price": 200 * m, "monthly_traffic_gb": 500,
             "features": ["До 5 устройств", "500 ГБ в месяц на аккаунт", "Доп. устройство: 200 ₽/мес.", "Доп. 100 ГБ: 100 ₽"],
             "active": True, "popular": m == 3} for m, p in VPN_PRICES.items()]


async def configured_offers(db):
    collection = getattr(db, 'admin_offers', None)
    return await collection.find({}, {'_id': 0}).to_list(None) if collection is not None else []


async def configured_catalog(db):
    result = catalog()
    offers = {row['code']: row for row in await configured_offers(db)}
    result['offers'] = list(offers.values())
    result['vpn']['plans'] = [{**p, 'price': offers.get(f"vpn_{p['months']}m", {}).get('price_minor', p['price'] * 100) / 100}
        for p in result['vpn']['plans'] if offers.get(f"vpn_{p['months']}m", {}).get('active', True)]
    for item in result['routers']:
        item['plans'] = [{**p, 'price': offers.get(f"router_{item['model']}_{p['months']}m", {}).get('price_minor', p['price'] * 100) / 100}
            for p in item['plans'] if offers.get(f"router_{item['model']}_{p['months']}m", {}).get('active', True)]
        item['renewal_monthly_price'] = offers.get(f"router_{item['model']}_1m", {}).get('price_minor', 250000) / 100
    for code, key in (('extra_device_month', 'extra_device_monthly_price'), ('extra_100gb', 'extra_100gb_price')):
        if code in offers:
            result['vpn'][key] = offers[code]['price_minor'] / 100
    return result


async def configured_legacy_plans(db):
    offers = {row['code']: row for row in await configured_offers(db)}
    defaults = legacy_plans()
    for plan in defaults:
        override = offers.get(plan['id'])
        if override:
            plan.update(price=override['price_minor'] / 100, active=override['active'])
    stored = await db.plans.find({}, {'_id': 0}).to_list(None)
    merged = {p['id']: p for p in defaults}
    merged.update({p['id']: p for p in stored})
    return [p for p in merged.values() if p.get('active', True)]


async def ensure_indexes(db):
    from services.xhub_payments import ensure_indexes as ensure_xhub_indexes
    await ensure_xhub_indexes(db)
    await db.commerce_orders.create_index([("user_id", 1), ("idempotency_key", 1)], unique=True)
    await db.commerce_orders.create_index("id", unique=True)
    await db.commerce_orders.create_index("invoice_payload", unique=True, sparse=True)
    await db.commerce_receipts.create_index("order_id", unique=True)


def public_order(order):
    return {k: order[k] for k in ("id", "kind", "quote", "status", "created_at", "paid_at", "fulfillment_status", "payment_state") if k in order} | {
        "instructions_url": f"/purchase/{order['id']}/instructions" if order["status"] in PAID_STATUSES else None}


async def owned_order(db, user_id, order_id):
    order = await db.commerce_orders.find_one({"id": order_id, "user_id": user_id})
    if not order:
        raise HTTPException(404, "Заказ не найден")
    return order


async def create_order(db, user_id, body):
    fingerprint = hashlib.sha256(body.model_dump_json(exclude={"idempotency_key"}).encode()).hexdigest()
    existing = await db.commerce_orders.find_one({"user_id": user_id, "idempotency_key": body.idempotency_key})
    if existing:
        if existing["request_digest"] != fingerprint:
            raise HTTPException(409, "Этот запрос уже использован для другого заказа")
        return public_order(existing)
    quote = build_quote(body, await configured_offers(db))
    if body.kind == "router_renewal":
        device = await db.router_devices.find_one({"id": body.router_id, "user_id": user_id})
        if not device:
            raise HTTPException(404, "Роутер не найден в вашем аккаунте")
        if device.get("commerce_model") not in ROUTER_PRICES:
            raise HTTPException(409, "Тариф этой модели ещё не привязан. Обратитесь в поддержку для продления")
        if device["commerce_model"] != body.router_model:
            raise HTTPException(409, "Выбранная модель не совпадает с вашим роутером")
    order = {"id": str(uuid.uuid4()), "user_id": user_id, "idempotency_key": body.idempotency_key,
             "request_digest": fingerprint, "kind": body.kind, "request": body.model_dump(exclude={"idempotency_key"}),
             "quote": quote, "status": "awaiting_payment", "created_at": now().isoformat(), "fulfillment_status": "not_paid"}
    try:
        await db.commerce_orders.insert_one(order)
    except DuplicateKeyError:
        return await create_order(db, user_id, body)
    return public_order(order)


def star_amount(order):
    prices = stars_prices()
    total = 0
    for line in order["quote"]["lines"]:
        price = prices.get(line["code"])
        if type(price) is not int:
            raise HTTPException(409, "Цена выбранных опций в Stars ещё не настроена")
        total += price * line.get("quantity", 1) * (line.get("months", 1) if line["code"] == "extra_device_month" else 1)
    return total


def instructions(order):
    if order["status"] not in PAID_STATUSES:
        raise HTTPException(409, "Инструкция покупки доступна после подтверждения оплаты")
    kind = order["quote"]["instructions_kind"]
    sections = []
    if kind in {"vpn", "combined"}:
        sections.append({"title": "VPN на телефоне и компьютере", "steps": [
            "Откройте кабинет TeaVPN. После активации подписки в нём появится личная ссылка подключения.",
            "Скачайте приложение TeaVPN с сайта или добавьте личную ссылку в совместимое приложение, например Happ или v2rayNG.",
            "Выберите страну и включите VPN. Личная ссылка предназначена только для вас."],
            "links": [{"title": "Приложения TeaVPN", "url": "/apps"}, {"title": "Настройка других приложений", "url": "/connect"},
                      {"title": "Моя подписка", "url": "/dashboard/subscriptions"}], "app_store": "App Store — скоро"})
    if kind in {"router", "combined"}:
        sections.append({"title": "Роутер TeaVPN", "steps": [
            "Дождитесь подтверждения доставки. Получив роутер, подключите питание и интернет-кабель к WAN-порту.",
            "Подключитесь к Wi-Fi с именем и паролем из индивидуальной карточки в комплекте.",
            "Откройте локальную панель по адресу из карточки, войдите и проверьте подключение VPN.",
            "Управляйте устройством из раздела «Мои роутеры». При продлении можно выбрать другой срок оплаты."],
            "links": [{"title": "Настройка роутера", "url": "/connect/router"}, {"title": "Мои роутеры", "url": "/dashboard/routers"}]})
    return {"order_id": order["id"], "kind": kind, "fulfillment_status": order.get("fulfillment_status", "pending"), "sections": sections}
