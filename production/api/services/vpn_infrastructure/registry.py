"""Server and route validation, revision protection, and provisioning fingerprints."""
import hashlib
import json
import uuid
from fastapi import HTTPException
from services.billing import transaction
from .audit import public, record, require_writer, utcnow

async def get_document(db, collection, identity, session=None):
    document = await getattr(db, collection).find_one({'id':identity}, {'_id':0}, session=session)
    if not document:
        raise HTTPException(404, 'Infrastructure object not found')
    return document

def route_config_digest(route, servers=None):
    """Bind operator verification to transport selection and server revisions."""
    fields = ('kind','entry_node_id','exit_node_id','entry_protocol','transit_protocol','exit_country')
    content = {key:route.get(key) for key in fields}
    if servers is not None:
        content['nodes'] = {node['id']:node.get('revision',0) for node in servers}
    return hashlib.sha256(json.dumps(content,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def canonical_template_digest(protocol, endpoint):
    """Fingerprint the immutable shipped outbound, independent of profile UUID."""
    if not endpoint.get('template_tag'):
        return None
    from .protocols import _template_outbound
    outbound=_template_outbound(endpoint['template_tag'])
    for server in outbound.get('settings',{}).get('vnext',[]):
        for user in server.get('users',[]):
            if 'id' in user:
                user['id']='__PROFILE_UUID__'
    return hashlib.sha256(json.dumps({'protocol':protocol,'outbound':outbound},sort_keys=True,
                                    separators=(',',':')).encode()).hexdigest()

async def route_digest(db, route, session=None):
    nodes = [await get_document(db,'vpn_infra_servers',identity,session) for identity in
             dict.fromkeys([route['entry_node_id'],route['exit_node_id']])]
    return route_config_digest(route, nodes)

LEGACY_TAG_COUNTRIES = {
    'proxy-xhttp-ru1':'RU','proxy-xhttp-ru2':'RU','proxy-reality-ru1':'RU','proxy-reality-ru2':'RU',
    'proxy-xhttp':'NL','proxy-xhttp-tw':'NL','proxy-reality-main':'NL','proxy-reality-nl':'NL',
    'proxy-xhttp-de':'DE','proxy-reality-de':'DE',
}

async def validate_server(db, body, identity=None, session=None):
    from .protocols import validate_endpoint,ProtocolError
    try:
        for endpoint in body['endpoints']:
            validate_endpoint(endpoint['protocol'],endpoint)
            if endpoint.get('template_tag') and LEGACY_TAG_COUNTRIES.get(endpoint['template_tag']) != body['country_code']:
                raise HTTPException(422,'Canonical template country does not match the server')
    except ProtocolError as error:
        raise HTTPException(422,str(error)) from None
    for fallback in body.get('fallback_server_ids',[]):
        if fallback == identity:
            raise HTTPException(422,'Server cannot back up itself')
        node = await get_document(db,'vpn_infra_servers',fallback,session)
        if node['country_code'] != body['country_code'] or not set(body['protocols']).issubset(node['protocols']):
            raise HTTPException(422,'Backup server must have matching country and protocols')
    if identity:
        routes = await db.vpn_infra_routes.find({'status':'active'}, {'_id':0}, session=session).to_list(10001)
        if len(routes)>10000:
            raise HTTPException(409,'Registry exceeds validation bound')
        for route in routes:
            if identity in (route['entry_node_id'],route['exit_node_id']):
                await validate_route(db,route,route['id'],session,override_node={**body,'id':identity},check_readiness=False,check_availability=False)

async def validate_route(db, body, identity=None, session=None, override_node=None, check_readiness=True, check_availability=True):
    async def node(identity):
        if override_node and identity == override_node['id']:
            return override_node
        return await get_document(db,'vpn_infra_servers',identity,session)
    entry, exit_node = await node(body['entry_node_id']), await node(body['exit_node_id'])
    if 'entry' not in entry['roles'] or 'exit' not in exit_node['roles']:
        raise HTTPException(422,'Entry and exit server roles are required')
    if body['entry_protocol'] not in entry['protocols']:
        raise HTTPException(422,'Entry server does not support this protocol')
    if exit_node['country_code'] != body['exit_country'] or body['exit_country'] == 'RU':
        raise HTTPException(422,'Exit country must match the foreign exit server')
    if body['kind'] == 'ru_relay':
        if entry['country_code'] != 'RU' or 'relay' not in entry['roles']:
            raise HTTPException(422,'RU relay requires a Russian entry with relay role')
        if body.get('transit_protocol') not in exit_node['protocols']:
            raise HTTPException(422,'Exit server does not support encrypted transit protocol')
    # The same native protocol must be usable on every fallback. Any platform
    # differences are additionally checked against operator/client capability receipts.
    visited = set()
    async def walk(route, path):
        for fallback_id in route.get('fallback_route_ids',[]):
            if fallback_id in path or fallback_id == identity:
                raise HTTPException(422,'Fallback route cycle')
            if fallback_id in visited:
                continue
            fallback = await get_document(db,'vpn_infra_routes',fallback_id,session)
            if (fallback['entry_protocol']=='amneziawg_3_1') != (body['entry_protocol']=='amneziawg_3_1'):
                raise HTTPException(422,'Fallback cannot change the required client engine')
            if fallback['exit_country'] != body['exit_country']:
                raise HTTPException(422,'Fallback must preserve selected exit country')
            if body['status']=='active' and fallback['status']!='active':
                raise HTTPException(422,'Active route requires active fallback routes')
            visited.add(fallback_id)
            if len(visited)>200:
                raise HTTPException(422,'Fallback graph too large')
            await walk(fallback,path | {fallback_id})
    await walk(body,{identity} if identity else set())
    if check_availability and body['status']=='active' and any(n.get('status')!='active' or n.get('maintenance') for n in (entry,exit_node)):
        raise HTTPException(422,'Active route requires active servers outside maintenance')
    if check_readiness and body['status']=='active' and (body['kind']=='ru_relay' or body['entry_protocol']=='amneziawg_3_1'):
        digest = route_config_digest(body,[entry,exit_node])
        receipt = await db.vpn_infra_readiness.find_one({'route_id':identity,'config_digest':digest,'status':'verified'}, session=session)
        if not receipt or not receipt.get('supported_clients') or not receipt.get('verified_at') or not receipt.get('expires_at') or receipt['expires_at'] <= utcnow().isoformat():
            raise HTTPException(409,'Verified provisioning and platform receipt is required before activation')

async def save(db, admin, collection, body, identity=None, expected_revision=None):
    async def apply(session):
        await require_writer(db,admin,session)
        before = await get_document(db,collection,identity,session) if identity else None
        if before and before.get('revision') != expected_revision:
            raise HTTPException(409,'Revision conflict; reload before editing')
        object_id = identity or str(uuid.uuid4())
        row = {**body,'id':object_id,'revision':(before or {}).get('revision',0)+1,
               'created_at':(before or {}).get('created_at',utcnow().isoformat()),'updated_at':utcnow().isoformat()}
        if collection=='vpn_infra_servers':
            # A redacted secret reference omitted on edit is preserved by protocol.
            if before:
                old = {e['protocol']:e for e in before.get('endpoints',[])}
                for endpoint in row['endpoints']:
                    if not endpoint.get('secret_ref') and old.get(endpoint['protocol'],{}).get('secret_ref'):
                        endpoint['secret_ref'] = old[endpoint['protocol']]['secret_ref']
            prior_endpoints={e['protocol']:e for e in (before or {}).get('endpoints',[])}
            row['canonical_template_digests']={}
            for endpoint in row['endpoints']:
                if endpoint.get('template_tag'):
                    protocol=endpoint['protocol']
                    old_endpoint=prior_endpoints.get(protocol,{})
                    previous=(before or {}).get('canonical_template_digests',{}).get(protocol)
                    row['canonical_template_digests'][protocol]=(previous if previous and
                        old_endpoint.get('template_tag')==endpoint['template_tag'] else
                        canonical_template_digest(protocol,endpoint))
            await validate_server(db,row,identity,session)
        elif collection=='vpn_infra_routes':
            await validate_route(db,row,identity,session)
        elif collection=='vpn_infra_groups':
            for user_id in row['user_ids']:
                if not await db.users.find_one({'id':user_id},session=session):
                    raise HTTPException(422,'Unknown group member')
        if before:
            changed=await getattr(db,collection).update_one({'id':identity,'revision':expected_revision},{'$set':row},session=session)
            if changed.matched_count!=1:
                raise HTTPException(409,'Revision conflict')
        else:
            await getattr(db,collection).insert_one(row,session=session)
        audit_id=await record(db,admin,collection+'.'+('update' if before else 'create'),
                              [{'collection':collection,'id':object_id,'before':before,'after':row}],session)
        return {**public(row),'audit_id':audit_id}
    return await transaction(db,apply)
