"""Read verified receipts once, excluding retail shadows and wallet transfers.

Cash receipts and sales are separate columns. No live FX conversion is used.
Historical amounts without a frozen quote are flagged instead of guessed.
"""
import csv
import io
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from .common import now, parse_date, pick

ZONE = ZoneInfo('Europe/Moscow')


def period(start=None, end=None):
    current = now().astimezone(ZONE)
    start = start or current.replace(day=1).date().isoformat()
    end = end or current.date().isoformat()
    try:
        first = date.fromisoformat(start)
        last = date.fromisoformat(end)
        if not 0 <= (last - first).days <= 365:
            raise ValueError()
    except (ValueError, TypeError):
        raise HTTPException(422, 'Выберите период от 1 до 366 дней в формате ГГГГ-ММ-ДД') from None
    return first, last


def inside(timestamp, first, last):
    value = parse_date(timestamp)
    return bool(value and first <= value.astimezone(ZONE).date() <= last)


def amount(value):
    try:
        number = Decimal(str(value))
        return int(number) if number.is_finite() and number == number.to_integral_value() and number >= 0 else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def event(identity, timestamp, user_id, order_id, currency, value, *, kind='sale', source='', category='subscription',
          cash=True, sale=True, renewal=False, status='confirmed', **extra):
    return {'id': identity, 'occurred_at': timestamp, 'user_id': user_id, 'order_id': order_id,
            'currency': currency, 'amount_minor': value, 'kind': kind, 'source': source, 'category': category,
            'cash_in_minor': value if cash and kind in ('sale', 'topup') else 0,
            'sales_minor': value if sale and kind == 'sale' else 0,
            'refund_minor': value if kind == 'refund' else 0,
            'expense_minor': value if kind == 'expense' else 0,
            'cash_out_minor': value if kind == 'expense' or (kind == 'refund' and cash) else 0,
            'renewal': renewal, 'status': status, **extra}


