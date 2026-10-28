"""
Public routes (no auth required)
"""
from fastapi import APIRouter, HTTPException
from datetime import datetime, timezone
from typing import Optional

from core.dependencies import get_db

router = APIRouter(tags=["Public"])


@router.get("/channels-status")
async def channels_status():
    from node_health import get_status
    return await get_status(get_db(), public=True)


@router.get("/plans")
async def get_plans():
    """Get all active plans"""
    db = get_db()
    plans = await db.plans.find({"active": True}, {"_id": 0}).to_list(100)
    return plans


@router.get("/servers")
async def get_servers(country: Optional[str] = None):
    """Get available servers"""
    db = get_db()
    query = {"status": "active"}
    if country:
        query["country_code"] = country.upper()

    servers = await db.servers.find(query, {"_id": 0, "ssh_key_encrypted": 0, "ssh_password": 0}).to_list(100)

    for server in servers:
        server["available_slots"] = server["max_clients"] - server.get("current_clients", 0)

    return servers


@router.get("/countries")
async def get_countries():
    """Get unique countries with servers"""
    db = get_db()
    pipeline = [
        {"$match": {"status": "active"}},
        {"$group": {
            "_id": "$country_code",
            "country": {"$first": "$country"},
            "servers_count": {"$sum": 1},
            "total_slots": {"$sum": "$max_clients"},
            "used_slots": {"$sum": "$current_clients"}
        }},
        {"$project": {
            "_id": 0,
            "code": "$_id",
            "name": "$country",
            "servers_count": 1,
            "available_slots": {"$subtract": ["$total_slots", "$used_slots"]}
        }}
    ]
    countries = await db.servers.aggregate(pipeline).to_list(100)
    return countries


@router.post("/promo/validate")
async def validate_promo_endpoint(code: str, amount: float):
    """Validate promo code"""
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
