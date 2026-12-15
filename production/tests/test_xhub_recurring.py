import copy
import uuid
from datetime import timedelta
from types import SimpleNamespace

import mongomock
import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from services import commerce, xhub, xhub_recurring as recurring


class Cursor:
    def __init__(self, value): self.value = value
    def sort(self, *args): self.value = self.value.sort(*args); return self
    def limit(self, *args): self.value = self.value.limit(*args); return self
    async def to_list(self, count): return list(self.value)[:count]


class Collection:
    def __init__(self, value): self.value = value
    def find(self, *args, **kw): kw.pop('session', None); return Cursor(self.value.find(*args, **kw))
    def __getattr__(self, name):
        async def call(*args, **kw): kw.pop('session', None); return getattr(self.value, name)(*args, **kw)
        return call


class Database:
    def __init__(self): self.value = mongomock.MongoClient().db
    def __getattr__(self, name): return Collection(self.value[name])


@pytest.fixture
def setup(monkeypatch):
    from services import router_devices
    for key, value in {'XHUB_API_KEY':'xh_live_fixture', 'XHUB_API_SECRET':'fixture-secret',
                       'XHUB_ENABLED':'true','XHUB_RETAIL_FULFILLMENT_READY':'true','XHUB_RECURRING_ENABLED':'true'}.items():
        monkeypatch.setenv(key, value)
    async def tx(db, fn): return await fn(None)
    async def rate(*args): pass
    monkeypatch.setattr(recurring, 'transaction', tx)
    monkeypatch.setattr(router_devices, 'rate_limit', rate)
    return Database()


def row(**patch):
    return {'_id':str(uuid.uuid4()),'order_id':'order','user_id':'owner','external_id':'teavpn-sub:order',
            'amount_minor':65000,'months':1,'interval_days':30,'provider_id':'sub_'+str(uuid.uuid4()),
            'status':'active','sandbox':False,'cycle':0,'live':True,'next_charge_at':recurring.now().isoformat(),
            'next_check_at':recurring.now().isoformat(), **patch}


def mandate(sub, **patch):
    return {'id':sub['provider_id'],'external_id':sub['external_id'],'status':'active','amount_rub':'650.00',
            'cap_amount_rub':'650.00','interval':'day','interval_count':30,'binding_charge':'none', **patch}


def charge(sub, **patch):
    return {'_id':str(uuid.uuid4()),'subscription_id':sub['_id'],'cycle':0,'external_id':'renew:cycle-0',
            'amount_minor':sub['amount_minor'],'status':'creating', **patch}


def payment(sub, item, **patch):
    return {'id':'pay_'+str(uuid.uuid4()),'subscription_id':sub['provider_id'],'external_id':item['external_id'],
            'payment_method':'recurring','period_ref':'a20261124-day30','amount_rub':'650.00',
            'actual_amount_rub':'650.00','status':'paid', **patch}


async def seed(db, sub):
    await db.xhub_subscriptions.insert_one(sub)
    await db.users.insert_one({'id':'owner','status':'active'})
    await db.commerce_orders.insert_one({'id':'order','user_id':'owner','kind':'vpn','status':'fulfilled','fulfillment_status':'fulfilled'})
    expiry = recurring.now() - timedelta(seconds=1)
    group = {'_id':'retail:order','user_id':'owner','status':'expired','started_at':(expiry-timedelta(days=30)).isoformat(),
             'expires_at':expiry.isoformat(),'months':1,'period':0,'used_bytes':600*1073741824,'extra_gb':100,'monthly_gb':500}
    await db.retail_entitlements.insert_one(group)
    for n in range(6):
        client = {'id':str(n),'uuid':str(uuid.uuid4()),'sub_token':str(uuid.uuid4()),'order_id':group['_id'],
                  'status':'expired','traffic_used_bytes':n*1073741824,'expires_at':expiry.isoformat()}
        await db.xray_clients.insert_one(client)
        await db.certificates.insert_one({'id':str(n),'xray_client_id':str(n),'order_id':group['_id'],'status':'expired','expires_at':expiry.isoformat()})
    return group


