"""Durable VLESS provisioning. Never turn a generation failure into an active demo profile."""
import asyncio, logging, secrets, uuid
from datetime import datetime, timezone, timedelta
from fastapi import HTTPException
from pymongo import ReturnDocument
from core.dependencies import get_db
from services.billing import transaction
from services.node_control import control
logger=logging.getLogger(__name__)


def generate_ovpn_config(*args,**kwargs):
    raise HTTPException(409,'Legacy OpenVPN generation is unavailable. Use the current VLESS subscription.')


def generate_local_ovpn_config(*args,**kwargs):return generate_ovpn_config(*args,**kwargs)


async def provision_certificates(order_id):
    db=get_db();order=await db.orders.find_one({'id':order_id})
    if not order or not order.get('settled_at'):raise HTTPException(409,'A verified settlement is required before provisioning')
    await db.provisioning_jobs.update_one({'_id':order_id},{'$setOnInsert':{'order_id':order_id,'status':'pending','attempts':0,'created_at':datetime.now(timezone.utc).isoformat()}},upsert=True)


async def provision_job(db,job):
    order_id=job['order_id'];now=datetime.now(timezone.utc)
    async def prepare(session):
        current_job = await db.provisioning_jobs.find_one({'_id': job['_id']}, session=session)
        if current_job and current_job.get('status') == 'cancelled':raise ValueError('Provisioning cancelled')
        order=await db.orders.find_one({'id':order_id},session=session)
        if not order or not order.get('settled_at') or order.get('status') not in ('paid','delivered') or order.get('type')=='balance_topup':raise ValueError('No settled VPN order')
        if not 1<=order.get('devices',0)<=10 or not 1<=order.get('duration_days',0)<=730:raise ValueError('Invalid frozen plan terms')
        expiry=(now+timedelta(days=order['duration_days'])).isoformat()
        from services.retail_fulfillment import prepare_quota
        group=await prepare_quota(db,order,now,session)
        if group:expiry=group['expires_at']
        for index in range(order['devices']):
            identity=f"{order_id}:{index}"
            await db.xray_clients.update_one({'order_device':identity},{'$setOnInsert':{'id':str(uuid.uuid4()),'uuid':str(uuid.uuid4()),'order_device':identity,'order_id':order_id,'user_id':order['user_id'],'name':f"VPN {index+1}",'sub_token':secrets.token_hex(32),'status':'provisioning','ownership':'purchase','traffic_used_bytes':0,'created_at':now.isoformat(),'expires_at':expiry,
                **({'retail_entitlement_id':order_id,'traffic_limit_gb':group['monthly_gb']+group['extra_gb'],
                    'retail_group_limit_bytes':(group['monthly_gb']+group['extra_gb'])*1073741824,
                    'retail_group_used_bytes':0} if group else {})}},upsert=True,session=session)
        return order
    order=await transaction(db,prepare)
    readiness=await asyncio.to_thread(control,'sync')
    if not readiness or any(not value.get('ready') for value in readiness.values()):raise RuntimeError('One or more VPN nodes are not ready')
    async def finish(session):
        current_job = await db.provisioning_jobs.find_one({'_id': job['_id']}, session=session)
        if current_job and current_job.get('status') == 'cancelled':raise ValueError('Provisioning cancelled')
        latest=await db.orders.find_one({'id':order_id},session=session)
        if not latest or latest.get('status') not in ('paid','delivered'):raise ValueError('Purchase no longer payable')
        clients=await db.xray_clients.find({'order_id':order_id},{'_id':0},session=session).to_list(10)
        if len(clients)!=order['devices']:raise ValueError('Incomplete device set')
        if any(c.get('status') in ('disabled','refunded','deleting','deleted') for c in clients):raise ValueError('Access revoked during provisioning')
        await db.xray_clients.update_many({'order_id':order_id},{'$set':{'status':'active','ready_at':now.isoformat(),'node_readiness':readiness}},session=session)
        for c in clients:
            await db.certificates.update_one({'id':c['id']},{'$set':{'user_id':order['user_id'],'order_id':order_id,'server_id':order['server_id'],'xray_client_id':c['id'],'protocol':'vless','common_name':c['name'],'name':c['name'],'status':'active','is_real_certificate':True,'auto_renew':False,'issued_at':c['created_at'],'expires_at':c['expires_at']}},upsert=True,session=session)
        await db.orders.update_one({'id':order_id},{'$set':{'status':'delivered','delivered_at':now.isoformat()}},session=session)
        await db.users.update_one({'id':order['user_id']},{'$set':{'subscription':{'status':'active','plan_name':order.get('plan_name','VPN'),'devices_limit':order['devices'],'started_at':clients[0]['created_at'],'expires_at':clients[0]['expires_at']}}},session=session)
        await db.provisioning_jobs.update_one({'_id':job['_id']},{'$set':{'status':'done','finished_at':now.isoformat()},'$unset':{'lease_until':''}},session=session)
    await transaction(db,finish)
    # Existing controllers only publish active clients. Synchronize again after
    # committing activation, so a finished job represents installed credentials.
    ready=await asyncio.to_thread(control,'sync')
    if not ready or any(not value.get('ready') for value in ready.values()):
        raise RuntimeError('Activated VPN credentials require node reconciliation')
    from services.retail_fulfillment import completed
    async def complete(session):
        await completed(db,order,session)
    await transaction(db,complete)


async def run_pending(db):
    now=datetime.now(timezone.utc)
    job=await db.provisioning_jobs.find_one_and_update({'$or':[{'status':'pending'},{'status':'running','lease_until':{'$lt':now.isoformat()}}]}, {'$set':{'status':'running','lease_until':(now+timedelta(minutes=10)).isoformat()},'$inc':{'attempts':1}},return_document=ReturnDocument.AFTER)
    if not job:return False
    try:await provision_job(db,job)
    except Exception as e:
        logger.error('Provisioning failed; durable job retained (%s)',type(e).__name__)
        await db.provisioning_jobs.update_one({'_id':job['_id'],'status':{'$ne':'cancelled'}},{'$set':{'status':'pending','last_error':type(e).__name__,'last_attempt':now.isoformat()},'$unset':{'lease_until':''}})
    return True


async def _purchase_worker(db):
    while True:
        try:
            from services.xhub_payments import reconcile
            await reconcile(db)
            from services.xhub_recurring import reconcile as reconcile_recurring
            await reconcile_recurring(db)
            from services.retail_fulfillment import tick
            await tick(db)
            from services.commerce_telegram import deliver_notifications
            await deliver_notifications(db)
            await run_pending(db)
        except asyncio.CancelledError:raise
        except Exception as e:logger.error('Provisioning worker failed (%s)',type(e).__name__)
        await asyncio.sleep(30)


async def worker(db):
    from services.manual_profiles import worker as manual_worker
    from services.admin_console.worker import worker as admin_worker
    await asyncio.gather(_purchase_worker(db), manual_worker(db), admin_worker(db))
