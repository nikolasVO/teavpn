"""
Certificate routes
"""
import os
import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response
import jwt

from core.dependencies import get_db, get_current_user, JWT_SECRET

router = APIRouter(tags=["Certificates"])
logger = logging.getLogger(__name__)


@router.get("/user/certificates")
async def get_user_certificates(current_user: dict = Depends(get_current_user)):
    """Get user's certificates"""
    db = get_db()
    user_id = current_user["sub"]

    pipeline = [
        {"$match": {"user_id": user_id}},
        {"$lookup": {
            "from": "servers",
            "localField": "server_id",
            "foreignField": "id",
            "as": "server"
        }},
        {"$lookup": {
            "from": "orders",
            "localField": "order_id",
            "foreignField": "id",
            "as": "order"
        }},
        {"$unwind": {"path": "$server", "preserveNullAndEmptyArrays": True}},
        {"$unwind": {"path": "$order", "preserveNullAndEmptyArrays": True}},
        {"$project": {
            "_id": 0,
            "id": 1,
            "common_name": 1,
            "name": 1,
            "status": 1,
            "auto_renew": 1,
            "issued_at": 1,
            "expires_at": 1,
            "server_name": "$server.name",
            "server_country": "$server.country",
            "server_country_code": "$server.country_code",
            "plan_id": "$order.plan_id"
        }}
    ]

    certificates = await db.certificates.aggregate(pipeline).to_list(100)

    now = datetime.now(timezone.utc)
    for cert in certificates:
        if cert.get("expires_at"):
            expires_at = datetime.fromisoformat(cert["expires_at"].replace('Z', '+00:00')) if isinstance(cert["expires_at"], str) else cert["expires_at"]
            if cert["status"] == "active" and expires_at < now:
                cert["status"] = "expired"

    return certificates


@router.get("/certificates/{cert_id}/download")
async def download_certificate(cert_id: str, current_user: dict = Depends(get_current_user)):
    from services.subscriptions import subscription_response, eligible
    db=get_db()
    cert=await db.certificates.find_one({'id':cert_id,'user_id':current_user['sub']},{'_id':0})
    if not cert:raise HTTPException(404,'Profile not found')
    if cert.get('protocol')!='vless':raise HTTPException(410,'Legacy profile is unavailable; contact support for migration')
    client=await db.xray_clients.find_one({'id':cert['xray_client_id'],'user_id':current_user['sub']},{'_id':0})
    if not eligible(client):raise HTTPException(403,'Subscription unavailable')
    response=await subscription_response(db,client['sub_token'],'json')
    response.headers['content-disposition']='attachment; filename=teavpn.json'
    return response


@router.get("/certificates/{cert_id}/file")
async def download_certificate_file(cert_id: str, token: str = None):
    from core.dependencies import get_current_user
    from fastapi.security import HTTPAuthorizationCredentials
    if not token:
        raise HTTPException(status_code=401, detail="Authenticated download required")
    owner = await get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))
    return await download_certificate(cert_id, current_user=owner)


@router.get("/certificates/{cert_id}/config")
async def get_certificate_config(cert_id: str, current_user: dict = Depends(get_current_user)):
    response=await download_certificate(cert_id,current_user)
    return {'config':response.body.decode(),'filename':'teavpn.json'}


@router.post("/certificates/{cert_id}/auto-renew")
async def toggle_auto_renew(cert_id: str, enabled: bool, current_user: dict = Depends(get_current_user)):
    db=get_db()
    cert=await db.certificates.find_one({'id':cert_id,'user_id':current_user['sub']},{'_id':0})
    if not cert:raise HTTPException(404,'Profile not found')
    if enabled and (cert.get('protocol')!='vless' or cert.get('status')!='active'):
        raise HTTPException(409,'Renewal requires an active current subscription')
    order=await db.orders.find_one({'id':cert['order_id'],'user_id':current_user['sub']})
    if enabled and (not order or not order.get('plan_id')):raise HTTPException(409,'This grant has no paid renewal plan')
    await db.certificates.update_many({'order_id':cert['order_id'],'user_id':current_user['sub']},{'$set':{'auto_renew':enabled,'renewal_source':'wallet_only','renewal_consent_at':datetime.now(timezone.utc).isoformat()}})
    return {'success':True,'auto_renew':enabled,'source':'wallet_only','message':'Автопродление использует только баланс USD; списания с карты не выполняются.'}


@router.get('/user/vpn-access')
async def user_vpn_access(current_user: dict = Depends(get_current_user)):
    from services.subscriptions import eligible
    from services.router_devices import site_url
    base_url = site_url()
    clients=await get_db().xray_clients.find({'user_id':current_user['sub']},{'_id':0}).to_list(1000)
    result=[]
    for c in clients:
        allowed=eligible(c)
        result.append({'id':c['id'],'name':c.get('name','VPN'),'status':c['status'] if allowed else 'unavailable','expires_at':c.get('expires_at'),'traffic_used_bytes':c.get('traffic_used_bytes',0),'traffic_limit_gb':c.get('traffic_limit_gb'),'subscription_url':base_url+'/api/sub/'+c['sub_token'] if allowed else None,'config_url':base_url+'/api/sub/'+c['sub_token']+'/full-config' if allowed else None})
    return result
