"""Audited, grouped access management using the existing durable VPN workers."""
import secrets
import uuid
from datetime import timedelta

from fastapi import HTTPException

from .access import allowed, require
from .common import audit, mutate, now, parse_date, pick

FIELDS = 'id name email user_id order_id admin_subscription_id ownership created_by created_at expires_at status traffic_limit_gb traffic_used_bytes provisioning_state provisioning_error provisioning_attempts ready_at admin_pending_job_id admin_device_disabled retail_entitlement_id retail_group_limit_bytes retail_group_used_bytes'


def group_id(client):
    return client.get('admin_subscription_id') or client.get('order_id') or client['id']


def scope(actor):
    query = {'status': {'$ne': 'deleted'}}
    if actor['role'] == 'sales':
        query.update(created_by=actor['sub'], ownership='manual_admin_grant')
    return query


async def clients_for(db, actor, identity, session=None):
    query = {**scope(actor), '$or': [{'admin_subscription_id': identity}, {'order_id': identity}, {'id': identity}]}
    clients = await db.xray_clients.find(query, session=session).sort([('created_at', 1), ('id', 1)]).to_list(None)
    if not clients:
        raise HTTPException(404, 'Подписка не найдена')
    actual = group_id(clients[0])
    return await db.xray_clients.find({**scope(actor), '$or': [{'admin_subscription_id': actual}, {'order_id': actual}, {'id': actual}]},
                                     session=session).sort([('created_at', 1), ('id', 1)]).to_list(None)


def public_group(clients, metadata=None, order=None, recurring=None):
    first = clients[0]
    effective = [c for c in clients if not c.get('admin_device_disabled')]
    expiries = [parse_date(c.get('expires_at')) for c in effective if c.get('expires_at')]
    expiry = min(expiries) if expiries and all(expiries) else None
    states = {c['status'] for c in effective}
    if not effective:
        state = 'disabled'
    elif states & {'refunded', 'deleting'}:
        state = 'refunded' if 'refunded' in states else 'deleting'
    elif expiry and expiry <= now():
        state = 'expired'
    elif 'provisioning' in states:
        state = 'provisioning'
    elif states == {'active'}:
        state = 'active'
    elif len(states) == 1:
        state = next(iter(states))
    else:
        state = 'mixed'
    metadata = metadata or {}
    source = 'manual' if first.get('ownership') == 'manual_admin_grant' else 'purchase'
    return {'id': group_id(first), 'name': metadata.get('name') or (order or {}).get('plan_name') or first.get('name', 'VPN'),
            'user_id': first.get('user_id'), 'status': state, 'source': source,
            'basis': metadata.get('basis', 'legacy_manual' if source == 'manual' else 'purchase'),
            'payment_status': 'confirmed' if (order or {}).get('settled_at') or metadata.get('payment_id') else 'free' if source == 'manual' else 'unknown',
            'created_at': first.get('created_at'), 'expires_at': expiry.isoformat() if expiry else None,
            'devices': len(effective), 'total_profiles': len(clients), 'traffic_limit_gb': metadata.get('traffic_limit_gb', first.get('traffic_limit_gb')),
            'traffic_used_bytes': sum(c.get('traffic_used_bytes', 0) for c in clients),
            'quota_scope': 'account' if first.get('retail_entitlement_id') else 'device',
            'group_limit_bytes': first.get('retail_group_limit_bytes'), 'group_used_bytes': first.get('retail_group_used_bytes'),
            'profiles': [pick(c, FIELDS) for c in clients],
            'recurring': pick(recurring or {}, 'status next_charge_at cancel_requested requires_attention last_payment_status'),
            'pending_jobs': list({c['admin_pending_job_id'] for c in clients if c.get('admin_pending_job_id')})}


async def list_groups(db, actor, *, user_id=None, status=None, search=None, offset=0, limit=50):
    query = scope(actor)
    if user_id:
        query['user_id'] = user_id
    groups = {}
    for client in await db.xray_clients.find(query, {**{f: 1 for f in FIELDS.split()}, '_id': 0}).sort('created_at', -1).to_list(None):
        groups.setdefault(group_id(client), []).append(client)
    ids = list(groups)
    metadata = {r['_id']: r for r in await db.admin_grants.find({'_id': {'$in': ids}}).to_list(None)}
    orders = {r['id']: r for r in await db.orders.find({'id': {'$in': ids}}, {'id': 1, 'plan_name': 1, 'settled_at': 1}).to_list(None)}
    commerce_ids = [i.removeprefix('retail:') for i in ids if i.startswith('retail:')]
    recurring = {r['order_id']: r for r in await db.xhub_subscriptions.find({'order_id': {'$in': commerce_ids}}).sort('created_at', 1).to_list(None)}
    items = [public_group(clients, metadata.get(identity), orders.get(identity), recurring.get(identity.removeprefix('retail:')))
             for identity, clients in groups.items()]
    if status:
        items = [r for r in items if r['status'] == status]
    if search:
        text = search.casefold()
        items = [r for r in items if text in ' '.join(str(r.get(f) or '') for f in ('id', 'name', 'user_id')).casefold()]
    return {'items': items[offset:offset + limit], 'total': len(items), 'offset': offset, 'limit': limit}


