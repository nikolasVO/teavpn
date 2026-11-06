"""Explicit router grants and account issuance without Mongo or live VPN nodes."""
import asyncio
import copy
import json
import uuid

import bcrypt
from fastapi import FastAPI, HTTPException
import httpx
import pytest

from core import dependencies
from services import router_devices as devices
from services import router_provisioning as service
from test_router_fleet import Collection, Database, ADMIN, SUPPORT


class ProjectionCollection(Collection):
    def find(self, query, projection=None, **kwargs):
        return super().find(query, **kwargs)


class RateCollection(Collection):
    async def find_one_and_update(self, query, updates, **kwargs):
        await self.update_one(query, updates, **kwargs)
        return await self.find_one(query)


@pytest.fixture
def database(monkeypatch):
    db = Database()
    for name in ("users", "orders", "xray_clients", "router_operator_grants", "router_pairings", "router_devices",
                 "router_rate_limits", "router_test_grants"):
        setattr(db, name, ProjectionCollection(("id", "identity_key") if name == "users" else ("id",)))
    db.router_rate_limits = RateCollection()
    db.admins.documents.extend([{"id": ADMIN["sub"], "role": "superadmin", "status": "active"},
                               {"id": SUPPORT["sub"], "role": "support", "status": "active"}])
    monkeypatch.setattr(dependencies, "_db", db)
    async def transaction(database, operation):
        async with database.lock:
            before = {name: copy.deepcopy(value.documents) for name, value in vars(database).items() if isinstance(value, Collection)}
            try:
                return await operation(None)
            except BaseException:
                for name, rows in before.items():
                    getattr(database, name).documents = rows
                raise
    monkeypatch.setattr(service, "transaction", transaction)
    monkeypatch.setattr(devices, "transaction", transaction)
    return db


def body(subscription="max_12m", **changes):
    return {"idempotency_key": str(uuid.uuid4()), "email": "new-router@example.org", "name": "Router Owner",
            "password": "local-private-password-123", "subscription": subscription,
            "reason": "New physical customer router", **changes}


async def ready():
    return {"nl": {"ready": True}, "de": {"ready": True}}


@pytest.mark.asyncio
@pytest.mark.parametrize("subscription", ["max_12m", "max_forever", "max_unpaid"])
async def test_explicit_grant_creates_one_account_slot_no_payment_and_vpn_remains_off(database, subscription):
    result = await service.create_account(database, ADMIN, body(subscription), ready)
    assert result["status"] == ("unpaid" if subscription == "max_unpaid" else "active")
    assert result["vpn_enabled"] is False and result["source"] == "operator_grant"
    assert len(database.users.documents) == len(database.xray_clients.documents) == len(database.router_operator_grants.documents) == 1
    assert not database.orders.documents
    client, grant = database.xray_clients.documents[0], database.router_operator_grants.documents[0]
    assert client["ownership"] == "router_operator" and "order_id" not in client
    assert grant["issued_by"] == ADMIN["sub"] and grant["reason"] == "New physical customer router"
    assert "password" not in json.dumps(result)
    assert bcrypt.checkpw(b"local-private-password-123", database.users.documents[0]["password_hash"].encode())
    access = await devices.router_access(database, client, result["user_id"])
    assert access["kind"] == ("operator_unpaid" if subscription == "max_unpaid" else "operator_customer")
    resolved, subscription_state = await devices.entitlement(database, {"xray_client_id": client["id"], "user_id": result["user_id"]})
    assert subscription_state["status"] == ("unpaid" if subscription == "max_unpaid" else "active")
    if subscription == "max_unpaid":
        assert resolved is None
        with pytest.raises(HTTPException) as exc:
            await devices.device_config(database, {"xray_client_id": client["id"], "user_id": result["user_id"]}, "NL")
        assert exc.value.status_code == 403
    assert database.router_fleet_audit.documents[0]["action"] == "account.operator_grant_created"


@pytest.mark.asyncio
async def test_concurrent_retries_reuse_single_identity_and_do_not_double_extend(database):
    data = body()
    first, second = await asyncio.gather(service.create_account(database, ADMIN, data, ready),
                                         service.create_account(database, ADMIN, data, ready))
    assert first["operation_id"] == second["operation_id"]
    third = await service.create_account(database, ADMIN, data, ready)
    assert third["status"] == "active"
    assert first["subscription"]["expires_at"] == third["subscription"]["expires_at"]
    assert len(database.users.documents) == len(database.xray_clients.documents) == len(database.router_operator_grants.documents) == 1


@pytest.mark.asyncio
async def test_existing_account_is_never_modified_even_case_insensitive(database):
    existing = {"id": "historic", "email": "NEW-ROUTER@EXAMPLE.ORG", "status": "active", "balance_minor": 500,
                "password_hash": "old-hash", "subscription": {"plan_name": "Existing plan"}}
    database.users.documents.append(copy.deepcopy(existing))
    with pytest.raises(HTTPException) as exc:
        await service.create_account(database, ADMIN, body(), ready)
    assert exc.value.status_code == 409
    assert database.users.documents == [existing]
    assert not database.xray_clients.documents and not database.router_operator_grants.documents


