"""Profile issuance rights are separate from general administration."""
import copy
from datetime import datetime
from types import SimpleNamespace

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from core import dependencies
from routes import xray
from routes.admin import router as admin_router
from test_router_fleet import Collection


class Profiles(Collection):
    def __init__(self):
        super().__init__(("manual_request_key",))

    async def create_indexes(self, models, **kwargs):
        assert kwargs == {'commitQuorum': 'majority', 'maxTimeMS': 10000}
        assert len(models) == 1 and models[0].document['unique'] is True
        assert models[0].document['partialFilterExpression'] == {'manual_request_key': {'$type': 'string'}}
        self.indexes.extend((model.document, kwargs) for model in models)

    def find(self, query, projection=None, **kwargs):
        return super().find(query, **kwargs)

    async def update_one(self, query, updates, **kwargs):
        before = await self.find_one(query)
        result = await super().update_one(query, updates, **kwargs)
        if before and result.matched_count:
            row = next(r for r in self.documents if r['id'] == before['id'])
            for key, operation in updates.get('$push', {}).items():
                row[key] = (row.get(key, []) + copy.deepcopy(operation['$each']))[operation['$slice']:]
        return result


@pytest.fixture
def database(monkeypatch):
    db = SimpleNamespace(admins=Collection(), xray_clients=Profiles())
    db.admins.documents = [
        {"id": "sales-a", "role": "sales", "status": "active"},
        {"id": "sales-b", "role": "sales", "status": "active"},
        {"id": "owner", "role": "superadmin", "status": "active"},
        {"id": "support", "role": "support", "status": "active"},
    ]
    monkeypatch.setattr(dependencies, "_db", db)
    monkeypatch.setattr(xray, "_generate_vless_link", lambda *args, **kwargs: "vless://synthetic")
    monkeypatch.setattr(xray, "_sync_remote_servers", lambda clients: {"RU3": {"ready": True}})
    return db


@pytest_asyncio.fixture
async def client(database):
    app = FastAPI()
    app.include_router(xray.router, prefix="/api")
    app.include_router(admin_router, prefix="/api")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as value:
        yield value


def headers(identity="sales-a", role="sales"):
    return {"Authorization": "Bearer " + dependencies.create_jwt_token(identity, role)}


def profile(identity, **changes):
    return {"id": identity, "uuid": identity, "name": identity, "created_by": identity,
            "ownership": "manual_admin_grant", "status": "active", "created_at": "2026-11-01",
            "sub_token": "a" * 64, **changes}


@pytest.mark.asyncio
async def test_sales_only_sees_own_manual_profiles_including_total(database, client):
    database.xray_clients.documents = [profile("sales-a"), profile("sales-b"),
        profile("old-order", created_by="sales-a", ownership="purchase")]
    result = await client.get("/api/admin/xray/clients?status=active", headers=headers())
    assert result.status_code == 200
    assert result.json()["total"] == 1
    assert [row["id"] for row in result.json()["clients"]] == ["sales-a"]
    assert (await client.get("/api/admin/xray/clients?status=expired", headers=headers())).json()["total"] == 0


@pytest.mark.asyncio
async def test_create_assigns_ownership_and_new_secret_even_with_spoofed_fields(database, client):
    existing = profile("sales-b", email="same@example.org")
    database.xray_clients.documents = [copy.deepcopy(existing)]
    response = await client.post("/api/admin/xray/clients", headers=headers(), json={
        "name": " Client ", "email": "same@example.org", "expires_days": 30,
        "created_by": "sales-b", "ownership": "purchase", "id": "sales-b",
        "status": "active", "sub_token": "b" * 64, "expires_at": "2099-01-01"})
    assert response.status_code == 202
    result = response.json()
    assert result["created_by"] == "sales-a" and result["ownership"] == "manual_admin_grant"
    assert result["status"] == "provisioning" and result["name"] == "Client"
    assert result["id"] != existing["id"] and result["sub_token"] != existing["sub_token"]
    assert "sub_url" not in result
    assert 29 < (datetime.fromisoformat(result["expires_at"]) - datetime.fromisoformat(result["created_at"])).total_seconds() / 86400 <= 30
    assert database.xray_clients.documents[0] == existing


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [{"expires_days": 0}, {"expires_days": 367}, {"expires_days": None},
    {"expires_days": -1}, {"name": "   "}, {"name": "a" * 101}, {"traffic_limit_gb": 0}])
async def test_invalid_grant_is_rejected_before_any_write(database, client, changes):
    result = await client.post("/api/admin/xray/clients", headers=headers(), json={"name": "Client", **changes})
    assert result.status_code == 422
    assert not database.xray_clients.documents


@pytest.mark.asyncio
@pytest.mark.parametrize("path,method", [("/api/admin/stats", "GET"), ("/api/admin/users", "GET"),
    ("/api/admin/xray/clients/other/toggle", "POST"),
    ("/api/admin/xray/clients/other/extend", "POST"), ("/api/admin/xray/sync-config", "POST"),
    ("/api/admin/xray/server-info", "GET")])
async def test_sales_cannot_use_general_admin_or_other_profile_mutations(client, path, method):
    assert (await client.request(method, path, headers=headers())).status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [{"status": "disabled"}, {"role": "support"}, {"id": "replaced"}])
