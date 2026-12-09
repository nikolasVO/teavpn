"""Durable manual grants: HTTP acceptance and node installation are separate."""
import asyncio
import hashlib
import json
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from pymongo import IndexModel, ReturnDocument
from pymongo.errors import DuplicateKeyError

from services.node_control import control

log = logging.getLogger(__name__)


def utcnow():
    return datetime.now(timezone.utc)


async def ensure_indexes(db):
    # votingMembers waits forever when a voting replica is offline. IndexModel
    # keeps index options separate from the command's bounded majority quorum.
    await db.xray_clients.create_indexes([IndexModel('manual_request_key', unique=True,
        name='teavpn_manual_request_key', partialFilterExpression={'manual_request_key': {'$type': 'string'}})],
        commitQuorum='majority', maxTimeMS=10000)


async def enqueue(db, data, admin, request_id=None):
    if request_id is not None:
        try:
            if str(uuid.UUID(request_id)) != request_id:
                raise ValueError()
        except (ValueError, TypeError, AttributeError):
            raise HTTPException(422, 'Некорректный идентификатор выдачи') from None
    request_id = request_id or str(uuid.uuid4())
    key = admin['sub'] + ':' + request_id
    fingerprint = hashlib.sha256(json.dumps(data, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    await ensure_indexes(db)

    def same_request(existing):
        if existing.get('manual_request_fingerprint') != fingerprint:
            raise HTTPException(409, 'Этот запрос уже использован для другого профиля')
        if existing.get('status') in ('deleting', 'deleted'):
            raise HTTPException(410, 'Профиль удалён. Для новой выдачи создайте новый запрос.')
        return existing

    existing = await db.xray_clients.find_one({'manual_request_key': key}, {'_id': 0})
    if existing:
        return same_request(existing)
    now = utcnow()
    client = {'id': str(uuid.uuid4()), 'uuid': str(uuid.uuid4()), 'name': data['name'],
        'email': data.get('email'), 'telegram_id': data.get('telegram_id'), 'sub_token': secrets.token_hex(32),
        'status': 'provisioning', 'ownership': 'manual_admin_grant', 'created_by': admin['sub'],
        'traffic_limit_gb': data.get('traffic_limit_gb'), 'traffic_used_bytes': 0,
        'created_at': now.isoformat(), 'expires_at': (now + timedelta(days=data['expires_days'])).isoformat() if data.get('expires_days') else None,
        'request_id': request_id, 'manual_request_key': key, 'manual_request_fingerprint': fingerprint,
        'provisioning_state': 'pending', 'provisioning_attempts': 0, 'provisioning_next_at': now.isoformat()}
    try:
        await db.xray_clients.insert_one(client)
    except DuplicateKeyError:
        existing = await db.xray_clients.find_one({'manual_request_key': key}, {'_id': 0})
        if not existing:
            raise
        return same_request(existing)
    client.pop('_id', None)
    return client


async def retry_later(db, client, lease, error):
    delay = min(300, 15 * 2 ** min(5, max(0, client.get('provisioning_attempts', 1) - 1)))
    await db.xray_clients.update_one({'id': client['id'], 'status': 'provisioning', 'provisioning_lease': lease},
        {'$set': {'provisioning_state': 'retrying', 'provisioning_error': type(error).__name__,
                  'provisioning_next_at': (utcnow() + timedelta(seconds=delay)).isoformat()},
         '$inc': {'diagnostic_event_count': 1},
         '$push': {'diagnostic_events': {'$each': [{'at': utcnow().isoformat(), 'phase': 'provisioning',
                                                   'code': type(error).__name__}], '$slice': -200}},
         '$unset': {'provisioning_lease': '', 'provisioning_lease_until': ''}})


async def _claim_pending(db):
    """Claim a bounded batch once; a restart retains the grants and their leases."""
    now = utcnow()
    lease = uuid.uuid4().hex
    claimed = []
    query = {'ownership': 'manual_admin_grant', 'status': 'provisioning', '$and': [
        {'$or': [{'provisioning_next_at': {'$exists': False}}, {'provisioning_next_at': {'$lte': now.isoformat()}}]},
        {'$or': [{'provisioning_lease_until': {'$exists': False}}, {'provisioning_lease_until': {'$lte': now.isoformat()}}]}]}
    for _ in range(25):
        row = await db.xray_clients.find_one_and_update(query,
            {'$set': {'provisioning_lease': lease, 'provisioning_lease_until': (now + timedelta(minutes=10)).isoformat(),
                      'provisioning_state': 'running'}, '$inc': {'provisioning_attempts': 1}},
            return_document=ReturnDocument.AFTER)
        if not row:
            break
        if row.get('expires_at') and datetime.fromisoformat(row['expires_at'].replace('Z', '+00:00')) <= now:
            await db.xray_clients.update_one({'id': row['id'], 'status': 'provisioning', 'provisioning_lease': lease},
                {'$set': {'status': 'expired', 'provisioning_state': 'expired'},
                 '$unset': {'provisioning_lease': '', 'provisioning_lease_until': ''}})
        else:
            claimed.append(row)
    return lease, claimed


async def _finish_installation(db, lease, claimed, readiness, error):
    if not claimed:
        return
    ready = (readiness or {}).get('route_quorum', {}).get('ingress_ready', [])
    if error or not ready:
        error = error or RuntimeError('No ingress acknowledged the installation')
        for row in claimed:
            await retry_later(db, row, lease, error)
        log.warning('Manual profile installation deferred (%s)', type(error).__name__)
        return
    for row in claimed:
        current = await db.xray_clients.find_one({'id': row['id'], 'status': 'provisioning', 'provisioning_lease': lease})
        if not current:
            continue
        if current.get('expires_at') and datetime.fromisoformat(current['expires_at'].replace('Z', '+00:00')) <= utcnow():
            await db.xray_clients.update_one({'id': row['id'], 'status': 'provisioning', 'provisioning_lease': lease},
                {'$set': {'status': 'expired', 'provisioning_state': 'expired'},
                 '$unset': {'provisioning_lease': '', 'provisioning_lease_until': ''}})
            continue
        if not set(current.get('relay_ingress_ready', [])) & set(ready):
            await retry_later(db, row, lease, RuntimeError('Missing per-profile ingress receipt'))
            continue
        await db.xray_clients.update_one({'id': row['id'], 'status': 'provisioning', 'provisioning_lease': lease},
            {'$set': {'status': 'active', 'ready_at': utcnow().isoformat(), 'provisioning_state': 'ready'},
             '$unset': {'provisioning_lease': '', 'provisioning_lease_until': '', 'provisioning_error': '', 'provisioning_next_at': ''}})
        if row.get('admin_subscription_id'):
            from services.admin_console.worker import publish_grant_certificate
            await publish_grant_certificate(db, row['id'])


async def enqueue_deletion(db, client_id, admin):
    """Keep the idempotency tombstone; deny exports before touching any node."""
    scope = {'id': client_id, 'ownership': 'manual_admin_grant'}
    if admin['role'] == 'sales':
        scope['created_by'] = admin['sub']
    row = await db.xray_clients.find_one(scope, {'_id': 0})
    if not row:
        raise HTTPException(404, 'Профиль не найден')
    if row['status'] not in ('deleting', 'deleted'):
        from services.subscriptions import TEMPLATE
        from services.relay_routing import country_for_tag
        # Include every published ingress, even if installation was in flight
        # and had not yet written a per-profile receipt when Delete arrived.
        template = json.loads(TEMPLATE.read_text())
        targets = {o['tag'].split('-')[1].upper() for o in template['outbounds']
                   if country_for_tag(o.get('tag', ''))}
        targets = {'RU' if name == 'RU1' else name for name in targets}
        targets.update(row.get('relay_ingress_ready', []))
        if not targets:
            raise HTTPException(503, 'Не удалось определить серверы для отзыва доступа')
        now = utcnow().isoformat()
        await db.xray_clients.update_one({**scope, 'status': {'$nin': ['deleting', 'deleted']}},
            {'$set': {'status': 'deleting', 'deletion_state': 'pending', 'deletion_requested_at': now,
                      'deletion_requested_by': admin['sub'], 'deletion_targets': sorted(targets),
                      'deletion_next_at': now, 'deletion_attempts': 0}})
    return await db.xray_clients.find_one(scope, {'_id': 0})


async def _claim_deletions(db):
    now = utcnow()
    lease = uuid.uuid4().hex
    claimed = []
    query = {'ownership': 'manual_admin_grant', 'status': 'deleting', '$and': [
        {'$or': [{'deletion_next_at': {'$exists': False}}, {'deletion_next_at': {'$lte': now.isoformat()}}]},
        {'$or': [{'deletion_lease_until': {'$exists': False}}, {'deletion_lease_until': {'$lte': now.isoformat()}}]}]}
    for _ in range(25):
        row = await db.xray_clients.find_one_and_update(query,
            {'$set': {'deletion_lease': lease, 'deletion_lease_until': (now + timedelta(minutes=10)).isoformat(),
                      'deletion_state': 'running'}, '$inc': {'deletion_attempts': 1}},
            return_document=ReturnDocument.AFTER)
        if not row:
            break
        claimed.append(row)
    return lease, claimed


async def _finish_deletions(db, lease, claimed, receipt, error):
    ready = set((receipt or {}).get('route_quorum', {}).get('ingress_ready', []))
    error_name = type(error).__name__ if error else 'MissingIngressAcknowledgement'
    for row in claimed:
        scope = {'id': row['id'], 'status': 'deleting', 'deletion_lease': lease}
        targets = set(row.get('deletion_targets', []))
        if targets and targets <= ready:
            await db.xray_clients.update_one(scope,
                {'$set': {'status': 'deleted', 'deletion_state': 'done', 'deleted_at': utcnow().isoformat()},
                 '$unset': {'deletion_lease': '', 'deletion_lease_until': '', 'deletion_next_at': '',
                            'deletion_error': '', 'provisioning_lease': '', 'provisioning_lease_until': ''}})
        else:
            delay = min(300, 15 * 2 ** min(5, max(0, row.get('deletion_attempts', 1) - 1)))
            await db.xray_clients.update_one(scope,
                {'$set': {'deletion_state': 'retrying', 'deletion_error': error_name,
                          'deletion_next_at': (utcnow() + timedelta(seconds=delay)).isoformat()},
                 '$inc': {'diagnostic_event_count': 1},
                 '$push': {'diagnostic_events': {'$each': [{'at': utcnow().isoformat(), 'phase': 'deletion',
                                                           'code': error_name}], '$slice': -200}},
                 '$unset': {'deletion_lease': '', 'deletion_lease_until': ''}})


async def run_jobs(db, *, install=True, revoke=True):
    # Claim both kinds before the root snapshot. Creation must not wait behind
    # a separate fleet-wide deletion sync when the same manifest handles both.
    installation = await _claim_pending(db) if install else (None, [])
    deletion = await _claim_deletions(db) if revoke else (None, [])
    if not installation[1] and not deletion[1]:
        return False
    receipt, error = None, None
    try:
        receipt = await asyncio.to_thread(control, 'sync')
    except asyncio.CancelledError:
        # The root thread may still run. Retain leases until bounded expiry.
        raise
    except Exception as failure:
        error = failure
    await _finish_installation(db, *installation, receipt, error)
    await _finish_deletions(db, *deletion, receipt, error)
    return True


async def run_pending(db):
    return await run_jobs(db, revoke=False)


async def run_deletions(db):
    return await run_jobs(db, install=False)


async def worker(db):
    while True:
        try:
            await run_jobs(db)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            log.warning('Manual profile worker will retry (%s)', type(error).__name__)
        await asyncio.sleep(5)
