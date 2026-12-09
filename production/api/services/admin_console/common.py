"""Atomic audited writes with retry-safe request IDs."""
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError
from services.billing import transaction


def now():
    return datetime.now(timezone.utc)


def parse_date(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=value.tzinfo or timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return parsed.replace(tzinfo=parsed.tzinfo or timezone.utc)
    except (TypeError, ValueError):
        return None


def pick(row, fields):
    return {key: row[key] for key in fields.split() if key in row}


def search_query(text, fields):
    return {'$or': [{field: {'$regex': re.escape(text), '$options': 'i'}} for field in fields.split()]} if text else {}


async def page(collection, query, fields, offset=0, limit=50, sort='created_at'):
    total = await collection.count_documents(query)
    rows = await collection.find(query, {**{k: 1 for k in fields.split()}, '_id': 0}).sort(sort, -1).skip(offset).limit(limit).to_list(limit)
    return {'items': rows, 'total': total, 'offset': offset, 'limit': limit}


async def audit(db, actor, action, entity, entity_id, details=None, session=None, event_id=None, user_id=None):
    record = {'_id': event_id or str(uuid.uuid4()), 'at': now().isoformat(), 'actor_id': actor['sub'],
              'actor_role': actor['role'], 'action': action, 'entity': entity, 'entity_id': entity_id,
              'user_id': user_id, 'details': details or {}}
    await db.admin_audit.insert_one(record, session=session)


async def mutate(db, actor, operation, body, request_id, callback):
    try:
        if str(uuid.UUID(request_id)) != request_id:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(422, 'Требуется UUID в заголовке Idempotency-Key') from None
    digest = hashlib.sha256(json.dumps({'operation': operation, 'body': body}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    key = actor['sub'] + ':' + request_id

    async def apply(session):
        existing = await db.admin_requests.find_one({'_id': key}, session=session)
        if existing:
            if existing['digest'] != digest:
                raise HTTPException(409, 'Идентификатор запроса уже использован для другой операции')
            return existing['result']
        result = await callback(session)
        await db.admin_requests.insert_one({'_id': key, 'digest': digest, 'operation': operation,
                                            'result': result, 'created_at': now().isoformat()}, session=session)
        return result
    try:
        return await transaction(db, apply)
    except DuplicateKeyError:
        existing = await db.admin_requests.find_one({'_id': key})
        if existing and existing['digest'] == digest:
            return existing['result']
        raise HTTPException(409, 'Запись уже существует или запрос конфликтует с другой операцией') from None


async def ensure_indexes(db):
    indexes = {
        'admin_audit': [('at', -1), ('user_id', 1), ('entity_id', 1)],
        'admin_money': [('occurred_at', -1), ('user_id', 1)],
        'admin_notes': [('user_id', 1), ('created_at', -1)],
        'admin_tickets': [('user_id', 1), ('status', 1), ('created_at', -1)],
        'admin_stock': [('state', 1), ('user_id', 1)],
        'admin_jobs': [('status', 1), ('next_at', 1)],
        'admin_notifications': [('status', 1), ('created_at', -1)],
        'orders': [('paid_at', -1)], 'commerce_orders': [('paid_at', -1)],
    }
    for name, keys in indexes.items():
        for key, direction in keys:
            await db[name].create_index([(key, direction)])
    await db.admin_money.create_index([('kind', 1), ('reference', 1)], unique=True)
    await db.admin_partners.create_index('code', unique=True)
    # Existing usernames are not rewritten; duplicate historical identities must
    # be reconciled explicitly before staff management can add an identical one.
    await db.admin_staff_guard.update_one({'_id': 'writes'}, {'$setOnInsert': {'version': 0}}, upsert=True)