async def customer(db, actor, user_id, session=None):
    query = {'id': user_id}
    if actor['role'] == 'sales':
        query['created_by'] = actor['sub']
    row = await db.users.find_one(query, session=session)
    if not row:
        raise HTTPException(404, 'Клиент не найден')
    if row.get('canonical_user_id'):
        raise HTTPException(409, 'Выберите основной аккаунт клиента')
    return row


def new_client(identity, user_id, name, days, traffic, actor, index, total, **extra):
    timestamp = now().isoformat()
    cid = str(uuid.uuid4())
    return {'id': cid, 'uuid': str(uuid.uuid4()), 'sub_token': secrets.token_hex(32),
            'user_id': user_id, 'name': name if total == 1 else f'{name} · {index + 1}',
            'ownership': 'manual_admin_grant', 'created_by': actor['sub'], 'admin_subscription_id': identity,
            'created_at': timestamp, 'expires_at': (now() + timedelta(days=days)).isoformat(),
            'traffic_limit_gb': traffic, 'traffic_used_bytes': 0, 'status': 'provisioning',
            'request_id': str(uuid.uuid4()), 'manual_request_key': identity + ':' + str(index),
            'provisioning_state': 'pending', 'provisioning_attempts': 0, 'provisioning_next_at': timestamp, **extra}


async def create(db, actor, body, request_id):
    require(actor, 'subscriptions.create' if actor['role'] == 'sales' else 'subscriptions.write')
    values = body.model_dump()
    async def apply(session):
        user = await customer(db, actor, body.user_id, session)
        if user.get('status', 'active') != 'active':
            raise HTTPException(409, 'Аккаунт клиента отключён')
        terms = dict(values)
        if body.plan_id:
            plan = await db.plans.find_one({'id': body.plan_id, 'active': True}, session=session)
            if not plan:
                raise HTTPException(409, 'Тариф недоступен')
            terms.update(days=plan['duration_days'], devices=plan['devices_included'],
                         traffic_limit_gb=plan.get('traffic_limit_gb'), plan_snapshot=pick(plan, 'id name duration_days devices_included price currency traffic_limit_gb'))
        identity = str(uuid.uuid4())
        if body.payment_id:
            payment = await db.admin_money.find_one({'_id': body.payment_id, 'kind': 'sale', 'user_id': body.user_id,
                                                     'category': 'subscription'}, session=session)
            refunded = await db.admin_money.find_one({'original_id': body.payment_id, 'kind': 'refund'}, session=session)
            if not payment or payment.get('grant_id') or refunded:
                raise HTTPException(409, 'Оплата недоступна, уже использована или возвращена')
            result = await db.admin_money.update_one({'_id': body.payment_id, 'grant_id': {'$exists': False}},
                                                      {'$set': {'grant_id': identity}}, session=session)
            if not result.modified_count:
                raise HTTPException(409, 'Оплата уже использована')
        profile_ids = []
        for index in range(terms['devices']):
            client = new_client(identity, body.user_id, body.name, terms['days'], terms['traffic_limit_gb'], actor, index, terms['devices'])
            await db.xray_clients.insert_one(client, session=session)
            profile_ids.append(client['id'])
        await db.admin_grants.insert_one({'_id': identity, **terms, 'client_ids': profile_ids,
            'created_by': actor['sub'], 'created_at': now().isoformat()}, session=session)
        await audit(db, actor, 'subscription.created', 'subscription', identity,
                    {k: terms[k] for k in ('reason', 'basis', 'days', 'devices', 'traffic_limit_gb', 'plan_id', 'payment_id')},
                    session=session, user_id=body.user_id)
        return {'id': identity, 'status': 'provisioning'}
    return await mutate(db, actor, 'subscriptions.create', values, request_id, apply)


