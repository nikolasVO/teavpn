"""Customer workspace, expenses, support, stock, catalog and staff."""
import asyncio
import uuid
from collections import Counter
from datetime import timedelta

import bcrypt
from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from . import finance, subscriptions
from .access import allowed, permissions, require
from .common import audit, mutate, now, page, parse_date, pick, search_query

CUSTOMER_FIELDS = 'id name email username telegram_id created_at status created_by subscription referred_by partner_id'


async def overview(db, actor):
    require(actor, 'overview')
    query = {'created_by': actor['sub']} if actor['role'] == 'sales' else {}
    result = {'customers': await db.users.count_documents(query),
              'open_tickets': await db.admin_tickets.count_documents({**({'created_by': actor['sub']} if actor['role'] == 'sales' else {}), 'status': {'$ne': 'resolved'}}),
              'generated_at': now().isoformat(), 'permissions': permissions(actor)}
    if allowed(actor, 'subscriptions.read'):
        groups = await subscriptions.list_groups(db, actor, limit=1)
        all_groups = await subscriptions.list_groups(db, actor, limit=groups['total'] or 1)
        result['subscriptions'] = dict(Counter(g['status'] for g in all_groups['items']))
        result['expiring'] = sum(1 for g in all_groups['items'] if g['status'] == 'active' and g['expires_at'] and parse_date(g['expires_at']) <= now() + timedelta(days=7))
        result['paid_subscriptions'] = sum(g['payment_status'] == 'confirmed' and g['status'] == 'active' for g in all_groups['items'])
    if allowed(actor, 'routers.read'):
        from services.router_fleet import online
        agents = await db.router_fleet_agents.find({'kind': 'router', 'status': 'active'}).to_list(None)
        result['routers'] = {'total': await db.router_fleet.count_documents({}), 'online': sum(online(a) for a in agents),
                             'offline': sum(not online(a) for a in agents)}
    if allowed(actor, 'finance.read'):
        monthly = await finance.report(db, limit=0)
        result['finance'] = {k: monthly[k] for k in ('start', 'end', 'currencies', 'daily', 'warnings')}
        today = now().astimezone(finance.ZONE).date().isoformat()
        result['finance_today'] = (await finance.report(db, today, today, limit=0))['currencies']
        result['payment_problems'] = await db.xhub_payments.count_documents({'provider_status': {'$in': ['failed', 'amount_mismatch', 'refund_pending', 'create_rejected']}})
    return result


async def customers(db, actor, search=None, offset=0, limit=50):
    require(actor, 'customers.read')
    query = search_query(search, 'id name email username')
    if search and search.isascii() and search.isdigit() and len(search) <= 16:
        query['$or'].extend([{'telegram_id': search}, {'telegram_id': int(search)}])
    if actor['role'] == 'sales':
        query['created_by'] = actor['sub']
    return await page(db.users, query, CUSTOMER_FIELDS, offset, limit)


async def create_customer(db, actor, body, key):
    require(actor, 'customers.write')
    password_hash = await asyncio.to_thread(lambda: bcrypt.hashpw(body.password.encode(), bcrypt.gensalt()).decode())
    async def apply(session):
        if await db.users.find_one({'email': body.email}, session=session):
            raise HTTPException(409, 'Клиент с таким email уже существует')
        await db.admin_identity_keys.insert_one({'_id': 'email:' + body.email}, session=session)
        identity = str(uuid.uuid4())
        await db.users.insert_one({'id': identity, 'name': body.name, 'email': body.email, 'password_hash': password_hash,
            'status': 'active', 'created_at': now().isoformat(), 'created_by': actor['sub'], 'balance_minor': 0,
            'balance_currency': 'USD', 'balance': 0, 'referral_code': uuid.uuid4().hex[:10].upper()}, session=session)
        await audit(db, actor, 'customer.created', 'customer', identity, {'reason': body.reason}, session=session, user_id=identity)
        return {'id': identity}
    return await mutate(db, actor, 'customers.create', body.model_dump(), key, apply)


