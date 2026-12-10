"""Read-only administrator verification cannot create sessions or leak credentials."""
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import uuid

import pytest
from test_router_control import OwnerCollection

SOURCE = Path(__file__).resolve().parents[2] / "deploy/teavpn/check_telegram_admin.py"
SPEC = importlib.util.spec_from_file_location("telegram_admin_verification", SOURCE)
verifier = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verifier)
TG = "123456789"


class ReadOnlyCollection:
    def __init__(self, rows=()):
        self.collection = OwnerCollection(("id",))
        self.collection.documents = copy.deepcopy(list(rows))

    def find(self, *args, **kwargs):
        return self.collection.find(*args, **kwargs)

    async def find_one(self, *args, **kwargs):
        return await self.collection.find_one(*args, **kwargs)

    def __getattr__(self, method):
        raise AssertionError("Verifier must never use database mutation: " + method)


@pytest.fixture
def database(monkeypatch):
    from services import subscriptions
    monkeypatch.setattr(subscriptions, 'TEMPLATE', Path(__file__).with_name('fixtures') / 'legacy_client_template.json')
    user = {"id": "user-id", "telegram_id": TG, "identity_key": "telegram:" + TG, "status": "active", "auth_methods": ["telegram"]}
    admin = {**user, "id": "admin-id", "role": "superadmin"}
    grant = {"id": "grant-id", "operation_key": "telegram-admin:" + TG, "telegram_id": TG,
        "user_id": user["id"], "xray_client_id": "profile-id", "subscription": "max_forever",
        "purpose": "router_customer_provisioning", "created_by": "root_telegram_admin", "issued_by": admin["id"],
        "created_at": (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(), "expires_at": None,
        "status": "active", "reason": "Synthetic owner request"}
    profile = {"id": grant["xray_client_id"], "uuid": str(uuid.uuid4()), "sub_token": "private-subscription-token-" + "s" * 32,
        "user_id": user["id"], "ownership": "router_operator", "operator_grant_id": grant["id"], "status": "active",
        "expires_at": None, "traffic_limit_gb": None, "name": "Synthetic administrator"}
    return SimpleNamespace(users=ReadOnlyCollection([user]), admins=ReadOnlyCollection([admin]),
        router_operator_grants=ReadOnlyCollection([grant]), xray_clients=ReadOnlyCollection([profile]),
        orders=ReadOnlyCollection(), router_test_grants=ReadOnlyCollection(), servers=ReadOnlyCollection([
            {"id": "tea-nl-main", "country_code": "NL", "country": "Netherlands", "status": "active"},
            {"id": "tea-de", "country_code": "DE", "country": "Germany", "status": "active"}]))


@pytest.mark.asyncio
async def test_verifier_uses_actual_entitlement_helpers_with_no_writes_or_sessions(database, monkeypatch):
    monkeypatch.delenv("TEAVPN_NODE_REGISTRY", raising=False)
    before = {name: copy.deepcopy(col.collection.documents) for name, col in vars(database).items()}
    result = await verifier.verify(database, TG)
    assert result["verified"] and result["read_only"] and not result["auth_session_created"]
    assert result["canonical_subscription_policy"] and result["router_policy"] and result["router_only_policy"]
    assert not result["native_mobile_policy"]
    assert result["available_countries"] == ["DE", "NL"] and result["other_owner_rejected"]
    assert not result["human_telegram_confirmation_tested"]
    profile = database.xray_clients.collection.documents[0]
    assert profile["uuid"] not in json.dumps(result) and profile["sub_token"] not in json.dumps(result)
    assert before == {name: col.collection.documents for name, col in vars(database).items()}


@pytest.mark.asyncio
@pytest.mark.parametrize("collection,field,value", [
    ("admins", "role", "support"), ("admins", "status", "revoked"),
    ("users", "password_hash", "unexpected-secret-hash"), ("users", "telegram_id", 123456789),
    ("router_operator_grants", "status", "provisioning"), ("router_operator_grants", "issued_by", "different-admin"),
    ("router_operator_grants", "expires_at", "2030-01-01T00:00:00+00:00"),
    ("xray_clients", "traffic_limit_gb", 10), ("xray_clients", "user_id", "another-user"),
    ("xray_clients", "order_id", "fake-paid-order")])
async def test_verifier_rejects_incomplete_or_incorrect_administrative_account(database, collection, field, value):
    getattr(database, collection).collection.documents[0][field] = value
    with pytest.raises(verifier.VerificationError):
        await verifier.verify(database, TG)


@pytest.mark.asyncio
async def test_duplicate_telegram_identity_is_not_silently_chosen(database):
    database.admins.collection.documents.append({"id": "duplicate-admin", "telegram_id": TG})
    with pytest.raises(verifier.VerificationError, match="exactly one"):
        await verifier.verify(database, TG)
