"""Independent, permission-checked API for /admin/office/."""
import asyncio
from typing import Optional, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from fastapi.exception_handlers import request_validation_exception_handler
from starlette.exceptions import HTTPException as StarletteHTTPException

from core.dependencies import get_db
from services.admin_console import models, operations as ops, subscriptions as subs, finance
from services.admin_console.access import administrator, require, permissions, allowed
from services.admin_console.common import audit, mutate, now, page, pick
from services.admin_console.worker import DEFAULT_SETTINGS
from services import router_fleet as fleet, router_ota as ota


class PrivateRoute(APIRoute):
    def get_route_handler(self):
        original = super().get_route_handler()
        async def handler(request):
            try:
                response = await original(request)
            except StarletteHTTPException as error:
                error.headers = {**(error.headers or {}), 'Cache-Control': 'no-store'}
                raise
            except RequestValidationError as error:
                # Passwords, payment references and notes must not be reflected
                # by Pydantic's default input/error-context response.
                safe = [{'type': e.get('type', 'value_error'), 'loc': e.get('loc', ()),
                         'msg': 'Проверьте значение поля'} for e in error.errors()]
                response = await request_validation_exception_handler(request, RequestValidationError(safe))
            response.headers.update({'Cache-Control': 'no-store', 'Pragma': 'no-cache',
                                      'X-Content-Type-Options': 'nosniff'})
            return response
        return handler


router = APIRouter(prefix='/admin/console', tags=['Administration console'], route_class=PrivateRoute)
Key = Header(None, alias='Idempotency-Key')
Offset = Query(0, ge=0, le=1000000)
Limit = Query(50, ge=1, le=200)
Search = Query(None, max_length=100)


@router.get('/me')
async def me(actor=Depends(administrator)):
    row = await get_db().admins.find_one({'id': actor['sub']})
    if not row:
        raise HTTPException(401, 'Административная учётная запись недоступна')
    return {**pick(row, 'id username role'), 'permissions': permissions(actor)}


@router.get('/overview')
async def overview(actor=Depends(administrator)):
    return await ops.overview(get_db(), actor)


@router.get('/customers')
async def customers(actor=Depends(administrator), search: Optional[str] = Search, offset: int = Offset, limit: int = Limit):
    return await ops.customers(get_db(), actor, search, offset, limit)


@router.post('/customers', status_code=201)
async def create_customer(body: models.Customer, actor=Depends(administrator), key: Optional[str] = Key):
    return await ops.create_customer(get_db(), actor, body, key)


@router.get('/customers/{identity}')
async def customer(identity: str, actor=Depends(administrator)):
    return await ops.customer_details(get_db(), actor, identity)


@router.post('/customers/{identity}/notes', status_code=201)
async def note(identity: str, body: models.Note, actor=Depends(administrator), key: Optional[str] = Key):
    return await ops.add_note(get_db(), actor, identity, body, key)


@router.post('/customers/{identity}/partner')
async def link_partner(identity: str, body: models.PartnerLink, actor=Depends(administrator), key: Optional[str] = Key):
    return await ops.link_partner(get_db(), actor, identity, body, key)


@router.get('/subscriptions')
async def subscriptions(actor=Depends(administrator), user_id: Optional[str] = Search, status: Optional[str] = Query(None, max_length=40),
                        search: Optional[str] = Search, offset: int = Offset, limit: int = Limit):
    require(actor, 'subscriptions.read')
    return await subs.list_groups(get_db(), actor, user_id=user_id, status=status, search=search, offset=offset, limit=limit)


@router.post('/subscriptions', status_code=202)
async def grant(body: models.Grant, actor=Depends(administrator), key: Optional[str] = Key):
    return await subs.create(get_db(), actor, body, key)


@router.post('/subscriptions/bulk', status_code=202)
async def bulk(body: models.Bulk, actor=Depends(administrator), key: Optional[str] = Key):
    return await subs.bulk(get_db(), actor, body, key)