async def customer_details(db, actor, identity):
    require(actor, 'customers.read')
    row = await subscriptions.customer(db, actor, identity)
    result = {'customer': pick(row, CUSTOMER_FIELDS),
              'notes': await page(db.admin_notes, {'user_id': identity}, 'id user_id text created_by created_at', limit=100),
              'tickets': await page(db.admin_tickets, {'user_id': identity}, 'id user_id subject priority status assignee_id created_at updated_at', limit=100)}
    if allowed(actor, 'subscriptions.read'):
        result['subscriptions'] = await subscriptions.list_groups(db, actor, user_id=identity, limit=200)
    if allowed(actor, 'routers.read'):
        result['devices'] = await db.router_devices.find({'user_id': identity}, {'_id': 0, 'id': 1, 'name': 1, 'model': 1,
            'status': 1, 'xray_client_id': 1, 'last_seen_at': 1, 'fleet_router_id': 1, 'firmware_version': 1}).to_list(200)
        result['stock'] = await page(db.admin_stock, {'user_id': identity}, 'id router_id state user_id order_id updated_at', limit=200, sort='updated_at')
        result['app_devices'] = await db.mobile_sessions.find({'user_id': identity}, {'_id': 0, 'id': 1, 'platform': 1,
            'name': 1, 'status': 1, 'last_seen_at': 1, 'created_at': 1}).to_list(200)
    if allowed(actor, 'finance.read'):
        end = now().astimezone(finance.ZONE).date()
        result['finance'] = await finance.report(db, (end - timedelta(days=365)).isoformat(), end.isoformat(), user_id=identity)
    if allowed(actor, 'events.read'):
        result['events'] = await events(db, actor, user_id=identity, limit=100)
    return result


async def add_note(db, actor, identity, body, key):
    require(actor, 'customers.write')
    async def apply(session):
        await subscriptions.customer(db, actor, identity, session)
        note_id = str(uuid.uuid4())
        await db.admin_notes.insert_one({'id': note_id, 'user_id': identity, 'text': body.text,
            'created_by': actor['sub'], 'created_at': now().isoformat()}, session=session)
        await audit(db, actor, 'customer.note_added', 'customer', identity, {'reason': body.reason, 'note_id': note_id}, session=session, user_id=identity)
        return {'id': note_id}
    return await mutate(db, actor, 'customers.note:' + identity, body.model_dump(), key, apply)


async def record_money(db, actor, body, key):
    require(actor, 'finance.write')
    if parse_date(body.occurred_at) > now() + timedelta(minutes=5):
        raise HTTPException(422, 'Операцию нельзя датировать будущим временем')
    async def apply(session):
        if body.user_id:
            await subscriptions.customer(db, actor, body.user_id, session)
        if body.partner_id and not await db.admin_partners.find_one({'_id': body.partner_id}, session=session):
            raise HTTPException(404, 'Партнёр не найден')
        if await db.admin_money.find_one({'kind': body.kind, 'reference': body.reference}, session=session):
            raise HTTPException(409, 'Операция с таким внешним номером уже зарегистрирована')
        if body.kind == 'refund':
            original = await db.admin_money.find_one({'_id': body.original_id, 'kind': 'sale'}, session=session)
            if not original or original['currency'] != body.currency or original.get('user_id') != body.user_id:
                raise HTTPException(409, 'Возврат должен соответствовать валюте и клиенту ручной продажи')
            if parse_date(body.occurred_at) < parse_date(original['occurred_at']):
                raise HTTPException(422, 'Возврат не может предшествовать оплате')
            refunded = original.get('refunded_minor', 0)
            if body.amount_minor + refunded > original['amount_minor']:
                raise HTTPException(409, 'Возврат превышает остаток исходной оплаты')
            # This write serializes simultaneous partial refunds and grant usage.
            await db.admin_money.update_one({'_id': original['_id']}, {'$inc': {'refunded_minor': body.amount_minor}}, session=session)
            if original.get('grant_id') and body.amount_minor + refunded == original['amount_minor']:
                from .models import SubscriptionChange
                await subscriptions.change_in_transaction(db, actor, original['grant_id'],
                    SubscriptionChange(action='disable', reason='Полный возврат ручной оплаты: ' + body.reason[:800]), session)
                await db.xray_clients.update_many({'admin_subscription_id': original['grant_id']},
                    {'$set': {'status': 'refunded'}}, session=session)
                await db.certificates.update_many({'order_id': original['grant_id']}, {'$set': {'status': 'refunded'}}, session=session)
        identity = str(uuid.uuid4())
        await db.admin_money.insert_one({'_id': identity, **body.model_dump(), 'created_by': actor['sub'],
                                         'created_at': now().isoformat()}, session=session)
        await audit(db, actor, 'finance.' + body.kind, 'money', identity,
                    body.model_dump(exclude={'reference'}), session=session, user_id=body.user_id)
        return {'id': identity}
    return await mutate(db, actor, 'finance.record', body.model_dump(), key, apply)


