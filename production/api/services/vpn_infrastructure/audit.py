"""Atomic administrator audit records; stored snapshots never leave the service unredacted."""
import copy
import uuid
from datetime import datetime, timezone
from fastapi import HTTPException

SENSITIVE = {'secret_ref','private_key','password','token','preshared_key','ssh_password','ssh_key_encrypted'}

def utcnow():
    return datetime.now(timezone.utc)

def public(document):
    if isinstance(document, list):
        return [public(item) for item in document]
    if isinstance(document, dict):
        result = {key: public(value) for key,value in document.items() if key not in SENSITIVE and key != '_id'}
        if document.get('secret_ref'):
            result['secret_configured'] = True
        return result
    return copy.deepcopy(document)

async def require_writer(db, admin, session=None):
    if admin.get('role') != 'superadmin':
        raise HTTPException(403, 'Superadmin required')
    actor = await db.admins.find_one({'id':admin.get('sub'),'role':'superadmin'}, session=session)
    if not actor or actor.get('status','active') != 'active':
        raise HTTPException(403, 'Active superadmin required')
    if not await db.vpn_infra_control.find_one({'id':'20261109_vpn_infrastructure_v1'}, session=session):
        raise HTTPException(409, 'Run the additive VPN infrastructure migration first')
    # A shared document serializes registry edits and assignment validation in
    # Mongo transactions, preventing write-skew between independent collections.
    await db.vpn_infra_control.update_one({'id':'revision'}, {'$inc':{'revision':1}}, upsert=True, session=session)

async def record(db, admin, action, changes, session=None, rollback_of=None):
    row = {'id':str(uuid.uuid4()),'action':action,'actor_id':admin['sub'],
           'created_at':utcnow().isoformat(),'changes':copy.deepcopy(changes),'rollback_of':rollback_of}
    await db.vpn_infra_audit.insert_one(row, session=session)
    return row['id']
