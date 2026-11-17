import copy
import uuid
from types import SimpleNamespace

import pytest
from services import relay_routing as relay

OWNER='005b4b35-78db-4e0d-9e57-494275b1c328'

def entries():
 return [{'name':n,'host':h,'public_key':'A'*43,'short_id':'1234'} for n,h in [('RU3','193.106.175.39'),('RU4','193.106.175.37')]]

def test_new_exports_have_only_russian_first_hops_and_no_public_direct_bypass():
 base={'outbounds':[{'protocol':'vless','tag':'proxy-eu','settings':{'vnext':[{'address':'1.2.3.4'}]}}],
       'routing':{'rules':[{'domain':['domain:ru'],'outboundTag':'direct'}]}}
 result=relay.build_public_template(base,entries())
 assert {o['settings']['vnext'][0]['address'] for o in result['outbounds'] if o['protocol']=='vless'}=={'193.106.175.39','193.106.175.37'}
 assert len([o for o in result['outbounds'] if o['protocol']=='vless'])==2*len(relay.COUNTRIES)
 assert all('ip' in r for r in result['routing']['rules'] if r.get('outboundTag')=='direct')
 assert base['routing']['rules'][0]['domain']==['domain:ru']
 actual=relay.personalize(result,OWNER)
 assert {o['settings']['vnext'][0]['users'][0]['id'] for o in actual['outbounds'] if o['protocol']=='vless'}=={relay.scoped_uuid(OWNER,c) for c in relay.COUNTRIES}


@pytest.mark.parametrize('retired', ['RU1','RU2'])
def test_public_exports_cannot_reintroduce_a_retired_russian_ingress(retired):
 with pytest.raises(ValueError):
  relay.build_public_template({}, entries()+[{'name':retired,'host':'201.24.50.167'}])


def test_withdrawn_country_has_no_public_path_or_ingress_identity():
 countries=('NL','DE','PL')
 template=relay.build_public_template({},entries(),countries=countries)
 assert len([o for o in template['outbounds'] if o['protocol']=='vless'])==6
 assert {relay.country_for_tag(o['tag']) for o in template['outbounds'] if o['protocol']=='vless'}==set(countries)
 base={'inbounds':[{'tag':'vpn','port':443,'protocol':'vless','settings':{'clients':[]}}]}
 role={'mode':'ingress','countries':{c:[{'protocol':'vless'}] for c in countries}}
 actual=relay.apply_relay(base,[{'uuid':OWNER}],role)
 clients=actual['inbounds'][0]['settings']['clients']
 assert {c['email'] for c in clients}=={OWNER+'_'+c for c in countries}
 assert not any('ee' in b['tag'] for b in actual['routing']['balancers'])


@pytest.mark.asyncio
async def test_one_unreachable_country_does_not_block_healthy_country_catalog():
 from datetime import datetime,timezone
 from services.router_devices import country_outbounds
 async def server_rows(_):
  return [{'country_code':'EE','country':'Estonia'}, {'country_code':'NL','country':'Netherlands'}]
 async def health_receipt(*args):
  return {'checked_at':datetime.now(timezone.utc).isoformat(),
          'channels':{'proxy-'+ru+'-'+country:{'up':country=='nl'} for ru in ['ru3','ru4'] for country in ['ee','nl']}}
 db=SimpleNamespace(servers=SimpleNamespace(find=lambda *args:SimpleNamespace(to_list=server_rows)),
                    release_checks=SimpleNamespace(find_one=health_receipt))
 countries=await country_outbounds(db,relay.build_public_template({},entries()))
 assert set(countries)=={'NL'}
 assert len(countries['NL']['outbounds'])==2


def test_service_identity_is_never_invented_on_exit_and_expired_input_can_be_removed():
 role={'mode':'exit','service_uuid':OWNER}
 assert relay.entitled_clients([],role)==[]
 other={'uuid':str(uuid.uuid4()),'status':'active'}
 original={'uuid':OWNER,'status':'expired'}
 assert relay.entitled_clients([other,original],role)==[original]
 # Entitlement filtering belongs to active() in node_control, not this pure overlay.


