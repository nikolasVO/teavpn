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
    customer_phone:str | None=None
    consent_to_payment_data:bool=False

@router.get('/methods')
async def get_payment_methods():
    from services import xhub
    return {'methods': [{'id': method, 'name': title, 'currency': 'RUB', 'available': method in xhub.available_methods()}
                        for method,title in xhub.METHODS.items()], 'xhub_configured': xhub.configured()}

@router.get('/quote/{order_id}')
async def payment_quote(order_id:str,current_user:dict=Depends(get_current_user)):
    order=await get_db().orders.find_one({'id':order_id,'user_id':current_user['sub']},{'_id':0})
    if not order:raise HTTPException(404,'Order not found')
    if not order.get('quote'):raise HTTPException(409,'Create a new order to obtain an accurate quote')
    return order['quote']

@router.post('/create')
async def create_payment_endpoint(data:PaymentCreate,current_user:dict=Depends(get_current_user),request:Request=None):
    from services.xhub_payments import invoice, Buyer
    from pydantic import ValidationError
    if not data.customer_email or not data.customer_phone:
        raise HTTPException(422,'Для оплаты укажите email и телефон плательщика')
    try:
        buyer=Buyer(customer_email=data.customer_email,customer_phone=data.customer_phone,payment_method=data.payment_method,consent_to_payment_data=data.consent_to_payment_data)
    except ValidationError:
        raise HTTPException(422,'Проверьте email, телефон с кодом страны и способ оплаты') from None
    return await invoice(get_db(),current_user['sub'],data.order_id,buyer,scope='legacy',request=request)

@router.post('/xhub-webhook')
async def xhub_webhook(request:Request):
    from services.xhub_payments import webhook
    return await webhook(get_db(),request)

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
    from services.router_devices import site_url
    url=site_url()
    return RedirectResponse(url+'/success/'+urlquote(order,safe='') if order else url)
