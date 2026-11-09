"""Owner operator provisions a customer's router without customer sign-in."""
import asyncio
import copy
from datetime import datetime, timedelta, timezone
import json
import uuid

from fastapi import FastAPI, HTTPException
import httpx
import pytest

from core import dependencies
from services import router_devices as devices
from services import router_provisioning as service
from test_router_fleet import ADMIN, SUPPORT
from test_router_provisioning import database, ProjectionCollection

USER = "12345678-1234-4234-8234-123456789abc"
OTHER_USER = "22345678-1234-4234-8234-123456789abc"
PROFILE = "32345678-1234-4234-8234-123456789abc"
OTHER_PROFILE = "42345678-1234-4234-8234-123456789abc"
TG = "316629757"
SECRET_UUID = "52345678-1234-4234-8234-123456789abc"


def populate(db):
    now = datetime.now(timezone.utc)
    db.users.documents.extend([{"id": USER, "telegram_id": TG, "identity_key": "telegram:" + TG,
                     "status": "active", "first_name": "Customer", "username": "customer_fixture", "password_hash": "unchanged"},
                    {"id": OTHER_USER, "telegram_id": "999", "status": "active", "name": "Another customer"}])
    db.orders.documents.append({"id": "existing-paid-order", "status": "delivered", "settled_at": now.isoformat(),
                     "user_id": USER, "duration_days": 365, "plan_name": "MAX 12 мес."})
    db.xray_clients.documents.append({"id": PROFILE, "uuid": SECRET_UUID, "name": "Existing customer VPN",
                     "user_id": USER, "ownership": "purchase", "order_id": "existing-paid-order", "status": "active",
                     "expires_at": (now + timedelta(days=365)).isoformat(), "sub_token": "private-existing-subscription-token",
                     "traffic_used_bytes": 4567})


async def code(db):
    return await devices.start_pairing(db, {"name": "Physical customer RD23", "model": "Xiaomi AX3000T RD23"}, "192.0.2.8")


def body(pairing, **changes):
    return {"telegram_id": TG, "user_id": USER, "user_code": pairing["user_code"], "xray_client_id": PROFILE,
            "profile_name": "Existing customer VPN", "idempotency_key": str(uuid.uuid4()),
            "reason": "Owner operator prepares the customer's physical router", **changes}


def customer_snapshot(db):
    return {name: copy.deepcopy(getattr(db, name).documents) for name in
            ("users", "orders", "xray_clients", "router_operator_grants", "admins")}


@pytest.mark.asyncio
async def test_operator_lookup_returns_exact_existing_customer_profiles_and_no_credentials(database):
    populate(database)
    before = customer_snapshot(database)
    result = await service.lookup_existing_account(database, ADMIN, {"telegram_id": TG})
    assert result["customer"] == {"id": USER, "telegram_id": TG, "name": "Customer", "username": "customer_fixture", "status": "active"}
    assert result["profiles"][0]["id"] == PROFILE and result["profiles"][0]["available"] is True
    assert result["source"] == "operator_existing_account" and result["creates_account"] is False
    assert result["creates_payment"] is False and result["vpn_enabled"] is False
    assert SECRET_UUID not in json.dumps(result) and "private-existing-subscription-token" not in json.dumps(result)
    assert "password_hash" not in json.dumps(result)
    assert customer_snapshot(database) == before


