import copy
import uuid
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from services import commerce as c
from services import commerce_telegram as tg

ADDRESS = {"recipient": "Тестовый покупатель", "phone": "+79991234567", "email": "buyer@example.org", "country": "Россия", "city": "Москва", "postal_code": "123456", "address": "Тестовая улица, дом 1", "note": ""}


def purchase(**values):
    return c.Purchase.model_validate({"idempotency_key": str(uuid.uuid4()), "kind": "vpn", **values})


@pytest.mark.parametrize("model,months,total", [("max",3,6750),("max",6,12150),("max",12,16650),("ultra",3,7500),("ultra",6,13500),("ultra",12,18500)])
def test_frozen_router_prices(model, months, total):
    quote = c.build_quote(purchase(kind="router", router_model=model, router_months=months, delivery=ADDRESS))
    assert quote["amount_minor"] == total * 100
    assert quote["physical"] and not quote["delivery_price_confirmed"]
    assert quote["lines"][0]["monthly_traffic_gb"] is None


@pytest.mark.parametrize("months,base", [(1,450),(3,1200)])
def test_vpn_quota_and_addon_pricing(months, base):
    q = c.build_quote(purchase(vpn_months=months, extra_devices=2, traffic_packs=3))
    assert q["amount_minor"] == (base + 2 * 200 * months + 300) * 100
    assert q["lines"][0]["monthly_traffic_gb"] == 500
    assert q["lines"][0]["quota_scope"] == "account"
    assert q["lines"][-1]["valid_months"] == 1


def test_combined_adds_separate_vpn_and_has_combined_guide():
    q = c.build_quote(purchase(kind="combined", delivery=ADDRESS, vpn_months=3))
    assert q["amount_minor"] == (7500 + 1200) * 100
    assert q["instructions_kind"] == "combined"


@pytest.mark.parametrize("values", [{"kind":"router"},{"kind":"combined"},{"kind":"router_renewal"},{"delivery":ADDRESS},{"kind":"router","delivery":ADDRESS,"router_months":1},{"kind":"router","delivery":ADDRESS,"extra_devices":1}])
def test_invalid_purchase_terms_are_rejected(values):
    with pytest.raises(HTTPException): c.build_quote(purchase(**values))


@pytest.mark.parametrize("field,value", [("amount_minor",1),("status","paid"),("currency","XTR"),("extra_devices",1.5),("traffic_packs",-1)])
def test_client_cannot_supply_price_status_or_fractional_quantities(field, value):
    with pytest.raises(ValidationError): purchase(**{field:value})


def test_address_required_and_validated():
    for patch in ({"phone":"123"},{"email":"bad"},{"address":""},{"postal_code":""}):
        with pytest.raises(ValidationError): purchase(kind="router", delivery={**ADDRESS, **patch})


def test_no_guessed_stars_prices_or_active_payment_defaults(monkeypatch):
    monkeypatch.delenv("TEAVPN_STARS_PRICES_JSON", raising=False)
    monkeypatch.delenv("TEAVPN_COMMERCE_FULFILLMENT_READY", raising=False)
    assert not any(x["available"] for x in c.payment_methods())
    monkeypatch.setenv("TEAVPN_STARS_PRICES_JSON", '{"vpn_1m":true,"vpn_3m":10}')
    assert c.stars_prices() == {}


@pytest.mark.parametrize("kind,sections", [("vpn",1),("router",1),("combined",2)])
def test_guides_require_server_verified_payment(kind, sections):
    order = {"id":"order", "status":"awaiting_payment", "quote":{"instructions_kind":kind}}
    with pytest.raises(HTTPException): c.instructions(order)
    order["status"] = "paid"
    result = c.instructions(order)
    assert len(result["sections"]) == sections
    if kind != "router": assert result["sections"][0]["app_store"] == "App Store — скоро"


def match(row, query):
    for key, value in query.items():
        if key == "$or":
            if not any(match(row, q) for q in value): return False
        elif isinstance(value, dict) and "$exists" in value:
            if (key in row) != value["$exists"]: return False
        elif row.get(key) != value: return False
    return True


class Collection:
    def __init__(self, rows=()): self.rows = copy.deepcopy(list(rows))
    async def find_one(self, query, *args, **kwargs):
        return next((copy.deepcopy(row) for row in self.rows if match(row, query)), None)
    async def insert_one(self, row, **kwargs): self.rows.append(copy.deepcopy(row))
    async def update_one(self, query, change, upsert=False, **kwargs):
        row = next((row for row in self.rows if match(row, query)), None)
        existed = row is not None
        if row is None and upsert:
            row = {**query, **copy.deepcopy(change.get("$setOnInsert", {}))}; self.rows.append(row)
        if row is not None: row.update(copy.deepcopy(change.get("$set", {})))
        return SimpleNamespace(modified_count=int(row is not None), matched_count=int(existed))


