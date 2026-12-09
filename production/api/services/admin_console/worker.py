"""Leased reconciliation and opt-in notifications, run by the existing leader."""
import asyncio
import logging
import uuid
from datetime import timedelta
from zoneinfo import ZoneInfo

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from services.node_control import control
from .common import audit, now, parse_date, pick

log = logging.getLogger(__name__)
SYSTEM = {'sub': 'admin-console-worker', 'role': 'system'}
DEFAULT_SETTINGS = {'enabled': True, 'expiry_days': 3, 'offline_minutes': 30,
                    'telegram_admin_id': None, 'customer_notifications': False}


async def sync_one(db):
    stamp = now()
    lease = str(uuid.uuid4())
    job = await db.admin_jobs.find_one_and_update({'kind': 'vpn_sync', 'next_at': {'$lte': stamp.isoformat()},
        '$or': [{'status': 'pending'}, {'status': 'running', 'lease_until': {'$lt': stamp.isoformat()}}]},
        {'$set': {'status': 'running', 'lease': lease, 'lease_until': (stamp + timedelta(minutes=15)).isoformat()},
         '$inc': {'attempts': 1}}, return_document=ReturnDocument.AFTER)
    if not job:
        return
    query = {'_id': job['_id'], 'lease': lease}
    try:
        receipt = await asyncio.to_thread(control, 'sync')
        ingress = set((receipt or {}).get('route_quorum', {}).get('ingress_ready', []))
        if not receipt or not (ingress or all(v.get('ready') for v in receipt.values())):
            raise RuntimeError('VPN nodes did not acknowledge the change')
        clients = await db.xray_clients.find({'id': {'$in': job['client_ids']}, 'admin_pending_job_id': job['_id']}).to_list(None)
        from services.billing import transaction
        async def activate(session):
            for client in clients:
                if client.get('status') != 'provisioning':
                    continue
                if ingress and not ingress.intersection(client.get('relay_ingress_ready', [])):
                    raise RuntimeError('Missing per-profile installation receipt')
                expiry = parse_date(client.get('expires_at'))
                if expiry and expiry <= now():
                    continue
                updated = await db.xray_clients.update_one({'id': client['id'], 'status': 'provisioning',
                    'admin_pending_job_id': job['_id']}, {'$set': {'status': 'active', 'ready_at': now().isoformat(), 'provisioning_state': 'ready'}}, session=session)
                if updated.modified_count:
                    order = await db.orders.find_one({'id': client.get('order_id')}, session=session) if client.get('order_id') else None
                    await db.certificates.update_one({'id': client['id']}, {'$set': {
                        'xray_client_id': client['id'], 'user_id': client.get('user_id'), 'order_id': client.get('order_id'),
                        'server_id': (order or {}).get('server_id'), 'protocol': 'vless', 'common_name': client.get('name'),
                        'name': client.get('name'), 'status': 'active', 'issued_at': client.get('created_at'),
                        'expires_at': client.get('expires_at'), 'is_real_certificate': True}}, upsert=True, session=session)
        await transaction(db, activate)
        # Controllers that publish active clients require this second pass.
        confirmed = await asyncio.to_thread(control, 'sync')
        if not confirmed or not ((confirmed.get('route_quorum') or {}).get('ingress_ready') or all(v.get('ready') for v in confirmed.values())):
            raise RuntimeError('Final VPN manifest was not acknowledged')
        async def finish(session):
            await db.xray_clients.update_many({'id': {'$in': job['client_ids']}, 'admin_pending_job_id': job['_id']},
                {'$unset': {'admin_pending_job_id': ''}}, session=session)
            await db.admin_jobs.update_one(query, {'$set': {'status': 'done', 'finished_at': now().isoformat()},
                '$unset': {'lease': '', 'lease_until': '', 'last_error': ''}}, session=session)
            await audit(db, SYSTEM, 'subscription.synchronized', 'subscription', job['subscription_id'],
                        {'job_id': job['_id']}, session=session, user_id=clients[0].get('user_id') if clients else None)
        await transaction(db, finish)
    except asyncio.CancelledError:
        raise
    except Exception as error:
        await db.admin_jobs.update_one(query, {'$set': {'status': 'pending', 'last_error': type(error).__name__,
            'last_error_at': now().isoformat(),
            'next_at': (now() + timedelta(seconds=min(900, 15 * 2 ** min(job['attempts'], 6)))).isoformat()},
            '$unset': {'lease': '', 'lease_until': ''}})
        log.warning('Admin VPN change will retry (%s)', type(error).__name__)


