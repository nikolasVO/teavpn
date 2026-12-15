from fastapi import APIRouter, Depends, HTTPException, Response, Request
from pydantic import BaseModel, ConfigDict
from typing import Literal
from core.dependencies import get_current_user, get_db
from services import commerce

router = APIRouter(prefix="/commerce", tags=["Commerce"])


@router.get("/catalog")
async def get_catalog():
    return await commerce.configured_catalog(get_db())


@router.post("/orders")
async def create_order(body: commerce.Purchase, response: Response, user=Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    from services.router_devices import rate_limit
    await rate_limit(get_db(), "commerce-create:" + user["sub"], 30, 3600)
    result = await commerce.create_order(get_db(), user["sub"], body)
    owned = await commerce.owned_order(get_db(), user["sub"], result["id"])
    return {**result, "delivery": owned.get("request", {}).get("delivery")}


@router.get("/orders")
async def list_orders(response: Response, user=Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    rows = await get_db().commerce_orders.find({"user_id": user["sub"]}).sort("created_at", -1).to_list(100)
    return [commerce.public_order(row) for row in rows]


@router.get("/orders/{order_id}")
async def get_order(order_id: str, response: Response, user=Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    order = await commerce.owned_order(get_db(), user["sub"], order_id)
    from services.xhub_payments import refresh_order
    await refresh_order(get_db(), user["sub"], order_id)
    order = await commerce.owned_order(get_db(), user["sub"], order_id)
    return {**commerce.public_order(order), "delivery": order.get("request", {}).get("delivery")}


class Payment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    method: Literal["rub", "crypto", "stars", "sbp", "card", "sberpay"]
    # Validate payer data together in Buyer so the UI receives a readable
    # error instead of FastAPI's validation array (rendered as just "422").
    customer_email: str | None = None
    customer_phone: str | None = None
    consent_to_payment_data: bool = False


@router.post("/orders/{order_id}/invoice")
async def create_invoice(order_id: str, body: Payment, request: Request, user=Depends(get_current_user)):
    if body.method in ("rub", "sbp", "card", "sberpay"):
        from services.xhub_payments import invoice, Buyer
        if not body.customer_email or not body.customer_phone:
            raise HTTPException(422, "Для оплаты укажите email и телефон плательщика")
        from pydantic import ValidationError
        try:
            buyer = Buyer(customer_email=body.customer_email, customer_phone=body.customer_phone,
                          payment_method="sbp" if body.method == "rub" else body.method,
                          consent_to_payment_data=body.consent_to_payment_data)
        except ValidationError as error:
            messages = {
                "customer_email": "Проверьте email плательщика: укажите полный адрес без опечаток, например name@mail.ru.",
                "customer_phone": "Проверьте телефон плательщика: укажите номер с кодом страны, например +79001234567.",
                "consent_to_payment_data": "Подтвердите согласие на передачу данных для оплаты.",
                "payment_method": "Выберите доступный способ оплаты.",
            }
            fields = {item["loc"][0] for item in error.errors() if item["loc"]}
            detail = " ".join(message for field, message in messages.items() if field in fields)
            raise HTTPException(422, detail or "Проверьте данные плательщика.") from None
        return await invoice(get_db(), user["sub"], order_id, buyer, request=request)
    from services.commerce_telegram import invoice
    return await invoice(get_db(), user["sub"], order_id, body.method)


@router.get("/orders/{order_id}/instructions")
async def purchase_instructions(order_id: str, response: Response, user=Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    return commerce.instructions(await commerce.owned_order(get_db(), user["sub"], order_id))


@router.get("/orders/{order_id}/subscription")
async def recurring_overview(order_id: str, response: Response, user=Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    from services.xhub_recurring import overview
    return await overview(get_db(), user["sub"], order_id)


from services.xhub_recurring import Consent


@router.post("/orders/{order_id}/subscription")
async def create_recurring(order_id: str, body: Consent, request: Request, response: Response, user=Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    from services.xhub_recurring import create
    return await create(get_db(), user["sub"], order_id, body, request)


@router.post("/subscriptions/{subscription_id}/cancel")
async def cancel_recurring(subscription_id: str, response: Response, user=Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    from services.xhub_recurring import cancel
    return await cancel(get_db(), user["sub"], subscription_id)