async def change_in_transaction(db, actor, identity, body, session):
    clients = await clients_for(db, actor, identity, session)
    identity = group_id(clients[0])
    first = clients[0]
    if any(c.get('status') in ('deleted', 'deleting', 'refunded') for c in clients):
        raise HTTPException(409, 'Этот доступ отозван; создайте новую подписку')
    before = [pick(c, 'id user_id expires_at status traffic_limit_gb admin_device_disabled') for c in clients]
    stamp = now().isoformat()
    if body.action == 'link':
        await customer(db, actor, body.user_id, session)
        if any(c.get('user_id') and c['user_id'] != body.user_id for c in clients):
            raise HTTPException(409, 'Передача доступа другого владельца требует отдельной проверки')
    if body.action == 'cancel_renewal':
        # Preserve the customer's recorded consent. Cancellation is durable;
        # enabling paid recurring charges is never an administrative shortcut.
        await db.certificates.update_many({'order_id': identity}, {'$set': {'auto_renew': False}}, session=session)
        await db.xhub_subscriptions.update_many({'order_id': identity.removeprefix('retail:')},
            {'$set': {'cancel_requested': True, 'next_check_at': stamp}}, session=session)
        await audit(db, actor, 'subscription.cancel_renewal', 'subscription', identity, {'reason': body.reason}, session=session, user_id=first.get('user_id'))
        return {'id': identity, 'status': 'cancel_requested'}
    if body.action in ('enable', 'extend') and any(c.get('status') == 'provisioning' for c in clients):
        raise HTTPException(409, 'Дождитесь завершения текущей настройки доступа')
    if body.action == 'limits' and any(c.get('status') == 'provisioning' for c in clients):
        raise HTTPException(409, 'Дождитесь настройки перед изменением числа устройств и лимитов')
    if body.action == 'enable' and any(parse_date(c.get('expires_at')) and parse_date(c['expires_at']) <= now() for c in clients if not c.get('admin_device_disabled')):
        raise HTTPException(409, 'Сначала продлите истёкшую подписку')

    job_id = str(uuid.uuid4())
    if body.action == 'disable':
        await db.provisioning_jobs.update_one({'_id': identity, 'status': {'$ne': 'done'}},
            {'$set': {'status': 'cancelled', 'cancel_reason': 'admin_disabled'}}, session=session)
    group = await db.retail_entitlements.find_one({'_id': identity}, session=session)
    if group and group.get('status') == 'refunded':
        raise HTTPException(409, 'Оплата возвращена')
    group_expiry = (max(parse_date(group.get('expires_at')) or now(), now()) + timedelta(days=body.days)).isoformat() if group and body.action == 'extend' else None
    effective = [c for c in clients if not c.get('admin_device_disabled')]
    # Devices are retained on shrink, preserving usage, UUIDs and audit history.
    if body.action == 'limits' and body.devices:
        if len(clients) < body.devices:
            for index in range(len(clients), body.devices):
                clone = new_client(identity, first.get('user_id'), first.get('name', 'VPN'), 1,
                                   body.traffic_limit_gb or first.get('traffic_limit_gb'), actor, index, body.devices,
                                   expires_at=first.get('expires_at'), admin_pending_job_id=job_id)
                if first.get('order_id'):
                    clone.pop('admin_subscription_id', None)
                    clone.update(order_id=first['order_id'], ownership=first.get('ownership', 'purchase'),
                                 order_device=first['order_id'] + ':admin:' + clone['id'])
                if group:
                    clone.update(retail_entitlement_id=identity, retail_group_limit_bytes=group.get('limit_bytes', 0),
                                 retail_group_used_bytes=group.get('used_bytes', 0))
                await db.xray_clients.insert_one(clone, session=session)
                clients.append(clone)
        effective = clients[:body.devices]

    effective_ids = {c['id'] for c in effective}
    for client in clients:
        values = {'admin_pending_job_id': job_id, 'admin_updated_at': stamp}
        if body.action == 'extend':
            values['expires_at'] = group_expiry or (max(parse_date(client.get('expires_at')) or now(), now()) + timedelta(days=body.days)).isoformat()
            if client['status'] == 'expired' and not client.get('admin_device_disabled'):
                values.update(status='provisioning', provisioning_state='pending', provisioning_next_at=stamp)
        elif body.action == 'disable':
            values['status'] = 'disabled'
        elif body.action in ('enable', 'retry') and client['id'] in effective_ids:
            if body.action == 'retry' and client['status'] not in ('active', 'provisioning'):
                raise HTTPException(409, 'Повтор настройки доступен для активного или настраиваемого доступа')
            values.update(status='provisioning', provisioning_state='pending', provisioning_next_at=stamp)
        elif body.action == 'rotate':
            values['sub_token'] = secrets.token_hex(32)
        elif body.action == 'link':
            values['user_id'] = body.user_id
            if client.get('ownership') == 'manual_admin_grant':
                values['admin_subscription_id'] = identity
        elif body.action == 'limits':
            if body.traffic_limit_gb:
                values['traffic_limit_gb'] = body.traffic_limit_gb
            if body.devices:
                disabled = client['id'] not in effective_ids
                values['admin_device_disabled'] = disabled
                if disabled:
                    values['status'] = 'disabled'
                elif client.get('admin_device_disabled'):
                    values.update(status='provisioning', provisioning_state='pending', provisioning_next_at=stamp)
        await db.xray_clients.update_one({'id': client['id']}, {'$set': values}, session=session)
        cert_values = {k: v for k, v in values.items() if k in ('expires_at', 'status', 'user_id')}
        if cert_values:
            await db.certificates.update_many({'xray_client_id': client['id']}, {'$set': cert_values}, session=session)
    if group:
        changes = {}
        if group_expiry:
            changes['expires_at'] = group_expiry
        if body.action == 'disable':
            changes['status'] = 'admin_disabled'
        if body.action in ('enable', 'extend') and group.get('status') in ('admin_disabled', 'expired'):
            changes['status'] = 'active'
        if body.action == 'limits' and body.traffic_limit_gb:
            changes.update(monthly_gb=body.traffic_limit_gb, limit_bytes=body.traffic_limit_gb * 1073741824)
            for client in clients:
                ceiling = client.get('traffic_used_bytes', 0) + max(0, changes['limit_bytes'] - group.get('used_bytes', 0))
                await db.xray_clients.update_one({'id': client['id']}, {'$set': {
                    'traffic_limit_gb': max(1, ceiling) / 1073741824, 'retail_group_limit_bytes': changes['limit_bytes']}}, session=session)
        if changes:
            await db.retail_entitlements.update_one({'_id': identity}, {'$set': changes}, session=session)
    if body.action in ('limits', 'link'):
        metadata = {k: v for k, v in body.model_dump().items() if k in ('devices', 'traffic_limit_gb', 'user_id') and v is not None}
        if metadata:
            if first.get('ownership') == 'manual_admin_grant':
                await db.admin_grants.update_one({'_id': identity}, {'$set': {**metadata, 'client_ids': [c['id'] for c in clients]},
                    '$setOnInsert': {'basis': 'legacy_manual', 'name': first.get('name'), 'reason': body.reason,
                                     'created_by': actor['sub'], 'created_at': stamp}}, upsert=True, session=session)
    await db.admin_jobs.insert_one({'_id': job_id, 'kind': 'vpn_sync', 'subscription_id': identity,
        'client_ids': [c['id'] for c in clients], 'status': 'pending', 'created_at': stamp,
        'next_at': stamp, 'attempts': 0, 'actor_id': actor['sub']}, session=session)
    await audit(db, actor, 'subscription.' + body.action, 'subscription', identity,
                {'reason': body.reason, 'before': before, 'changes': body.model_dump(exclude={'reason'})}, session=session,
                user_id=body.user_id if body.action == 'link' else first.get('user_id'))
    return {'id': identity, 'job_id': job_id, 'status': 'pending'}


async def change(db, actor, identity, body, request_id):
    require(actor, 'subscriptions.write')
    async def apply(session):
        return await change_in_transaction(db, actor, identity, body, session)
    return await mutate(db, actor, 'subscriptions.change:' + identity, body.model_dump(), request_id, apply)


async def bulk(db, actor, body, request_id):
    require(actor, 'subscriptions.write')
    if body.change.action in ('link', 'rotate'):
        raise HTTPException(422, 'Привязка владельца и перевыпуск ссылок выполняются индивидуально')
    async def apply(session):
        results = []
        seen = set()
        for identity in dict.fromkeys(body.subscription_ids):
            canonical = group_id((await clients_for(db, actor, identity, session))[0])
            if canonical in seen:
                continue
            seen.add(canonical)
            results.append(await change_in_transaction(db, actor, canonical, body.change, session))
        return {'items': results}
    return await mutate(db, actor, 'subscriptions.bulk', body.model_dump(), request_id, apply)