async def rows(db, first, last, user_id=None):
    # Receipts are the settlement evidence. The order's current fulfillment
    # status cannot turn an unpaid draft into revenue or hide a paid failure.
    result, warnings, seen = [], [], set()
    user_query = {'user_id': user_id} if user_id else {}
    legacy = await db.orders.find({**user_query, 'settled_at': {'$exists': True}, 'commerce_order_id': {'$exists': False}}).to_list(None)
    legacy_ids = [o['id'] for o in legacy]
    receipts = await db.payment_receipts.find({'order_id': {'$in': legacy_ids}}).to_list(None)
    legacy_receipts = {r['order_id']: r for r in receipts}
    payments = await db.xhub_payments.find(user_query).to_list(None)
    payment_by_order = {(p.get('scope'), p.get('order_id')): p for p in payments}
    for order in legacy:
        receipt = legacy_receipts.get(order['id'])
        # Wallet renewals use their transaction ledger as the receipt.
        if not receipt and order.get('is_auto_renewal'):
            receipt = await db.wallet_ledger.find_one({'_id': order['id'], 'source': 'wallet_renewal'})
        if not receipt:
            if inside(order.get('paid_at'), first, last):
                warnings.append({'order_id': order['id'], 'code': 'missing_receipt'})
            continue
        source = order.get('payment_method') or receipt.get('source')
        quote = order.get('quote') or {}
        is_wallet = source in ('balance', 'wallet_renewal')
        currency = 'USD' if is_wallet else quote.get('provider_currency')
        value = amount(quote.get('wallet_minor') if is_wallet else quote.get('provider_minor'))
        if value is None or currency not in ('RUB', 'USD', 'KZT', 'XTR'):
            if inside(order.get('paid_at'), first, last):
                warnings.append({'order_id': order['id'], 'code': 'missing_frozen_amount'})
            continue
        topup = order.get('type') == 'balance_topup'
        identity = 'legacy:' + str(receipt.get('_id', order['id']))
        row = event(identity, order.get('paid_at', receipt.get('created_at')), order.get('user_id'), order['id'], currency, value,
                    kind='topup' if topup else 'sale', source=source, cash=not is_wallet, sale=not topup,
                    renewal=bool(order.get('is_auto_renewal') or order.get('original_order_id')))
        if order.get('discount') and quote.get('currency'):
            from services.money import minor
            row.update(discount_minor=minor(order['discount']), discount_currency=quote['currency'])
        result.append(row)
        payment = payment_by_order.get(('legacy', order['id']))
        if order.get('status') == 'refunded' or (payment and payment.get('provider_status') == 'refunded'):
            refund_at = (payment or {}).get('refunded_at')
            if refund_at:
                result.append(event(identity + ':refund', refund_at, row['user_id'], row['order_id'], currency, value,
                                    kind='refund', source=source, cash=not is_wallet, sale=False))
            else:
                warnings.append({'order_id': order['id'], 'code': 'refund_date_unknown'})

    commerce_orders = await db.commerce_orders.find(user_query).to_list(None)
    commerce = {o['id']: o for o in commerce_orders}
    for receipt in await db.commerce_receipts.find({'order_id': {'$in': list(commerce)}}).to_list(None):
        order = commerce[receipt['order_id']]
        currency = receipt.get('currency')
        value = amount(receipt.get('total_amount') if currency == 'XTR' else receipt.get('amount_minor'))
        identity = 'commerce:' + str(receipt['_id'])
        if value is None or currency not in ('RUB', 'USD', 'KZT', 'XTR'):
            warnings.append({'order_id': order['id'], 'code': 'missing_frozen_amount'})
            continue
        category = 'router' if order.get('kind') in ('router', 'router_renewal') else 'combined' if order.get('kind') == 'combined' else 'subscription'
        result.append(event(identity, receipt.get('created_at'), order.get('user_id'), order['id'], currency, value,
                            source=order.get('payment_method', receipt.get('provider', '')), category=category,
                            renewal=order.get('kind') == 'router_renewal'))
        payment = payment_by_order.get(('commerce', order['id']))
        if order.get('status') == 'refunded' or (payment and payment.get('provider_status') == 'refunded'):
            if (payment or {}).get('refunded_at'):
                result.append(event(identity + ':refund', payment['refunded_at'], order.get('user_id'), order['id'], currency, value,
                                    kind='refund', source=order.get('payment_method'), category=category))
            else:
                warnings.append({'order_id': order['id'], 'code': 'refund_date_unknown'})

    subscriptions = await db.xhub_subscriptions.find(user_query).to_list(None)
    subscription_map = {s['_id']: s for s in subscriptions}
    for receipt in await db.xhub_recurring_receipts.find({'subscription_id': {'$in': list(subscription_map)}}).to_list(None):
        sub = subscription_map[receipt['subscription_id']]
        value = amount(receipt.get('amount_minor'))
        if value is None:
            warnings.append({'order_id': receipt.get('order_id'), 'code': 'missing_frozen_amount'})
            continue
        identity = 'recurring:' + str(receipt['_id'])
        result.append(event(identity, receipt.get('created_at'), sub.get('user_id'), receipt.get('order_id'), 'RUB', value,
                            source='xhub_recurring', renewal=True))
        if receipt.get('refunded_at'):
            result.append(event(identity + ':refund', receipt['refunded_at'], sub.get('user_id'), receipt.get('order_id'),
                                'RUB', value, kind='refund', source='xhub_recurring'))

    for entry in await db.admin_money.find(user_query).to_list(None):
        result.append(event('manual:' + entry['_id'], entry['occurred_at'], entry.get('user_id'), entry.get('order_id'),
                            entry['currency'], entry['amount_minor'], kind=entry['kind'], source='manual', category=entry['category'],
                            renewal=entry.get('renewal', False), reference=entry['reference'],
                            original_id=entry.get('original_id'), partner_id=entry.get('partner_id')))
    filtered = []
    for row in result:
        if row['id'] not in seen and inside(row['occurred_at'], first, last):
            seen.add(row['id'])
            filtered.append(row)
    return sorted(filtered, key=lambda r: (parse_date(r['occurred_at']), r['id']), reverse=True), warnings


