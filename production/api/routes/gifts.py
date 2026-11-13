"""
Gift certificate routes
"""
import os
import uuid
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from core.dependencies import get_db, get_current_user
from services.gifts import GIFT_DISCOUNT, GIFT_EXPIRY_DAYS, generate_gift_code, generate_gift_message
from services.provisioning import generate_ovpn_config

router = APIRouter(prefix="/gifts", tags=["Gifts"])
logger = logging.getLogger(__name__)

# Import payment module
try:
    from oxypay_payment import create_card_payment, is_configured as oxypay_is_configured
    OXYPAY_AVAILABLE = bool(os.environ.get('OXYPAY_API_KEY'))
except ImportError:
    OXYPAY_AVAILABLE = False
    oxypay_is_configured = lambda: False


class GiftCreate(BaseModel):
    plan_id: str
    recipient_username: Optional[str] = None
    message: Optional[str] = None
    sender_name: Optional[str] = None


class GiftClaim(BaseModel):
    code: str


@router.get("/plans")
async def get_gift_plans():
    """Get available gift plans with discounts"""
    db = get_db()
    plans = await db.plans.find({"active": True}, {"_id": 0}).to_list(100)

    gift_plans = []
    for plan in plans:
        gift_plan = {
            **plan,
            "original_price": plan["price"],
            "gift_price": round(plan["price"] * (1 - GIFT_DISCOUNT), 2),
            "discount_percent": int(GIFT_DISCOUNT * 100)
        }
        gift_plans.append(gift_plan)

    return gift_plans


@router.post("/create")
async def create_gift(data: GiftCreate, current_user: dict = Depends(get_current_user)):
    from services.money import quote,decimal,minor
    from services.billing import transaction
    import secrets
    db=get_db();plan=await db.plans.find_one({'id':data.plan_id,'active':True},{'_id':0})
    sender=await db.users.find_one({'id':current_user['sub']},{'_id':0})
    if not plan or not sender:raise HTTPException(404,'Plan or account unavailable')
    price=minor(decimal(plan['price'])*decimal('0.90'))/100
    q=await quote(price,plan['currency']);now=datetime.now(timezone.utc).isoformat();gift_id=str(uuid.uuid4());order_id='gift-payment:'+gift_id
    code='GIFT-'+secrets.token_hex(16).upper()
    display=(data.sender_name or sender.get('first_name') or 'Участник TEA')[:100]
    gift={'id':gift_id,'code':code,'sender_id':current_user['sub'],'sender_name':display,'recipient_username':data.recipient_username,'plan_id':plan['id'],'plan_name':plan['name'],'plan_duration_days':plan['duration_days'],'devices':plan['devices_included'],'original_price':plan['price'],'gift_price':price,'currency':plan['currency'],'custom_message':(data.message or '')[:2000],'gift_message':generate_gift_message(display,plan['name'],(data.message or '')[:2000]),'status':'pending_payment','created_at':now,'expires_at':(datetime.now(timezone.utc)+timedelta(days=GIFT_EXPIRY_DAYS)).isoformat(),'order_id':order_id,'quote':q}
    order={'id':order_id,'user_id':current_user['sub'],'type':'gift','gift_id':gift_id,'plan_id':plan['id'],'plan_name':plan['name'],'devices':plan['devices_included'],'duration_days':plan['duration_days'],'server_id':'tea-nl-main','amount':price,'currency':plan['currency'],'quote':q,'status':'pending','created_at':now}
    async def create(session):
        await db.orders.insert_one(order,session=session)
        await db.gift_certificates.insert_one(gift,session=session)
    await transaction(db,create)
    return {'success':True,'gift_id':gift_id,'code':code,'amount':price,'currency':plan['currency'],'quote':q,'expires_at':gift['expires_at']}


@router.post("/{gift_id}/pay")
async def pay_gift(gift_id: str, current_user: dict = Depends(get_current_user), method: str = 'sbp'):
    from routes.payments import create_payment_endpoint,PaymentCreate
    gift=await get_db().gift_certificates.find_one({'id':gift_id,'sender_id':current_user['sub']})
    if not gift:raise HTTPException(404,'Gift not found')
    if not gift.get('order_id'):raise HTTPException(409,'Legacy gift requires manual payment reconciliation')
    return await create_payment_endpoint(PaymentCreate(order_id=gift['order_id'],payment_method=method),current_user)


@router.post("/{gift_id}/confirm-payment")
async def confirm_gift_payment(gift_id: str):
    raise HTTPException(410, 'Legacy unverified gift confirmation is disabled')


