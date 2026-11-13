"""
Order routes
"""
import os
import uuid
import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Depends, BackgroundTasks
from pydantic import BaseModel, Field

from core.dependencies import get_db, get_current_user
from services.provisioning import provision_certificates

router = APIRouter(tags=["Orders"])
logger = logging.getLogger(__name__)


class OrderCreate(BaseModel):
    plan_id: str
    server_id: str
    devices: int = Field(default=1,ge=1,le=10)
    promo_code: Optional[str] = None


async def _validate_promo_code(code: str, amount: float) -> dict:
    """Validate promo code - internal function"""
    db = get_db()

    promo = await db.promo_codes.find_one({
        "code": code.upper(),
        "active": True
    }, {"_id": 0})

    if not promo:
        raise HTTPException(status_code=404, detail="Promo code not found")

    now = datetime.now(timezone.utc)

    if promo.get("valid_until"):
        valid_until = promo["valid_until"]
        if isinstance(valid_until, str):
            if len(valid_until) == 10:
                valid_until = datetime.fromisoformat(valid_until + "T23:59:59+00:00")
            else:
                valid_until = datetime.fromisoformat(valid_until.replace('Z', '+00:00'))
        if valid_until.tzinfo is None:
            valid_until = valid_until.replace(tzinfo=timezone.utc)
        if now > valid_until:
            raise HTTPException(status_code=400, detail="Promo code expired")

    if promo.get("max_uses", 0) > 0 and promo.get("uses", 0) >= promo["max_uses"]:
        raise HTTPException(status_code=400, detail="Promo code usage limit reached")

    if amount < promo.get("min_amount", 0):
        raise HTTPException(status_code=400, detail=f"Minimum order amount: {promo['min_amount']}")

    discount = 0
    if promo.get("discount_percent", 0) > 0:
        discount = amount * promo["discount_percent"] / 100
    elif promo.get("discount_amount", 0) > 0:
        discount = promo["discount_amount"]

    return {
        "valid": True,
        "code": promo["code"],
        "discount": min(discount, amount),
        "discount_percent": promo.get("discount_percent", 0),
        "discount_amount": promo.get("discount_amount", 0)
    }


@router.post("/orders")
async def create_order(data: OrderCreate, current_user: dict = Depends(get_current_user)):
    """Create new order"""
    db = get_db()
    user_id = current_user["sub"]

    plan = await db.plans.find_one({"id": data.plan_id, "active": True}, {"_id": 0})
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")

    if not 1 <= int(plan.get('duration_days',0)) <= 730 or plan.get('price',-1)<0 or plan.get('extra_device_price',0)<0:
        raise HTTPException(409,'Plan terms are unavailable')
    server = await db.servers.find_one({"id": data.server_id, "status": "active"}, {"_id": 0})
    if not server:
        raise HTTPException(status_code=404, detail="Server not found")
    if str(server.get('protocol', '')).upper() != 'VLESS':
        raise HTTPException(409, 'This server does not support current VPN subscriptions')

    if server.get("current_clients", 0) >= server["max_clients"]:
        raise HTTPException(status_code=400, detail="Server is full")

    amount = plan["price"]
    extra_devices = max(0, data.devices - plan["devices_included"])
    amount += extra_devices * plan.get("extra_device_price", 0)

    discount = 0
    if data.promo_code:
        try:
            promo_result = await _validate_promo_code(data.promo_code, amount)
            discount = promo_result["discount"]
        except HTTPException:
            raise

    final_amount = max(0, amount - discount)

    from services.money import quote
    price_quote = await quote(final_amount, plan["currency"])
    order = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "plan_id": data.plan_id,
        "server_id": data.server_id,
        "devices": data.devices,
        "amount": price_quote["amount_minor"]/100,
        "quote": price_quote,
        "duration_days": plan["duration_days"],
        "plan_name": plan.get("name", "VPN"),
        "currency": plan["currency"],
        "promo_code": data.promo_code.upper() if data.promo_code else None,
        "discount": discount,
        "status": "pending",
        "created_at": datetime.now(timezone.utc).isoformat()
    }

    await db.orders.insert_one(order)

    return {
        "id": order["id"],
        "amount": order["amount"],
        "currency": order["currency"],
        "status": order["status"],
        "discount": discount,
        "quote": price_quote
    }


@router.post("/orders/{order_id}/pay")
async def pay_order(order_id: str, current_user: dict = Depends(get_current_user), background_tasks: BackgroundTasks = None):
    raise HTTPException(status_code=410, detail="Mock payment is disabled. Use verified checkout.")
