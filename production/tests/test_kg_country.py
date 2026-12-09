"""Both KG exits share a country identity across router and mobile transports."""
from services import mobile_profiles as mobile, relay_routing as relay, router_fleet

OWNER='005b4b35-78db-4e0d-9e57-494275b1c328'

def test_kg_profiles_keep_scoped_identity_across_all_six_transports():
    entries=[{'name':name,'host':host,'public_key':'A'*43,'short_id':'1234'}
             for name,host in mobile.INGRESSES.items()]
    base=relay.personalize(relay.build_public_template({},entries,countries=['DE','KG']),OWNER)
    client={'uuid':OWNER,'relay_ingress_ready':['RU3','RU4']}
    publication={'schema_version':1,'enabled':True,'entries':[
        {'name':name,'host':host,'port':443,'server_name':'teavpn.cc',
         'path':mobile.MOBILE_PATH,'countries':['DE','KG'],'enabled':True,'ready':True,
         'max_reality_ready':True,'certificate_expires_at':'2099-01-01T00:00:00Z'}
        for name,host in mobile.INGRESSES.items()]}
    profiles=mobile.build_happ_profiles(client,base,country='KG',entries=publication)
    assert len(profiles)==1 and profiles[0]['remarks']=='🇰🇬 Кыргызстан · Бишкек'
    routes=[o for o in profiles[0]['outbounds'] if o['protocol']=='vless']
    assert len(routes)==6 and all(o['tag'].endswith('-kg') for o in routes)
    assert {o['settings']['vnext'][0]['users'][0]['id'] for o in routes}=={relay.scoped_uuid(OWNER,'KG')}
    assert relay.scoped_uuid(OWNER,'DE')!=relay.scoped_uuid(OWNER,'KG')
    assert {'id':'KG','name':'Кыргызстан · Бишкек'} in router_fleet.COUNTRIES

def test_two_kg_exits_preserve_country_selection_and_russian_domain_rules():
    role={'mode':'ingress','country_failover':True,'ru_direct_domains':['domain:vk.com'],
          'countries':{'DE':[{'protocol':'vless'}],'KG':[
              {'protocol':'vless','settings':{'vnext':[{'address':ip}]}}
              for ip in ('195.38.165.81','195.38.165.108')]}}
    base={'inbounds':[{'tag':'vpn','protocol':'vless','port':443,'settings':{'clients':[]}}]}
    actual=relay.apply_relay(base,[{'uuid':OWNER}],role)
    kg=next(b for b in actual['routing']['balancers'] if b['tag']=='tea-country-kg')
    assert kg['selector']==['tea-exit-kg-0','tea-exit-kg-1']
    clients=actual['inbounds'][0]['settings']['clients']
    assert sum(c['id']==relay.scoped_uuid(OWNER,'KG') for c in clients)==1
    rules=actual['routing']['rules']
    ru=next(i for i,r in enumerate(rules) if r.get('domain')==['domain:vk.com'])
    chosen=next(i for i,r in enumerate(rules) if r.get('user')==[OWNER+'_KG'])
    assert ru<chosen and rules[chosen]['balancerTag']=='tea-country-kg'