@router.get('/subscriptions/{identity}/events')
async def subscription_events(identity: str, actor=Depends(administrator)):
    return await ops.subscription_timeline(get_db(), actor, identity)


@router.get('/subscriptions/{identity}')
async def subscription(identity: str, actor=Depends(administrator)):
    require(actor, 'subscriptions.read')
    db = get_db()
    clients = await subs.clients_for(db, actor, identity)
    canonical = subs.group_id(clients[0])
    metadata = await db.admin_grants.find_one({'_id': canonical})
    order = await db.orders.find_one({'id': canonical})
    recurring = await db.xhub_subscriptions.find_one({'order_id': canonical.removeprefix('retail:')}, sort=[('created_at', -1)])
    return subs.public_group(clients, metadata, order, recurring)


@router.post('/subscriptions/{identity}/change', status_code=202)
async def change(identity: str, body: models.SubscriptionChange, actor=Depends(administrator), key: Optional[str] = Key):
    return await subs.change(get_db(), actor, identity, body, key)


@router.post('/subscriptions/{identity}/links')
async def subscription_links(identity: str, body: models.Change, actor=Depends(administrator), key: Optional[str] = Key):
    require(actor, 'subscriptions.read')
    clients = await subs.clients_for(get_db(), actor, identity)
    # Explicit reveal is logged, but credentials are never saved in the audit
    # log, mutation result cache or the normal subscription list.
    async def apply(session):
        await audit(get_db(), actor, 'subscription.links_viewed', 'subscription', subs.group_id(clients[0]),
                    {'reason': body.reason}, session=session, user_id=clients[0].get('user_id'))
        return {'id': subs.group_id(clients[0])}
    await mutate(get_db(), actor, 'subscriptions.links:' + identity, body.model_dump(), key, apply)
    from services.subscriptions import eligible
    from services.router_devices import site_url
    return {'items': [{'id': c['id'], 'name': c.get('name'), 'url': site_url() + '/api/sub/' + c['sub_token']}
                      for c in clients if c.get('sub_token') and eligible(c)]}


@router.get('/jobs')
async def jobs(actor=Depends(administrator), status: Optional[str] = Query(None, max_length=40), subscription_id: Optional[str] = Search,
               offset: int = Offset, limit: int = Limit):
    require(actor, 'subscriptions.read')
    if actor['role'] == 'sales':
        raise HTTPException(403, 'Недостаточно прав')
    return await page(get_db().admin_jobs, {k: v for k, v in {'status': status, 'subscription_id': subscription_id}.items() if v},
        'kind subscription_id status created_at next_at attempts last_error finished_at actor_id', offset, limit)


async def external_request(actor, key, operation, body, entity, identity):
    async def apply(session):
        await audit(get_db(), actor, operation + '.requested', entity, identity,
                    {'reason': body.reason}, session=session)
        return {'requested': True}
    return await mutate(get_db(), actor, operation + ':' + identity, body.model_dump(), key, apply)


@router.get('/finance')
async def finance_report(actor=Depends(administrator), start: Optional[str] = Query(None, max_length=10), end: Optional[str] = Query(None, max_length=10),
                         user_id: Optional[str] = Search, kind: Optional[str] = Search, currency: Optional[str] = Search,
                         source: Optional[str] = Search, category: Optional[str] = Search, offset: int = Offset, limit: int = Limit):
    require(actor, 'finance.read')
    return await finance.report(get_db(), start, end, user_id=user_id, kind=kind, currency=currency, source=source, category=category, offset=offset, limit=limit)


@router.get('/finance/export.csv')
async def export_finance(actor=Depends(administrator), start: Optional[str] = Query(None, max_length=10), end: Optional[str] = Query(None, max_length=10),
                         user_id: Optional[str] = Search, kind: Optional[str] = Search, currency: Optional[str] = Search,
                         source: Optional[str] = Search, category: Optional[str] = Search):
    require(actor, 'finance.read')
    report = await finance.report(get_db(), start, end, user_id=user_id, kind=kind, currency=currency, source=source, category=category, limit=1000000)
    return Response(finance.csv_export(report['items']), media_type='text/csv; charset=utf-8',
                    headers={'Content-Disposition': 'attachment; filename="teavpn-finance.csv"'})


