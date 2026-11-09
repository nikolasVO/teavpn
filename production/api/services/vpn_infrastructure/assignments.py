"""Country-scoped assignment previews, atomic apply, and revision-safe rollback."""
import copy
import hashlib
from datetime import timedelta
from fastapi import HTTPException
from services.billing import transaction
from .audit import public, record, require_writer, utcnow
from .registry import get_document, route_digest, validate_route


def assignment_id(scope, target_id, country, client_type=None):
    return hashlib.sha256('\0'.join((scope,target_id,country,client_type or '*')).encode()).hexdigest()

async def targets(db, selector, session=None):
    scope, ids = selector['scope'], selector.get('target_ids',[])
    if scope=='global':
        return ['*']
    if selector.get('device_type'):
        kind=selector['device_type']
        collection = {'android':'mobile_sessions','ios':'mobile_sessions','openwrt':'router_devices','third_party':'xray_clients'}[kind]
        query={'status':'active'}
        if kind in ('android','ios'):
            query['platform']=kind
        if ids:
            query['id']={'$in':ids}
        rows=await getattr(db,collection).find(query,{'_id':0,'id':1},session=session).to_list(501)
        if len(rows)>500:
            raise HTTPException(422,'Batch exceeds 500 devices; select a smaller batch')
        result=[row['id'] for row in rows]
        if ids and set(ids)!=set(result):
            raise HTTPException(422,'Unknown or incompatible selected device')
        return sorted(result)
    collections={'user':['users'],'group':['vpn_infra_groups'],'plan':['plans'],
                 'device':['router_devices','mobile_sessions','xray_clients']}[scope]
    for identity in ids:
        found=False
        for collection in collections:
            if await getattr(db,collection).find_one({'id':identity},session=session):
                found=True
                break
        if not found:
            raise HTTPException(422,'Unknown assignment target')
    return sorted(ids)

async def validate_assignment_route(db, body, session=None):
    route=await get_document(db,'vpn_infra_routes',body['route_id'],session)
    if route['status']!='active' or route['exit_country']!=body['exit_country']:
        raise HTTPException(422,'Assignment requires an active route matching the country')
    await validate_route(db,route,route['id'],session)
    from .protocols import supported_protocols
    client_types=[body['client_type']] if body.get('client_type') else ['android','openwrt','third_party']
    route_ids=[route['id']]
    if route.get('auto_failover'):
        route_ids.extend(route.get('fallback_route_ids',[]))
    for route_id in route_ids:
        candidate=route if route_id==route['id'] else await get_document(db,'vpn_infra_routes',route_id,session)
        for client_type in client_types:
            permitted = supported_protocols(client_type)
            if client_type == 'third_party' and body.get('client_type') == 'third_party':
                permitted += supported_protocols(client_type, config_format='awg')
            if candidate['entry_protocol'] not in permitted:
                raise HTTPException(422,'Route or fallback protocol is unavailable for the selected client type')
    return route

async def dependency_snapshot(db, body, session=None):
    """Include fallback transport changes and server-owned group membership."""
    snapshot={}
    pending=[body['route_id']]
    while pending:
        identity=pending.pop()
        if identity in snapshot:
            continue
        if len(snapshot)>200:
            raise HTTPException(422,'Fallback graph exceeds validation bound')
        route=await get_document(db,'vpn_infra_routes',identity,session)
        snapshot[identity]={'revision':route['revision'],'digest':await route_digest(db,route,session)}
        if route.get('auto_failover'):
            pending.extend(route.get('fallback_route_ids',[]))
    groups={}
    selector=body.get('selector',{})
    if selector.get('scope')=='group':
        for identity in selector['target_ids']:
            group=await get_document(db,'vpn_infra_groups',identity,session)
            groups[identity]=group['revision']
    return {'routes':snapshot,'groups':groups}

async def preview(db, admin, body):
    body={**body,'client_type':body.get('client_type') or body['selector'].get('device_type')}
    async def prepare(session):
        await require_writer(db,admin,session)
        selector=body['selector']
        route=await validate_assignment_route(db,body,session)
        target_ids=await targets(db,selector,session)
        if not target_ids:
            raise HTTPException(422,'No devices match the selector')
        effective_client=body.get('client_type') or selector.get('device_type')
        if selector['scope']=='device':
            for target_id in target_ids:
                platform=None
                for collection,kind in [('router_devices','openwrt'),('mobile_sessions',None),('xray_clients','third_party')]:
                    target=await getattr(db,collection).find_one({'id':target_id},session=session)
                    if target:
                        platform=kind or target.get('platform')
                        break
                if effective_client and effective_client!=platform:
                    raise HTTPException(422,'Client type does not match the target device platform')
                await validate_assignment_route(db,{**body,'client_type':platform},session)
        if effective_client != body.get('client_type'):
            await validate_assignment_route(db,{**body,'client_type':effective_client},session)
        changes=[]
        for target_id in target_ids:
            identity=assignment_id(selector['scope'],target_id,body['exit_country'],effective_client)
            before=await db.vpn_infra_assignments.find_one({'id':identity},{'_id':0},session=session)
            after={'id':identity,'scope':selector['scope'],'target_id':target_id,
                   'exit_country':body['exit_country'],'route_id':body['route_id'],'client_type':effective_client,
                   'enabled':True,'revision':(before or {}).get('revision',0)+1,
                   'created_at':(before or {}).get('created_at',utcnow().isoformat()),'updated_at':utcnow().isoformat()}
            changes.append({'collection':'vpn_infra_assignments','id':identity,'before':before,'after':after})
        import uuid
        document={'id':str(uuid.uuid4()),'actor_id':admin['sub'],'body':copy.deepcopy(body),'changes':changes,
                  'route_revision':route['revision'],'config_digest':await route_digest(db,route,session),
                  'dependencies':await dependency_snapshot(db,body,session),
                  'target_ids':target_ids,'status':'pending','created_at':utcnow().isoformat(),
                  'expires_at':(utcnow()+timedelta(minutes=15)).isoformat(),
                  'purge_at':utcnow()+timedelta(days=1)}
        await db.vpn_infra_previews.insert_one(document,session=session)
        await record(db,admin,'assignments.preview',[],session)
        return {'preview_id':document['id'],'expires_at':document['expires_at'],'changes':public(changes),'count':len(changes)}
    return await transaction(db,prepare)

