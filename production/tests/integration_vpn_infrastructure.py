"""Opt-in integration checks against a disposable, loopback Mongo replica set.

No .env file is read. Requires TEAVPN_INFRA_TEST_URI with replicaSet and a
non-default loopback port, and TEAVPN_INFRA_TEST_DB=teavpn_infra_test_<unique>.
The database must not exist and is removed on exit. This checks real Mongo
transactions and HTTP API behavior; it does not claim a live VPN handshake.

    TEAVPN_INFRA_TEST_URI='mongodb://127.0.0.1:37019/?replicaSet=teavpn_infra_staging' \
    TEAVPN_INFRA_TEST_DB=teavpn_infra_test_example python tests/integration_vpn_infrastructure.py
"""
import asyncio
import base64
import copy
from datetime import datetime,timedelta,timezone
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs,urlparse
import uuid


def configuration():
    uri=os.environ.get('TEAVPN_INFRA_TEST_URI','')
    name=os.environ.get('TEAVPN_INFRA_TEST_DB','')
    parsed=urlparse(uri)
    if (parsed.scheme!='mongodb' or parsed.hostname not in {'127.0.0.1','localhost','::1'} or
            parsed.port in {None,27017} or parsed.username or parsed.password or
            ',' in parsed.netloc or not parse_qs(parsed.query).get('replicaSet')):
        raise RuntimeError('Explicit non-default loopback disposable replica-set URI is required')
    if not re.fullmatch(r'teavpn_infra_test_[a-zA-Z0-9_]{1,60}',name):
        raise RuntimeError('Disposable teavpn_infra_test_ database name is required')
    return uri,name


