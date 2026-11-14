from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict
from typing import Literal
from core.dependencies import get_current_user, get_db
from services import commerce

router = APIRouter(prefix="/commerce", tags=["Commerce"])


@router.get("/catalog")
async def get_catalog():
    return commerce.catalog()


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
    return {**commerce.public_order(order), "delivery": order.get("request", {}).get("delivery")}


class Payment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    method: Literal["rub", "crypto", "stars"]


@router.post("/orders/{order_id}/invoice")
async def create_invoice(order_id: str, body: Payment, user=Depends(get_current_user)):
    from services.commerce_telegram import invoice
    return await invoice(get_db(), user["sub"], order_id, body.method)


@router.get("/orders/{order_id}/instructions")
async def purchase_instructions(order_id: str, response: Response, user=Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    return commerce.instructions(await commerce.owned_order(get_db(), user["sub"], order_id))
