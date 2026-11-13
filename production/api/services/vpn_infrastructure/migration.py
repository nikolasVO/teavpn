"""Additive/idempotent migration. Run explicitly, never from a user request handler.

    cd production && PYTHONPATH=api python -m services.vpn_infrastructure.migration

MongoDB replica-set transactions are required, as for the existing billing code.
No legacy users, credentials, servers, subscriptions or profiles are modified.
"""
from datetime import datetime, timezone

MIGRATION_ID='20261109_vpn_infrastructure_v1'

async def migrate(db):
    names=('servers','routes','assignments','groups','audit','previews','control','readiness','credentials','health','connection_state','events','diagnostics','secrets','usage')
    for suffix in names:
        await getattr(db,'vpn_infra_'+suffix).create_index('id',unique=True,sparse=True)
    await db.vpn_infra_assignments.create_index(
        [('scope',1),('target_id',1),('exit_country',1),('client_type',1)],unique=True)
    await db.vpn_infra_assignments.create_index([('exit_country',1),('enabled',1)])
    await db.vpn_infra_groups.create_index('user_ids')
    await db.vpn_infra_routes.create_index([('exit_country',1),('status',1)])
    await db.vpn_infra_audit.create_index([('created_at',-1),('id',1)])
    await db.vpn_infra_previews.create_index('purge_at',expireAfterSeconds=0)
    await db.vpn_infra_readiness.create_index([('route_id',1),('config_digest',1)],unique=True)
    await db.vpn_infra_usage.create_index('expires_at',expireAfterSeconds=0)
    await db.vpn_infra_usage.create_index([('route_id',1),('issued_at',-1)])
    await db.vpn_infra_health.create_index([('scope',1),('target_id',1)],unique=True)
    await db.vpn_infra_credentials.create_index([('route_id',1),('profile_id',1),('config_digest',1)],unique=True)
    await db.vpn_infra_control.update_one({'id':'revision'},{'$setOnInsert':{'revision':0}},upsert=True)
    await db.vpn_infra_control.update_one({'id':MIGRATION_ID},{'$setOnInsert':{
        'applied_at':datetime.now(timezone.utc).isoformat(),'legacy_mutations':False}},upsert=True)
    return {'migration':MIGRATION_ID,'legacy_mutations':False}

async def main():
    from core.database import init_db,close_db
    db=await init_db()
    try:
        print(await migrate(db))
    finally:
        await close_db()

if __name__=='__main__':
    import asyncio
    asyncio.run(main())


# Name used by optional application startup; remains strictly additive.
ensure_indexes = migrate
