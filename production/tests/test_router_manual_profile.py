"""Operator binding to an unchanged manual profile, without a new VPN identity."""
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
from test_router_fleet import Collection, ADMIN, SUPPORT
from test_router_provisioning import database, ProjectionCollection

PROFILE_ID = "7ec71449-426d-4c78-a540-8941e439ff10"
PROFILE_UUID = "11111111-2222-4333-8444-555555555555"
PROFILE_SUB_TOKEN = "private-existing-manual-subscription-token"


def profile(**changes):
    return {"id": PROFILE_ID, "name": "TeaFather", "uuid": PROFILE_UUID, "ownership": "legacy_manual", "status": "active",
            "sub_token": PROFILE_SUB_TOKEN, "traffic_used_bytes": 4321, "traffic_up_bytes": 1234, "traffic_down_bytes": 3087,
            "traffic_limit_gb": 0, "expires_at": None, **changes}


async def pairing(db):
    return await devices.start_pairing(db, {"model": "Xiaomi AX3000T RD23", "name": "New RD23"}, "192.0.2.8")


def request(code, **changes):
    return {"user_code": code, "xray_client_id": PROFILE_ID, "profile_name": "TeaFather",
            "reason": "Explicit existing profile for new physical router", "idempotency_key": str(uuid.uuid4()), **changes}


async def approved(db):
    db.xray_clients.documents.append(profile())
    code = await pairing(db)
    result = await service.approve_manual_profile(db, ADMIN, request(code["user_code"]))
    return code, result