async def publish_grant_certificate(db, client_id):
    client = await db.xray_clients.find_one({'id': client_id, 'ownership': 'manual_admin_grant', 'status': 'active'})
    if not client or not client.get('admin_subscription_id') or not client.get('user_id'):
        return
    grant = await db.admin_grants.find_one({'_id': client['admin_subscription_id'], 'user_id': client['user_id'], 'client_ids': client_id})
    if not grant:
        return
    await db.certificates.update_one({'id': client_id}, {'$set': {
        'xray_client_id': client_id, 'user_id': client['user_id'], 'order_id': client['admin_subscription_id'],
        'protocol': 'vless', 'common_name': client.get('name'), 'name': client.get('name'), 'status': 'active',
        'issued_at': client.get('created_at'), 'expires_at': client.get('expires_at'), 'is_real_certificate': True},
        '$setOnInsert': {'auto_renew': False}}, upsert=True)


async def notice(db, identity, kind, title, *, user_id=None, entity_id=None, customer=False):
    await db.admin_notifications.update_one({'_id': identity}, {'$setOnInsert': {
        'id': identity, 'kind': kind, 'title': title, 'user_id': user_id, 'entity_id': entity_id,
        'created_at': now().isoformat(), 'status': 'open', 'read_by': [], 'delivery_status': 'pending',
        'customer_delivery': 'pending' if customer else 'disabled', 'attempts': 0}}, upsert=True)


async def generate_notifications(db, settings):
    from .subscriptions import list_groups
    groups = await list_groups(db, {'sub': SYSTEM['sub'], 'role': 'superadmin'}, limit=1)
    items = (await list_groups(db, {'sub': SYSTEM['sub'], 'role': 'superadmin'}, limit=groups['total'] or 1))['items']
    for group in items:
        expiry = parse_date(group.get('expires_at'))
        if group['status'] == 'active' and expiry and now() < expiry <= now() + timedelta(days=settings['expiry_days']):
            await notice(db, 'expiry:' + group['id'] + ':' + group['expires_at'], 'expiry',
                f"Подписка «{group['name']}» заканчивается {expiry.astimezone(ZoneInfo('Europe/Moscow')).strftime('%d.%m.%Y')}",
                user_id=group.get('user_id'), entity_id=group['id'], customer=settings['customer_notifications'])
    for agent in await db.router_fleet_agents.find({'kind': 'router', 'status': 'active'}).to_list(None):
        last = parse_date(agent.get('last_seen_at') or agent.get('created_at'))
        if last and last <= now() - timedelta(minutes=settings['offline_minutes']):
            await notice(db, 'offline:' + agent['id'] + ':' + last.isoformat(), 'router_offline',
                         'Роутер давно не выходил на связь: ' + agent.get('name', agent.get('router_id', agent['id'])),
                         user_id=agent.get('owner_user_id'), entity_id=agent.get('router_id'))
    for payment in await db.xhub_payments.find({'provider_status': {'$in': ['failed', 'amount_mismatch', 'refund_pending', 'create_rejected']}}).to_list(None):
        await notice(db, 'payment:' + str(payment['_id']) + ':' + payment['provider_status'], 'payment',
                     'Платёж требует внимания: ' + payment['provider_status'], user_id=payment.get('user_id'), entity_id=payment.get('order_id'))
    for sub in await db.xhub_subscriptions.find({'requires_attention': True}).to_list(None):
        await notice(db, 'renewal:' + str(sub['_id']) + ':' + str(sub.get('cycle', 0)) + ':' + str(sub.get('last_payment_status')),
                     'renewal', 'Проблема автопродления: ' + str(sub.get('last_payment_status') or 'требуется проверка'),
                     user_id=sub.get('user_id'), entity_id='retail:' + sub['order_id'], customer=settings['customer_notifications'])


async def observe_profiles(db):
    fields = 'status expires_at provisioning_state provisioning_attempts traffic_limit_gb'
    for client in await db.xray_clients.find({'is_service': {'$ne': True}}, {**{f: 1 for f in fields.split()}, 'id': 1, 'user_id': 1, 'order_id': 1, 'admin_subscription_id': 1}).to_list(None):
        if client.get('admin_subscription_id') and client.get('status') == 'active':
            await publish_grant_certificate(db, client['id'])
        snapshot = pick(client, fields)
        old = await db.admin_observations.find_one_and_update({'_id': client['id']}, {'$set': {'snapshot': snapshot}}, upsert=True)
        if old and old.get('snapshot') != snapshot:
            await audit(db, SYSTEM, 'profile.state_changed', 'subscription', client.get('admin_subscription_id') or client.get('order_id') or client['id'],
                        {'profile_id': client['id'], 'before': old['snapshot'], 'after': snapshot}, user_id=client.get('user_id'))