async def main():
    uri,name=configuration()
    # All configuration is synthetic and intentionally replaces any inherited
    # application credentials before application modules are imported.
    os.environ['JWT_SECRET']='infrastructure-staging-signing-key-only-'+uuid.uuid4().hex
    os.environ['TELEGRAM_BOT_TOKEN']='12345:synthetic-integration-token'
    os.environ['MONGO_URL']=uri
    os.environ['DB_NAME']=name
    os.environ['TEAVPN_TESTING']='1'
    os.environ['TEAVPN_ROUTING_POLICIES']='true'
    os.environ['VPN_INFRA_SECRET_KEY']=base64.b64encode(os.urandom(32)).decode()
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'api'))
    import httpx
    from fastapi import FastAPI,HTTPException
    from motor.motor_asyncio import AsyncIOMotorClient
    from core import dependencies
    from routes.vpn_infrastructure import router
    from services.subscriptions import build_config,subscription_response
    from services.vpn_infrastructure import migration,registry,resolver,secrets

    client=AsyncIOMotorClient(uri,serverSelectionTimeoutMS=5000)
    if name in await client.list_database_names():
        client.close()
        raise RuntimeError('Refusing to use an existing database')
    db=client[name]
    dependencies.set_database(db)
    checks=[]
    app=FastAPI();app.include_router(router)
    headers={role:{'Authorization':'Bearer '+dependencies.create_jwt_token(role,role=role)}
             for role in ('superadmin','support','user')}
    transport=httpx.ASGITransport(app=app)
    try:
        hello=await client.admin.command('hello')
        assert hello.get('setName') and hello.get('isWritablePrimary')
        for role in ('superadmin','support'):
            await db.admins.insert_one({'id':role,'role':role,'status':'active'})
        for identity in ('alice','bob'):
            await db.users.insert_one({'id':identity,'status':'active','balance_minor':100,'balance_currency':'USD'})
        await db.plans.insert_one({'id':'paid-plan','name':'Synthetic plan'})
        await db.orders.insert_one({'id':'paid','user_id':'alice','plan_id':'paid-plan','status':'delivered',
            'settled_at':datetime.now(timezone.utc).isoformat()})
        await db.mobile_sessions.insert_one({'id':'phone','user_id':'alice','platform':'android','status':'active'})
        await db.router_devices.insert_one({'id':'router','user_id':'alice','status':'active'})
        profile={'id':'slot','user_id':'alice','uuid':str(uuid.uuid4()),'order_id':'paid','status':'active',
                 'sub_token':'synthetic-'+uuid.uuid4().hex,'ownership':'purchase'}
        await db.xray_clients.insert_one(copy.deepcopy(profile))
        legacy_collections=('users','plans','orders','mobile_sessions','router_devices','xray_clients','servers')
        baseline={key:await db[key].find({},{'_id':0}).to_list(100) for key in legacy_collections}
        await migration.migrate(db)
        await migration.migrate(db)
        assert await db.vpn_infra_control.count_documents({'id':migration.MIGRATION_ID})==1
        indexes=await db.vpn_infra_assignments.index_information()
        assert any(index.get('unique') and len(index.get('key',[]))==4 for index in indexes.values())
        receipt_indexes=await db.vpn_infra_readiness.index_information()
        assert any(index.get('unique') and index.get('key')==[('route_id',1),('config_digest',1)] for index in receipt_indexes.values())
        checks.append('real_additive_migration_is_idempotent_and_unique_indexes_exist')
        assert await resolver.resolve(db,profile,'DE',device_id='phone',client_type='android') is None
        legacy=build_config(profile)
        response=await subscription_response(db,profile['sub_token'],'json')
        assert json.loads(response.body)==legacy and legacy['routing']['balancers']
        checks.append('unassigned_subscription_and_legacy_balancer_unchanged')

        async with httpx.AsyncClient(transport=transport,base_url='https://isolated.test') as api:
            async def request(method,path,body=None,role='superadmin',expected=200):
                response=await api.request(method,'/admin/vpn-infrastructure'+path,json=body,headers=headers[role])
                assert response.status_code==expected,(method,path,response.status_code,response.text)
                assert response.headers['cache-control']=='no-store'
                return response.json()
            await request('GET','/capabilities',role='support')
            await request('GET','/capabilities',role='user',expected=403)
            invalid={'name':'not allowed'}
            await request('POST','/groups',{'name':'x','user_ids':[]},role='support',expected=403)
            checks.append('real_http_admin_rbac_and_no_store')

            async def server(country,tag,roles):
                return await request('POST','/servers',{'name':country+' test','country_code':country,'roles':roles,
                    'protocols':['vless_xhttp_tls'],'endpoints':[{'protocol':'vless_xhttp_tls','template_tag':tag}]})
            de=await server('DE','proxy-xhttp-de',['entry','exit'])
            ru=await server('RU','proxy-xhttp-ru1',['entry','relay'])
            async def direct(name):
                return await request('POST','/routes',{'name':name,'kind':'direct','entry_node_id':de['id'],
                    'exit_node_id':de['id'],'entry_protocol':'vless_xhttp_tls','exit_country':'DE','status':'active'})
            primary=await direct('DE Direct')
            alternate=await direct('DE Device')
            async def assignment(route,scope='user',ids=None):
                preview=await request('POST','/assignments/preview',{'selector':{'scope':scope,'target_ids':ids or ['alice']},
                    'exit_country':'DE','route_id':route['id']})
                return preview,await request('POST','/assignments/apply',{'preview_id':preview['preview_id']})
            preview,applied=await assignment(primary)
            assert applied['applied']==1
            result=await resolver.resolve(db,profile,'DE',device_id='phone',client_type='android')
            assert result.route['id']==primary['id'] and result.entry['id']==result.exit['id']==de['id']
            await assignment(alternate,'device',['router'])
            result=await resolver.resolve(db,profile,'DE',device_id='router',client_type='openwrt')
            assert result.route['id']==alternate['id']
            result=await resolver.resolve(db,profile,'DE',device_id='phone',client_type='android')
            assert result.route['id']==primary['id']
            bob={**profile,'id':'bob-slot','user_id':'bob'}
            assert await resolver.resolve(db,bob,'DE',device_id='bob-phone',client_type='android') is None
            checks.append('real_http_assignments_and_server_owned_device_user_precedence')

            stale=await request('POST','/assignments/preview',{'selector':{'scope':'user','target_ids':['alice']},
                'exit_country':'DE','route_id':alternate['id']})
            _,latest=await assignment(alternate)
            await request('POST','/assignments/apply',{'preview_id':stale['preview_id']},expected=409)
            await request('POST','/assignments/rollback',{'audit_id':latest['audit_id']})
            assert (await resolver.resolve(db,profile,'DE',device_id='phone',client_type='android')).route['id']==primary['id']
            checks.append('real_transaction_preview_conflict_and_cas_rollback')

            race_preview=await request('POST','/assignments/preview',{'selector':{'scope':'user','target_ids':['alice','bob']},
                'exit_country':'DE','route_id':primary['id']})
            race=await asyncio.gather(*(api.post('/admin/vpn-infrastructure/assignments/apply',
                json={'preview_id':race_preview['preview_id']},headers=headers['superadmin']) for _ in range(2)))
            assert sorted(response.status_code for response in race)==[200,409]
            assert await db.vpn_infra_assignments.count_documents({'scope':'user','exit_country':'DE','enabled':True})==2
            checks.append('real_concurrent_transaction_apply_commits_exactly_once')

            relay_body={'name':'RU fixed DE','kind':'ru_relay','entry_node_id':ru['id'],'exit_node_id':de['id'],
                        'entry_protocol':'vless_xhttp_tls','transit_protocol':'vless_xhttp_tls','exit_country':'DE','status':'test'}
            relay=await request('POST','/routes',relay_body)
            await request('PUT',f"/routes/{relay['id']}?expected_revision=1",{**relay_body,'status':'active'},expected=409)
            digest=await registry.route_digest(db,relay)
            expires=(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
            await db.vpn_infra_readiness.insert_one({'route_id':relay['id'],'config_digest':digest,'status':'verified',
                'supported_clients':['android','openwrt','third_party'],'verified_at':datetime.now(timezone.utc).isoformat(),
                'expires_at':expires})
            dedicated_uuid=str(uuid.uuid4())
            purpose=f"route:{relay['id']}:profile:slot:digest:{digest}"
            secret_ref=await secrets.put_secret(db,{'uuid':dedicated_uuid},purpose=purpose)
            await db.vpn_infra_credentials.insert_one({'route_id':relay['id'],'profile_id':'slot','config_digest':digest,
                'status':'verified','secret_ref':secret_ref,'expires_at':expires})
            stored=await db.vpn_infra_secrets.find_one({'id':secret_ref})
            assert dedicated_uuid not in json.dumps(stored,default=str)
            relay=await request('PUT',f"/routes/{relay['id']}?expected_revision=1",{**relay_body,'status':'active'})
            await assignment(relay)
            result=await resolver.resolve(db,profile,'DE',device_id='phone',client_type='android')
            assert result.entry['id']==ru['id'] and result.exit['id']==de['id']
            assert result.outbound['settings']['vnext'][0]['users'][0]['id']==dedicated_uuid
            checks.append('real_fixed_relay_requires_encrypted_dedicated_profile_and_fresh_operator_receipt')
            await db.vpn_infra_credentials.update_one({'route_id':relay['id'],'profile_id':'slot'},{'$set':{'status':'revoked'}})
            try:
                await resolver.resolve(db,profile,'DE',device_id='phone',client_type='android')
            except HTTPException as error:
                assert error.status_code==503
            else:
                raise AssertionError('Revoked dedicated credential was issued')
            checks.append('credential_revocation_fails_closed')

            await request('GET','/overview')
            before=await db.vpn_infra_routes.find_one({'id':primary['id']},{'_id':0})
            update={key:before[key] for key in ('name','kind','entry_node_id','exit_node_id','entry_protocol',
                'transit_protocol','exit_country','fallback_route_ids','auto_failover','status')}
            await request('PUT',f"/routes/{primary['id']}?expected_revision=999",update,expected=409)
            assert (await db.vpn_infra_routes.find_one({'id':primary['id']}))['revision']==before['revision']
            checks.append('real_http_registry_revision_conflict_is_atomic')
        for collection,rows in baseline.items():
            assert await db[collection].find({},{'_id':0}).to_list(100)==rows,collection
        checks.append('legacy_billing_accounts_devices_and_credentials_untouched')
        result={'kind':'disposable_mongodb_replica_set_integration','mongodb_version':(await client.admin.command('buildInfo'))['version'],
                'checks':checks,'passed':len(checks),'vpn_handshake_tested':False,'database_removed_on_exit':True}
    finally:
        await client.drop_database(name)
        client.close()
    print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':
    asyncio.run(main())