async def orders(db, actor, status=None, user_id=None, offset=0, limit=50):
    require(actor, 'finance.read')
    items = []
    fields = 'id user_id kind type status payment_method payment_state payment_provider amount currency quote created_at paid_at delivered_at fulfillment_status is_auto_renewal commerce_order_id discount'
    query = {**({'user_id': user_id} if user_id else {}), **({'status': status} if status else {})}
    for collection, source in ((db.orders, 'legacy'), (db.commerce_orders, 'commerce')):
        q = {**query, **({'commerce_order_id': {'$exists': False}} if source == 'legacy' else {})}
        for row in await collection.find(q, {**{f: 1 for f in fields.split()}, '_id': 0}).to_list(None):
            items.append({**row, 'source': source})
    items.sort(key=lambda r: r.get('created_at', ''), reverse=True)
    return {'items': items[offset:offset + limit], 'total': len(items), 'offset': offset, 'limit': limit}


async def events(db, actor, *, user_id=None, entity_id=None, action=None, offset=0, limit=50):
    require(actor, 'events.read')
    query = {k: v for k, v in {'user_id': user_id, 'entity_id': entity_id, 'action': action}.items() if v}
    result = await page(db.admin_audit, query, 'at actor_id actor_role action entity entity_id user_id details', offset, limit, sort='at')
    # Router history remains in its canonical collection and is included in the
    # unified feed, with exact attribution rather than matching client emails.
    fleet_query = {'router_id': entity_id} if entity_id else {}
    if user_id:
        devices = await db.router_devices.find({'user_id': user_id}, {'fleet_router_id': 1}).to_list(None)
        fleet_query = {'router_id': {'$in': [d['fleet_router_id'] for d in devices if d.get('fleet_router_id')]}}
    if action:
        fleet_query['action'] = action
    fleet_events = await db.router_fleet_audit.find(fleet_query, {'_id': 0}).sort('at', -1).limit(offset + limit).to_list(offset + limit)
    # Merge before pagination; total reflects both sources.
    own = await db.admin_audit.find(query, {'_id': 0}).sort('at', -1).limit(offset + limit).to_list(offset + limit)
    combined = own + [{'at': e.get('at'), 'actor_id': e.get('actor_id'), 'action': e.get('action'),
                        'entity': 'router', 'entity_id': e.get('router_id'), 'details': e.get('details', {})} for e in fleet_events]
    combined.sort(key=lambda r: r.get('at', ''), reverse=True)
    result.update(items=combined[offset:offset + limit], total=await db.admin_audit.count_documents(query) + await db.router_fleet_audit.count_documents(fleet_query))
    return result


