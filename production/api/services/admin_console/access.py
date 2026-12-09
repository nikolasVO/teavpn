"""Explicit permissions, including for accounts whose roles predate the console."""
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from core.dependencies import _verified_administrator, security

PERMISSIONS = {
    'superadmin': {'*'},
    'support': {'overview', 'customers.read', 'customers.write', 'subscriptions.read',
                'subscriptions.write', 'routers.read', 'routers.diagnostics', 'stock.write', 'tickets.read',
                'tickets.write', 'events.read', 'notifications.read'},
    'sales': {'overview', 'customers.read', 'customers.write', 'subscriptions.read',
              'subscriptions.create', 'tickets.read', 'tickets.write'},
    'finance': {'overview', 'finance.read', 'finance.write', 'customers.read',
                'reports.read', 'partners.read', 'partners.write', 'events.read'},
    'viewer': {'overview', 'customers.read', 'subscriptions.read', 'routers.read',
               'tickets.read', 'events.read', 'notifications.read'},
}


async def administrator(credentials: HTTPAuthorizationCredentials = Depends(security)):
    return await _verified_administrator(credentials, tuple(PERMISSIONS))


def allowed(actor, permission):
    rights = PERMISSIONS.get(actor.get('role'), set())
    return '*' in rights or permission in rights


def require(actor, permission):
    if not allowed(actor, permission):
        raise HTTPException(403, 'Недостаточно прав для этой операции')


def permissions(actor):
    return sorted(PERMISSIONS.get(actor.get('role'), set()))