def database():
    return SimpleNamespace(**{key: Collection() for key in ("commerce_orders","commerce_receipts","commerce_notifications","commerce_fulfillment_jobs","users","router_devices")})


@pytest.mark.asyncio
async def test_owned_idempotent_drafts_do_not_store_pii_in_public_response():
    db = database(); body = purchase(kind="router", delivery=ADDRESS)
    a = await c.create_order(db,"owner",body); b = await c.create_order(db,"owner",body)
    assert a["id"] == b["id"] and len(db.commerce_orders.rows) == 1
    assert ADDRESS["address"] not in str(a) and "request_digest" not in a and "request" not in a
    assert a["instructions_url"] is None
    with pytest.raises(HTTPException) as error: await c.owned_order(db,"other",a["id"])
    assert error.value.status_code == 404
    with pytest.raises(HTTPException): await c.create_order(db,"owner",body.model_copy(update={"router_months":6}))


@pytest.mark.asyncio
async def test_renewal_checks_ownership():
    with pytest.raises(HTTPException) as error:
        await c.create_order(database(),"owner",purchase(kind="router_renewal",router_id="foreign"))
    assert error.value.status_code == 404


@pytest.mark.asyncio
async def test_renewal_cannot_downgrade_the_hardware_model():
    db = database()
    db.router_devices.rows.append({"id":"owned", "user_id":"owner", "commerce_model":"ultra"})
    with pytest.raises(HTTPException):
        await c.create_order(db,"owner",purchase(kind="router_renewal",router_id="owned",router_model="max"))
    result = await c.create_order(db,"owner",purchase(kind="router_renewal",router_id="owned",router_months=1))
    assert result["quote"]["amount_minor"] == 250000


@pytest.mark.asyncio
async def test_physical_goods_cannot_be_charged_stars(monkeypatch):
    db = database(); row = await c.create_order(db,"owner",purchase(kind="router",delivery=ADDRESS))
    monkeypatch.setenv("TEAVPN_COMMERCE_FULFILLMENT_READY","true")
    monkeypatch.setenv("TEAVPN_STARS_PRICES_JSON",'{"vpn_1m":123,"vpn_3m":456}')
    with pytest.raises(HTTPException): await tg.invoice(db,"owner",row["id"],"stars")
    assert db.commerce_orders.rows[0]["status"] == "awaiting_payment"


@pytest.mark.asyncio
async def test_verified_settlement_is_idempotent_and_tampering_never_pays(monkeypatch):
    db = database(); result = await c.create_order(db,"owner",purchase())
    order = db.commerce_orders.rows[0]
    order.update(invoice_payload="tea:secret",telegram_buyer_id="123",stars_amount=50,status="checkout_reserved")
    payment = {"invoice_payload":"tea:secret","currency":"XTR","total_amount":50,"telegram_payment_charge_id":"charge-1"}
    async def tx(db, apply): return await apply(None)
    monkeypatch.setattr(tg,"transaction",tx)
    for patch in ({"total_amount":49},{"currency":"RUB"},{"invoice_payload":"tea:other"}):
        with pytest.raises(HTTPException): await tg.settle_stars(db,{**payment,**patch},123)
    with pytest.raises(HTTPException): await tg.settle_stars(db,payment,999)
    assert not db.commerce_receipts.rows
    await tg.settle_stars(db,payment,123)
    await tg.settle_stars(db,payment,123)
    assert len(db.commerce_receipts.rows) == len(db.commerce_notifications.rows) == len(db.commerce_fulfillment_jobs.rows) == 1
    assert db.commerce_orders.rows[0]["status"] == "paid"
    with pytest.raises(HTTPException): await tg.settle_stars(db,{**payment,"telegram_payment_charge_id":"charge-2"},123)


def test_routes_require_authentication_and_widgets_follow_explicit_flag(monkeypatch):
    from routes.commerce import router
    import routes.commerce as commerce_routes
    monkeypatch.setattr(commerce_routes, 'get_db', database)
    from services import telegram_widgets
    app = FastAPI(); app.include_router(router,prefix="/api")
    client = TestClient(app)
    assert client.get("/api/commerce/catalog").json()["vpn"]["plans"][0]["price"] == 450
    assert client.get("/api/commerce/orders/foreign/instructions").status_code == 401
    monkeypatch.delenv("TEAVPN_TELEGRAM_HTML_WIDGETS", raising=False)
    assert telegram_widgets.enabled() is False
    assert client.get("/api/commerce/catalog").json()["features"]["telegram_html_widgets"] is False
    monkeypatch.setenv("TEAVPN_TELEGRAM_HTML_WIDGETS", "true")
    features = client.get("/api/commerce/catalog").json()["features"]
    assert features["telegram_html_widgets"] is True
    assert features["telegram_html_widgets_mode"] == "experimental"
    assert features["telegram_primary"] == "mini_app"
    assert "7500" in telegram_widgets.storefront_html()
