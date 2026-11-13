"""Administrative routing invariants using an atomic transactional database double."""
import asyncio
import copy
import json
from datetime import timedelta
from types import SimpleNamespace
import httpx
import pytest
from fastapi import FastAPI,HTTPException
from pydantic import ValidationError
from core import dependencies
from services.vpn_infrastructure import admin_service,assignments,audit,migration,registry
from services.vpn_infrastructure.models import AssignmentPreviewInput,RouteInput,ServerInput
from test_router_fleet import Collection as BaseCollection,ADMIN,SUPPORT

class Collection(BaseCollection):
    def find(self,query,projection=None,**kwargs):
        return super().find(query,**kwargs)

class Database:
    def __init__(self):
        self.lock=asyncio.Lock()
        for name in ('admins','users','plans','router_devices','mobile_sessions','xray_clients'):
            setattr(self,name,Collection(('id',)))
        for name in ('servers','routes','assignments','groups','audit','previews','control','readiness','credentials',
                     'health','connection_state','events','diagnostics','secrets','usage'):
            setattr(self,'vpn_infra_'+name,Collection(('id',)))

@pytest.fixture
def database(monkeypatch):
    db=Database()
    db.admins.documents.extend([{'id':ADMIN['sub'],'role':'superadmin','status':'active'},
                               {'id':SUPPORT['sub'],'role':'support','status':'active'}])
    db.vpn_infra_control.documents.append({'id':migration.MIGRATION_ID})
    db.users.documents.extend([{'id':'alice'},{'id':'bob'}])
    db.plans.documents.append({'id':'paid'})
    db.mobile_sessions.documents.extend([{'id':'phone','user_id':'alice','platform':'android','status':'active'},
                                        {'id':'tablet','user_id':'alice','platform':'android','status':'active'}])
    async def transaction(database,operation):
        async with database.lock:
            snapshot={key:copy.deepcopy(value.documents) for key,value in vars(database).items() if isinstance(value,Collection)}
            try:
                return await operation(None)
            except BaseException:
                for key,value in snapshot.items():
                    getattr(database,key).documents=value
                raise
    for module in (registry,assignments,admin_service):
        monkeypatch.setattr(module,'transaction',transaction)
    monkeypatch.setattr(dependencies,'_db',db)
    return db

def node(country='DE',**changes):
    return ServerInput.model_validate({'name':country,'country_code':country,'roles':['entry','exit'],
        'protocols':['vless_xhttp_tls'],'endpoints':[{'protocol':'vless_xhttp_tls','host':'vpn.example.org',
            'server_name':'vpn.example.org','secret_ref':'vault:encrypted-secret'}],**changes}).model_dump()

async def route(db,country='DE',**changes):
    server=await registry.save(db,ADMIN,'vpn_infra_servers',node(country))
    body=RouteInput.model_validate({'name':country+' Direct','kind':'direct','entry_node_id':server['id'],
        'exit_node_id':server['id'],'entry_protocol':'vless_xhttp_tls','exit_country':country,'status':'active',**changes}).model_dump()
    return await registry.save(db,ADMIN,'vpn_infra_routes',body)

def request(route_id,scope='user',ids=None,**changes):
    return AssignmentPreviewInput.model_validate({'selector':{'scope':scope,'target_ids':ids or ['alice']},
        'route_id':route_id,'exit_country':'DE',**changes}).model_dump()

@pytest.mark.asyncio
async def test_support_read_only_and_plain_user_denied_admin_api(database):
    from routes.vpn_infrastructure import router
    app=FastAPI();app.include_router(router)
    transport=httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport,base_url='https://test') as client:
        for role,status in [('user',403),('support',200),('superadmin',200)]:
            identity='ordinary' if role=='user' else (ADMIN['sub'] if role=='superadmin' else SUPPORT['sub'])
            headers={'Authorization':'Bearer '+dependencies.create_jwt_token(identity,role=role)}
            response=await client.get('/admin/vpn-infrastructure/capabilities',headers=headers)
            assert response.status_code==status
            if status==200:
                assert response.json()['permissions']['write']==(role=='superadmin')
            response=await client.post('/admin/vpn-infrastructure/servers',headers=headers,json=node())
            assert response.status_code==(200 if role=='superadmin' else 403)
        headers={'Authorization':'Bearer '+dependencies.create_jwt_token(ADMIN['sub'],role='superadmin')}
        response=await client.get('/admin/vpn-infrastructure/servers?limit=100000',headers=headers)
        assert response.status_code==422
        malicious=node();malicious['private_key']='not-a-reference'
        assert (await client.post('/admin/vpn-infrastructure/servers',headers=headers,json=malicious)).status_code==422

