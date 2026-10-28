"""Checkout and verified provider notifications. Provider status is authoritative."""
import os
from datetime import datetime, timezone
from urllib.parse import quote as urlquote, urlparse
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, BackgroundTasks
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from core.dependencies import get_db, get_current_user
from services.billing import verified_payment, settle
from oxypay_payment import get_payment_status, get_headers, OXYPAY_API_URL, is_configured

router=APIRouter(prefix='/payment',tags=['Payments'])

class PaymentCreate(BaseModel):
    order_id:str
    payment_method:str='sbp'
    return_url:str | None=None
    customer_email:str | None=None

@router.get('/methods')
async def get_payment_methods():
    return {'methods':[{'id':'sbp','name':'СБП','currency':'RUB','available':True}] if is_configured() else [],'oxypay_configured':is_configured()}

@router.get('/quote/{order_id}')
async def payment_quote(order_id:str,current_user:dict=Depends(get_current_user)):
    order=await get_db().orders.find_one({'id':order_id,'user_id':current_user['sub']},{'_id':0})
    if not order:raise HTTPException(404,'Order not found')
    if not order.get('quote'):raise HTTPException(409,'Create a new order to obtain an accurate quote')
    return order['quote']

@router.post('/create')
async def create_payment_endpoint(data:PaymentCreate,current_user:dict=Depends(get_current_user)):
    db=get_db();order=await db.orders.find_one({'id':data.order_id,'user_id':current_user['sub']})
    if not order:raise HTTPException(404,'Order not found')
    if order['status']!='pending':raise HTTPException(409,'Order already processed')
    if not order.get('quote'):raise HTTPException(409,'Create a new order to obtain an accurate quote')
    q=order['quote']
    if data.payment_method=='balance' or (q['amount_minor']==0 and order.get('type')!='balance_topup'):
        return await settle(db,order['id'],'balance',user_id=current_user['sub'])
    if data.payment_method!='sbp':raise HTTPException(400,'Only SBP and wallet payments are available')
    if order.get('payment_url'):
        return {'success':True,'payment_url':order['payment_url'],'order_id':order['id'],'quote':q}
    if (datetime.now(timezone.utc)-datetime.fromisoformat(q['created_at'])).total_seconds()>900:raise HTTPException(409,'Quote expired; create a new order')
    if not is_configured():raise HTTPException(503,'Payment provider is unavailable')
    lock=await db.orders.update_one({'id':order['id'],'status':'pending','payment_state':{'$exists':False}}, {'$set':{'payment_state':'creating'}})
    if not lock.modified_count:raise HTTPException(409,'Payment creation is in progress or requires reconciliation')
    url=os.environ.get('WEBAPP_URL','https://vpntea.store').rstrip('/')
    user=await db.users.find_one({'id':current_user['sub']})
    email=data.customer_email or (user or {}).get('email') or 'customer@vpntea.store'
    payload={'product':'VPN TEA subscription','amount':q['provider_minor'],'currency':q['provider_currency'],'orderNumber':order['id'],'extraReturnParam':order['id'],'callbackUrl':url+'/api/payment/oxypay-webhook','redirectSuccessUrl':url+'/success/'+urlquote(order['id'],safe=''),'redirectFailUrl':url+'/payment/fail','locale':'ru','customer':{'email':email}}
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r=await client.post(OXYPAY_API_URL+'/payments',headers=get_headers(),json=payload);r.raise_for_status();result=r.json()
        token=result.get('token');payment_url=result.get('selectorUrl')
        processing=result.get('processingUrl')
        if isinstance(processing,str):payment_url=processing
        elif isinstance(processing,list) and processing and isinstance(processing[0],dict):payment_url=next(iter(processing[0].values()))
        if not result.get('success') or not token or not payment_url or urlparse(payment_url).scheme!='https':raise ValueError('Invalid provider response')
        await db.orders.update_one({'id':order['id']},{'$set':{'payment_token':str(token),'payment_url':payment_url,'payment_state':'created','payment_currency':q['provider_currency'],'amount_local':q['provider_minor']/100,'payment_method':'sbp'}})
        return {'success':True,'payment_url':payment_url,'order_id':order['id'],'quote':q,'amount_rub':q['provider_minor']/100}
    except Exception:
        # An ambiguous POST must never be retried automatically and create two invoices.
        await db.orders.update_one({'id':order['id']},{'$set':{'payment_state':'reconciliation_required'}})
        raise HTTPException(502,'Payment creation requires provider reconciliation; no wallet debit was made')

@router.post('/oxypay-webhook')
async def oxypay_webhook(request:Request,background_tasks:BackgroundTasks):
    if int(request.headers.get('content-length','0'))>65536:raise HTTPException(413,'Notification too large')
    try:payload=await request.json() if 'application/json' in request.headers.get('content-type','') else dict(await request.form())
    except Exception:raise HTTPException(400,'Invalid notification')
    token=payload.get('token') if isinstance(payload,dict) else None
    if not isinstance(token,str) or not token or len(token)>256:raise HTTPException(400,'Missing payment token')
    db=get_db();order=await db.orders.find_one({'payment_token':token})
    if not order:raise HTTPException(404,'Unknown payment')
    result=await get_payment_status(token)
    if not result.get('success'):raise HTTPException(503,'Provider verification is unavailable; retry notification')
    if not verified_payment(order,result.get('payment',{})):return {'status':'pending'}
    await settle(db,order['id'],'oxypay',provider_token=token)
    return {'status':'ok'}

@router.get('/callback')
async def payment_callback(order:str | None=None,status:str | None=None,token:str | None=None):
    url=os.environ.get('WEBAPP_URL','https://vpntea.store').rstrip('/')
    return RedirectResponse(url+'/success/'+urlquote(order,safe='') if order else url)