@pytest.mark.asyncio
async def test_manual_profile_end_to_end_reuses_exact_identity_and_does_not_create_account_order_or_grant(database, monkeypatch):
    database.servers = ProjectionCollection()
    database.servers.documents.append({"id": "tea-nl-main", "status": "active", "country_code": "NL", "country": "Netherlands"})
    monkeypatch.setattr(devices, "build_config", lambda client: {"outbounds": [{"protocol": "vless", "tag": "proxy-xhttp-tw",
                                            "streamSettings": {"network": "xhttp"}, "settings": {"id": client["uuid"]}}], "dns": {}})
    before_profile = profile()
    code, approval = await approved(database)
    metadata = await service.list_manual_profiles(database, ADMIN)
    assert metadata["profiles"][0]["available"] is False
    assert metadata["source"] == "existing_manual_profile" and metadata["creates_payment"] is False
    raw_public = json.dumps([metadata, approval])
    assert PROFILE_UUID not in raw_public and PROFILE_SUB_TOKEN not in raw_public
    exchange = await devices.poll_pairing(database, code["device_code"], "192.0.2.8")
    device = await devices.authenticate_device(database, exchange["access_token"])
    assert device["owner_type"] == "operator" and device["user_id"] == "operator:" + ADMIN["sub"]
    state = await devices.device_state(database, device)
    assert state["subscription"]["status"] == "active"
    assert state["subscription"]["plan_code"] == "manual_profile"
    assert state["subscription"]["label"] == "Профиль TeaFather"
    assert state["subscription"]["source"] == "existing_manual_profile"
    config = await devices.device_config(database, device, "NL")
    assert config["outbound"]["settings"]["id"] == PROFILE_UUID
    listed = await service.manual_devices(database, ADMIN, PROFILE_ID)
    assert listed["devices"][0]["id"] == approval["device_id"]
    assert PROFILE_UUID not in json.dumps(listed) and PROFILE_SUB_TOKEN not in json.dumps(listed)
    await devices.revoke_device(database, device["user_id"], device["id"])
    with pytest.raises(HTTPException) as exc:
        await devices.authenticate_device(database, exchange["access_token"])
    assert exc.value.status_code == 401
    assert database.xray_clients.documents == [before_profile]
    assert not database.users.documents and not database.orders.documents and not database.router_operator_grants.documents
    assert database.router_fleet_audit.documents[0]["action"] == "manual_profile.router_approved"


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [{"ownership": "purchase"}, {"is_service": True}, {"user_id": "someone"},
                         {"order_id": "some-order"}, {"status": "disabled"}, {"status": "provisioning"},
                         {"uuid": "not-a-uuid"}, {"traffic_limit_gb": 1, "traffic_used_bytes": 1073741824},
                         {"expires_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()}])
async def test_only_exact_current_active_unowned_manual_identity_is_selectable(database, changes):
    database.xray_clients.documents.append(profile(**changes))
    assert (await service.list_manual_profiles(database, ADMIN))["profiles"] == []
    code = await pairing(database)
    with pytest.raises(HTTPException) as exc:
        await service.approve_manual_profile(database, ADMIN, request(code["user_code"]))
    assert exc.value.status_code == 409
    assert not database.router_devices.documents


@pytest.mark.asyncio
async def test_manual_legacy_identity_is_not_a_blanket_user_entitlement(database):
    database.users.documents.append({"id": "customer", "status": "active"})
    database.xray_clients.documents.append(profile())
    assert await devices.router_access(database, profile(), "customer") is None
    assert (await devices.account_clients(database, "customer"))["clients"] == []
    code = await pairing(database)
    with pytest.raises(HTTPException) as exc:
        await devices.approve_pairing(database, "customer", code["user_code"], PROFILE_ID)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_manual_approval_is_exact_named_idempotent_and_never_takes_another_active_slot(database):
    database.xray_clients.documents.append(profile())
    code = await pairing(database)
    data = request(code["user_code"])
    first, second = await asyncio.gather(service.approve_manual_profile(database, ADMIN, data),
                                         service.approve_manual_profile(database, ADMIN, data))
    assert first == second and len(database.router_devices.documents) == 1
    for changes in ({"profile_name": "VpnFather"}, {"reason": "Different reason"}, {"user_code": "ABCD-1234"}):
        with pytest.raises(HTTPException) as exc:
            await service.approve_manual_profile(database, ADMIN, {**data, **changes})
        assert exc.value.status_code == 409
    other = await pairing(database)
    with pytest.raises(HTTPException) as exc:
        await service.approve_manual_profile(database, ADMIN, request(other["user_code"]))
    assert exc.value.status_code == 409
    assert len(database.router_devices.documents) == len(database.router_fleet_requests.documents) == 1


@pytest.mark.asyncio
async def test_same_operation_cannot_reserve_two_different_profiles(database):
    database.xray_clients.documents.extend([profile(), profile(id="different-profile", name="Second manual profile")])
    first, second = await pairing(database), await pairing(database)
    data = request(first["user_code"])
    results = await asyncio.gather(service.approve_manual_profile(database, ADMIN, data),
                    service.approve_manual_profile(database, ADMIN, {**data, "xray_client_id": "different-profile",
                                             "profile_name": "Second manual profile", "user_code": second["user_code"]}), return_exceptions=True)
    assert sum(isinstance(item, dict) for item in results) == 1
    assert len(database.router_devices.documents) == len(database.router_fleet_requests.documents) == 1
    assert database.router_fleet_requests.documents[0]["_id"].startswith("manual-pair:")


@pytest.mark.asyncio
@pytest.mark.parametrize("changes", [{"name": "Renamed"}, {"uuid": "11111111-2222-4333-8444-666666666666"},
                       {"sub_token": "rotated-subscription-token"}, {"ownership": "purchase"}, {"user_id": "owner"},
                       {"status": "revoked"}, {"is_service": True}])
async def test_profile_replacement_or_rotation_after_approval_prevents_exchange(database, changes):
    code, _ = await approved(database)
    database.xray_clients.documents[0].update(changes)
    with pytest.raises(HTTPException) as exc:
        await devices.poll_pairing(database, code["device_code"], "192.0.2.8")
    assert exc.value.status_code == 403
    assert "token_hash" not in database.router_devices.documents[0]


@pytest.mark.asyncio
async def test_admin_disable_demotion_and_namespace_collision_revoke_manual_token_use(database):
    code, _ = await approved(database)
    exchange = await devices.poll_pairing(database, code["device_code"], "192.0.2.8")
    for changes in ({"status": "suspended"}, {"role": "support"}):
        database.admins.documents[0] = {"id": ADMIN["sub"], "role": "superadmin", "status": "active", **changes}
        with pytest.raises(HTTPException) as exc:
            await devices.authenticate_device(database, exchange["access_token"])
        assert exc.value.status_code == 401
    database.admins.documents[0] = {"id": ADMIN["sub"], "role": "superadmin", "status": "active"}
    database.users.documents.append({"id": "operator:" + ADMIN["sub"], "status": "active"})
    with pytest.raises(HTTPException) as exc:
        await devices.authenticate_device(database, exchange["access_token"])
    assert exc.value.status_code == 401
    with pytest.raises(HTTPException) as exc:
        await service.list_manual_profiles(database, ADMIN)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_active_token_loses_access_when_manual_profile_changes_or_expires(database):
    code, _ = await approved(database)
    exchange = await devices.poll_pairing(database, code["device_code"], "192.0.2.8")
    original = copy.deepcopy(database.xray_clients.documents[0])
    for changes in ({"name": "Renamed"}, {"sub_token": "rotated-profile-token"},
                    {"uuid": "11111111-2222-4333-8444-666666666666"},
                    {"expires_at": (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()},
                    {"traffic_limit_gb": 1, "traffic_used_bytes": 1073741824}):
        database.xray_clients.documents[0] = {**original, **changes}
        with pytest.raises(HTTPException) as exc:
            await devices.authenticate_device(database, exchange["access_token"])
        assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_expired_or_revoked_binding_cannot_be_replayed_into_new_authorization(database):
    database.xray_clients.documents.append(profile())
    code = await pairing(database)
    data = request(code["user_code"])
    first = await service.approve_manual_profile(database, ADMIN, data)
    database.router_devices.documents[0]["pair_expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    with pytest.raises(HTTPException) as exc:
        await service.approve_manual_profile(database, ADMIN, data)
    assert exc.value.status_code == 409
    assert database.router_devices.documents[0]["status"] == "expired"
    assert "active_client_key" not in database.router_devices.documents[0]
    assert len(database.router_devices.documents) == 1
    other = await pairing(database)
    second = await service.approve_manual_profile(database, ADMIN, request(other["user_code"]))
    assert second["device_id"] != first["device_id"]
    await devices.revoke_device(database, "operator:" + ADMIN["sub"], second["device_id"])
    assert all(row["status"] in ("revoked", "expired") for row in database.router_devices.documents)


@pytest.mark.asyncio
async def test_explicit_operator_revoke_recovers_rotated_expired_profile_without_modifying_it(database):
    code, approval = await approved(database)
    await devices.poll_pairing(database, code["device_code"], "192.0.2.8")
    database.xray_clients.documents[0].update(sub_token="rotated-profile-token",
                      expires_at=(datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat())
    before = copy.deepcopy(database.xray_clients.documents)
    first = await service.revoke_manual_device(database, ADMIN, PROFILE_ID, approval["device_id"])
    second = await service.revoke_manual_device(database, ADMIN, PROFILE_ID, approval["device_id"])
    assert first["status"] == second["status"] == "revoked"
    assert database.xray_clients.documents == before
    assert "token_hash" not in database.router_devices.documents[0]
    assert "active_client_key" not in database.router_devices.documents[0]
    assert len([row for row in database.router_fleet_audit.documents if row["action"] == "manual_profile.router_revoked"]) == 1
    assert not database.users.documents and not database.orders.documents


@pytest.mark.asyncio
async def test_operator_revoke_forbids_support_other_operator_wrong_client_and_ordinary_user_device(database):
    _, approval = await approved(database)
    database.admins.documents.append({"id": "another-owner", "role": "superadmin", "status": "active"})
    original = copy.deepcopy(database.router_devices.documents)
    for admin, client_id, device_id, status in ((SUPPORT, PROFILE_ID, approval["device_id"], 403),
              ({"sub": "another-owner", "role": "superadmin"}, PROFILE_ID, approval["device_id"], 404),
              (ADMIN, "other-profile", approval["device_id"], 404), (ADMIN, PROFILE_ID, "other-device", 404)):
        with pytest.raises(HTTPException) as exc:
            await service.revoke_manual_device(database, admin, client_id, device_id)
        assert exc.value.status_code == status
        assert database.router_devices.documents == original
    database.router_devices.documents[0]["owner_type"] = "user"
    with pytest.raises(HTTPException) as exc:
        await service.revoke_manual_device(database, ADMIN, PROFILE_ID, approval["device_id"])
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_manual_resume_is_scoped_to_issuing_operator_and_current_profile_snapshot(database):
    code, approval = await approved(database)
    database.admins.documents.append({"id": "another-owner", "role": "superadmin", "status": "active"})
    other = {"sub": "another-owner", "role": "superadmin"}
    assert (await service.manual_devices(database, other, PROFILE_ID))["devices"] == []
    assert (await service.manual_devices(database, ADMIN, PROFILE_ID))["devices"][0]["id"] == approval["device_id"]
    database.xray_clients.documents[0]["sub_token"] = "rotated-token"
    assert (await service.manual_devices(database, ADMIN, PROFILE_ID))["devices"] == []


@pytest.mark.asyncio
async def test_manual_metadata_and_approval_require_owner_auth_and_redact_extra_secrets(database):
    from routes.router_provisioning import router
    database.xray_clients.documents.append(profile())
    app = FastAPI(); app.include_router(router, prefix="/api")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.org") as client:
        for path in ("manual-profiles", "manual-profiles/" + PROFILE_ID + "/devices"):
            response = await client.get("/api/admin/routers/provisioning/" + path)
            assert response.status_code == 401 and response.headers["cache-control"] == "no-store"
            support = dependencies.create_jwt_token(SUPPORT["sub"], role="support")
            response = await client.get("/api/admin/routers/provisioning/" + path, headers={"Authorization": "Bearer " + support})
            assert response.status_code == 403
        owner = dependencies.create_jwt_token(ADMIN["sub"], role="superadmin")
        response = await client.post("/api/admin/routers/provisioning/manual-approve", headers={"Authorization": "Bearer " + owner},
                                     json={**request("ABCD-1234"), "password": "private-extra-secret"})
        assert response.status_code == 422 and "private-extra-secret" not in response.text
        response = await client.delete("/api/admin/routers/provisioning/manual-profiles/" + PROFILE_ID + "/devices/unknown-device")
        assert response.status_code == 401 and response.headers["cache-control"] == "no-store"