@router.get("/check/{code}")
async def check_gift(code: str):
    """Check gift certificate status (public endpoint)"""
    db = get_db()
    gift = await db.gift_certificates.find_one({"code": code.upper()}, {"_id": 0})
    if not gift:
        raise HTTPException(status_code=404, detail="Подарочный сертификат не найден")

    now = datetime.now(timezone.utc)
    expires_at = datetime.fromisoformat(gift["expires_at"].replace("Z", "+00:00"))

    if gift["status"] == "claimed":
        return {
            "valid": False,
            "status": "claimed",
            "message": "Этот подарок уже активирован"
        }

    if gift["status"] != "paid":
        return {
            "valid": False,
            "status": gift["status"],
            "message": "Подарок ещё не оплачен"
        }

    if now > expires_at:
        await db.gift_certificates.update_one({"id": gift["id"]}, {"$set": {"status": "expired"}})
        return {
            "valid": False,
            "status": "expired",
            "message": "Срок действия подарка истёк"
        }

    return {
        "valid": True,
        "status": "paid",
        "sender_name": gift["sender_name"],
        "plan_name": gift["plan_name"],
        "plan_duration_days": gift["plan_duration_days"],
        "custom_message": gift.get("custom_message"),
        "gift_message": gift["gift_message"],
        "expires_at": gift["expires_at"]
    }


@router.post("/claim")
async def claim_gift(data: GiftClaim, current_user: dict = Depends(get_current_user)):
    from services.billing import transaction
    db=get_db();now=datetime.now(timezone.utc)
    async def claim(session):
        gift=await db.gift_certificates.find_one({'code':data.code.strip().upper()},session=session)
        if not gift:raise HTTPException(404,'Gift not found')
        if gift.get('claimed_by')==current_user['sub']:return {'success':True,'already_processed':True,'order_id':'gift-claim:'+gift['id']}
        if gift['status']!='paid':raise HTTPException(409,'Gift is not available')
        if gift['sender_id']==current_user['sub']:raise HTTPException(409,'Cannot claim your own gift')
        if datetime.fromisoformat(gift['expires_at'].replace('Z','+00:00'))<=now:raise HTTPException(409,'Gift expired')
        payment=await db.orders.find_one({'id':gift.get('order_id'),'settled_at':{'$exists':True}},session=session)
        if not payment:raise HTTPException(409,'Verified gift settlement is required')
        order_id='gift-claim:'+gift['id']
        order={k:payment[k] for k in ['plan_id','plan_name','devices','duration_days','server_id','currency']}
        order.update(id=order_id,user_id=current_user['sub'],amount=0,status='paid',payment_method='gift',gift_id=gift['id'],source_order_id=payment['id'],settled_at=now.isoformat(),paid_at=now.isoformat(),created_at=now.isoformat())
        await db.orders.insert_one(order,session=session)
        await db.gift_certificates.update_one({'_id':gift['_id']},{'$set':{'status':'claimed','claimed_by':current_user['sub'],'claimed_at':now.isoformat()}},session=session)
        await db.provisioning_jobs.insert_one({'_id':order_id,'order_id':order_id,'status':'pending','attempts':0,'created_at':now.isoformat()},session=session)
        return {'success':True,'order_id':order_id,'message':'Подарок принят. VPN-профили появятся после настройки узлов.'}
    return await transaction(db,claim)


@router.get("/sent")
async def get_sent_gifts(current_user: dict = Depends(get_current_user)):
    """Get gifts sent by current user"""
    db = get_db()
    user_id = current_user["sub"]

    gifts = await db.gift_certificates.find(
        {"sender_id": user_id},
        {"_id": 0}
    ).sort("created_at", -1).to_list(50)

    return gifts


@router.get("/received")
async def get_received_gifts(current_user: dict = Depends(get_current_user)):
    """Get gifts received by current user"""
    db = get_db()
    user_id = current_user["sub"]
    user = await db.users.find_one({"id": user_id}, {"_id": 0})

    query = {"$or": [
        {"claimed_by": user_id},
        {"recipient_username": {"$regex": f"^{user.get('username', '')}$", "$options": "i"}}
    ]}

    gifts = await db.gift_certificates.find(query, {"_id": 0}).sort("created_at", -1).to_list(50)

    return gifts


@router.get("/{gift_id}/message")
async def get_gift_message(gift_id: str, current_user: dict = Depends(get_current_user)):
    """Get formatted gift message for sharing"""
    db = get_db()
    gift = await db.gift_certificates.find_one({"id": gift_id, "sender_id": current_user["sub"]}, {"_id": 0})
    if not gift:
        raise HTTPException(status_code=404, detail="Gift not found")

    if gift["status"] != "paid":
        raise HTTPException(status_code=400, detail="Gift not ready for sharing")

    from services.router_devices import site_url
    webapp_url = site_url()
    claim_url = f"{webapp_url}/gift/{gift['code']}"

    share_message = gift["gift_message"] + f"\n\n🔗 Активировать: {claim_url}\n📝 Код: `{gift['code']}`"

    return {
        "message": share_message,
        "code": gift["code"],
        "claim_url": claim_url
    }
