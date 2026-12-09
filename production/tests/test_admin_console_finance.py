from datetime import timedelta
import pytest
from fastapi import HTTPException

from services.admin_console import finance, models, operations
from admin_console_fixtures import console_db, OWNER, NOW, key


def legacy(db, identity, source='oxypay', topup=False, **extra):
    row = {'id': identity, 'user_id': 'customer', 'status': 'paid', 'payment_method': source,
           'created_at': NOW.isoformat(), 'paid_at': NOW.isoformat(), 'settled_at': NOW.isoformat(),
           'quote': {'provider_minor': 90000, 'provider_currency': 'RUB', 'wallet_minor': 1000}, **extra}
    if topup: row['type'] = 'balance_topup'
    db.raw.orders.insert_one(row)
    db.raw.payment_receipts.insert_one({'_id': 'receipt:' + identity, 'order_id': identity, 'source': source, 'created_at': NOW.isoformat()})


@pytest.mark.asyncio
async def test_cash_wallet_sales_shadows_and_free_grants_are_not_double_counted(console_db):
    db = console_db
    legacy(db, 'topup', topup=True)
    legacy(db, 'wallet-purchase', source='balance')
    legacy(db, 'direct-purchase')
    legacy(db, 'shadow', commerce_order_id='retail')
    db.raw.commerce_orders.insert_one({'id': 'retail', 'kind': 'vpn', 'user_id': 'customer', 'status': 'paid', 'payment_method': 'xhub'})
    db.raw.commerce_receipts.insert_one({'_id': 'xhub:one', 'order_id': 'retail', 'currency': 'RUB', 'amount_minor': 45000, 'created_at': NOW.isoformat()})
    db.raw.admin_grants.insert_one({'_id': 'gift', 'basis': 'gift', 'user_id': 'customer'})
    report = await finance.report(db, '2026-11-25', '2026-11-25')
    totals = {r['currency']: r for r in report['currencies']}
    assert report['total'] == 4
    assert totals['RUB']['cash_in_minor'] == 225000
    assert totals['RUB']['sales_minor'] == 135000
    assert totals['RUB']['topup_minor'] == 90000
    assert totals['USD']['cash_in_minor'] == 0
    assert totals['USD']['sales_minor'] == 1000


@pytest.mark.asyncio
async def test_report_has_no_old_thousand_order_truncation_and_uses_moscow_day(console_db):
    db = console_db
    for index in range(1005): legacy(db, str(index))
    legacy(db, 'moscow-next-day', paid_at='2026-11-25T22:00:00+00:00')
    report = await finance.report(db, '2026-11-25', '2026-11-25', limit=10)
    assert report['total'] == 1005 and len(report['items']) == 10
    assert report['currencies'][0]['cash_in_minor'] == 1005 * 90000


@pytest.mark.asyncio
async def test_missing_evidence_is_reported_and_unknown_amount_never_guessed(console_db):
    db = console_db
    legacy(db, 'bad-amount', quote={})
    db.raw.orders.insert_one({'id': 'bad-receipt', 'settled_at': NOW.isoformat(), 'paid_at': NOW.isoformat()})
    db.raw.orders.insert_one({'id': 'unpaid', 'status': 'delivered', 'amount': 999999, 'paid_at': NOW.isoformat()})
    report = await finance.report(db, '2026-11-25', '2026-11-25')
    assert report['total'] == 0
    assert {w['code'] for w in report['warnings']} == {'missing_receipt', 'missing_frozen_amount'}


@pytest.mark.asyncio
async def test_recurring_refund_is_on_refund_day_and_currencies_remain_separate(console_db):
    db = console_db
    db.raw.xhub_subscriptions.insert_one({'_id': 'sub', 'user_id': 'customer'})
    db.raw.xhub_recurring_receipts.insert_one({'_id': 'xhub:renew', 'subscription_id': 'sub', 'order_id': 'first',
        'amount_minor': 45000, 'created_at': '2026-11-20T00:00:00Z', 'refunded_at': NOW.isoformat()})
    result = await finance.report(db, '2026-11-25', '2026-11-25')
    assert result['total'] == 1
    assert result['currencies'][0]['refund_minor'] == 45000
    assert result['currencies'][0]['cash_result_minor'] == -45000


def money_body(**values):
    return models.Money(kind='sale', amount_minor=45000, currency='RUB', category='subscription',
        occurred_at=NOW.isoformat(), reference=key(), user_id='customer', reason='Оплата наличными', **values)


@pytest.mark.asyncio
async def test_external_payment_is_retry_safe_and_partial_refunds_cannot_exceed_sale(console_db):
    db = console_db
    body, request_id = money_body(), key()
    first = await operations.record_money(db, OWNER, body, request_id)
    assert await operations.record_money(db, OWNER, body, request_id) == first
    assert db.raw.admin_money.count_documents({}) == 1
    for value in (20000, 25000):
        refund = models.Money(kind='refund', amount_minor=value, currency='RUB', category='subscription', occurred_at=NOW.isoformat(),
            reference=key(), user_id='customer', original_id=first['id'], reason='Возврат наличными')
        await operations.record_money(db, OWNER, refund, key())
    with pytest.raises(HTTPException) as error:
        await operations.record_money(db, OWNER, refund.model_copy(update={'amount_minor': 1, 'reference': key()}), key())
    assert error.value.status_code == 409
    assert db.raw.admin_money.count_documents({}) == 3


@pytest.mark.asyncio
async def test_reusing_key_with_changed_data_is_rejected(console_db):
    body, request_id = money_body(), key()
    await operations.record_money(console_db, OWNER, body, request_id)
    with pytest.raises(HTTPException) as error:
        await operations.record_money(console_db, OWNER, body.model_copy(update={'amount_minor': 1}), request_id)
    assert error.value.status_code == 409


def test_export_defuses_spreadsheet_formulas_and_keeps_integer_amounts():
    exported = finance.csv_export([{'id': '=WEBSERVICE("https://invalid")', 'reference': '@SUM(1)', 'amount_minor': 45000}])
    assert "'=WEBSERVICE" in exported and "'@SUM" in exported and '45000' in exported


@pytest.mark.asyncio
async def test_manual_renewal_is_separate_from_first_sale(console_db):
    body = money_body().model_copy(update={'renewal': True})
    await operations.record_money(console_db, OWNER, body, key())
    report = await finance.report(console_db, '2026-11-25', '2026-11-25')
    assert report['currencies'][0]['renewal_sales_minor'] == 45000
    assert report['currencies'][0]['first_sales_minor'] == 0


@pytest.mark.parametrize('start,end', [('2026-11-26','2026-11-25'), ('bad','2026-11-25'), ('2020-01-01','2026-11-25')])
def test_invalid_periods_are_rejected(start, end):
    with pytest.raises(HTTPException): finance.period(start, end)
