import copy
import hashlib
import hmac
import json
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from services import xhub, xhub_payments as xp, retail_fulfillment as rf
from test_commerce import Collection, database, purchase, match

KEY='xh_live_test-key'; SECRET='test-only-api-secret'; ID='pay_'+str(uuid.uuid4())


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setenv('XHUB_API_KEY',KEY);monkeypatch.setenv('XHUB_API_SECRET',SECRET)
    monkeypatch.setenv('XHUB_ENABLED','true');monkeypatch.setenv('XHUB_WEBHOOK_SECRET','test-only-webhook-secret')
    monkeypatch.setenv('TEAVPN_COMMERCE_FULFILLMENT_READY','true')
    monkeypatch.setenv('XHUB_RETAIL_FULFILLMENT_READY','true')


def record(**patch):
    return {'_id':str(uuid.uuid4()),'scope':'commerce','order_id':'order','user_id':'owner','external_id':'commerce:order',
            'provider_id':ID,'amount_minor':45000,'method':'sbp','sandbox':False,**patch}


def payment(**patch):
    return {'id':ID,'external_id':'commerce:order','amount_rub':'450.00','actual_amount_rub':'450.00',
            'payment_method':'sbp','sandbox':False,'status':'paid','refund_pending':False,**patch}


@pytest.mark.parametrize('patch',[{'amount_rub':'449.99'},{'external_id':'other'},{'sandbox':True},{'sandbox':None},
                                  {'id':'pay_'+str(uuid.uuid4())},{'payment_method':'card'},{'amount_rub':'NaN'}])
def test_provider_payment_must_match_frozen_invoice(patch):
    with pytest.raises(HTTPException):xp.matches(record(),payment(**patch))


def test_buyer_phone_email_and_separate_consent_are_required():
    base={'customer_email':'buyer@example.org','customer_phone':'+7 (900) 123-45-67','consent_to_payment_data':True}
    assert xp.Buyer(**base).customer_phone=='+79001234567'
    for patch in [{'consent_to_payment_data':False},{'customer_email':'bad'},{'customer_phone':'9001234567'}]:
        with pytest.raises(ValidationError):xp.Buyer(**{**base,**patch})
    with pytest.raises(ValidationError):xp.Buyer(customer_email='buyer@example.org',customer_phone='+79001234567')


@pytest.mark.parametrize('status', ['paid', 'settled'])
@pytest.mark.parametrize('actual', ['missing', None, '450.00'])
def test_confirmed_sbp_amount_handles_nullable_actual_without_deducting_commission(status, actual):
    response = payment(status=status, paid_at=datetime.now(timezone.utc).isoformat(),
                       amount_received=None, net_amount_rub='427.50')
    if actual == 'missing':
        response.pop('actual_amount_rub')
    else:
        response['actual_amount_rub'] = actual
    assert xhub.paid_amount_minor(response) == 45000


@pytest.mark.parametrize('actual', ['0.00', '449.00', '451.00'])
def test_explicit_actual_amount_is_never_replaced_by_requested_amount(actual):
    assert xhub.paid_amount_minor(payment(actual_amount_rub=actual)) == xhub.amount_minor(actual)