@router.post('/finance', status_code=201)
async def money(body: models.Money, actor=Depends(administrator), key: Optional[str] = Key):
    return await ops.record_money(get_db(), actor, body, key)


@router.get('/orders')
async def orders(actor=Depends(administrator), status: Optional[str] = Search, user_id: Optional[str] = Search,
                 offset: int = Offset, limit: int = Limit):
    return await ops.orders(get_db(), actor, status, user_id, offset, limit)


class PaymentRefresh(models.Change):
    scope: Literal['commerce', 'legacy'] = 'commerce'


@router.post('/orders/{identity}/refresh')
async def refresh_payment(identity: str, body: PaymentRefresh, actor=Depends(administrator), key: Optional[str] = Key):
    require(actor, 'finance.write')
    row = await get_db().xhub_payments.find_one({'order_id': identity, 'scope': body.scope})
    if not row:
        raise HTTPException(404, 'Счёт X-Hub не найден')
    async def apply(session):
        await audit(get_db(), actor, 'payment.refresh_requested', 'order', identity, {'reason': body.reason}, session=session, user_id=row.get('user_id'))
        return {'id': identity}
    await mutate(get_db(), actor, 'payments.refresh:' + body.scope + ':' + identity, body.model_dump(), key, apply)
    from services.xhub_payments import refresh
    await refresh(get_db(), row, force=True)
    current = await get_db().xhub_payments.find_one({'_id': row['_id']})
    return pick(current, 'order_id provider_status last_checked_at last_error')


@router.get('/events')
async def events(actor=Depends(administrator), user_id: Optional[str] = Search, entity_id: Optional[str] = Search,
                 action: Optional[str] = Search, offset: int = Offset, limit: int = Limit):
    return await ops.events(get_db(), actor, user_id=user_id, entity_id=entity_id, action=action, offset=offset, limit=limit)


@router.get('/tickets')
async def tickets(actor=Depends(administrator), status: Optional[str] = Search, user_id: Optional[str] = Search,
                  offset: int = Offset, limit: int = Limit):
    return await ops.tickets(get_db(), actor, status, user_id, offset, limit)


@router.post('/tickets', status_code=201)
async def create_ticket(body: models.Ticket, actor=Depends(administrator), key: Optional[str] = Key):
    return await ops.create_ticket(get_db(), actor, body, key)


@router.patch('/tickets/{identity}')
async def update_ticket(identity: str, body: models.TicketUpdate, actor=Depends(administrator), key: Optional[str] = Key):
    return await ops.update_ticket(get_db(), actor, identity, body, key)


@router.get('/stock')
async def stock(actor=Depends(administrator), state: Optional[str] = Search, offset: int = Offset, limit: int = Limit):
    return await ops.stock(get_db(), actor, state, offset, limit)


@router.post('/stock')
async def update_stock(body: models.Stock, actor=Depends(administrator), key: Optional[str] = Key):
    return await ops.update_stock(get_db(), actor, body, key)


@router.get('/staff')
async def staff(actor=Depends(administrator)):
    return await ops.staff(get_db(), actor)


@router.post('/staff', status_code=201)
async def create_staff(body: models.Staff, actor=Depends(administrator), key: Optional[str] = Key):
    return await ops.create_staff(get_db(), actor, body, key)


@router.patch('/staff/{identity}')
async def update_staff(identity: str, body: models.StaffUpdate, actor=Depends(administrator), key: Optional[str] = Key):
    return await ops.update_staff(get_db(), actor, identity, body, key)


@router.get('/catalog')
async def catalog(actor=Depends(administrator)):
    return await ops.catalog(get_db(), actor)


@router.post('/catalog/plans')
async def plan(body: models.Plan, actor=Depends(administrator), key: Optional[str] = Key):
    return await ops.save_plan(get_db(), actor, body, key)


