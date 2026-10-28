"""Explicit wallet-only renewals: one debit for the whole order, with stable device credentials."""
from datetime import datetime,timezone,timedelta
from fastapi import HTTPException
from services.billing import transaction
from services.money import quote

async def renew_order(db,order_id):
    order=await db.orders.find_one({'id':order_id})
    if not order or not order.get('settled_at') or not order.get('plan_id'):return
    plan=await db.plans.find_one({'id':order['plan_id'],'active':True})
    if not plan:return
    price=plan['price']+max(0,order['devices']-plan['devices_included'])*plan.get('extra_device_price',0)
    q=await quote(price,plan['currency']);now=datetime.now(timezone.utc)
    async def renew(session):
        certs=await db.certificates.find({'order_id':order_id,'protocol':'vless','status':'active','auto_renew':True},session=session).to_list(10)
        if len(certs)!=order['devices']:return
        expiry=min(datetime.fromisoformat(c['expires_at'].replace('Z','+00:00')) for c in certs)
        if expiry>now+timedelta(days=1):return
        key='renew:'+order_id+':'+expiry.isoformat()
        if await db.wallet_ledger.find_one({'_id':key},session=session):return
        amount=q['wallet_minor']
        user=await db.users.update_one({'id':order['user_id'],'balance_currency':'USD','balance_minor':{'$gte':amount}},{'$inc':{'balance_minor':-amount,'balance':-amount/100}},session=session)
        if not user.modified_count and amount:raise HTTPException(409,'Insufficient wallet balance for renewal')
        new_expiry=(max(expiry,now)+timedelta(days=plan['duration_days'])).isoformat()
        await db.wallet_ledger.insert_one({'_id':key,'order_id':order_id,'user_id':order['user_id'],'amount_minor':-amount,'currency':'USD','source':'wallet_renewal','created_at':now.isoformat()},session=session)
        await db.orders.insert_one({'id':key,'user_id':order['user_id'],'original_order_id':order_id,'plan_id':plan['id'],'server_id':order['server_id'],'devices':order['devices'],'amount':price,'currency':plan['currency'],'quote':q,'is_auto_renewal':True,'status':'delivered','payment_method':'balance','settled_at':now.isoformat(),'paid_at':now.isoformat(),'created_at':now.isoformat(),'expires_at':new_expiry},session=session)
        await db.xray_clients.update_many({'order_id':order_id,'user_id':order['user_id'],'status':'active'},{'$set':{'expires_at':new_expiry}},session=session)
        await db.certificates.update_many({'order_id':order_id,'protocol':'vless','status':'active'},{'$set':{'expires_at':new_expiry,'last_renewed_at':now.isoformat()}},session=session)
        await db.users.update_one({'id':order['user_id']},{'$max':{'subscription.expires_at':new_expiry}},session=session)
    await transaction(db,renew)