@pytest.mark.asyncio
async def test_operator_pairing_keeps_customer_as_owner_and_all_existing_entitlements_unchanged(database, monkeypatch):
    populate(database)
    database.servers = ProjectionCollection()
    database.servers.documents.append({"id": "tea-nl-main", "status": "active", "country_code": "NL", "country": "Netherlands"})
    monkeypatch.setattr(devices, "build_config", lambda client: {"outbounds": [{"protocol": "vless", "tag": "proxy-xhttp-tw",
                     "streamSettings": {"network": "xhttp"}, "settings": {"id": client["uuid"]}}], "dns": {}})
    before = customer_snapshot(database)
    pairing = await code(database)
    approved = await service.approve_existing_account(database, ADMIN, body(pairing))
    assert approved["user_id"] == USER and approved["telegram_id"] == TG
    assert approved["source"] == "operator_existing_account" and approved["vpn_enabled"] is False
    exchange = await devices.poll_pairing(database, pairing["device_code"], "192.0.2.8")
    router = await devices.authenticate_device(database, exchange["access_token"])
    assert router["user_id"] == USER and router["owner_type"] == "user"
    assert "operator_admin_id" not in router and "operator_profile" not in router
    assert router["provisioned_by_admin_id"] == ADMIN["sub"]
    assert (await devices.list_devices(database, USER))["devices"][0]["id"] == approved["device_id"]
    assert (await devices.device_state(database, router))["subscription"]["status"] == "active"
    assert (await devices.device_config(database, router, "NL"))["outbound"]["settings"]["id"] == SECRET_UUID
    assert customer_snapshot(database) == before
    assert database.router_fleet_audit.documents[0]["actor_id"] == ADMIN["sub"]
    assert database.router_fleet_audit.documents[0]["action"] == "existing_account.router_approved"
    # Later operator demotion does not transfer or revoke the customer's router.
    database.admins.documents[0]["role"] = "support"
    assert (await devices.authenticate_device(database, exchange["access_token"]))["user_id"] == USER
    database.users.documents[0]["status"] = "disabled"
    with pytest.raises(HTTPException) as exc:
        await devices.authenticate_device(database, exchange["access_token"])
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_existing_operator_grant_is_reused_without_issuing_another_grant(database):
    populate(database)
    now = datetime.now(timezone.utc).isoformat()
    database.xray_clients.documents[0].update(ownership="router_operator", operator_grant_id="existing-grant", expires_at=None)
    database.xray_clients.documents[0].pop("order_id")
    database.router_operator_grants.documents.append({"id": "existing-grant", "user_id": USER, "xray_client_id": PROFILE,
                  "status": "active", "subscription": "max_forever", "purpose": "router_customer_provisioning",
                  "created_at": now, "expires_at": None, "issued_by": "historical-owner", "reason": "Existing explicit grant"})
    before = customer_snapshot(database)
    pairing = await code(database)
    result = await service.approve_existing_account(database, ADMIN, body(pairing))
    assert result["xray_client_id"] == PROFILE
    assert customer_snapshot(database) == before and len(database.router_operator_grants.documents) == 1


@pytest.mark.asyncio
async def test_numeric_stored_id_is_supported_but_duplicate_or_inconsistent_mapping_fails_closed(database):
    populate(database)
    database.users.documents[0]["telegram_id"] = int(TG)
    assert (await service.lookup_existing_account(database, ADMIN, {"telegram_id": TG}))["customer"]["id"] == USER
    database.users.documents.append({"id": str(uuid.uuid4()), "telegram_id": TG, "status": "active"})
    with pytest.raises(HTTPException) as exc:
        await service.lookup_existing_account(database, ADMIN, {"telegram_id": TG})
    assert exc.value.status_code == 409
    database.users.documents.pop()
    database.users.documents[0]["telegram_id"] = "different"
    with pytest.raises(HTTPException) as exc:
        await service.lookup_existing_account(database, ADMIN, {"telegram_id": TG})
    assert exc.value.status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [{"user_id": OTHER_USER}, {"telegram_id": "999"}, {"profile_name": "Different name"},
                                  {"xray_client_id": OTHER_PROFILE}])
async def test_customer_profile_and_expected_uuid_cannot_be_substituted(database, changes):
    populate(database)
    database.xray_clients.documents.append({**database.xray_clients.documents[0], "id": OTHER_PROFILE, "user_id": OTHER_USER})
    before = customer_snapshot(database)
    pairing = await code(database)
    with pytest.raises(HTTPException) as exc:
        await service.approve_existing_account(database, ADMIN, body(pairing, **changes))
    assert exc.value.status_code == 409
    assert not database.router_devices.documents and customer_snapshot(database) == before


@pytest.mark.asyncio
async def test_customer_telegram_id_alone_and_support_or_inactive_admin_never_authorize_pairing(database):
    populate(database)
    pairing = await code(database)
    for actor, status in ((SUPPORT, 403), ({"sub": "absent", "role": "superadmin"}, 401)):
        with pytest.raises(HTTPException) as exc:
            await service.approve_existing_account(database, actor, body(pairing))
        assert exc.value.status_code == status
    database.admins.documents[0]["status"] = "disabled"
    with pytest.raises(HTTPException) as exc:
        await service.lookup_existing_account(database, ADMIN, {"telegram_id": TG})
    assert exc.value.status_code == 401 and not database.router_devices.documents


