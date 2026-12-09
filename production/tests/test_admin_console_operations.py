import asyncio
from datetime import timedelta

import pytest
from fastapi import HTTPException

from services.admin_console import models, operations as ops, subscriptions as subs, worker
from services import router_devices, commerce
from admin_console_fixtures import console_db, OWNER, NOW, key


def grant_body(**values):
    return models.Grant(user_id='customer', name='VPN клиента', days=30, devices=2, reason='Выдача тестового доступа', **values)


@pytest.mark.asyncio
async def test_grant_retry_creates_one_group_and_never_marks_uninstalled_vpn_ready(console_db):
    db = console_db
    body, request_id = grant_body(), key()
    result = await subs.create(db, OWNER, body, request_id)
    assert await subs.create(db, OWNER, body, request_id) == result
    assert db.raw.xray_clients.count_documents({}) == 2
    assert db.raw.admin_money.count_documents({}) == 0
    assert {c['status'] for c in db.raw.xray_clients.find()} == {'provisioning'}
    assert db.raw.admin_audit.count_documents({'action': 'subscription.created'}) == 1
    groups = await subs.list_groups(db, OWNER)
    assert groups['total'] == 1 and groups['items'][0]['devices'] == 2
    assert 'sub_token' not in str(groups) and 'uuid' not in str(groups)


@pytest.mark.asyncio
async def test_explicit_grant_is_available_in_account_without_forging_purchase(console_db):
    db = console_db
    result = await subs.create(db, OWNER, grant_body(), key())
    client = db.raw.xray_clients.find_one()
    assert await router_devices.admin_account_access(db, client, 'customer', NOW) is None
    db.raw.xray_clients.update_many({}, {'$set': {'status': 'active'}})
    client = db.raw.xray_clients.find_one()
    access = await router_devices.router_access(db, client, 'customer', NOW)
    assert access['kind'] == 'admin_grant'
    assert await router_devices.router_access(db, client, 'other', NOW) is None
    assert await router_devices.paid_client(db, client, 'customer', NOW) is None
    db.raw.admin_grants.update_one({'_id': result['id']}, {'$set': {'client_ids': []}})
    assert await router_devices.router_access(db, client, 'customer', NOW) is None


@pytest.mark.asyncio
async def test_external_payment_cannot_be_reused_and_full_refund_disables_access(console_db):
    db = console_db
    payment = await ops.record_money(db, OWNER, models.Money(kind='sale', amount_minor=45000, currency='RUB', category='subscription',
        user_id='customer', occurred_at=NOW.isoformat(), reference='manual-receipt', reason='Оплата наличными'), key())
    body = grant_body(basis='external_payment', payment_id=payment['id'])
    granted = await subs.create(db, OWNER, body, key())
    with pytest.raises(HTTPException): await subs.create(db, OWNER, body, key())
    await ops.record_money(db, OWNER, models.Money(kind='refund', amount_minor=45000, currency='RUB', category='subscription',
        user_id='customer', original_id=payment['id'], occurred_at=NOW.isoformat(), reference='refund-receipt', reason='Вернули оплату'), key())
    assert {r['status'] for r in db.raw.xray_clients.find()} == {'refunded'}
    assert db.raw.admin_jobs.count_documents({'status': 'pending'}) == 1
    assert db.raw.admin_grants.count_documents({}) == 1


@pytest.mark.asyncio
async def test_bulk_is_atomic_and_deduplicates_aliases_of_one_group(console_db):
    db = console_db
    group = await subs.create(db, OWNER, grant_body(), key())
    db.raw.xray_clients.update_many({}, {'$set': {'status': 'active'}})
    body = models.Bulk(subscription_ids=[group['id'], 'missing'], reason='Пакетная компенсация',
                       change=models.SubscriptionChange(action='extend', days=7, reason='Пакетная компенсация'))
    before = db.raw.xray_clients.find_one()['expires_at']
    with pytest.raises(HTTPException): await subs.bulk(db, OWNER, body, key())
    assert db.raw.xray_clients.find_one()['expires_at'] == before
    profile_id = db.raw.xray_clients.find_one()['id']
    result = await subs.bulk(db, OWNER, body.model_copy(update={'subscription_ids': [group['id'], profile_id]}), key())
    assert len(result['items']) == 1
    assert db.raw.xray_clients.find_one()['expires_at'] == (NOW + timedelta(days=37)).isoformat()


@pytest.mark.asyncio
async def test_device_shrink_keeps_uuid_usage_and_expansion_does_not_reset_counters(console_db):
    db = console_db
    group = await subs.create(db, OWNER, grant_body(), key())
    db.raw.xray_clients.update_many({}, {'$set': {'status': 'active', 'traffic_used_bytes': 1234}})
    ids = [(c['id'], c['uuid']) for c in db.raw.xray_clients.find()]
    await subs.change(db, OWNER, group['id'], models.SubscriptionChange(action='limits', devices=1, reason='Изменение пакета'), key())
    assert db.raw.xray_clients.count_documents({'admin_device_disabled': True}) == 1
    await subs.change(db, OWNER, group['id'], models.SubscriptionChange(action='limits', devices=3, reason='Расширение пакета'), key())
    assert db.raw.xray_clients.count_documents({}) == 3
    for identity, vpn_uuid in ids:
        row = db.raw.xray_clients.find_one({'id': identity})
        assert row['uuid'] == vpn_uuid and row['traffic_used_bytes'] == 1234
    assert (await subs.list_groups(db, OWNER))['items'][0]['devices'] == 3