@pytest.mark.asyncio
async def test_secrets_redacted_in_api_and_audit_but_preserved_on_edit(database):
    created=await registry.save(database,ADMIN,'vpn_infra_servers',node())
    assert 'encrypted-secret' not in json.dumps(created)
    rows=await admin_service.list_objects(database,'audit')
    assert 'encrypted-secret' not in json.dumps(rows)
    changed=node();changed['endpoints'][0]['secret_ref']=None
    await registry.save(database,ADMIN,'vpn_infra_servers',changed,created['id'],1)
    assert database.vpn_infra_servers.documents[0]['endpoints'][0]['secret_ref']=='vault:encrypted-secret'

@pytest.mark.asyncio
async def test_route_country_protocol_validation_and_revision_conflict(database):
    direct=await route(database)
    original=await registry.get_document(database,'vpn_infra_routes',direct['id'])
    invalid={**original,'exit_country':'NL'}
    with pytest.raises(HTTPException,match='country'):
        await registry.validate_route(database,invalid,direct['id'])
    with pytest.raises(HTTPException,match='protocol'):
        await registry.validate_route(database,{**original,'entry_protocol':'vless_reality'},direct['id'])
    with pytest.raises(HTTPException) as failure:
        await registry.save(database,ADMIN,'vpn_infra_routes',original,direct['id'],99)
    assert failure.value.status_code==409
    assert database.vpn_infra_routes.documents[0]['revision']==1

@pytest.mark.asyncio
async def test_relay_requires_fixed_foreign_country_and_operator_verification(database):
    ru=await registry.save(database,ADMIN,'vpn_infra_servers',node('RU',roles=['entry','relay']))
    de=await registry.save(database,ADMIN,'vpn_infra_servers',node())
    relay=RouteInput.model_validate({'name':'RU-DE','kind':'ru_relay','entry_node_id':ru['id'],'exit_node_id':de['id'],
        'entry_protocol':'vless_xhttp_tls','transit_protocol':'vless_xhttp_tls','exit_country':'DE','status':'test'}).model_dump()
    created=await registry.save(database,ADMIN,'vpn_infra_routes',relay)
    with pytest.raises(HTTPException) as failure:
        await registry.save(database,ADMIN,'vpn_infra_routes',{**relay,'status':'active'},created['id'],1)
    assert failure.value.status_code==409
    digest=await registry.route_digest(database,created)
    await database.vpn_infra_readiness.insert_one({'route_id':created['id'],'config_digest':digest,'status':'verified',
        'supported_clients':['android','openwrt'],'verified_at':audit.utcnow().isoformat(),
        'expires_at':(audit.utcnow()+timedelta(days=1)).isoformat()})
    ready=await registry.save(database,ADMIN,'vpn_infra_routes',{**relay,'status':'active'},created['id'],1)
    assert ready['status']=='active'
    await registry.save(database,ADMIN,'vpn_infra_servers',node('RU',roles=['entry','relay'],provider='new'),ru['id'],1)
    with pytest.raises(HTTPException) as stale:
        await registry.validate_route(database,ready,ready['id'])
    assert stale.value.status_code==409

@pytest.mark.asyncio
async def test_cycles_country_and_client_engine_fallback_rejected(database):
    first=await route(database)
    second=await route(database,fallback_route_ids=[first['id']],auto_failover=True)
    data={key:first[key] for key in RouteInput.model_fields}
    with pytest.raises(HTTPException,match='cycle'):
        await registry.save(database,ADMIN,'vpn_infra_routes',{**data,'fallback_route_ids':[second['id']]},first['id'],1)
    nl=await route(database,'NL')
    with pytest.raises(HTTPException,match='country'):
        await registry.save(database,ADMIN,'vpn_infra_routes',{**data,'fallback_route_ids':[nl['id']]},first['id'],1)

@pytest.mark.asyncio
async def test_bulk_preview_is_non_applying_concurrency_conflict_and_safe_rollback(database):
    direct=await route(database)
    preview=await assignments.preview(database,ADMIN,request(direct['id'],ids=['alice','bob']))
    assert preview['count']==2 and not database.vpn_infra_assignments.documents
    first,second=await asyncio.gather(assignments.apply(database,ADMIN,preview['preview_id']),
        assignments.apply(database,ADMIN,preview['preview_id']),return_exceptions=True)
    assert isinstance(first,dict) and isinstance(second,HTTPException) and second.status_code==409
    assert first['applied']==2
    restored=await assignments.rollback(database,ADMIN,first['audit_id'])
    assert restored['restored']==2 and all(not row['enabled'] for row in database.vpn_infra_assignments.documents)
    with pytest.raises(HTTPException):
        await assignments.rollback(database,ADMIN,first['audit_id'])
    fresh=await assignments.preview(database,ADMIN,request(direct['id']))
    applied=await assignments.apply(database,ADMIN,fresh['preview_id'])
    later=await assignments.preview(database,ADMIN,request(direct['id']))
    await assignments.apply(database,ADMIN,later['preview_id'])
    with pytest.raises(HTTPException) as unsafe:
        await assignments.rollback(database,ADMIN,applied['audit_id'])
    assert unsafe.value.status_code==409

