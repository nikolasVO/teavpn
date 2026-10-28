"""Run explicitly against a disposable replica-set database, never against production records."""
import asyncio, json, os, sys
from datetime import datetime,timezone,timedelta
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'api'))
from motor.motor_asyncio import AsyncIOMotorClient
from fastapi import HTTPException
from core.dependencies import set_database
from services.billing import settle
from services import provisioning
from routes import auth,payments,gifts
from starlette.requests import Request

async def main():
    name=os.environ['TEAVPN_INTEGRATION_DB']
    if not name.startswith('teavpn_release_test_'):raise RuntimeError('A disposable test database is required')
    client=AsyncIOMotorClient(os.environ['TEAVPN_INTEGRATION_URI']);db=client[name];set_database(db)
    checks=[]
    try:
        await db.users.create_index('identity_key',unique=True,partialFilterExpression={'identity_key':{'$type':'string'}})
        await db.xray_clients.create_index('order_device',unique=True,partialFilterExpression={'order_device':{'$type':'string'}})
        await db.orders.create_index('id',unique=True)
        await db.users.insert_one({'id':'synthetic-user','balance':10.0,'balance_minor':1000,'balance_currency':'USD','status':'active'})
        base={'user_id':'synthetic-user','status':'pending','devices':2,'duration_days':30,'plan_id':'synthetic-plan','server_id':'synthetic-server','quote':{'wallet_minor':600,'provider_minor':60000,'provider_currency':'RUB'}}
        for identity in ['a','b']:await db.orders.insert_one(dict(base,id=identity))
        results=await asyncio.gather(settle(db,'a','balance',user_id='synthetic-user'),settle(db,'b','balance',user_id='synthetic-user'),return_exceptions=True)
        assert sum(isinstance(r,dict) for r in results)==1
        assert (await db.users.find_one({'id':'synthetic-user'}))['balance_minor']==400
        paid=await db.orders.find_one({'settled_at':{'$exists':True}})
        assert await db.payment_receipts.count_documents({})==1
        checks.append('concurrent_wallet_spend_is_atomic')
        topup={'id':'topup','user_id':'synthetic-user','type':'balance_topup','status':'pending','payment_token':'synthetic-provider-token','quote':{'wallet_minor':700,'provider_minor':70000,'provider_currency':'RUB'}}
        await db.orders.insert_one(topup)
        await asyncio.gather(*(settle(db,'topup','oxypay',provider_token=topup['payment_token']) for _ in range(12)))
        assert (await db.users.find_one({'id':'synthetic-user'}))['balance_minor']==1100
        assert await db.payment_receipts.count_documents({'order_id':'topup'})==1
        checks.append('twelve_duplicate_notifications_credit_once')
        previous=payments.get_payment_status
        async def forged(_):return {'success':True,'payment':{'token':'synthetic-provider-token','order_number':'topup','amount':1,'currency':'USD','status':'approved'}}
        payments.get_payment_status=forged
        body=json.dumps({'token':'synthetic-provider-token','status':'approved','amount':70000,'currency':'RUB'}).encode()
        async def receive():return {'type':'http.request','body':body,'more_body':False}
        request=Request({'type':'http','method':'POST','path':'/','headers':[(b'content-type',b'application/json')],'query_string':b''},receive)
        try:await payments.oxypay_webhook(request,None)
        except HTTPException as e:assert e.status_code==409
        else:raise AssertionError('Forged amount accepted')
        payments.get_payment_status=previous
        assert (await db.users.find_one({'id':'synthetic-user'}))['balance_minor']==1100
        checks.append('webhook_requires_matching_provider_fact')
        await db.invitations.insert_one({'code':'SYNTHETIC','status':'pending','max_uses':1,'current_uses':0,'expires_at':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()})
        registrations=await asyncio.gather(*(auth.register_via_invite(auth.InviteRegistrationData(invitation_code='SYNTHETIC',name='Test User',email=f'synthetic{i}@example.com',password='Synthetic-pass-123')) for i in range(2)),return_exceptions=True)
        assert sum(isinstance(r,dict) for r in registrations)==1, [(type(r).__name__,getattr(r,'detail',str(r))) for r in registrations]
        assert (await db.invitations.find_one({'code':'SYNTHETIC'}))['current_uses']==1
        checks.append('single_use_invitation_is_atomic')
        previous_control=provisioning.control
        provisioning.control=lambda *args:{n:{'ready':True} for n in ['TW','DE','NL','RU','RU2']}
        job=await db.provisioning_jobs.find_one({'_id':paid['id']})
        await provisioning.provision_job(db,job)
        identities=[c['uuid'] async for c in db.xray_clients.find({'order_id':paid['id']})]
        assert len(identities)==2 and len(set(identities))==2
        await provisioning.provision_job(db,job)
        assert identities==[c['uuid'] async for c in db.xray_clients.find({'order_id':paid['id']})]
        assert await db.certificates.count_documents({'order_id':paid['id'],'status':'active'})==2
        checks.append('retry_keeps_device_identity_and_does_not_duplicate_profiles')
        failed_id='failed-sync';await db.orders.insert_one(dict(base,id=failed_id,settled_at=datetime.now(timezone.utc).isoformat(),status='paid'))
        def fail_control(*args):raise RuntimeError('Synthetic node failure')
        provisioning.control=fail_control
        try:await provisioning.provision_job(db,{'_id':failed_id,'order_id':failed_id})
        except RuntimeError:pass
        else:raise AssertionError('Node failure hidden')
        assert await db.certificates.count_documents({'order_id':failed_id,'status':'active'})==0
        assert await db.xray_clients.count_documents({'order_id':failed_id,'status':'active'})==0
        provisioning.control=previous_control
        checks.append('failed_node_sync_never_issues_ready_profile')
        # Cause a late write error after the wallet decrement: the entire transaction must abort.
        await db.orders.insert_one(dict(base,id='rollback'))
        await db.wallet_ledger.insert_one({'_id':'order:rollback'})
        before=(await db.users.find_one({'id':'synthetic-user'}))['balance_minor']
        try:await settle(db,'rollback','balance',user_id='synthetic-user')
        except Exception:pass
        else:raise AssertionError('Late write conflict not raised')
        assert (await db.users.find_one({'id':'synthetic-user'}))['balance_minor']==before
        assert (await db.orders.find_one({'id':'rollback'}))['status']=='pending'
        assert await db.payment_receipts.count_documents({'order_id':'rollback'})==0
        checks.append('late_transaction_failure_rolls_back_balance_and_order')
        # A gift is redeemable only after the same verified settlement path; two claimants cannot win.
        await db.plans.insert_one({'id':'gift-plan','active':True,'price':10,'currency':'USD','name':'Gift plan','duration_days':30,'devices_included':2})
        old_quote=gifts.__dict__.get('quote')
        import services.money as money
        real_quote=money.quote
        async def fake_quote(amount,currency):return {'amount_minor':900,'currency':'USD','wallet_minor':900,'provider_minor':90000,'provider_currency':'RUB','created_at':datetime.now(timezone.utc).isoformat()}
        money.quote=fake_quote
        gift=await gifts.create_gift(gifts.GiftCreate(plan_id='gift-plan'),{'sub':'synthetic-user'})
        money.quote=real_quote
        gift_order='gift-payment:'+gift['gift_id']
        await settle(db,gift_order,'balance',user_id='synthetic-user')
        assert (await db.gift_certificates.find_one({'id':gift['gift_id']}))['status']=='paid'
        assert await db.provisioning_jobs.count_documents({'order_id':gift_order})==0
        for i in [1,2]:await db.users.insert_one({'id':'recipient'+str(i),'status':'active','balance':0,'balance_minor':0,'balance_currency':'USD'})
        claims=await asyncio.gather(*(gifts.claim_gift(gifts.GiftClaim(code=gift['code']),{'sub':'recipient'+str(i)}) for i in [1,2]),return_exceptions=True)
        assert sum(isinstance(c,dict) for c in claims)==1
        assert await db.provisioning_jobs.count_documents({'order_id':'gift-claim:'+gift['gift_id']})==1
        checks.append('paid_gift_has_one_recipient_and_one_provisioning_job')
        print(json.dumps({'integration_checks':checks,'passed':len(checks),'database_removed_on_exit':True}))
    finally:
        await client.drop_database(name);client.close()

if __name__=='__main__':asyncio.run(main())