@pytest.mark.asyncio
async def test_support_cannot_issue_or_view_grant_catalog(database):
    for operation in (lambda: service.catalog(SUPPORT),):
        with pytest.raises(HTTPException) as exc:
            operation()
        assert exc.value.status_code == 403
    with pytest.raises(HTTPException) as exc:
        await service.create_account(database, SUPPORT, body(), ready)
    assert exc.value.status_code == 403 and not database.users.documents


@pytest.mark.asyncio
async def test_node_failure_is_durable_pending_without_active_entitlement_and_retry_same_identity(database):
    data = body()
    async def fail():
        raise RuntimeError("private-controller-output")
    first = await service.create_account(database, ADMIN, data, fail)
    assert first["status"] == "provisioning" and first["retryable"]
    client = database.xray_clients.documents[0]
    assert client["status"] == "provisioning"
    assert await devices.router_access(database, client, first["user_id"]) is None
    assert "private-controller-output" not in json.dumps(database.router_operator_grants.documents)
    second = await service.create_account(database, ADMIN, data, ready)
    assert second["status"] == "active" and second["operation_id"] == first["operation_id"]
    assert len(database.users.documents) == len(database.xray_clients.documents) == 1


@pytest.mark.asyncio
async def test_deferred_http_creation_is_durable_and_status_scoped_to_issuing_admin(database):
    data = body()
    async def forbidden():
        raise AssertionError("HTTP create must not block on node control")
    result = await service.create_account(database, ADMIN, data, forbidden, defer=True)
    assert result["status"] == "provisioning"
    current = await service.account_status(database, ADMIN, result["operation_id"])
    assert current["operation_id"] == result["operation_id"] and current["status"] == "provisioning"
    with pytest.raises(HTTPException) as exc:
        await service.account_status(database, {"sub": "different-admin", "role": "superadmin"}, result["operation_id"])
    assert exc.value.status_code == 404
    finished = await service.create_account(database, ADMIN, data, ready)
    assert finished["status"] == "active" and finished["operation_id"] == result["operation_id"]


@pytest.mark.asyncio
async def test_idempotency_rejects_changed_terms_or_password(database):
    data = body("max_unpaid")
    await service.create_account(database, ADMIN, data, ready)
    before = copy.deepcopy(database.users.documents)
    for changes in ({"subscription": "max_forever"}, {"password": "different-password-123"}, {"email": "other@example.org"}):
        with pytest.raises(HTTPException) as exc:
            await service.create_account(database, ADMIN, {**data, **changes}, ready)
        assert exc.value.status_code == 409
    assert database.users.documents == before and len(database.xray_clients.documents) == 1


@pytest.mark.asyncio
async def test_unpaid_slot_pairing_gets_device_credential_but_never_config(database):
    result = await service.create_account(database, ADMIN, body("max_unpaid"), ready)
    pairing = await devices.start_pairing(database, {"model": "RD23"}, "192.0.2.1")
    await devices.approve_pairing(database, result["user_id"], pairing["user_code"], result["xray_client_id"])
    exchange = await devices.poll_pairing(database, pairing["device_code"], "192.0.2.1")
    assert exchange["status"] == "approved"
    device = await devices.authenticate_device(database, exchange["access_token"])
    assert (await devices.entitlement(database, device))[1]["status"] == "unpaid"
    with pytest.raises(HTTPException) as exc:
        await devices.device_config(database, device, "NL")
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_forged_or_revoked_operator_grants_are_not_paid_access(database):
    result = await service.create_account(database, ADMIN, body(), ready)
    client = database.xray_clients.documents[0]
    valid = copy.deepcopy(database.router_operator_grants.documents[0])
    for changes in ({"status": "revoked"}, {"issued_by": ""}, {"purpose": "not-router"}, {"expires_at": None}):
        database.router_operator_grants.documents[0] = {**valid, **changes}
        assert await devices.router_access(database, client, result["user_id"]) is None
    database.router_operator_grants.documents[0] = valid
    assert await devices.router_access(database, {**client, "order_id": "fabricated-order"}, result["user_id"]) is None


@pytest.mark.asyncio
async def test_http_auth_no_store_and_password_validation_redaction(database):
    from routes.router_provisioning import router
    app = FastAPI()
    app.include_router(router, prefix="/api")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.org") as client:
        path = "/api/admin/routers/provisioning/accounts"
        response = await client.post(path, json=body())
        assert response.status_code == 401 and response.headers["cache-control"] == "no-store"
        token = dependencies.create_jwt_token(ADMIN["sub"], role="superadmin")
        response = await client.post(path, json=body(password="private-short"[:-5]), headers={"Authorization": "Bearer " + token})
        assert response.status_code == 422 and "private" not in response.text
        response = await client.get("/api/admin/routers/provisioning/catalog", headers={"Authorization": "Bearer " + token})
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        assert response.json()["creates_payment"] is False
