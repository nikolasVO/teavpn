"""
User routes
"""
import os
import uuid
import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel

from core.dependencies import get_db, get_current_user
from services.provisioning import provision_certificates

router = APIRouter(prefix="/user", tags=["User"])
logger = logging.getLogger(__name__)

# Import payment modules
try:
    from oxypay_payment import create_sbp_payment as oxypay_create_sbp_payment, is_configured as oxypay_is_configured
    OXYPAY_AVAILABLE = bool(os.environ.get('OXYPAY_API_KEY'))
except ImportError:
    OXYPAY_AVAILABLE = False
    oxypay_is_configured = lambda: False

try:
    from jusan_payment import create_tokenization_url, is_configured as jusan_is_configured
    JUSAN_AVAILABLE = bool(os.environ.get('JUSAN_MERCHANT'))
except ImportError:
    JUSAN_AVAILABLE = False
    jusan_is_configured = lambda: False
    create_tokenization_url = None


class TopUpBalanceRequest(BaseModel):
    amount: float  # Amount in USD


@router.get("/referrals")
async def get_user_referrals(current_user: dict = Depends(get_current_user)):
    """Get user's referral stats"""
    db = get_db()
    user_id = current_user["sub"]

    user = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    referrals = await db.referrals.find({"referrer_id": user_id}, {"_id": 0}).to_list(1000)
    total_bonus = sum(r.get("bonus_amount", 0) for r in referrals)

    return {
        "referral_code": user.get("referral_code"),
        "total_referrals": len(referrals),
        "total_bonus": total_bonus,
        "balance": user["balance_minor"]/100 if "balance_minor" in user else user.get("balance", 0),
        "referrals": referrals[:10]
    }


@router.post("/apply-referral")
async def apply_referral_code(code: str, current_user: dict = Depends(get_current_user)):
    """Apply referral code to user"""
    db = get_db()
    user_id = current_user["sub"]

    user = await db.users.find_one({"id": user_id}, {"_id": 0})
    if user.get("referred_by"):
        raise HTTPException(status_code=400, detail="Referral code already applied")

    referrer = await db.users.find_one({"referral_code": code.upper()}, {"_id": 0})
    if not referrer:
        raise HTTPException(status_code=404, detail="Invalid referral code")

    if referrer["id"] == user_id:
        raise HTTPException(status_code=400, detail="Cannot use own referral code")

    await db.users.update_one(
        {"id": user_id},
        {"$set": {"referred_by": referrer["id"]}}
    )

    return {"success": True, "message": "Referral code applied"}


@router.get("/orders")
async def get_user_orders(current_user: dict = Depends(get_current_user)):
    """Get user's orders"""
    db = get_db()
    user_id = current_user["sub"]

    pipeline = [
        {"$match": {"user_id": user_id}},
        {"$lookup": {
            "from": "plans",
            "localField": "plan_id",
            "foreignField": "id",
            "as": "plan"
        }},
        {"$lookup": {
            "from": "servers",
            "localField": "server_id",
            "foreignField": "id",
            "as": "server"
        }},
        {"$unwind": {"path": "$plan", "preserveNullAndEmptyArrays": True}},
        {"$unwind": {"path": "$server", "preserveNullAndEmptyArrays": True}},
        {"$project": {
            "_id": 0,
            "id": 1,
            "amount": 1,
            "currency": 1,
            "status": 1,
            "devices": 1,
            "created_at": 1,
            "paid_at": 1,
            "plan_name": "$plan.name",
            "server_name": "$server.name",
            "server_country": "$server.country"
        }},
        {"$sort": {"created_at": -1}}
    ]

    orders = await db.orders.aggregate(pipeline).to_list(100)
    return orders


@router.get("/balance")
async def get_user_balance(current_user: dict = Depends(get_current_user)):
    """Get user's balance and bonus history"""
    db = get_db()
    user_id = current_user["sub"]

    user = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    bonuses = await db.referrals.find(
        {"referrer_id": user_id},
        {"_id": 0, "bonus_amount": 1, "created_at": 1, "referred_id": 1}
    ).sort("created_at", -1).to_list(20)

    for bonus in bonuses:
        referred = await db.users.find_one({"id": bonus["referred_id"]}, {"_id": 0, "full_name": 1, "first_name": 1})
        bonus["referred_name"] = referred.get("full_name") or referred.get("first_name") or "Unknown" if referred else "Unknown"

    return {
        "balance": user["balance_minor"]/100 if "balance_minor" in user else user.get("balance", 0),
        "bonus_history": bonuses
    }