def test_frozen_recurring_amount_excludes_one_off_traffic():
    body=commerce.Purchase(idempotency_key=str(uuid.uuid4()),kind='vpn',vpn_months=3,extra_devices=2,traffic_packs=3)
    order={'kind':'vpn','quote':commerce.build_quote(body)}
    assert order['quote']['amount_minor']==270000
    assert recurring.terms(order)=={'amount_minor':240000,'months':3,'interval_days':90}


def test_explicit_separate_consents_required():
    payload={'idempotency_key':str(uuid.uuid4()),'consent_to_recurring':True,'consent_to_payment_data':True}
    assert recurring.Consent(**payload)
    for key in ['consent_to_recurring','consent_to_payment_data']:
        with pytest.raises(ValidationError):recurring.Consent(**{**payload,key:False})
        with pytest.raises(ValidationError):recurring.Consent(**{k:v for k,v in payload.items() if k!=key})


@pytest.mark.parametrize('patch',[{'amount_rub':'649.99'},{'cap_amount_rub':'700.00'},{'interval_count':1},
                                 {'binding_charge':'first'},{'external_id':'foreign'},{'sandbox':True},{'status':'invented'}])
def test_mandate_must_match_consent(patch):
    sub=row()
    with pytest.raises(HTTPException):recurring.match_subscription(sub,mandate(sub,**patch))


@pytest.mark.parametrize('patch',[{'amount_rub':'649.99'},{'subscription_id':'foreign'}, {'external_id':'foreign'},
                                 {'payment_method':'sbp'},{'sandbox':True},{'period_ref':None}])
def test_charge_identity_amount_period_and_mode(patch):
    sub=row();item=charge(sub)
    with pytest.raises(HTTPException):recurring.match_charge(sub,item,payment(sub,item,**patch))


@pytest.mark.asyncio
async def test_verified_renewal_once_preserves_credentials_and_resets_quota(setup):
    db=setup;sub=row();await seed(db,sub);item=charge(sub);await db.xhub_recurring_charges.insert_one(item)
    before=list(db.value.xray_clients.find({}));paid=payment(sub,item)
    await recurring.apply_charge(db,sub,item,paid)
    await recurring.apply_charge(db,sub,item,paid)
    assert db.value.xhub_recurring_receipts.count_documents({})==1
    after=list(db.value.xray_clients.find({}))
    assert [(v['uuid'],v['sub_token'],v['traffic_used_bytes']) for v in before]==[(v['uuid'],v['sub_token'],v['traffic_used_bytes']) for v in after]
    assert all(v['status']=='active' for v in after)
    group=await db.retail_entitlements.find_one({'_id':'retail:order'})
    assert group['extra_gb']==0 and group['used_bytes']==0 and group['limit_bytes']==500*1073741824
    assert (await db.xhub_subscriptions.find_one({'_id':sub['_id']}))['cycle']==1


@pytest.mark.asyncio
async def test_renewal_accepts_authenticated_dated_success_with_null_actual(setup):
    db=setup;sub=row();await seed(db,sub);item=charge(sub)
    await db.xhub_recurring_charges.insert_one(item)
    paid=payment(sub,item,actual_amount_rub=None,paid_at=recurring.now().isoformat())
    await recurring.apply_charge(db,sub,item,paid)
    await recurring.apply_charge(db,sub,item,paid)
    assert db.value.xhub_recurring_receipts.count_documents({})==1
    assert (await db.xhub_subscriptions.find_one({'_id':sub['_id']}))['cycle']==1


@pytest.mark.asyncio
@pytest.mark.parametrize('patch',[{'actual_amount_rub':'600.00'},{'refund_pending':True},{'status':'pending'},{'status':'failed'}])
async def test_no_extension_for_unconfirmed_or_short_payment(setup,patch):
    db=setup;sub=row();group=await seed(db,sub);item=charge(sub);await db.xhub_recurring_charges.insert_one(item)
    await recurring.apply_charge(db,sub,item,payment(sub,item,**patch))
    assert db.value.xhub_recurring_receipts.count_documents({})==0
    assert (await db.retail_entitlements.find_one({'_id':'retail:order'}))['expires_at']==group['expires_at']


