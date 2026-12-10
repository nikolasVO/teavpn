"""Router bundles cannot authorize a phone or portable subscription export."""
import copy
import uuid

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from services import mobile_account as mobile, router_devices, subscriptions
from services.access_scopes import permits_mobile_export
from test_mobile_account import database, profile, login
from test_router_control import OwnerCollection


@pytest.mark.asyncio
@pytest.mark.parametrize("platform", ["ios", "android"])
async def test_router_grant_stays_usable_on_router_but_never_on_phone(database, platform):
    client = await profile(database)
    client.update(ownership="router_operator", operator_grant_id="router-only", expires_at=None,
                  access_scope="mobile")  # Even a contradictory marker cannot widen this grant.
    client.pop("order_id")
    database.xray_clients.documents[0] = copy.deepcopy(client)
    database.router_operator_grants.documents.append({
        "id": "router-only", "user_id": "owner-a", "xray_client_id": client["id"],
        "status": "active", "subscription": "max_forever", "purpose": "router_customer_provisioning",
        "created_at": database.clock.isoformat(), "expires_at": None,
        "issued_by": "owner", "reason": "Router bundle", "access_scope": "router"})
    _, payload = await login(database, installation=str(uuid.uuid4()))
    database.mobile_sessions.documents[-1]["platform"] = platform
    assert (await router_devices.router_access(database, client, "owner-a"))["kind"] == "operator_customer"
    assert not await mobile.allowed_profile(database, client, "owner-a")
    snapshot = await mobile.account(database, payload)
    assert snapshot["subscription"]["status"] != "active"
    assert not any(row["available"] for row in snapshot["servers"])
    with pytest.raises(HTTPException) as error:
        await mobile.vpn_config(database, payload, {"country": "NL"})
    assert error.value.status_code == 403
    for form in ["links", "mobile", "json", "happ", "awg"]:
        with pytest.raises(HTTPException) as error:
            await subscriptions.subscription_response(database, client["sub_token"], form)
        assert error.value.status_code == 403


@pytest.mark.asyncio
async def test_legacy_paid_mobile_rights_are_not_rewritten_or_revoked(database):
    client = await profile(database)
    before = copy.deepcopy(database.xray_clients.documents)
    assert await mobile.allowed_profile(database, client, "owner-a")
    assert database.xray_clients.documents == before
    assert not await mobile.allowed_profile(database, client, "owner-b")


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["router", "router_renewal", "combined"])
async def test_frozen_physical_order_cannot_unlock_mobile_by_profile_marker(database, kind):
    client = await profile(database)
    client["access_scope"] = "mobile"
    database.orders.documents[0]["type"] = kind
    assert not await mobile.allowed_profile(database, client, "owner-a")


@pytest.mark.asyncio
async def test_retail_scope_uses_frozen_server_order_not_client_claims(database):
    client = await profile(database)
    database.commerce_orders = OwnerCollection(("id",))
    database.orders.documents[0]["commerce_order_id"] = "retail-test"
    assert not await permits_mobile_export(database, client)
    database.commerce_orders.documents.append({"id": "retail-test", "kind": "vpn", "quote": {"physical": False}})
    assert await permits_mobile_export(database, client)
    database.commerce_orders.documents[0].update(kind="combined", quote={"physical": True})
    assert not await permits_mobile_export(database, client)


def test_phone_request_cannot_supply_a_new_scope():
    with pytest.raises(ValidationError):
        mobile.VPNConfig.model_validate({"country": "NL", "access_scope": "mobile"})
