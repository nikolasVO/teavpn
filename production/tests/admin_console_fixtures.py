"""Async Mongo-shaped fixtures; only disposable in-memory data is used."""
import asyncio
import copy
import uuid
from datetime import datetime, timezone

import mongomock
import pytest

from core import dependencies
from services import billing
from services.admin_console import common

NOW = datetime(2026, 11, 25, 12, tzinfo=timezone.utc)
OWNER = {'sub': 'owner', 'role': 'superadmin'}


class Cursor:
    def __init__(self, raw): self.raw = raw
    def sort(self, *args): self.raw = self.raw.sort(*args); return self
    def skip(self, *args): self.raw = self.raw.skip(*args); return self
    def limit(self, *args): self.raw = self.raw.limit(*args); return self
    async def to_list(self, length): return list(self.raw)[:length]


class Collection:
    def __init__(self, raw): self.raw = raw
    def find(self, *args, **kwargs):
        kwargs.pop('session', None)
        return Cursor(self.raw.find(*args, **kwargs))
    def aggregate(self, *args, **kwargs):
        kwargs.pop('session', None)
        return Cursor(self.raw.aggregate(*args, **kwargs))
    def __getattr__(self, name):
        async def call(*args, **kwargs):
            kwargs.pop('session', None)
            return getattr(self.raw, name)(*args, **kwargs)
        return call


class Database:
    def __init__(self):
        self.raw = mongomock.MongoClient().admin_console_fixture
        self.lock = asyncio.Lock()
    def __getattr__(self, name): return Collection(self.raw[name])
    def __getitem__(self, name): return Collection(self.raw[name])


async def transaction(db, callback):
    # This verifies application atomicity/rollback, not MongoDB's isolation.
    async with db.lock:
        snapshot = {name: list(db.raw[name].find()) for name in db.raw.list_collection_names()}
        try:
            return await callback(None)
        except Exception:
            for name in db.raw.list_collection_names():
                db.raw[name].delete_many({})
            for name, rows in snapshot.items():
                if rows: db.raw[name].insert_many(copy.deepcopy(rows))
            raise


@pytest.fixture
def console_db(monkeypatch):
    db = Database()
    for role in ('superadmin', 'support', 'sales', 'finance', 'viewer'):
        identity = 'owner' if role == 'superadmin' else role
        db.raw.admins.insert_one({'id': identity, 'username': identity, 'role': role, 'status': 'active'})
    db.raw.users.insert_many([{'id': 'customer', 'email': 'client@example.test', 'name': 'Клиент', 'status': 'active',
                               'created_at': NOW.isoformat(), 'created_by': 'sales'},
                              {'id': 'other', 'email': 'other@example.test', 'status': 'active', 'created_at': NOW.isoformat()}])
    db.raw.admin_money.create_index([('kind', 1), ('reference', 1)], unique=True)
    db.raw.admin_partners.create_index('code', unique=True)
    monkeypatch.setattr(common, 'transaction', transaction)
    monkeypatch.setattr(billing, 'transaction', transaction)
    from services import router_fleet
    monkeypatch.setattr(router_fleet, 'transaction', transaction)
    monkeypatch.setattr(common, 'now', lambda: NOW)
    from services.admin_console import finance, subscriptions, operations, worker
    for module in (finance, subscriptions, operations, worker):
        monkeypatch.setattr(module, 'now', lambda: NOW)
    previous = dependencies._db
    dependencies.set_database(db)
    yield db
    dependencies.set_database(previous)


def key(): return str(uuid.uuid4())


def token(role='superadmin'):
    return dependencies.create_jwt_token('owner' if role == 'superadmin' else role, role)


def headers(role='superadmin', identity=None):
    return {'Authorization': 'Bearer ' + token(role), 'Idempotency-Key': identity or key()}