async def subscription_timeline(db, actor, identity):
    require(actor, 'subscriptions.read')
    clients = await subscriptions.clients_for(db, actor, identity)
    canonical = subscriptions.group_id(clients[0])
    result = []
    for client in clients:
        for timestamp, action in (('created_at', 'profile.created'), ('ready_at', 'profile.ready'), ('deleted_at', 'profile.deleted')):
            if client.get(timestamp):
                result.append({'at': client[timestamp], 'action': action, 'entity_id': client['id']})
        for error in client.get('diagnostic_events', []):
            result.append({'at': error.get('at'), 'action': 'profile.' + error.get('phase', 'error'),
                           'entity_id': client['id'], 'details': {'code': error.get('code')}})
    if actor['role'] != 'sales':
        own = await db.admin_audit.find({'entity_id': canonical}, {'_id': 0}).sort('at', -1).to_list(None)
        result.extend(own)
    order = await db.orders.find_one({'id': canonical})
    if order:
        for field, action in (('created_at', 'order.created'), ('paid_at', 'payment.confirmed'), ('delivered_at', 'access.delivered')):
            if order.get(field):
                result.append({'at': order[field], 'action': action, 'entity_id': canonical})
    commerce_id = canonical.removeprefix('retail:')
    recurring_ids = [r['_id'] for r in await db.xhub_subscriptions.find({'order_id': commerce_id}, {'_id': 1}).to_list(None)]
    for charge in await db.xhub_recurring_charges.find({'subscription_id': {'$in': recurring_ids}}, {'_id': 0, 'created_at': 1, 'checked_at': 1, 'status': 1, 'failure_reason': 1}).to_list(None):
        result.append({'at': charge.get('checked_at') or charge.get('created_at'), 'action': 'renewal.' + charge.get('status', 'unknown'),
                       'entity_id': canonical, 'details': {'code': charge.get('failure_reason')}})
    for renewal in await db.wallet_ledger.find({'order_id': canonical, 'source': 'wallet_renewal'}, {'created_at': 1}).to_list(None):
        result.append({'at': renewal.get('created_at'), 'action': 'renewal.wallet_confirmed', 'entity_id': canonical})
    for job in await db.admin_jobs.find({'subscription_id': canonical, 'last_error': {'$exists': True}},
                                      {'last_error': 1, 'last_error_at': 1, 'created_at': 1}).to_list(None):
        result.append({'at': job.get('last_error_at') or job.get('created_at'), 'action': 'synchronization.failed',
                       'entity_id': canonical, 'details': {'code': job['last_error']}})
    result.sort(key=lambda e: e.get('at') or '', reverse=True)
    return {'items': result, 'history_note': 'Исторические события показаны по сохранённым данным; журнал изменений ведётся с установки кабинета.'}


async def tickets(db, actor, status=None, user_id=None, offset=0, limit=50):
    require(actor, 'tickets.read')
    query = {k: v for k, v in {'status': status, 'user_id': user_id}.items() if v}
    if actor['role'] == 'sales':
        query['created_by'] = actor['sub']
    return await page(db.admin_tickets, query, 'id user_id subject priority status assignee_id router_id subscription_id created_at updated_at created_by messages', offset, limit)


async def create_ticket(db, actor, body, key):
    require(actor, 'tickets.write')
    async def apply(session):
        await subscriptions.customer(db, actor, body.user_id, session)
        if body.subscription_id:
            cs = await subscriptions.clients_for(db, actor, body.subscription_id, session)
            if any(c.get('user_id') != body.user_id for c in cs):
                raise HTTPException(409, 'Подписка принадлежит другому клиенту')
        if body.router_id and not await db.router_devices.find_one({'user_id': body.user_id, 'fleet_router_id': body.router_id}, session=session):
            raise HTTPException(409, 'Роутер не привязан к этому клиенту')
        identity, stamp = str(uuid.uuid4()), now().isoformat()
        await db.admin_tickets.insert_one({'id': identity, **body.model_dump(exclude={'message', 'reason'}),
            'status': 'open', 'created_by': actor['sub'], 'created_at': stamp, 'updated_at': stamp,
            'messages': [{'at': stamp, 'actor_id': actor['sub'], 'text': body.message}]}, session=session)
        await audit(db, actor, 'ticket.created', 'ticket', identity, {'reason': body.reason}, session=session, user_id=body.user_id)
        return {'id': identity}
    return await mutate(db, actor, 'tickets.create', body.model_dump(), key, apply)