async def test_issued_token_is_revalidated_against_current_admin(database, client, changes):
    database.admins.documents[0].update(changes)
    assert (await client.get("/api/admin/xray/clients", headers=headers())).status_code == 401


@pytest.mark.asyncio
async def test_anonymous_and_customer_tokens_cannot_issue(database, client):
    for auth, expected in [({}, 401), (headers("customer", "user"), 403)]:
        assert (await client.get("/api/admin/xray/clients", headers=auth)).status_code == expected
        assert (await client.post("/api/admin/xray/clients", headers=auth, json={"name": "Denied"})).status_code == expected
    assert not database.xray_clients.documents


@pytest.mark.asyncio
@pytest.mark.parametrize("identity,role", [("owner", "superadmin"), ("support", "support")])
async def test_existing_admin_roles_keep_catalog_access(database, client, identity, role):
    database.xray_clients.documents = [profile("sales-a"), profile("sales-b")]
    result = await client.get("/api/admin/xray/clients", headers=headers(identity, role))
    assert result.status_code == 200 and result.json()["total"] == 2


@pytest.mark.asyncio
async def test_sync_failure_never_publishes_ready_profile(database, client, monkeypatch):
    def failed(clients):
        raise RuntimeError("Synthetic unavailable ingress")
    monkeypatch.setattr(xray, "_sync_remote_servers", failed)
    result = await client.post("/api/admin/xray/clients", headers=headers(), json={"name": "Pending"})
    assert result.status_code == 202
    assert database.xray_clients.documents[0]["status"] == "provisioning"


@pytest.mark.asyncio
async def test_retrying_same_request_does_not_create_duplicate_or_extend_expiry(database, client):
    import asyncio
    key = "00000000-1111-4222-8333-444444444444"
    auth = {**headers(), "Idempotency-Key": key}
    first, second = await asyncio.gather(*[client.post("/api/admin/xray/clients", headers=auth,
        json={"name": "Same request", "expires_days": 30}) for _ in range(2)])
    assert first.status_code == second.status_code == 202
    assert first.json()['id'] == second.json()['id']
    assert first.json()['expires_at'] == second.json()['expires_at']
    assert len(database.xray_clients.documents) == 1
    changed = await client.post("/api/admin/xray/clients", headers=auth, json={"name": "Changed"})
    assert changed.status_code == 409
    other = await client.post("/api/admin/xray/clients", headers={**headers('sales-b'), "Idempotency-Key": key}, json={"name": "Same request", "expires_days": 30})
    assert other.status_code == 202 and other.json()['id'] != first.json()['id']


@pytest.mark.asyncio
async def test_invalid_request_key_fails_without_creating_profile(database, client):
    result = await client.post("/api/admin/xray/clients", headers={**headers(), "Idempotency-Key": "broken"}, json={"name": "Denied"})
    assert result.status_code == 422 and not database.xray_clients.documents


@pytest.mark.asyncio
async def test_sales_deletion_is_scoped_and_immediately_denies_subscription(database, client, monkeypatch):
    from services import manual_profiles, subscriptions
    monkeypatch.setattr(manual_profiles, 'control', lambda *args: pytest.fail('DELETE must not wait on servers'))
    auth = {**headers(), 'Idempotency-Key': '00000000-1111-4222-8333-444444444444'}
    original = (await client.post('/api/admin/xray/clients', headers=auth, json={'name': 'Delete probe'})).json()
    row = database.xray_clients.documents[0]
    row.update(status='active', relay_ingress_ready=['RU3'])
    database.xray_clients.documents.extend([profile('sales-b'), profile('purchased', created_by='sales-a', ownership='purchase')])
    for denied in ('sales-b', 'purchased', 'missing'):
        assert (await client.delete('/api/admin/xray/clients/' + denied, headers=headers())).status_code == 404
    for _ in range(2):
        result = await client.delete('/api/admin/xray/clients/' + original['id'], headers=headers())
        assert result.status_code == 202 and result.json()['status'] == 'deleting'
    assert row['deletion_targets'] == ['RU3', 'RU4'] and row['deletion_attempts'] == 0
    with pytest.raises(subscriptions.HTTPException) as error:
        await subscriptions.subscription_response(database, original['sub_token'])
    assert error.value.status_code == 404
    assert (await client.post('/api/admin/xray/clients', headers=auth, json={'name': 'Delete probe'})).status_code == 410
    assert len(database.xray_clients.documents) == 3


@pytest.mark.asyncio
async def test_deleted_tombstone_hidden_and_cannot_be_reactivated(database, client):
    database.xray_clients.documents = [profile('sales-a', status='deleted')]
    for suffix in ('', '?status=deleted'):
        result = await client.get('/api/admin/xray/clients' + suffix, headers=headers())
        assert result.json()['clients'] == [] and result.json()['total'] == 0
    assert (await client.delete('/api/admin/xray/clients/sales-a', headers=headers())).json()['status'] == 'deleted'
    for path in ('toggle', 'extend'):
        response = await client.post('/api/admin/xray/clients/sales-a/' + path, headers=headers('owner', 'superadmin'))
        assert response.status_code == 404
