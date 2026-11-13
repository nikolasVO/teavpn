import copy, json, sys, uuid
from pathlib import Path
from datetime import datetime,timezone,timedelta
import pytest
from fastapi import HTTPException
from services.billing import verified_payment
from services.money import minor,convert
from services.subscriptions import build_config,eligible,links
from traffic_collector import deltas,parse_stats
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'deploy'/'teavpn'))
from node_control import candidate,active


def client(**changes):
    return {'uuid':str(uuid.uuid4()),'status':'active','name':'Synthetic','expires_at':(datetime.now(timezone.utc)+timedelta(days=1)).isoformat(),**changes}


def test_exact_money_and_cross_currency_conversion():
    assert minor('0.105')==11
    rates={'USD':'1','KZT':'500','RUB':'100'}
    assert convert(299000,'KZT','USD',rates)==598
    assert convert(299000,'KZT','RUB',rates)==59800
    for value in ['NaN','Infinity',None]:
        with pytest.raises(HTTPException):minor(value)


def test_provider_payment_must_match_frozen_amount_currency_order_token_and_type():
    order={'id':'synthetic-order','payment_token':'synthetic-token','quote':{'provider_minor':12345,'provider_currency':'RUB'}}
    payment={'amount':'12345','currency':'RUB','order_number':order['id'],'token':order['payment_token'],'operation_type':'pay','status':'approved'}
    assert verified_payment(order,payment)
    for field,value in [('amount',1),('currency','USD'),('order_number','wrong'),('token','wrong'),('operation_type','payout')]:
        with pytest.raises(HTTPException):verified_payment(order,dict(payment,**{field:value}))
    assert not verified_payment(order,dict(payment,status='pending'))


def test_canonical_exports_have_only_real_transports_and_no_direct_proxy_fallback():
    from services.relay_routing import country_for_tag, scoped_uuid
    c=client();cfg=build_config(c)
    balancer=cfg['routing']['balancers'][0]
    bytag={o['tag']:o for o in cfg['outbounds']}
    assert bytag[balancer['fallbackTag']]['protocol']=='vless'
    assert len(links(c))==len([o for o in bytag.values() if o['protocol']=='vless'])
    assert cfg['routing']['rules'][-1]['balancerTag']==balancer['tag']
    for outbound in bytag.values():
        if outbound['protocol']!='vless':continue
        country = country_for_tag(outbound['tag'])
        expected = scoped_uuid(c['uuid'], country) if country else c['uuid']
        assert outbound['settings']['vnext'][0]['users'][0]['id']==expected
        stream=outbound['streamSettings']
        if stream['network']=='xhttp':assert stream['xhttpSettings']['path']=='/exchange/'
        if stream['security']=='reality':assert stream['realitySettings']['serverName']!='www.google.com'


def test_expiry_quota_and_readiness_apply_to_exports_and_nodes():
    assert eligible(client())
    for c in [client(status='provisioning'),client(expires_at='2020-01-01T00:00:00+00:00'),client(traffic_limit_gb=1,traffic_used_bytes=1073741824)]:
        assert not eligible(c)
        if c['status']!='provisioning':assert not active([c])
    assert eligible(client(traffic_limit_gb=None,traffic_used_bytes=999999999999))


def test_node_updates_preserve_private_keys_routes_and_unknown_inbounds():
    c=client();original={'inbounds':[{'tag':'vless','protocol':'vless','settings':{'clients':[]},'streamSettings':{'security':'reality','realitySettings':{'privateKey':'SYNTHETIC'}}},{'protocol':'dokodemo-door','tag':'api-in'}],'outbounds':[{'tag':'exit-nl','protocol':'vless','settings':{'synthetic':True}}],'routing':{'rules':[{'type':'field','inboundTag':['api-in'],'outboundTag':'api'}]}}
    before=copy.deepcopy(original);updated=candidate(original,[c])
    assert original==before
    assert updated['inbounds'][0]['streamSettings']==original['inbounds'][0]['streamSettings']
    assert updated['inbounds'][1]==original['inbounds'][1]
    assert updated['outbounds'][0]==original['outbounds'][0]
    assert updated['routing']['rules'][0]['outboundTag']=='api'
    assert updated['routing']['rules'][1]['ruleTag']=='teavpn-private-isolation'
    assert '127.0.0.0/8' in updated['routing']['rules'][1]['ip']


def test_traffic_repeated_cumulative_samples_do_not_count_twice():
    current={'abc':{'up':100,'down':200}}
    assert deltas(current,{})==current
    assert deltas(current,current)=={'abc':{'up':0,'down':0}}
    assert deltas({'abc':{'up':105,'down':210}},current)=={'abc':{'up':5,'down':10}}


def test_runtime_modules_never_import_from_the_legacy_deployment_directory():
    import ast
    root=Path(__file__).resolve().parents[1]/'api'
    for source in root.rglob('*.py'):
        for node in ast.walk(ast.parse(source.read_text())):
            if isinstance(node,ast.Call):
                assert not (isinstance(node.func,ast.Attribute) and isinstance(node.func.value,ast.Attribute) and isinstance(node.func.value.value,ast.Name) and node.func.value.value.id=='sys' and node.func.value.attr=='path' and node.func.attr in ('insert','append')),str(source)


def test_bank_business_dates_use_moscow_timezone_at_utc_day_boundary():
    from services.money import valid_source_date
    now=datetime(2026,10,28,22,0,tzinfo=timezone.utc)
    assert valid_source_date('29.10.2026','Europe/Moscow',now)
    assert valid_source_date('29.10.2026','Asia/Almaty',now)
    assert not valid_source_date('30.10.2026','Europe/Moscow',now)
    assert not valid_source_date('19.10.2026','Europe/Moscow',now)