async def update_ticket(db, actor, identity, body, key):
    require(actor, 'tickets.write')
    async def apply(session):
        query = {'id': identity, **({'created_by': actor['sub']} if actor['role'] == 'sales' else {})}
        ticket = await db.admin_tickets.find_one(query, session=session)
        if not ticket:
            raise HTTPException(404, 'Обращение не найдено')
        if body.assignee_id and not await db.admins.find_one({'id': body.assignee_id, 'status': {'$ne': 'disabled'}}, session=session):
            raise HTTPException(404, 'Сотрудник не найден')
        values = body.model_dump(exclude_none=True, exclude={'message', 'reason'})
        update = {'$set': {**values, 'updated_at': now().isoformat()}}
        if body.message:
            if len(ticket.get('messages', [])) >= 500:
                raise HTTPException(409, 'В обращении уже 500 сообщений; создайте связанное новое обращение')
            update['$push'] = {'messages': {'at': now().isoformat(), 'actor_id': actor['sub'], 'text': body.message}}
        await db.admin_tickets.update_one(query, update, session=session)
        await audit(db, actor, 'ticket.updated', 'ticket', identity, {'reason': body.reason, 'changes': values,
                    'message_added': bool(body.message)}, session=session, user_id=ticket['user_id'])
        return {'id': identity}
    return await mutate(db, actor, 'tickets.update:' + identity, body.model_dump(), key, apply)


STOCK_TRANSITIONS = {'purchased': {'prepared', 'returned', 'repair', 'retired'},
    'prepared': {'sold', 'repair', 'retired'}, 'sold': {'delivered', 'returned'},
    'delivered': {'returned'}, 'returned': {'repair', 'prepared', 'retired'},
    'repair': {'prepared', 'retired'}, 'retired': set()}


async def stock(db, actor, state=None, offset=0, limit=50):
    require(actor, 'routers.read')
    result = await page(db.admin_stock, {'state': state} if state else {},
        'id router_id state user_id order_id purchase_cost_minor currency created_at updated_at', offset, limit, sort='updated_at')
    if not allowed(actor, 'finance.read'):
        for item in result['items']:
            item.pop('purchase_cost_minor', None)
    return result


async def update_stock(db, actor, body, key):
    require(actor, 'stock.write')
    if body.purchase_cost_minor is not None:
        require(actor, 'finance.write')
    async def apply(session):
        if not await db.router_fleet.find_one({'id': body.router_id}, session=session):
            raise HTTPException(404, 'Сначала добавьте устройство в реестр роутеров')
        old = await db.admin_stock.find_one({'_id': body.router_id}, session=session)
        if not old and body.state != 'purchased':
            raise HTTPException(409, 'Начальное состояние — «Закуплен»')
        if old and old['state'] != body.state and body.state not in STOCK_TRANSITIONS[old['state']]:
            raise HTTPException(409, 'Недопустимый переход состояния склада')
        if body.state in ('sold', 'delivered') and not body.user_id:
            raise HTTPException(422, 'Для продажи и выдачи выберите клиента')
        if body.user_id:
            await subscriptions.customer(db, actor, body.user_id, session)
        if body.order_id:
            order = await db.commerce_orders.find_one({'id': body.order_id, 'user_id': body.user_id}, session=session)
            if not order or order.get('kind') not in ('router', 'combined'):
                raise HTTPException(409, 'Заказ роутера не принадлежит этому клиенту')
        values = body.model_dump(exclude={'reason'}, exclude_none=True)
        if old and body.purchase_cost_minor is None:
            values.pop('currency', None)
        if old and 'purchase_cost_minor' in old and body.purchase_cost_minor is not None and body.currency != old.get('currency'):
            raise HTTPException(409, 'Валюта уже учтённой себестоимости сохраняется')
        values.update(id=body.router_id, updated_at=now().isoformat())
        await db.admin_stock.update_one({'_id': body.router_id}, {'$set': values, '$setOnInsert': {'created_at': now().isoformat()}}, upsert=True, session=session)
        if body.purchase_cost_minor is not None and (not old or 'purchase_cost_minor' not in old) and body.purchase_cost_minor:
            await db.admin_money.insert_one({'_id': 'stock:' + body.router_id, 'kind': 'expense', 'category': 'procurement',
                'amount_minor': body.purchase_cost_minor, 'currency': body.currency, 'reference': 'stock:' + body.router_id,
                'occurred_at': now().isoformat(), 'created_at': now().isoformat(), 'created_by': actor['sub'], 'reason': body.reason}, session=session)
        elif old and body.purchase_cost_minor is not None and body.purchase_cost_minor != old.get('purchase_cost_minor'):
            raise HTTPException(409, 'Себестоимость уже учтена. Внесите отдельную корректирующую операцию расходов')
        await audit(db, actor, 'stock.updated', 'router', body.router_id,
                    {'reason': body.reason, 'before': pick(old or {}, 'state user_id order_id'), 'after': pick(values, 'state user_id order_id')}, session=session, user_id=body.user_id)
        return {'id': body.router_id, 'state': body.state}
    return await mutate(db, actor, 'stock.update:' + body.router_id, body.model_dump(), key, apply)