@pytest.mark.asyncio
async def test_changed_route_and_changed_assignment_invalidate_preview(database):
    direct=await route(database)
    first=await assignments.preview(database,ADMIN,request(direct['id']))
    second=await assignments.preview(database,ADMIN,request(direct['id']))
    await assignments.apply(database,ADMIN,first['preview_id'])
    with pytest.raises(HTTPException,match='Assignment changed'):
        await assignments.apply(database,ADMIN,second['preview_id'])
    third=await assignments.preview(database,ADMIN,request(direct['id']))
    body={key:direct[key] for key in RouteInput.model_fields};body['name']='renamed'
    await registry.save(database,ADMIN,'vpn_infra_routes',body,direct['id'],1)
    with pytest.raises(HTTPException,match='Route changed'):
        await assignments.apply(database,ADMIN,third['preview_id'])

@pytest.mark.asyncio
async def test_device_type_batch_and_country_scopes(database):
    direct=await route(database)
    body=request(direct['id'],scope='device',ids=['phone']);body['selector']['device_type']='android'
    preview=await assignments.preview(database,ADMIN,body)
    assert preview['changes'][0]['after']['client_type']=='android'
    await assignments.apply(database,ADMIN,preview['preview_id'])
    assert database.vpn_infra_assignments.documents[0]['target_id']=='phone'
    assert database.vpn_infra_assignments.documents[0]['exit_country']=='DE'
    assert database.mobile_sessions.documents[1]['id']=='tablet'

@pytest.mark.asyncio
async def test_additive_migration_idempotent_and_legacy_untouched(database):
    original=copy.deepcopy(database.users.documents)
    await migration.migrate(database);await migration.migrate(database)
    assert database.users.documents==original
    assert len([row for row in database.vpn_infra_control.documents if row['id']==migration.MIGRATION_ID])==1
    assert not database.vpn_infra_assignments.documents

@pytest.mark.asyncio
async def test_group_membership_edit_invalidates_preview_and_all_mutations_bump_guard(database):
    direct=await route(database)
    group=await registry.save(database,ADMIN,'vpn_infra_groups',{'name':'Test group','user_ids':['alice']})
    preview=await assignments.preview(database,ADMIN,request(direct['id'],scope='group',ids=[group['id']]))
    before=next(row for row in database.vpn_infra_control.documents if row['id']=='revision')['revision']
    await registry.save(database,ADMIN,'vpn_infra_groups',{'name':'Test group','user_ids':['alice','bob']},group['id'],1)
    assert next(row for row in database.vpn_infra_control.documents if row['id']=='revision')['revision']==before+1
    with pytest.raises(HTTPException,match='membership changed'):
        await assignments.apply(database,ADMIN,preview['preview_id'])

@pytest.mark.asyncio
async def test_server_maintenance_and_retirement_allowed_without_legacy_mutation(database):
    direct=await route(database)
    server=database.vpn_infra_servers.documents[0]
    original_users=copy.deepcopy(database.users.documents)
    body={key:server[key] for key in ServerInput.model_fields}
    maintenance=await registry.save(database,ADMIN,'vpn_infra_servers',{**body,'maintenance':True},server['id'],1)
    assert maintenance['maintenance'] is True
    with pytest.raises(HTTPException,match='maintenance'):
        await registry.validate_route(database,direct,direct['id'])
    retired=await registry.save(database,ADMIN,'vpn_infra_servers',{**body,'status':'retired'},server['id'],2)
    assert retired['status']=='retired' and database.users.documents==original_users

@pytest.mark.asyncio
async def test_template_cannot_relabel_ru_bridge_as_foreign_direct(database, legacy_canonical_template):
    body=node();body['endpoints']=[{'protocol':'vless_xhttp_tls','template_tag':'proxy-xhttp-ru1'}]
    with pytest.raises(HTTPException,match='country'):
        await registry.save(database,ADMIN,'vpn_infra_servers',body)