@router.post('/catalog/offers')
async def offer(body: models.Offer, actor=Depends(administrator), key: Optional[str] = Key):
    return await ops.save_offer(get_db(), actor, body, key)


@router.post('/catalog/promos')
async def promo(body: models.Promo, actor=Depends(administrator), key: Optional[str] = Key):
    return await ops.save_promo(get_db(), actor, body, key)


@router.get('/partners')
async def partners(actor=Depends(administrator)):
    return await ops.partners(get_db(), actor)


@router.post('/partners')
async def partner(body: models.Partner, actor=Depends(administrator), key: Optional[str] = Key):
    return await ops.save_partner(get_db(), actor, body, key)


@router.get('/reports')
async def reports(actor=Depends(administrator), start: Optional[str] = Query(None, max_length=10), end: Optional[str] = Query(None, max_length=10)):
    return await ops.reports(get_db(), actor, start, end)


@router.get('/routers')
async def routers(actor=Depends(administrator), search: Optional[str] = Search, online: Optional[bool] = None,
                  offset: int = Offset, limit: int = Limit):
    require(actor, 'routers.read')
    result = await fleet.list_routers(get_db(), actor, search=search, is_online=online, offset=offset, limit=limit)
    for row in result.get('routers', []):
        owners = await get_db().router_devices.find({'fleet_router_id': row['id'], 'status': {'$ne': 'revoked'}},
            {'_id': 0, 'user_id': 1, 'xray_client_id': 1, 'id': 1}).to_list(10)
        row['owners'] = owners
    result.update(offset=offset, limit=limit)
    return result


@router.get('/routers/{identity}')
async def router_detail(identity: str, actor=Depends(administrator)):
    require(actor, 'routers.read')
    result = await fleet.get_router(get_db(), identity)
    result['owners'] = await get_db().router_devices.find({'fleet_router_id': identity}, {'_id': 0, 'id': 1, 'user_id': 1,
        'xray_client_id': 1, 'status': 1, 'name': 1, 'last_seen_at': 1}).to_list(100)
    return result


class Inventory(models.Change):
    routers: list[fleet.InventoryInput]


@router.post('/routers', status_code=201)
async def inventory(body: Inventory, actor=Depends(administrator), key: Optional[str] = Key):
    require(actor, 'routers.write')
    if not 1 <= len(body.routers) <= 100:
        raise HTTPException(422, 'Добавляйте от 1 до 100 роутеров')
    async def apply(session):
        ids = []
        for data in body.routers:
            existing = await get_db().router_fleet.find_one({'asset_tag': data.asset_tag}, session=session)
            if existing:
                raise HTTPException(409, 'Инвентарный номер уже зарегистрирован')
            identity = str(__import__('uuid').uuid4())
            await get_db().router_fleet.insert_one({'id': identity, **data.model_dump(exclude_none=True),
                'created_at': now().isoformat(), 'updated_at': now().isoformat()}, session=session)
            await audit(get_db(), actor, 'inventory.created', 'router', identity, {'reason': body.reason, 'asset_tag': data.asset_tag}, session=session)
            ids.append(identity)
        return {'ids': ids}
    return await mutate(get_db(), actor, 'routers.inventory', body.model_dump(), key, apply)


class RouterCommand(models.Change):
    job: fleet.JobInput


@router.post('/router-commands', status_code=202)
async def router_command(body: RouterCommand, actor=Depends(administrator), key: Optional[str] = Key):
    require(actor, 'routers.diagnostics' if body.job.action == 'diagnostics' else 'routers.write')
    # Existing fleet service enforces supported capabilities, leases and owner
    # boundaries. Reuse its idempotency contract rather than bypassing it.
    if not key or key != body.job.idempotency_key:
        raise HTTPException(422, 'Идентификаторы команды должны совпадать')
    await external_request(actor, key, 'router.command', body, 'router',
                           body.job.router_ids[0] if len(body.job.router_ids) == 1 else 'bulk')
    result = await fleet.create_jobs(get_db(), actor, body.job.model_dump())
    await get_db().admin_audit.update_one({'_id': 'fleet:' + actor['sub'] + ':' + key}, {'$setOnInsert': {
        'at': now().isoformat(), 'actor_id': actor['sub'], 'actor_role': actor['role'], 'action': 'router.command_requested',
        'entity': 'router', 'entity_id': body.job.router_ids[0] if len(body.job.router_ids) == 1 else 'bulk',
        'details': {'reason': body.reason, 'action': body.job.action, 'router_ids': body.job.router_ids}}}, upsert=True)
    return result