async def staff(db, actor):
    require(actor, 'staff.read')
    return await page(db.admins, {}, 'id username role status created_at session_version', limit=200)


async def create_staff(db, actor, body, key):
    require(actor, 'staff.write')
    hashed = await asyncio.to_thread(lambda: bcrypt.hashpw(body.password.encode(), bcrypt.gensalt()).decode())
    async def apply(session):
        await db.admin_staff_guard.update_one({'_id': 'writes'}, {'$inc': {'version': 1}}, upsert=True, session=session)
        if await db.admins.find_one({'username': body.username}, session=session):
            raise HTTPException(409, 'Логин уже занят')
        identity = str(uuid.uuid4())
        await db.admins.insert_one({'id': identity, 'username': body.username, 'role': body.role, 'password_hash': hashed,
            'status': 'active', 'session_version': 0, 'created_at': now().isoformat()}, session=session)
        await audit(db, actor, 'staff.created', 'staff', identity, {'reason': body.reason, 'role': body.role}, session=session)
        return {'id': identity}
    return await mutate(db, actor, 'staff.create', body.model_dump(), key, apply)


async def update_staff(db, actor, identity, body, key):
    require(actor, 'staff.write')
    hashed = await asyncio.to_thread(lambda: bcrypt.hashpw(body.password.encode(), bcrypt.gensalt()).decode()) if body.password else None
    async def apply(session):
        # Serialize all staff changes so two owners cannot disable each other
        # in concurrent snapshots and leave no active owner.
        await db.admin_staff_guard.update_one({'_id': 'writes'}, {'$inc': {'version': 1}}, upsert=True, session=session)
        row = await db.admins.find_one({'id': identity}, session=session)
        if not row:
            raise HTTPException(404, 'Сотрудник не найден')
        if identity == actor['sub'] and (body.status == 'disabled' or (body.role and body.role != 'superadmin')):
            raise HTTPException(409, 'Нельзя отключить или понизить собственный аккаунт')
        if row.get('role') == 'superadmin' and (body.status == 'disabled' or (body.role and body.role != 'superadmin')):
            owners = await db.admins.count_documents({'role': 'superadmin', 'status': {'$ne': 'disabled'}}, session=session)
            if owners <= 1:
                raise HTTPException(409, 'Должен остаться хотя бы один активный владелец')
        values = body.model_dump(exclude_none=True, exclude={'password', 'reason'})
        if hashed:
            values['password_hash'] = hashed
        await db.admins.update_one({'id': identity}, {'$set': values, '$inc': {'session_version': 1}}, session=session)
        await audit(db, actor, 'staff.updated', 'staff', identity, {'reason': body.reason,
                    'changes': body.model_dump(exclude_none=True, exclude={'password', 'reason'}), 'password_changed': bool(hashed)}, session=session)
        return {'id': identity, 'sessions_revoked': True}
    return await mutate(db, actor, 'staff.update:' + identity, body.model_dump(), key, apply)