@pytest.mark.asyncio
async def test_retries_are_atomic_and_same_operation_cannot_bind_another_customer_slot(database):
    populate(database)
    pairing = await code(database)
    data = body(pairing)
    first, second = await asyncio.gather(service.approve_existing_account(database, ADMIN, data),
                                        service.approve_existing_account(database, ADMIN, data))
    assert first == second and len(database.router_devices.documents) == len(database.router_fleet_requests.documents) == 1
    assert len(database.router_fleet_audit.documents) == 1
    for changes in ({"reason": "A different request"}, {"user_code": "ABCD-1234"}):
        with pytest.raises(HTTPException) as exc:
            await service.approve_existing_account(database, ADMIN, {**data, **changes})
        assert exc.value.status_code == 409
    await devices.revoke_device(database, USER, first["device_id"])
    with pytest.raises(HTTPException) as exc:
        await service.approve_existing_account(database, ADMIN, data)
    assert exc.value.status_code == 409 and len(database.router_devices.documents) == 1


@pytest.mark.asyncio
async def test_same_operation_different_profile_is_uniquely_reserved(database):
    populate(database)
    database.xray_clients.documents.append({**database.xray_clients.documents[0], "id": OTHER_PROFILE, "name": "Another own VPN"})
    first, second = await code(database), await code(database)
    data = body(first)
    results = await asyncio.gather(service.approve_existing_account(database, ADMIN, data),
                    service.approve_existing_account(database, ADMIN, {**data, "user_code": second["user_code"],
                                                "xray_client_id": OTHER_PROFILE, "profile_name": "Another own VPN"}), return_exceptions=True)
    assert sum(isinstance(result, dict) for result in results) == 1
    assert len(database.router_devices.documents) == len(database.router_fleet_requests.documents) == 1


@pytest.mark.asyncio
async def test_occupied_slot_is_visible_and_never_replaced_or_revoked(database):
    populate(database)
    existing = {"id": "existing-router", "user_id": USER, "xray_client_id": PROFILE, "active_client_key": PROFILE,
                "status": "active", "token_hash": "unchanged-existing-token", "token_expires_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()}
    database.router_devices.documents.append(copy.deepcopy(existing))
    result = await service.lookup_existing_account(database, ADMIN, {"telegram_id": TG})
    assert result["profiles"][0]["available"] is False and result["devices"][0]["id"] == existing["id"]
    pairing = await code(database)
    with pytest.raises(HTTPException) as exc:
        await service.approve_existing_account(database, ADMIN, body(pairing))
    assert exc.value.status_code == 409 and database.router_devices.documents == [existing]


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [{"status": "revoked"}, {"expires_at": "2000-01-01T00:00:00+00:00"},
                                  {"ownership": "legacy_manual"}, {"is_service": True}])
async def test_unavailable_or_manual_profiles_cannot_be_used_as_customer_access(database, change):
    populate(database)
    database.xray_clients.documents[0].update(change)
    pairing = await code(database)
    with pytest.raises(HTTPException) as exc:
        await service.approve_existing_account(database, ADMIN, body(pairing))
    assert exc.value.status_code == 409 and not database.router_devices.documents


@pytest.mark.asyncio
async def test_http_endpoints_require_owner_and_do_not_echo_extra_passwords_or_tokens(database):
    from routes.router_provisioning import router
    populate(database)
    app = FastAPI(); app.include_router(router, prefix="/api")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.org") as client:
        paths = ("lookup", "approve")
        for path in paths:
            response = await client.post("/api/admin/routers/provisioning/existing-account/" + path, json={})
            assert response.status_code == 401 and response.headers["cache-control"] == "no-store"
        support = dependencies.create_jwt_token(SUPPORT["sub"], role="support")
        response = await client.post("/api/admin/routers/provisioning/existing-account/lookup", json={"telegram_id": TG},
                                     headers={"Authorization": "Bearer " + support})
        assert response.status_code == 403
        owner = dependencies.create_jwt_token(ADMIN["sub"], role="superadmin")
        response = await client.post("/api/admin/routers/provisioning/existing-account/lookup",
                    json={"telegram_id": TG, "password": "private-extra-password"}, headers={"Authorization": "Bearer " + owner})
        assert response.status_code == 422 and "private-extra-password" not in response.text
        response = await client.post("/api/admin/routers/provisioning/existing-account/lookup",
                    json={"telegram_id": TG}, headers={"Authorization": "Bearer " + owner})
        assert response.status_code == 200 and response.json()["customer"]["id"] == USER