async def apply(db, admin, preview_id):
    async def commit(session):
        await require_writer(db,admin,session)
        planned=await db.vpn_infra_previews.find_one({'id':preview_id,'actor_id':admin['sub']},session=session)
        if not planned:
            raise HTTPException(404,'Preview not found')
        if planned['status']!='pending' or planned['expires_at']<=utcnow().isoformat():
            raise HTTPException(409,'Preview expired or already applied')
        route=await validate_assignment_route(db,planned['body'],session)
        if route['revision']!=planned['route_revision'] or await route_digest(db,route,session)!=planned['config_digest']:
            raise HTTPException(409,'Route changed; create a fresh preview')
        if await dependency_snapshot(db,planned['body'],session)!=planned['dependencies']:
            raise HTTPException(409,'Route dependencies or group membership changed; create a fresh preview')
        if await targets(db,planned['body']['selector'],session)!=planned['target_ids']:
            raise HTTPException(409,'Batch membership changed; create a fresh preview')
        for change in planned['changes']:
            before,after=change['before'],change['after']
            current=await db.vpn_infra_assignments.find_one({'id':change['id']},{'_id':0},session=session)
            if current!=before:
                raise HTTPException(409,'Assignment changed; create a fresh preview')
            if before:
                result=await db.vpn_infra_assignments.update_one({'id':change['id'],'revision':before['revision']},{'$set':after},session=session)
                if result.matched_count!=1:
                    raise HTTPException(409,'Assignment revision conflict')
            else:
                await db.vpn_infra_assignments.insert_one(copy.deepcopy(after),session=session)
        audit_id=await record(db,admin,'assignments.apply',planned['changes'],session)
        await db.vpn_infra_previews.update_one({'id':preview_id,'status':'pending'},
            {'$set':{'status':'applied','audit_id':audit_id}},session=session)
        return {'audit_id':audit_id,'applied':len(planned['changes'])}
    return await transaction(db,commit)

async def rollback(db, admin, audit_id):
    async def revert(session):
        await require_writer(db,admin,session)
        original=await get_document(db,'vpn_infra_audit',audit_id,session)
        if original['action'] not in ('assignments.apply','assignments.disable') or original.get('rolled_back_by'):
            raise HTTPException(409,'This action cannot be rolled back')
        changes=[]
        for change in original['changes']:
            if change['collection']!='vpn_infra_assignments':
                raise HTTPException(409,'Only assignment actions can be rolled back')
            current=await get_document(db,'vpn_infra_assignments',change['id'],session)
            if current!=change['after']:
                raise HTTPException(409,'Assignment changed since this action; rollback is unsafe')
            restored=copy.deepcopy(change['before'] or current)
            if not change['before']:
                restored['enabled']=False
            elif restored.get('enabled'):
                await validate_assignment_route(db,restored,session)
            restored['revision']=current['revision']+1
            restored['updated_at']=utcnow().isoformat()
            result=await db.vpn_infra_assignments.update_one({'id':current['id'],'revision':current['revision']},
                                                           {'$set':restored},session=session)
            if result.matched_count!=1:
                raise HTTPException(409,'Assignment revision conflict')
            changes.append({'collection':'vpn_infra_assignments','id':current['id'],'before':current,'after':restored})
        new_id=await record(db,admin,'assignments.rollback',changes,session,rollback_of=audit_id)
        await db.vpn_infra_audit.update_one({'id':audit_id},{'$set':{'rolled_back_by':new_id}},session=session)
        return {'audit_id':new_id,'restored':len(changes)}
    return await transaction(db,revert)

async def disable(db, admin, identity, expected_revision):
    async def commit(session):
        await require_writer(db,admin,session)
        before=await get_document(db,'vpn_infra_assignments',identity,session)
        if before['revision']!=expected_revision:
            raise HTTPException(409,'Assignment revision conflict')
        after={**before,'enabled':False,'revision':before['revision']+1,'updated_at':utcnow().isoformat()}
        await db.vpn_infra_assignments.update_one({'id':identity,'revision':expected_revision},{'$set':after},session=session)
        audit_id=await record(db,admin,'assignments.disable',
            [{'collection':'vpn_infra_assignments','id':identity,'before':before,'after':after}],session)
        return {**public(after),'audit_id':audit_id}
    return await transaction(db,commit)
