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
    from services.node_registry import apply_registry, current_registry
    try:
        config = apply_registry(config, current_registry(config))
    except (ValueError, TypeError, KeyError, AttributeError):
        raise HTTPException(503, 'VPN topology temporarily unavailable') from None
    config['remarks'] = 'VPN TEA '+client.get('name','VPN')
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
    if client.get('user_id') and not await db.users.find_one({'id':client['user_id'],'status':'active'},{'_id':0,'id':1}):raise HTTPException(404,'Subscription unavailable')
    from services.vpn_infrastructure.distribution import managed_config
    managed = await managed_config(db, client, country=country, config_format='awg' if format=='awg' else 'xray')
    info=f"upload={int(client.get('traffic_up_bytes',0))}; download={int(client.get('traffic_down_bytes',0))}"
    if client.get('traffic_limit_gb'): info+=f"; total={int(float(client['traffic_limit_gb'])*1073741824)}"
    if client.get('expires_at'):info+=f"; expire={int(datetime.fromisoformat(client['expires_at'].replace('Z','+00:00')).timestamp())}"
    headers={'cache-control':'no-store','subscription-userinfo':info,'profile-update-interval':'1','profile-title':'VPN TEA'}
    if format=='awg':
        headers['content-disposition']='attachment; filename=teavpn.conf'
        return Response(managed,media_type='text/plain',headers=headers)
    if format=='json':return Response(json.dumps(managed if managed is not None else build_config(client),ensure_ascii=False),media_type='application/json',headers=headers)
    return Response(base64.b64encode('\n'.join(links(client,managed)).encode()).decode(),media_type='text/plain',headers=headers)