@pytest.mark.parametrize('patch', [
    {'paid_at':None}, {'paid_at':'bad'}, {'paid_at':'2026-01-01T00:00:00'},
    {'paid_at':(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()},
    {'status':'pending'}, {'status':'amount_mismatch'}, {'status':'refunded'},
])
def test_incomplete_or_unconfirmed_payment_cannot_use_nominal_amount(patch):
    with pytest.raises(HTTPException):
        xhub.paid_amount_minor(payment(actual_amount_rub=None, **patch))


@pytest.mark.asyncio
async def test_live_paid_sbp_with_null_actual_reaches_settlement_and_updates_status(monkeypatch):
    db = SimpleNamespace(xhub_payments=Collection(), commerce_orders=Collection())
    row = record()
    db.xhub_payments.rows.append(row)
    db.commerce_orders.rows.append({'id':row['order_id']})
    settled = []
    async def settle(db, row, payment): settled.append(row['order_id'])
    monkeypatch.setattr(xp, 'settle_commerce', settle)
    await xp.apply_status(db, row, payment(actual_amount_rub=None,
        paid_at=datetime.now(timezone.utc).isoformat(), net_amount_rub='427.50'))
    assert settled == [row['order_id']]
    assert db.xhub_payments.rows[0]['provider_status'] == 'paid'
    assert db.commerce_orders.rows[0]['payment_state'] == 'paid'


@pytest.mark.asyncio
@pytest.mark.parametrize('patch,expected_receipts', [
    ({'actual_amount_rub':None}, 1),
    ({'actual_amount_rub':None,'refund_pending':True}, 0),
    ({'actual_amount_rub':'449.00'}, 0),
    ({'status':'amount_mismatch','actual_amount_rub':None}, 0),
])
async def test_paid_response_reconciliation_queues_exactly_one_purchase(monkeypatch,patch,expected_receipts):
    from test_xhub_recurring import Database
    from services import commerce
    db=Database()
    await db.users.insert_one({'id':'owner','status':'active'})
    await db.servers.insert_one({'id':'server','status':'active','protocol':'VLESS'})
    await db.commerce_orders.insert_one({'id':'order','user_id':'owner','kind':'vpn',
        'status':'awaiting_payment','quote':commerce.build_quote(purchase())})
    row=record()
    await db.xhub_payments.insert_one(row)
    async def tx(db,fn):return await fn(None)
    monkeypatch.setattr(xp,'transaction',tx)
    response=payment(paid_at=datetime.now(timezone.utc).isoformat(),**patch)
    await xp.apply_status(db,row,response)
    await xp.apply_status(db,row,response)
    assert db.value.commerce_receipts.count_documents({})==expected_receipts
    assert db.value.provisioning_jobs.count_documents({})==expected_receipts
    shadow=await db.orders.find_one({'id':'retail:order'})
    if expected_receipts:
        assert shadow['amount']==450 and shadow['currency']=='RUB'
        assert shadow['devices']==5 and shadow['duration_days']==30
        assert (await db.commerce_orders.find_one({'id':'order'}))['status']=='paid'
    else:
        assert shadow is None


def headers(raw,when,secret='test-only-webhook-secret'):
    stamp=when.isoformat();return {'x-webhook-id':str(uuid.uuid4()),'x-webhook-timestamp':stamp,
        'x-webhook-signature':'sha256='+hmac.new(secret.encode(),stamp.encode()+b'.'+raw,hashlib.sha256).hexdigest()}


def test_hmac_verifies_raw_body_and_rejects_replay_and_future():
    raw=b'{ "status": "paid" }';current=datetime.now(timezone.utc);h=headers(raw,current)
    assert xp.xhub.verify_webhook(raw,h,now=current)==h['x-webhook-id']
    for body,head in [(raw+b' ',h),(raw,headers(raw,current-timedelta(minutes=6))),
                       (raw,headers(raw,current+timedelta(minutes=2))), (raw,{**h,'x-webhook-id':'bad'}),
                       (raw,headers(raw,current,secret=SECRET))]:
        with pytest.raises(HTTPException) as error:xhub.verify_webhook(body,head,now=current)
        assert error.value.status_code==401


def test_absent_webhook_secret_never_uses_api_secret(monkeypatch):
    monkeypatch.delenv('XHUB_WEBHOOK_SECRET');raw=b'{}'
    with pytest.raises(HTTPException) as e:xhub.verify_webhook(raw,headers(raw,datetime.now(timezone.utc),SECRET))
    assert e.value.status_code==503


@pytest.mark.parametrize('url',['http://bank.example/pay','https://u:p@bank.example/pay','https://127.0.0.1/pay','https://[::1]/pay','https://localhost/pay','javascript:alert(1)'])
def test_provider_redirect_rejects_unsafe_urls(url):
    with pytest.raises(HTTPException):xhub.payment_url(url)


@pytest.mark.asyncio
async def test_api_network_failover_reuses_auth_body_and_uuid(monkeypatch):
    calls=[];identity=str(uuid.uuid4());original=httpx.AsyncClient
    def handler(req):
        calls.append(req)
        if len(calls)==1:raise httpx.ConnectError('offline',request=req)
        return httpx.Response(201,json=payment())
    monkeypatch.setattr(xhub.httpx,'AsyncClient',lambda **kw:original(transport=httpx.MockTransport(handler),**kw))
    await xhub.request('POST','/payments',payload={'amount_rub':'450.00'},idempotency_key=identity)
    assert [r.url.host for r in calls]==['api.x-hub.online','api2.x-hub.online']
    for req in calls:
        assert req.headers['X-Api-Secret']==SECRET and req.headers['Idempotency-Key']==identity
        assert json.loads(req.content)=={'amount_rub':'450.00'}


@pytest.mark.asyncio
async def test_http_error_is_not_retried_on_another_host_or_leaked(monkeypatch):
    calls=[];original=httpx.AsyncClient
    def handler(req):
        calls.append(req);return httpx.Response(503,json={'error':{'code':'PAYMENT_ROUTE_UNAVAILABLE','message':SECRET}})
    monkeypatch.setattr(xhub.httpx,'AsyncClient',lambda **kw:original(transport=httpx.MockTransport(handler),**kw))
    with pytest.raises(xhub.ProviderError) as error:await xhub.request('GET','/balance')
    assert len(calls)==1 and SECRET not in str(error.value.detail)


@pytest.mark.asyncio
async def test_mismatch_and_refund_pending_never_settle(monkeypatch):
    settled=[];db=SimpleNamespace(xhub_payments=Collection(),commerce_orders=Collection())
    async def settle(*args):settled.append(args)
    monkeypatch.setattr(xp,'settle_commerce',settle)
    await xp.apply_status(db,record(),payment(actual_amount_rub='449.00'))
    await xp.apply_status(db,record(),payment(refund_pending=True))
    assert settled==[]


@pytest.mark.asyncio
async def test_verified_settlement_queues_exact_terms_once(monkeypatch):
    from services import commerce
    db=database()
    for name in ['orders','provisioning_jobs','servers']:setattr(db,name,Collection())
    db.servers.rows.append({'id':'vpn-server','status':'active','protocol':'VLESS'})
    db.users.rows.append({'id':'owner','status':'active'})
    body=purchase(vpn_months=3,extra_devices=2,traffic_packs=3)
    result=await commerce.create_order(db,'owner',body)
    row=record(order_id=result['id'],amount_minor=(1200+1200+300)*100)
    async def transaction(db,fn):return await fn(None)
    monkeypatch.setattr(xp,'transaction',transaction)
    await xp.settle_commerce(db,row,payment());await xp.settle_commerce(db,row,payment())
    assert len(db.commerce_receipts.rows)==len(db.orders.rows)==len(db.provisioning_jobs.rows)==1
    shadow=db.orders.rows[0]
    assert shadow['devices']==7 and shadow['duration_days']==90
    assert shadow['retail_terms']=={'months':3,'monthly_gb':500,'extra_gb':300}
    assert db.commerce_orders.rows[0]['status']=='paid'


def test_shared_monthly_quota_and_first_month_addons():
    start=datetime(2026,11,1,tzinfo=timezone.utc)
    assert rf.period_at(start.isoformat(),3,start+timedelta(days=29))==0
    assert rf.period_at(start.isoformat(),3,start+timedelta(days=30))==1
    assert rf.period_at(start.isoformat(),3,start+timedelta(days=65))==2
    assert rf.quota_bytes(500,200,0)==700*rf.GIB
    assert rf.quota_bytes(500,200,1)==500*rf.GIB


def test_registered_at_is_original_timezone_aware_account_date():
    assert xp.registered({'created_at':'2026-10-01T15:00:00Z'})=='2026-10-01T15:00:00+00:00'
    for value in [None,'bad','1999-01-01T00:00:00Z']:
        with pytest.raises(HTTPException):xp.registered({'created_at':value})


@pytest.mark.asyncio
async def test_disabling_new_invoices_preserves_reconciliation(monkeypatch):
    monkeypatch.setenv('XHUB_ENABLED','false')
    calls=[]
    class Cursor:
        def sort(self,*args):return self
        def limit(self,*args):return self
        async def to_list(self,*args):return [record()]
    db=SimpleNamespace(xhub_payments=SimpleNamespace(find=lambda query:Cursor()))
    async def refresh(db,row):calls.append(row)
    monkeypatch.setattr(xp,'refresh',refresh)
    assert xhub.available_methods()==[]
    await xp.reconcile(db)
    assert len(calls)==1