def summarize(items):
    currencies = {}
    daily = {}
    for row in items:
        code = row['currency']
        totals = currencies.setdefault(code, {'currency': code, 'cash_in_minor': 0, 'sales_minor': 0, 'refund_minor': 0,
                                              'expense_minor': 0, 'cash_out_minor': 0, 'first_sales_minor': 0,
                                              'renewal_sales_minor': 0, 'subscription_sales_minor': 0, 'router_sales_minor': 0,
                                              'combined_sales_minor': 0, 'sale_count': 0, 'topup_minor': 0})
        for key in ('cash_in_minor', 'sales_minor', 'refund_minor', 'expense_minor', 'cash_out_minor'):
            totals[key] += row[key]
        if row['kind'] == 'sale':
            totals['sale_count'] += 1
            totals['renewal_sales_minor' if row['renewal'] else 'first_sales_minor'] += row['sales_minor']
            category_key = row['category'] + '_sales_minor'
            if category_key in totals:
                totals[category_key] += row['sales_minor']
        if row['kind'] == 'topup':
            totals['topup_minor'] += row['amount_minor']
        date = parse_date(row['occurred_at']).astimezone(ZONE).date().isoformat()
        day = daily.setdefault((date, code), {'date': date, 'currency': code, 'cash_in_minor': 0, 'sales_minor': 0, 'cash_out_minor': 0})
        for key in ('cash_in_minor', 'sales_minor', 'cash_out_minor'):
            day[key] += row[key]
    for totals in currencies.values():
        totals['cash_result_minor'] = totals['cash_in_minor'] - totals['cash_out_minor']
        totals['sales_result_minor'] = totals['sales_minor'] - totals['refund_minor'] - totals['expense_minor']
        totals['average_sale_minor'] = round(totals['sales_minor'] / totals['sale_count']) if totals['sale_count'] else 0
    return {'currencies': list(currencies.values()), 'daily': sorted(daily.values(), key=lambda d: (d['date'], d['currency']))}


async def report(db, start=None, end=None, *, user_id=None, kind=None, currency=None, source=None, category=None, offset=0, limit=50):
    first, last = period(start, end)
    items, warnings = await rows(db, first, last, user_id)
    items = [r for r in items if (not kind or r['kind'] == kind) and (not currency or r['currency'] == currency)
             and (not source or r['source'] == source) and (not category or r['category'] == category)]
    discounts = defaultdict(int)
    for item in items:
        if item.get('discount_currency'):
            discounts[item['discount_currency']] += item['discount_minor']
    grants_query = {'user_id': user_id} if user_id else {}
    grants = [pick(g, 'user_id name basis created_at') | {'id': g['_id']} for g in await db.admin_grants.find(grants_query).to_list(None)
              if g.get('basis') in ('test', 'gift', 'compensation') and inside(g.get('created_at'), first, last)]
    return {'start': first.isoformat(), 'end': last.isoformat(), 'timezone': 'Europe/Moscow', **summarize(items),
            'items': items[offset:offset + limit], 'total': len(items), 'offset': offset, 'limit': limit,
            'discounts': [{'currency': code, 'amount_minor': value} for code, value in discounts.items()],
            'free_grants': {'total': len(grants), 'items': grants[:200]},
            'warnings': warnings, 'expense_coverage': 'entered_expenses_only',
            'notes': ['Пополнения кошелька входят в поступления; покупки с кошелька — в продажи.',
                      'Валюты не суммируются. Результат учитывает только внесённые расходы; это управленческий отчёт.']}


def csv_export(items):
    stream = io.StringIO(newline='')
    fields = ['id', 'occurred_at', 'user_id', 'order_id', 'kind', 'category', 'source', 'currency', 'amount_minor',
              'cash_in_minor', 'sales_minor', 'refund_minor', 'expense_minor', 'reference']
    writer = csv.DictWriter(stream, fieldnames=fields, extrasaction='ignore')
    writer.writeheader()
    for row in items:
        # Spreadsheet formula injection also applies to user names/references.
        writer.writerow({k: "'" + v if isinstance(v, str) and v[:1] in ('=', '+', '-', '@', '\t', '\r', '\n') else v
                         for k, v in row.items()})
    return '\ufeff' + stream.getvalue()
