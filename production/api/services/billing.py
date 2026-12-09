"""Verified settlement. All ledger, balance, order and outbox changes share one transaction."""
from datetime import datetime, timezone
from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from services.money import decimal


def verified_payment(order,payment):
    q=order.get('quote')
    if not q or not order.get('payment_token'):raise HTTPException(409,'Payment has no verified quote')
    try:
        amount=decimal(payment.get('amount'))
        correct=(str(payment.get('token',''))==order['payment_token'] and
                 str(payment.get('order_number',payment.get('orderNumber','')))==order['id'] and
                 payment.get('operation_type','pay')=='pay' and
                 str(payment.get('currency','')).upper()==q['provider_currency'] and
                 amount==q['provider_minor'])
    except (HTTPException,TypeError,KeyError):correct=False
    if not correct:raise HTTPException(409,'Provider payment does not match the order')
    return str(payment.get('status','')).lower() in ('approved','accepted')


async def transaction(db,operation):
    async with await db.client.start_session() as session:
        return await session.with_transaction(operation)


async def settle(db,order_id,source,provider_token=None,user_id=None):
    async def apply(session):
        order=await db.orders.find_one({'id':order_id},session=session)
        if not order or (user_id and order['user_id']!=user_id):raise HTTPException(404,'Order not found')
        if source=='xhub' and (provider_token!=order.get('payment_token') or order.get('payment_provider')!='xhub'):
            raise HTTPException(409,'Unknown X-Hub payment')
        if order.get('settled_at'):return {'success':True,'already_processed':True,'order_id':order_id}
        if order['status']!='pending' or not order.get('quote'):raise HTTPException(409,'Order is not payable')
        q=order['quote'];amount=q['wallet_minor'];now=datetime.now(timezone.utc).isoformat()
        if source=='oxypay' and provider_token!=order.get('payment_token'):raise HTTPException(409,'Unknown provider payment')
        if source=='balance':
            if q.get('created_at') and (datetime.now(timezone.utc)-datetime.fromisoformat(q['created_at'])).total_seconds()>900:raise HTTPException(409,'Quote expired; create a new order')
            if order.get('type')=='balance_topup':raise HTTPException(400,'Cannot top up using balance')
            result=await db.users.update_one({'id':order['user_id'],'balance_currency':'USD','balance_minor':{'$gte':amount}}, {'$inc':{'balance_minor':-amount,'balance':-amount/100}},session=session)
            if result.modified_count==0 and amount:raise HTTPException(409,'Insufficient wallet balance')
        elif source not in ('oxypay','xhub'):raise HTTPException(400,'Unsupported settlement source')
        if order.get('type')=='balance_topup':
            credited=await db.users.update_one({'id':order['user_id'],'balance_currency':'USD'}, {'$inc':{'balance_minor':amount,'balance':amount/100}},session=session)
            if credited.matched_count!=1:raise HTTPException(409,'Wallet requires account reconciliation')
            status='completed'
        elif order.get('type')=='gift':
            result=await db.gift_certificates.update_one({'id':order['gift_id'],'status':'pending_payment'},{'$set':{'status':'paid','paid_at':now}},session=session)
            if not result.modified_count:raise HTTPException(409,'Gift is unavailable')
            status='completed'
        else:
            promo=order.get('promo_code')
            if promo:
                p=await db.promo_codes.find_one({'code':promo,'active':True},session=session)
                if not p:raise HTTPException(409,'Promotion is unavailable')
                limit=p.get('max_uses',0)
                condition={'_id':p['_id']}
                if limit:condition['uses']={'$lt':limit}
                result=await db.promo_codes.update_one(condition,{'$inc':{'uses':1}},session=session)
                if not result.modified_count:raise HTTPException(409,'Promotion usage limit reached')
            status='paid'
            await db.provisioning_jobs.update_one({'_id':order_id},{'$setOnInsert':{'order_id':order_id,'status':'pending','attempts':0,'created_at':now}},upsert=True,session=session)
        await db.payment_receipts.insert_one({'_id':(source+':'+provider_token) if source in ('oxypay','xhub') else 'wallet:'+order_id,'order_id':order_id,'source':source,'created_at':now},session=session)
        await db.wallet_ledger.insert_one({'_id':'order:'+order_id,'user_id':order['user_id'],'order_id':order_id,'currency':'USD','amount_minor':amount if order.get('type')=='balance_topup' else -amount if source=='balance' else 0,'source':source,'created_at':now},session=session)
        await db.orders.update_one({'id':order_id},{'$set':{'status':status,'payment_method':source,'settled_at':now,'paid_at':now}},session=session)
        return {'success':True,'order_id':order_id,'status':status,'amount_paid':amount/100,'currency':'USD'}
    return await transaction(db,apply)