@router.get('/ota')
async def ota_status(actor=Depends(administrator)):
    require(actor, 'routers.read')
    return {'releases': await ota.list_releases(get_db()), 'campaigns': await ota.list_campaigns(get_db())}


class OTARelease(models.Change):
    release: ota.RegisterInput


@router.post('/ota/releases')
async def register_release(body: OTARelease, actor=Depends(administrator), key: Optional[str] = Key):
    require(actor, 'routers.ota')
    await external_request(actor, key, 'ota.register', body, 'ota_release', body.release.release_id)
    return await ota.register_release(get_db(), actor, body.release.model_dump())


class OTACampaign(models.Change):
    campaign: ota.CampaignInput


@router.post('/ota/campaigns', status_code=202)
async def create_campaign(body: OTACampaign, actor=Depends(administrator), key: Optional[str] = Key):
    require(actor, 'routers.ota')
    if key != body.campaign.idempotency_key:
        raise HTTPException(422, 'Идентификаторы кампании должны совпадать')
    await external_request(actor, key, 'ota.campaign', body, 'ota_release', body.campaign.release_id)
    return await ota.create_campaign(get_db(), actor, body.campaign.model_dump())


@router.post('/ota/campaigns/{identity}/pause')
async def pause_campaign(identity: str, body: models.Change, actor=Depends(administrator), key: Optional[str] = Key):
    require(actor, 'routers.ota')
    await external_request(actor, key, 'ota.pause', body, 'ota_campaign', identity)
    return await ota.pause_campaign(get_db(), actor, identity)


@router.get('/notifications')
async def notifications(actor=Depends(administrator), offset: int = Offset, limit: int = Limit):
    require(actor, 'notifications.read')
    result = await page(get_db().admin_notifications, {}, 'id kind title user_id entity_id created_at status read_by delivery_status customer_delivery last_error', offset, limit)
    result['unread'] = await get_db().admin_notifications.count_documents({'read_by': {'$ne': actor['sub']}})
    return result


@router.post('/notifications/{identity}/read')
async def read_notification(identity: str, body: models.Change, actor=Depends(administrator), key: Optional[str] = Key):
    require(actor, 'notifications.read')
    async def apply(session):
        found = await get_db().admin_notifications.update_one({'_id': identity}, {'$addToSet': {'read_by': actor['sub']}}, session=session)
        if not found.matched_count:
            raise HTTPException(404, 'Уведомление не найдено')
        return {'id': identity}
    return await mutate(get_db(), actor, 'notifications.read:' + identity, body.model_dump(), key, apply)


@router.get('/notification-settings')
async def notification_settings(actor=Depends(administrator)):
    require(actor, 'settings.write')
    return {**DEFAULT_SETTINGS, **pick(await get_db().admin_settings.find_one({'_id': 'notifications'}) or {},
        'enabled expiry_days offline_minutes telegram_admin_id customer_notifications')}


@router.post('/notification-settings')
async def save_notifications(body: models.NotificationSettings, actor=Depends(administrator), key: Optional[str] = Key):
    require(actor, 'settings.write')
    async def apply(session):
        await get_db().admin_settings.update_one({'_id': 'notifications'}, {'$set': body.model_dump(exclude={'reason'})}, upsert=True, session=session)
        await audit(get_db(), actor, 'settings.notifications_updated', 'settings', 'notifications', body.model_dump(), session=session)
        return {'saved': True}
    return await mutate(get_db(), actor, 'settings.notifications', body.model_dump(), key, apply)
