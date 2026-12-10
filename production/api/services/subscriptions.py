"""Canonical subscription policy used by every supported export format."""
import base64, json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlencode
from fastapi import HTTPException
from fastapi.responses import Response

TEMPLATE = Path(__file__).with_name('client_template.json')


def eligible(client, now=None):
    if not client or client.get('status') != 'active': return False
    now = now or datetime.now(timezone.utc)
    try:
        if client.get('expires_at') and datetime.fromisoformat(client['expires_at'].replace('Z','+00:00')) <= now: return False
    except (ValueError, TypeError): return False
    limit = client.get('traffic_limit_gb')
    return not limit or client.get('traffic_used_bytes',0) < float(limit)*1073741824


def build_config(client):
    config = json.loads(TEMPLATE.read_text().replace('__UUID__',client['uuid']))
    from services.relay_routing import personalize, provisioned_template
    from services.node_registry import apply_registry, current_registry
    try:
        config = apply_registry(config, current_registry(config))
        config = personalize(config, client['uuid'])
        config = provisioned_template(config, client)
    except (ValueError, TypeError, KeyError, AttributeError):
        raise HTTPException(503, 'VPN topology temporarily unavailable') from None
    config['remarks'] = 'VPN TEA '+client.get('name','VPN')
    from services.vpn_resilience import specification
    spec = specification(client, [row for row in config['outbounds']
                                 if row.get('protocol') == 'vless'])
    if spec:
        config.setdefault('teavpn', {})['resilience'] = spec
    return config


def links(client, config=None):
    result=[]
    for outbound in (config if config is not None else build_config(client))['outbounds']:
        if outbound['protocol'] != 'vless': continue
        stream=outbound['streamSettings']; network=stream['network']; security=stream['security']
        node=outbound['settings']['vnext'][0]; user=node['users'][0]
        params={'type':network,'security':security,'encryption':'none'}
        if user.get('flow'): params['flow']=user['flow']
        tls=stream.get('tlsSettings',stream.get('realitySettings',{}))
        params.update({'sni':tls['serverName'],'fp':tls.get('fingerprint','chrome')})
        if security=='reality': params.update(pbk=tls['publicKey'],sid=tls['shortId'])
        if network in ('xhttp','ws'):
            opts=stream[network+'Settings']; params.update(path=opts['path'],host=opts.get('host',tls['serverName']))
            if network=='xhttp': params['mode']=opts['mode']
        result.append(f"vless://{user['id']}@{node['address']}:{node['port']}?{urlencode(params)}#{quote(client.get('name','VPN')+'-'+outbound['tag'],safe='')}")
    return result


async def subscription_response(db,token,format='links',country=None):
    if not token or len(token)>256: raise HTTPException(404,'Invalid subscription')
    client=await db.xray_clients.find_one({'sub_token':token},{'_id':0})
    if not eligible(client): raise HTTPException(404,'Subscription unavailable')
    from services.access_scopes import permits_mobile_export
    if not await permits_mobile_export(db, client):
        raise HTTPException(403, 'This entitlement is restricted to the paired router',
                            headers={'Cache-Control': 'no-store'})
    if client.get('pinned_ru_enrolled') is True:
        raise HTTPException(426, {'code': 'pinned_ru_managed_client_required',
                                'message': 'Для строгого режима используйте обновлённый официальный клиент TeaVPN'},
                            headers={'Cache-Control': 'no-store'})
    if client.get('user_id') and not await db.users.find_one({'id':client['user_id'],'status':'active'},{'_id':0,'id':1}):raise HTTPException(404,'Subscription unavailable')
    from services.vpn_infrastructure.distribution import managed_config
    managed = await managed_config(db, client, country=None if format=='mobile' else country, config_format='awg' if format=='awg' else 'xray')
    info=f"upload={int(client.get('traffic_up_bytes',0))}; download={int(client.get('traffic_down_bytes',0))}"
    if client.get('retail_entitlement_id'):
        info=f"upload=0; download={int(client.get('retail_group_used_bytes',0))}; total={int(client.get('retail_group_limit_bytes',0))}"
    elif client.get('traffic_limit_gb'): info+=f"; total={int(float(client['traffic_limit_gb'])*1073741824)}"
    if client.get('expires_at'):info+=f"; expire={int(datetime.fromisoformat(client['expires_at'].replace('Z','+00:00')).timestamp())}"
    headers={'cache-control':'no-store','subscription-userinfo':info,'profile-update-interval':'1','profile-title':'VPN TEA'}
    # Happ country menu: preserve the token and the selected country's boundary.
    if managed is None and format in ('links', 'happ', 'mobile', 'json'):
        from services.mobile_profiles import build_happ_profiles, build_mobile_config
        base = build_config(client)
        config = (build_mobile_config(client, base, country=country) if format=='json'
                  else build_happ_profiles(client, base, country=country))
        headers.update({'profile-title': 'TeaVPN', 'profile-web-page-url': 'https://teavpn.cc',
                        'announce': 'base64:0JLRi9Cx0LXRgNC40YLQtSDRgdGC0YDQsNC90YMg0LLRgNGD0YfQvdGD0Y4g0LjQu9C4INC90LDQttC80LjRgtC1IMKr0JDQstGC0L7QvNCw0YLQuNGH0LXRgdC60LjCuy4='})
        return Response(json.dumps(config,ensure_ascii=False),media_type='application/json',headers=headers)
    if format=='happ':
        format='json'
    if format=='mobile':
        # An opt-in transport must not bypass administrator-owned route assignments.
        if managed is not None:
            raise HTTPException(409, 'Mobile transports are unavailable for this routing policy')
        from services.mobile_profiles import build_mobile_config
        config = build_mobile_config(client, build_config(client), country=country)
        headers['profile-title'] = 'TeaVPN Mobile'
        return Response(json.dumps(config,ensure_ascii=False),media_type='application/json',headers=headers)
    if format=='awg':
        headers['content-disposition']='attachment; filename=teavpn.conf'
        return Response(managed,media_type='text/plain',headers=headers)
    if format=='json':return Response(json.dumps(managed if managed is not None else build_config(client),ensure_ascii=False),media_type='application/json',headers=headers)
    return Response(base64.b64encode('\n'.join(links(client,managed)).encode()).decode(),media_type='text/plain',headers=headers)