@router.post("/topup-balance")
async def topup_balance(data: TopUpBalanceRequest, current_user: dict = Depends(get_current_user)):
    from services.money import minor, quote
    from routes.payments import PaymentCreate, create_payment_endpoint
    amount=minor(data.amount)
    if not 100 <= amount <= 100000:
        raise HTTPException(400, 'Top-up must be between 1 and 1000 USD')
    order_id=str(uuid.uuid4())
    order={'id':order_id,'user_id':current_user['sub'],'type':'balance_topup','amount':amount/100,'currency':'USD','quote':await quote(amount/100,'USD'),'status':'pending','created_at':datetime.now(timezone.utc).isoformat()}
    await get_db().orders.insert_one(order)
    return await create_payment_endpoint(PaymentCreate(order_id=order_id,payment_method='sbp'),current_user)


@router.post("/pay-with-balance")
async def pay_order_with_balance(order_id: str, current_user: dict = Depends(get_current_user), background_tasks: BackgroundTasks = None):
    from services.billing import settle
    return await settle(get_db(),order_id,'balance',user_id=current_user['sub'])


# ==================== SAVED CARDS & AUTO TOP-UP ====================

@router.get("/cards")
async def get_saved_cards(current_user: dict = Depends(get_current_user)):
    """Get user's saved cards"""
    db = get_db()
    user_id = current_user["sub"]

    cards = await db.saved_cards.find(
        {"user_id": user_id},
        {"_id": 0, "token_id": 0}
    ).to_list(10)

    return cards


@router.post("/cards/add")
async def initiate_card_save(current_user: dict = Depends(get_current_user)):
    raise HTTPException(409,'Saving cards is unavailable for the configured SBP provider')


@router.delete("/cards/{card_id}")
async def delete_saved_card(card_id: str, current_user: dict = Depends(get_current_user)):
    """Delete a saved card"""
    db = get_db()
    user_id = current_user["sub"]

    result = await db.saved_cards.delete_one({"id": card_id, "user_id": user_id})

    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Card not found")

    await db.auto_topup_settings.update_one(
        {"user_id": user_id, "card_id": card_id},
        {"$set": {"enabled": False, "card_id": None}}
    )

    return {"success": True}


@router.post("/cards/{card_id}/default")
async def set_default_card(card_id: str, current_user: dict = Depends(get_current_user)):
    """Set a card as default"""
    db = get_db()
    user_id = current_user["sub"]

    card = await db.saved_cards.find_one({"id": card_id, "user_id": user_id}, {"_id": 0})
    if not card:
        raise HTTPException(status_code=404, detail="Card not found")

    await db.saved_cards.update_many(
        {"user_id": user_id},
        {"$set": {"is_default": False}}
    )

    await db.saved_cards.update_one(
        {"id": card_id},
        {"$set": {"is_default": True}}
    )

    return {"success": True}


@router.get("/auto-topup")
async def get_auto_topup_settings(current_user: dict = Depends(get_current_user)):
    """Get auto top-up settings"""
    db = get_db()
    user_id = current_user["sub"]

    settings = await db.auto_topup_settings.find_one(
        {"user_id": user_id},
        {"_id": 0}
    )

    if not settings:
        settings = {
            "user_id": user_id,
            "enabled": False,
            "card_id": None,
            "min_balance": 1000,
            "top_up_amount": 5000,
            "max_monthly": 50000,
            "used_this_month": 0
        }

    if settings.get("card_id"):
        card = await db.saved_cards.find_one(
            {"id": settings["card_id"]},
            {"_id": 0, "token_id": 0}
        )
        settings["card"] = card

    return settings


@router.post("/auto-topup")
async def update_auto_topup_settings(
    enabled: bool,
    card_id: Optional[str] = None,
    min_balance: float = 1000,
    top_up_amount: float = 5000,
    current_user: dict = Depends(get_current_user)
):
    """Update auto top-up settings"""
    db = get_db()
    user_id = current_user["sub"]

    if enabled:
        raise HTTPException(409, 'Automatic card charging is unavailable for the configured SBP provider')
        if not card_id:
            raise HTTPException(status_code=400, detail="Card ID required when enabling auto top-up")

        card = await db.saved_cards.find_one({"id": card_id, "user_id": user_id}, {"_id": 0})
        if not card:
            raise HTTPException(status_code=404, detail="Card not found")

    if min_balance < 0 or top_up_amount < 100:
        raise HTTPException(status_code=400, detail="Invalid amounts")

    settings = {
        "user_id": user_id,
        "enabled": enabled,
        "card_id": card_id if enabled else None,
        "min_balance": min_balance,
        "top_up_amount": top_up_amount,
        "max_monthly": 50000,
    }

    await db.auto_topup_settings.update_one(
        {"user_id": user_id},
        {"$set": settings},
        upsert=True
    )

    return {"success": True, "settings": settings}