@pytest.mark.asyncio
async def test_cancellation_persists_even_when_provider_is_unavailable(setup,monkeypatch):
    db=setup;sub=row();await seed(db,sub)
    async def offline(*args,**kw):raise xhub.ProviderError('NETWORK_UNAVAILABLE')
    monkeypatch.setattr(xhub,'request',offline)
    with pytest.raises(xhub.ProviderError):await recurring.cancel(db,'owner',sub['_id'])
    assert (await db.xhub_subscriptions.find_one({'_id':sub['_id']}))['cancel_requested'] is True
    assert (await db.xhub_subscriptions.find_one({'_id':sub['_id']}))['live'] is False
    with pytest.raises(HTTPException) as e:await recurring.cancel(db,'foreign',sub['_id'])
    assert e.value.status_code==404


@pytest.mark.asyncio
@pytest.mark.parametrize('patch',[{'cancel_requested':True},{'status':'pending_binding'},{'requires_attention':True},
                                 {'rebind_required':True},{'next_charge_at':(recurring.now()+timedelta(days=1)).isoformat()}])
async def test_no_debit_without_due_active_authorization(setup,monkeypatch,patch):
    db=setup;sub=row(**patch);await seed(db,sub)
    async def forbidden(*args,**kw):pytest.fail('Bank must not be called')
    monkeypatch.setattr(xhub,'request',forbidden)
    await recurring.charge_due(db,sub)


@pytest.mark.asyncio
async def test_uncertain_creation_reuses_durable_body_and_key(setup,monkeypatch):
    db=setup;sub=row();await seed(db,sub);calls=[]
    async def pending(method,path,**kw):
        calls.append(copy.deepcopy(kw));raise xhub.ProviderError('NETWORK_UNAVAILABLE')
    monkeypatch.setattr(xhub,'request',pending)
    for _ in range(2):
        with pytest.raises(xhub.ProviderError):await recurring.charge_due(db,sub)
    assert calls[0]==calls[1] and len(calls)==2
    assert db.value.xhub_recurring_charges.count_documents({})==1


@pytest.mark.asyncio
async def test_full_refund_removes_only_latest_extension(setup):
    db=setup;sub=row();old=await seed(db,sub);item=charge(sub);await db.xhub_recurring_charges.insert_one(item)
    paid=payment(sub,item);await recurring.apply_charge(db,sub,item,paid)
    await recurring.apply_charge(db,sub,item,{**paid,'status':'refunded'})
    restored=await db.retail_entitlements.find_one({'_id':'retail:order'})
    assert restored['expires_at']==old['expires_at']
    assert db.value.xray_clients.count_documents({'status':'expired'})==6
    assert (await db.xhub_subscriptions.find_one({'_id':sub['_id']}))['cancel_requested'] is True


@pytest.mark.asyncio
async def test_provider_next_allowed_at_reschedules_without_new_consent(setup,monkeypatch):
    db=setup;sub=row();await seed(db,sub);later=(recurring.now()+timedelta(hours=2)).isoformat()
    async def provider(method,path,**kw):
        if method=='POST':raise xhub.ProviderError('CHARGE_BEFORE_WINDOW',409,{'next_allowed_at':later})
        if '/charges' in path:return {'data':[],'pagination':{'total_pages':1}}
        return mandate(sub)
    monkeypatch.setattr(xhub,'request',provider)
    await recurring.sync(db,sub,allow_charge=True)
    saved=await db.xhub_subscriptions.find_one({'_id':sub['_id']})
    assert saved['next_charge_at']==later and not saved.get('requires_attention')


@pytest.mark.asyncio
async def test_feature_off_blocks_new_debits_but_still_reconciles_cancel(setup,monkeypatch):
    db=setup;sub=row(cancel_requested=True);await seed(db,sub);calls=[]
    monkeypatch.setenv('XHUB_RECURRING_ENABLED','false')
    async def provider(method,path,**kw):
        calls.append((method,path))
        if '/charges' in path:return {'data':[],'pagination':{'total_pages':1}}
        return mandate(sub,status='cancelled' if path.endswith('/cancel') else 'active')
    monkeypatch.setattr(xhub,'request',provider)
    await recurring.sync(db,sub,allow_charge=True)
    assert any(path.endswith('/cancel') for _,path in calls)
    assert not any(method=='POST' and path.endswith('/charges') for method,path in calls)