async def catalog(db, actor):
    require(actor, 'catalog.read')
    from services import commerce
    return {'plans': (await page(db.plans, {}, 'id name price currency duration_days devices_included traffic_limit_gb active', limit=200))['items'],
            'offers': await db.admin_offers.find({}, {'_id': 0}).to_list(None), 'public_catalog': await commerce.configured_catalog(db),
            'promos': (await page(db.promo_codes, {}, 'code discount_percent discount_amount max_uses uses active created_at', limit=200))['items']}


async def save_plan(db, actor, body, key):
    require(actor, 'catalog.write')
    async def apply(session):
        before = await db.plans.find_one({'id': body.id}, session=session)
        values = body.model_dump(exclude={'reason', 'price_minor'})
        values.update(price=body.price_minor / 100)
        await db.plans.update_one({'id': body.id}, {'$set': values, '$setOnInsert': {'created_at': now().isoformat(), 'extra_device_price': 0}}, upsert=True, session=session)
        await audit(db, actor, 'plan.saved', 'plan', body.id, {'reason': body.reason, 'before': pick(before or {}, 'price currency active duration_days devices_included'), 'after': values}, session=session)
        return {'id': body.id}
    return await mutate(db, actor, 'catalog.plan:' + body.id, body.model_dump(), key, apply)


async def save_offer(db, actor, body, key):
    require(actor, 'catalog.write')
    async def apply(session):
        await db.admin_offers.update_one({'_id': body.code}, {'$set': {**body.model_dump(exclude={'reason'}), 'updated_at': now().isoformat()}}, upsert=True, session=session)
        await audit(db, actor, 'offer.saved', 'offer', body.code, body.model_dump(), session=session)
        return {'id': body.code}
    return await mutate(db, actor, 'catalog.offer:' + body.code, body.model_dump(), key, apply)


async def save_promo(db, actor, body, key):
    require(actor, 'catalog.write')
    async def apply(session):
        previous = await db.promo_codes.find_one({'code': body.code}, session=session)
        if previous and body.max_uses and previous.get('uses', 0) > body.max_uses:
            raise HTTPException(409, 'Лимит меньше числа уже использованных активаций')
        await db.promo_codes.update_one({'code': body.code}, {'$set': body.model_dump(exclude={'reason'}), '$setOnInsert': {'uses': 0, 'created_at': now().isoformat()}}, upsert=True, session=session)
        await audit(db, actor, 'promo.saved', 'promo', body.code, body.model_dump(), session=session)
        return {'id': body.code}
    return await mutate(db, actor, 'catalog.promo:' + body.code, body.model_dump(), key, apply)


async def partners(db, actor):
    require(actor, 'partners.read')
    items = []
    for row in await db.admin_partners.find().to_list(None):
        items.append({**pick(row, 'name code commission_percent active created_at'), 'id': row['_id'],
                      'customers': await db.users.count_documents({'partner_id': row['_id']})})
    return {'items': items}


async def save_partner(db, actor, body, key):
    require(actor, 'partners.write')
    async def apply(session):
        current = await db.admin_partners.find_one({'code': body.code}, session=session)
        identity = current['_id'] if current else str(uuid.uuid4())
        await db.admin_partners.update_one({'_id': identity}, {'$set': body.model_dump(exclude={'reason'}),
            '$setOnInsert': {'created_at': now().isoformat()}}, upsert=True, session=session)
        await audit(db, actor, 'partner.saved', 'partner', identity, body.model_dump(), session=session)
        return {'id': identity}
    return await mutate(db, actor, 'partners.save:' + body.code, body.model_dump(), key, apply)