@pytest.mark.asyncio
async def test_awg_cannot_mix_client_engine_or_be_assigned_to_native_clients(database):
    import base64
    key=base64.b64encode(b'1'*32).decode()
    server=await registry.save(database,ADMIN,'vpn_infra_servers',node(protocols=['amneziawg_3_1'],
        endpoints=[{'protocol':'amneziawg_3_1','host':'vpn.example.org','port':51820,'public_key':key,
                    'awg_version':'3.1','secret_ref':'vault:awg-params'}]))
    body=RouteInput.model_validate({'name':'AWG','kind':'direct','entry_node_id':server['id'],'exit_node_id':server['id'],
        'entry_protocol':'amneziawg_3_1','exit_country':'DE','status':'test'}).model_dump()
    created=await registry.save(database,ADMIN,'vpn_infra_routes',body)
    await database.vpn_infra_readiness.insert_one({'route_id':created['id'],
        'config_digest':await registry.route_digest(database,created),'status':'verified','supported_clients':['third_party'],
        'verified_at':audit.utcnow().isoformat(),'expires_at':(audit.utcnow()+timedelta(days=1)).isoformat()})
    active=await registry.save(database,ADMIN,'vpn_infra_routes',{**body,'status':'active'},created['id'],1)
    for client_type in (None,'android','ios','openwrt'):
        with pytest.raises(HTTPException) as unsupported:
            await assignments.preview(database,ADMIN,request(active['id'],client_type=client_type))
        assert unsupported.value.status_code==422
    approved=await assignments.preview(database,ADMIN,request(active['id'],client_type='third_party'))
    assert approved['count']==1
    direct=await route(database)
    with pytest.raises(HTTPException,match='client engine'):
        await registry.save(database,ADMIN,'vpn_infra_routes',{**body,'fallback_route_ids':[direct['id']]},active['id'],2)

@pytest.mark.asyncio
async def test_consented_network_report_is_unverified_and_has_no_identity_or_ip(database):
    direct=await route(database)
    result=await admin_service.diagnostic_result(database,ADMIN,{'route_id':direct['id'],'operator_asn':12345,
        'network_type':'cellular','consent':True,'stages':{'tcp':{'status':'ok','rtt_ms':15},'tls':{'status':'error','rtt_ms':None}}})
    assert result['source']=='client_report' and result['status']=='unverified'
    assert 'user_id' not in result and 'actor_id' not in result and 'ip' not in result
    with pytest.raises(HTTPException):
        await admin_service.diagnostic_result(database,ADMIN,{'route_id':direct['id'],'network_type':'unknown',
            'consent':False,'stages':{'dns':{'status':'error'}}})
    assert len(database.vpn_infra_diagnostics.documents)==1


@pytest.mark.asyncio
async def test_missing_migration_blocks_unindexed_mutations_and_errors_no_store(database):
    from routes.vpn_infrastructure import router
    database.vpn_infra_control.documents.clear()
    app=FastAPI();app.include_router(router)
    headers={'Authorization':'Bearer '+dependencies.create_jwt_token(ADMIN['sub'],role='superadmin')}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='https://test') as client:
        result=await client.post('/admin/vpn-infrastructure/servers',headers=headers,json=node())
        assert result.status_code==409 and result.headers['Cache-Control']=='no-store'
        assert not database.vpn_infra_servers.documents
        invalid=await client.post('/admin/vpn-infrastructure/servers',headers=headers,json={'password':'forbidden'})
        assert invalid.status_code==422 and invalid.headers['Cache-Control']=='no-store'

@pytest.mark.asyncio
async def test_device_assignment_cannot_hide_incompatible_platform_filter(database):
    direct=await route(database)
    with pytest.raises(HTTPException,match='platform'):
        await assignments.preview(database,ADMIN,request(direct['id'],scope='device',ids=['phone'],client_type='third_party'))
    with pytest.raises(ValidationError,match='device type'):
        AssignmentPreviewInput.model_validate({'selector':{'scope':'device','target_ids':['phone'],'device_type':'android'},
            'exit_country':'DE','route_id':direct['id'],'client_type':'openwrt'})

@pytest.mark.asyncio
async def test_managed_canonical_physical_snapshot_survives_unrelated_server_edit(database,monkeypatch,legacy_canonical_template):
    from services.vpn_infrastructure import protocols
    body=node();body['endpoints']=[{'protocol':'vless_xhttp_tls','template_tag':'proxy-xhttp-de'}]
    created=await registry.save(database,ADMIN,'vpn_infra_servers',body)
    pinned=created['canonical_template_digests']['vless_xhttp_tls']
    assert len(pinned)==64
    original=protocols._template_outbound
    def changed_template(tag):
        value=original(tag)
        value['settings']['vnext'][0]['address']='new-physical.example.org'
        return value
    monkeypatch.setattr(protocols,'_template_outbound',changed_template)
    current=registry.canonical_template_digest('vless_xhttp_tls',body['endpoints'][0])
    assert current!=pinned
    edited=await registry.save(database,ADMIN,'vpn_infra_servers',{**body,'maintenance':True},created['id'],1)
    assert edited['canonical_template_digests']['vless_xhttp_tls']==pinned
    new_server=await registry.save(database,ADMIN,'vpn_infra_servers',body)
    assert new_server['canonical_template_digests']['vless_xhttp_tls']==current