@pytest.mark.asyncio
async def test_failed_sync_retains_job_and_disabled_access(console_db, monkeypatch):
    db = console_db
    group = await subs.create(db, OWNER, grant_body(), key())
    await subs.change(db, OWNER, group['id'], models.SubscriptionChange(action='disable', reason='Запрос клиента'), key())
    monkeypatch.setattr(worker, 'control', lambda action: (_ for _ in ()).throw(TimeoutError()))
    await worker.sync_one(db)
    job = db.raw.admin_jobs.find_one()
    assert job['status'] == 'pending' and job['last_error'] == 'TimeoutError'
    assert {r['status'] for r in db.raw.xray_clients.find()} == {'disabled'}
    assert db.raw.admin_jobs.count_documents({}) == 1


@pytest.mark.asyncio
async def test_successful_sync_and_concurrent_disable_cannot_reactivate_access(console_db, monkeypatch):
    db = console_db
    group = await subs.create(db, OWNER, grant_body(), key())
    db.raw.xray_clients.update_many({}, {'$set': {'status': 'active'}})
    await subs.change(db, OWNER, group['id'], models.SubscriptionChange(action='retry', reason='Повтор настройки'), key())
    def sync(action):
        db.raw.xray_clients.update_many({}, {'$set': {'status': 'disabled', 'admin_pending_job_id': 'newer-job'}})
        return {'RU3': {'ready': True}, 'route_quorum': {'ingress_ready': ['RU3']}}
    monkeypatch.setattr(worker, 'control', sync)
    await worker.sync_one(db)
    assert {r['status'] for r in db.raw.xray_clients.find()} == {'disabled'}
    assert {r['admin_pending_job_id'] for r in db.raw.xray_clients.find()} == {'newer-job'}


@pytest.mark.asyncio
async def test_catalog_price_update_changes_new_quote_preserves_existing_order(console_db):
    db = console_db
    body = commerce.Purchase(idempotency_key=key(), kind='vpn')
    original = await commerce.create_order(db, 'customer', body)
    await ops.save_offer(db, OWNER, models.Offer(code='vpn_1m', price_minor=55000, active=True, reason='Обновление цены'), key())
    assert (await commerce.create_order(db, 'customer', body))['quote'] == original['quote']
    assert (await commerce.create_order(db, 'customer', commerce.Purchase(idempotency_key=key(), kind='vpn')))['quote']['amount_minor'] == 55000
    await ops.save_offer(db, OWNER, models.Offer(code='vpn_1m', price_minor=55000, active=False, reason='Пауза продаж'), key())
    with pytest.raises(HTTPException):
        await commerce.create_order(db, 'customer', commerce.Purchase(idempotency_key=key(), kind='vpn'))
    assert (await commerce.create_order(db, 'customer', body))['id'] == original['id']


@pytest.mark.asyncio
async def test_stock_transitions_and_cost_are_recorded_once(console_db):
    db = console_db
    db.raw.router_fleet.insert_one({'id': 'router', 'asset_tag': 'RD23-001'})
    body = models.Stock(router_id='router', state='purchased', purchase_cost_minor=350000, currency='RUB', reason='Закупка партии')
    request_id = key()
    await ops.update_stock(db, OWNER, body, request_id)
    await ops.update_stock(db, OWNER, body, request_id)
    assert db.raw.admin_money.count_documents({'category': 'procurement'}) == 1
    with pytest.raises(HTTPException):
        await ops.update_stock(db, OWNER, body.model_copy(update={'state': 'delivered', 'user_id': 'customer'}), key())
    assert db.raw.admin_stock.find_one()['state'] == 'purchased'
    await ops.update_stock(db, OWNER, body.model_copy(update={'state': 'prepared'}), key())
    await ops.update_stock(db, OWNER, body.model_copy(update={'state': 'sold', 'user_id': 'customer'}), key())
    assert db.raw.admin_money.count_documents({'category': 'procurement'}) == 1


@pytest.mark.asyncio
async def test_support_stock_update_preserves_hidden_cost_currency(console_db):
    db = console_db
    db.raw.router_fleet.insert_one({'id': 'router', 'asset_tag': 'RD23-001'})
    await ops.update_stock(db, OWNER, models.Stock(router_id='router', state='purchased', purchase_cost_minor=3000,
        currency='USD', reason='Закупка роутера'), key())
    await ops.update_stock(db, {'sub': 'support', 'role': 'support'}, models.Stock(router_id='router', state='prepared', reason='Подготовка завершена'), key())
    assert db.raw.admin_stock.find_one()['currency'] == 'USD'
    assert db.raw.admin_money.find_one()['currency'] == 'USD'


@pytest.mark.asyncio
async def test_notification_generation_is_deduplicated_and_sending_is_opt_in(console_db, monkeypatch):
    db = console_db
    body = grant_body().model_copy(update={'days': 2})
    await subs.create(db, OWNER, body, key())
    db.raw.xray_clients.update_many({}, {'$set': {'status': 'active'}})
    await worker.generate_notifications(db, worker.DEFAULT_SETTINGS)
    await worker.generate_notifications(db, worker.DEFAULT_SETTINGS)
    assert db.raw.admin_notifications.count_documents({}) == 1
    assert db.raw.admin_notifications.find_one()['customer_delivery'] == 'disabled'
    from services import commerce_telegram
    async def forbidden(*args): pytest.fail('Messages must remain disabled by default')
    monkeypatch.setattr(commerce_telegram, 'bot_call', forbidden)
    await worker.deliver_one(db, worker.DEFAULT_SETTINGS)