async def link_partner(db, actor, identity, body, key):
    require(actor, 'partners.write')
    async def apply(session):
        await subscriptions.customer(db, actor, identity, session)
        if body.partner_id and not await db.admin_partners.find_one({'_id': body.partner_id, 'active': True}, session=session):
            raise HTTPException(404, 'Партнёр недоступен')
        await db.users.update_one({'id': identity}, {'$set': {'partner_id': body.partner_id}}, session=session)
        await audit(db, actor, 'customer.partner_linked', 'customer', identity, body.model_dump(), session=session, user_id=identity)
        return {'id': identity}
    return await mutate(db, actor, 'customers.partner:' + identity, body.model_dump(), key, apply)


async def reports(db, actor, start=None, end=None):
    require(actor, 'reports.read')
    first, last = finance.period(start, end)
    items, warnings = await finance.rows(db, first, last)
    sales = [r for r in items if r['kind'] == 'sale']
    buyers = {r['user_id'] for r in sales if r.get('user_id')}
    referrals = await db.referrals.find({}, {'_id': 0}).to_list(None)
    customers_rows = await db.users.find({}, {'id': 1, 'partner_id': 1, 'referred_by': 1, 'created_at': 1}).to_list(None)
    customer_map = {u['id']: u for u in customers_rows}
    partner_rows = await db.admin_partners.find().to_list(None)
    partner_map = {p['_id']: p for p in partner_rows}
    partner_totals = {}
    for row in sales:
        partner = partner_map.get(customer_map.get(row.get('user_id'), {}).get('partner_id'))
        if not partner:
            continue
        total = partner_totals.setdefault((partner['_id'], row['currency']), {'id': partner['_id'], 'name': partner['name'], 'currency': row['currency'], 'sales_minor': 0, 'estimated_commission_minor': 0})
        total['sales_minor'] += row['sales_minor']
        total['estimated_commission_minor'] += row['sales_minor'] * partner['commission_percent'] // 100
    all_clients = await db.xray_clients.find({'is_service': {'$ne': True}, 'ownership': 'purchase'}, {'order_id': 1, 'user_id': 1, 'expires_at': 1, 'status': 1}).to_list(None)
    groups = {}
    for client in all_clients:
        groups.setdefault(client.get('order_id', client.get('user_id')), []).append(client)
    expired_groups, due = 0, 0
    for clients in groups.values():
        expiry = min((parse_date(c.get('expires_at')) for c in clients if parse_date(c.get('expires_at'))), default=None)
        if expiry and first <= expiry.astimezone(finance.ZONE).date() <= last:
            due += 1
            if expiry <= now():
                expired_groups += 1
    observations = await db.admin_daily_snapshots.find({'date': {'$gte': first.isoformat(), '$lte': last.isoformat()}}).sort('date', 1).to_list(None)
    churn = None
    if len(observations) >= 2:
        beginning, ending = observations[0], observations[-1]
        initial_users = set(beginning['active_paid_customers'])
        lost = initial_users - set(ending['active_paid_customers'])
        churn = {'start': beginning['date'], 'end': ending['date'], 'initial_customers': len(initial_users),
                 'lost_customers': len(lost), 'percent': round(len(lost) * 100 / len(initial_users), 2) if initial_users else 0}
    return {'start': first.isoformat(), 'end': last.isoformat(), **finance.summarize(items), 'warnings': warnings, 'observed_churn': churn,
            'paying_customers': len(buyers), 'new_customers': sum(finance.inside(u.get('created_at'), first, last) for u in customers_rows),
            'first_purchases': sum(not r['renewal'] for r in sales), 'renewals': sum(r['renewal'] for r in sales),
            'expired_paid_subscriptions': expired_groups, 'subscriptions_due_in_period': due,
            'renewal_share_percent': round(100 * sum(r['renewal'] for r in sales) / len(sales), 2) if sales else 0,
            'referred_customers': sum(bool(u.get('referred_by')) for u in customers_rows), 'referral_records': len(referrals),
            'referrals': referrals[:200], 'partners': list(partner_totals.values()),
            'notes': ['Доля продлений считается по продажам периода. Отток считается между дневными наблюдениями платящих клиентов; история накапливается после установки кабинета.',
                      'Комиссия партнёра — оценка по текущим привязкам и ставке. Фактические выплаты учитываются расходами.']}