def test_ingress_routes_country_ids_separately_and_retains_billable_owner_email():
 base={'inbounds':[{'tag':'api-in','port':10085,'protocol':'dokodemo-door'},
                   {'tag':'reality','port':443,'protocol':'vless','settings':{'clients':[]}}],
       'routing':{'rules':[{'inboundTag':['api-in'],'outboundTag':'api'}]}}
 exit={'protocol':'vless','settings':{'vnext':[{'address':'45.129.242.244'}]}}
 role={'mode':'ingress','countries':{c:[exit] for c in relay.COUNTRIES},'ru_direct_domains':['domain:example.ru']}
 result=relay.apply_relay(base,[{'id':str(uuid.uuid4()),'uuid':OWNER}],role)
 clients=result['inbounds'][1]['settings']['clients']
 assert len(clients)==len(relay.COUNTRIES) and {c['id'] for c in clients}=={relay.scoped_uuid(OWNER,c) for c in relay.COUNTRIES}
 assert all(c['email'].split('_')[0]==OWNER for c in clients)
 for country in relay.COUNTRIES:
  rule=next(r for r in result['routing']['rules'] if r.get('balancerTag')=='tea-country-'+country.lower())
  assert rule['user']==[OWNER+'_'+country]
  b=next(b for b in result['routing']['balancers'] if b['tag']==rule['balancerTag'])
  assert b['selector']==['tea-exit-'+country.lower()+'-0'] and b['fallbackTag']==b['selector'][0]
 assert result['routing']['rules'][0]['outboundTag']=='api'
 assert next(r for r in result['routing']['rules'] if 'ip' in r)['outboundTag']=='block'
 assert {r['port'] for r in result['routing']['rules'] if str(r.get('outboundTag','')).startswith('tea-control-')}=={'80','443'}
 assert result['routing']['rules'][-1]['outboundTag']=='block'
 assert relay.apply_relay(result,[{'uuid':OWNER}],role)==result


def test_existing_russian_entries_keep_legacy_users_and_default_country():
 original={'id':OWNER,'email':OWNER,'flow':relay.VISION}
 base={'inbounds':[{'tag':'reality','port':443,'protocol':'vless','settings':{'clients':[original]}}]}
 exit={'protocol':'vless'}
 role={'mode':'ingress','countries':{c:[exit] for c in relay.COUNTRIES},'legacy_clients':True,'legacy_country':'DE'}
 result=relay.apply_relay(base,[{'uuid':OWNER}],role)
 assert original in result['inbounds'][0]['settings']['clients']
 assert result['routing']['rules'][-1]['balancerTag']=='tea-country-de'


def test_new_profile_is_not_published_on_ingresses_that_missed_provisioning():
 template=relay.build_public_template({},entries())
 actual=relay.provisioned_template(template,{'relay_ingress_ready':['RU4']})
 tags=[o['tag'] for o in actual['outbounds'] if o['protocol']=='vless']
 assert len(tags)==len(relay.COUNTRIES) and all(tag.startswith('proxy-ru4-') for tag in tags)
 assert actual['routing']['balancers'][0]['selector']==tags
 assert actual['routing']['balancers'][0]['fallbackTag'] in tags
 with pytest.raises(ValueError):relay.provisioned_template(template,{'relay_ingress_ready':[]})
 assert relay.provisioned_template(template,{'is_service':True,'relay_ingress_ready':[]})==template


@pytest.mark.parametrize('updates', [
 {'status':'disabled'}, {'status':'expired'},
 {'expires_at':'2020-01-01T00:00:00+00:00'},
 {'traffic_limit_gb':1,'traffic_used_bytes':1073741824},
])
def test_disabled_expired_and_exhausted_profiles_have_no_scoped_ingress_ids(tmp_path,monkeypatch,updates):
 import sys,json
 from pathlib import Path
 sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'deploy/teavpn'))
 import node_control
 monkeypatch.setitem(sys.modules,'relay_routing',relay)
 role=tmp_path/'role.json'
 role.write_text(json.dumps({'mode':'ingress','countries':{country:[{'protocol':'vless'}] for country in relay.COUNTRIES}}))
 monkeypatch.setattr(node_control,'RELAY_ROLE',role)
 config={'inbounds':[{'tag':'vpn','port':443,'protocol':'vless','settings':{'clients':[]},'streamSettings':{'security':'reality'}}]}
 owner={'uuid':OWNER,'status':'active',**updates}
 rendered=node_control.candidate(config,[owner])
 assert rendered['inbounds'][0]['settings']['clients']==[]