@pytest.mark.asyncio
async def test_binding_creation_is_owned_opt_in_and_idempotent_without_a_debit(setup,monkeypatch):
    db=setup;sub=row();await seed(db,sub);await db.xhub_subscriptions.delete_many({})
    body=commerce.Purchase(idempotency_key=str(uuid.uuid4()),kind='vpn',extra_devices=1,traffic_packs=1)
    await db.commerce_orders.update_one({'id':'order'},{'$set':{'quote':commerce.build_quote(body)}})
    await db.retail_entitlements.update_one({'_id':'retail:order'},{'$set':{'status':'active','expires_at':(recurring.now()+timedelta(days=29)).isoformat()}})
    await db.xhub_payments.insert_one({'scope':'commerce','order_id':'order','user_id':'owner','payload':{'client_phone':'+79001234567'}})
    calls=[];provider_sub=None
    async def provider(method,path,**kw):
        nonlocal provider_sub
        calls.append((method,path,kw))
        if method=='POST':
            assert path=='/subscriptions';assert kw['payload']['binding_charge']=='none'
            assert kw['payload']['amount_rub']=='650.00' and kw['payload']['interval_count']==30
            provider_sub=mandate({**sub,'external_id':kw['payload']['external_id']},status='pending_binding',binding_url='https://pay.x-hub.online/binding')
            return provider_sub
        if '/charges' in path:return {'data':[],'pagination':{'total_pages':1}}
        return provider_sub
    monkeypatch.setattr(xhub,'request',provider)
    consent=recurring.Consent(idempotency_key=uuid.uuid4(),consent_to_recurring=True,consent_to_payment_data=True)
    with pytest.raises(HTTPException) as denied:await recurring.create(db,'foreign','order',consent)
    assert denied.value.status_code==404 and not calls
    first=await recurring.create(db,'owner','order',consent)
    second=await recurring.create(db,'owner','order',consent)
    assert first['id']==second['id'] and first['status']=='pending_binding'
    assert db.value.xhub_subscriptions.count_documents({})==1
    assert sum(method=='POST' for method,_,_ in calls)==1
    assert not any('client_phone' in key or 'payload' in key or 'consent' in key for key in first)


@pytest.mark.asyncio
async def test_refund_event_without_subscription_id_finds_owned_charge(setup,monkeypatch):
    db=setup;sub=row();await seed(db,sub);item=charge(sub,provider_id='pay_'+str(uuid.uuid4()))
    await db.xhub_recurring_charges.insert_one(item);checked=[]
    async def sync(db,row,**kw):checked.append((row['_id'],kw))
    monkeypatch.setattr(recurring,'sync',sync)
    result=await recurring.webhook(db,{'event':'refund.completed','payment_id':item['provider_id']})
    assert result=={'status':'ok'} and checked==[(sub['_id'],{'force':True})]


@pytest.mark.asyncio
async def test_unexpected_binding_charge_stops_scheduler_and_never_grants_access(setup,monkeypatch):
    db=setup;sub=row();await seed(db,sub);foreign=payment(sub,charge(sub),external_id=None)
    async def provider(method,path,**kw):
        assert method=='GET'
        if '/charges' in path:return {'data':[foreign],'pagination':{'total_pages':1}}
        return mandate(sub)
    monkeypatch.setattr(xhub,'request',provider)
    await recurring.sync(db,sub,allow_charge=True)
    assert (await db.xhub_subscriptions.find_one({'_id':sub['_id']}))['requires_attention'] is True
    assert db.value.xhub_recurring_receipts.count_documents({})==0
    assert db.value.xhub_recurring_alerts.count_documents({})==1


@pytest.mark.asyncio
async def test_initial_payment_under_refund_stops_future_debits(setup,monkeypatch):
    db=setup;sub=row();await seed(db,sub)
    await db.commerce_orders.update_one({'id':'order'},{'$set':{'payment_state':'refund_pending'}})
    async def forbidden(*args,**kw):pytest.fail('No new debit during refund')
    monkeypatch.setattr(xhub,'request',forbidden)
    await recurring.charge_due(db,sub)
    assert (await db.xhub_subscriptions.find_one({'_id':sub['_id']}))['cancel_requested'] is True
