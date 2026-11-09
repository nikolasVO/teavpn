"""Bounded, redacted administrative read models and diagnostic operations."""
from fastapi import HTTPException
from services.billing import transaction
from .audit import public, record, require_writer, utcnow
from .registry import get_document

COLLECTIONS={'servers':'vpn_infra_servers','routes':'vpn_infra_routes','assignments':'vpn_infra_assignments',
             'groups':'vpn_infra_groups','audit':'vpn_infra_audit'}

async def list_objects(db, resource, offset=0, limit=100, country=None):
    collection=getattr(db,COLLECTIONS[resource])
    query={}
    if country:
        query['country_code' if resource=='servers' else 'exit_country']=country
    rows=await collection.find(query,{'_id':0}).sort([('created_at',-1),('id',1)]).skip(offset).limit(limit).to_list(limit)
    return {'items':public(rows),'total':await collection.count_documents(query),'offset':offset,'limit':limit}

async def capabilities(admin):
    from .flags import routing_enabled
    from .protocols import PROTOCOLS
    protocols=[]
    if isinstance(PROTOCOLS,dict):
        for identity,details in PROTOCOLS.items():
            protocols.append({'id':identity,**(details if isinstance(details,dict) else {'name':str(details)})})
    else:
        protocols=PROTOCOLS
    return {'permissions':{'read':True,'write':admin.get('role')=='superadmin'},
            'feature_enabled':routing_enabled(),'legacy_default':True,'protocols':protocols,
            'client_types':['android','ios','openwrt','third_party'],
            'assignment_precedence':['device','user','group','plan','global'],
            'metrics_source':'server_observation','client_network_proof':False}

async def overview(db):
    from .flags import routing_enabled
    counts={name:await getattr(db,collection).count_documents({}) for name,collection in COLLECTIONS.items() if name!='audit'}
    assignments=await db.vpn_infra_assignments.find({'enabled':True},{'_id':0,'route_id':1}).limit(10001).to_list(10001)
    distribution={}
    for assignment in assignments[:10000]:
        identity=assignment['route_id']
        distribution[identity]=distribution.get(identity,0)+1
    from .health import summary
    measurements=await summary(db)
    return {'enabled':routing_enabled(),'counts':counts,'metrics':measurements,
            'distribution':[{'route_id':identity,'assignment_count':count} for identity,count in sorted(distribution.items())],
            'distribution_truncated':len(assignments)>10000,'distribution_unit':'assignment_rules',
            'client_metrics':None,'traffic_content_collected':False}

async def readiness(db, route_id):
    from .registry import route_digest
    route=await get_document(db,'vpn_infra_routes',route_id)
    digest=await route_digest(db,route)
    receipt=await db.vpn_infra_readiness.find_one({'route_id':route_id,'config_digest':digest,'status':'verified'}, {'_id':0})
    valid=bool(receipt and receipt.get('expires_at','')>utcnow().isoformat())
    return {'route_id':route_id,'config_digest':digest,'verified':valid,
            'supported_clients':receipt.get('supported_clients',[]) if valid else [],
            'verified_at':receipt.get('verified_at') if receipt else None,
            'expires_at':receipt.get('expires_at') if receipt else None}

async def diagnostics(db,admin,server_id,protocol):
    from .diagnostics import probe_server
    async def authorize(session):
        await require_writer(db,admin,session)
        server=await get_document(db,'vpn_infra_servers',server_id,session)
        if protocol not in server['protocols']:
            raise HTTPException(422,'Server does not support this protocol')
        await record(db,admin,'diagnostics.request',[],session)
        return server
    server=await transaction(db,authorize)
    result=await probe_server(server,protocol)
    await db.vpn_infra_diagnostics.insert_one(dict(result))
    return public(result)


async def diagnostic_result(db,admin,body):
    from .diagnostics import anonymous_network_report,DiagnosticError
    async def commit(session):
        await require_writer(db,admin,session)
        await get_document(db,'vpn_infra_routes',body['route_id'],session)
        payload={key:value for key,value in body.items() if key!='consent'}
        try:
            result=anonymous_network_report(payload,consent=body['consent'],allowed_route_ids={body['route_id']})
        except DiagnosticError as error:
            raise HTTPException(422,str(error)) from None
        await db.vpn_infra_diagnostics.insert_one(result,session=session)
        await record(db,admin,'diagnostics.result',[],session)
        return public(result)
    return await transaction(db,commit)