async def daily_snapshot(db):
    from .subscriptions import list_groups
    actor = {'sub': SYSTEM['sub'], 'role': 'superadmin'}
    size = (await list_groups(db, actor, limit=1))['total']
    groups = (await list_groups(db, actor, limit=size or 1))['items']
    users = sorted({g['user_id'] for g in groups if g.get('user_id') and g['status'] == 'active' and g['payment_status'] == 'confirmed'})
    day = now().astimezone(ZoneInfo('Europe/Moscow')).date().isoformat()
    # One immutable observation per day; reports describe these observations,
    # not an invented reconstruction of pre-installation historical churn.
    await db.admin_daily_snapshots.update_one({'_id': day}, {'$setOnInsert': {'date': day,
        'observed_at': now().isoformat(), 'active_paid_customers': users, 'active_paid_count': len(users)}}, upsert=True)


async def deliver_one(db, settings):
    from services.commerce_telegram import bot_call
    if not settings.get('telegram_admin_id') and not settings.get('customer_notifications'):
        return
    stamp = now()
    row = await db.admin_notifications.find_one_and_update({'next_delivery_at': {'$not': {'$gt': stamp.isoformat()}},
        '$and': [{'$or': [{'delivery_status': 'pending'}, {'customer_delivery': 'pending'}]},
                 {'$or': [{'delivery_lease_until': {'$exists': False}}, {'delivery_lease_until': {'$lt': stamp.isoformat()}}]}]},
        {'$set': {'delivery_lease_until': (stamp + timedelta(minutes=2)).isoformat()}, '$inc': {'attempts': 1}}, return_document=ReturnDocument.AFTER)
    if not row:
        return
    try:
        if settings.get('telegram_admin_id') and row.get('delivery_status') == 'pending':
            await bot_call('sendMessage', {'chat_id': settings['telegram_admin_id'], 'text': 'TeaVPN · ' + row['title']})
            await db.admin_notifications.update_one({'_id': row['_id']}, {'$set': {'delivery_status': 'sent'}})
        if settings.get('customer_notifications') and row.get('customer_delivery') == 'pending':
            user = await db.users.find_one({'id': row.get('user_id'), 'status': {'$ne': 'disabled'}})
            telegram_id = (user or {}).get('telegram_id')
            if telegram_id and str(telegram_id).isdigit():
                await bot_call('sendMessage', {'chat_id': str(telegram_id), 'text': 'TeaVPN · ' + row['title']})
                state = 'sent'
            else:
                state = 'unavailable'
            await db.admin_notifications.update_one({'_id': row['_id']}, {'$set': {'customer_delivery': state}})
        await db.admin_notifications.update_one({'_id': row['_id']}, {'$unset': {'delivery_lease_until': '', 'last_error': ''},
            '$set': {'next_delivery_at': (stamp + timedelta(hours=1)).isoformat()}})
    except asyncio.CancelledError:
        raise
    except Exception as error:
        await db.admin_notifications.update_one({'_id': row['_id']}, {'$set': {'last_error': type(error).__name__,
            'next_delivery_at': (stamp + timedelta(minutes=min(60, 2 ** min(row['attempts'], 6)))).isoformat()},
            '$unset': {'delivery_lease_until': ''}})


async def tick(db):
    await sync_one(db)
    stamp = now()
    try:
        lock = await db.admin_runtime.find_one_and_update({'_id': 'notifications', '$or': [
            {'next_at': {'$exists': False}}, {'next_at': {'$lte': stamp.isoformat()}}]},
            {'$set': {'next_at': (stamp + timedelta(minutes=1)).isoformat()}}, upsert=True, return_document=ReturnDocument.AFTER)
    except DuplicateKeyError:
        return
    if not lock:
        return
    settings = {**DEFAULT_SETTINGS, **(await db.admin_settings.find_one({'_id': 'notifications'}) or {})}
    await observe_profiles(db)
    await daily_snapshot(db)
    if settings['enabled']:
        await generate_notifications(db, settings)
        await deliver_one(db, settings)


async def worker(db):
    while True:
        try:
            await tick(db)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            log.warning('Administration worker will retry (%s)', type(error).__name__)
        await asyncio.sleep(5)
