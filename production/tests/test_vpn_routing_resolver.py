"""Managed issuance uses actual production resolvers with a disposable Mongo fake.

No live VPN, production database, keys or cloud provider are contacted.
"""
import asyncio
import base64
import copy
import json
from datetime import datetime, timedelta, timezone

import httpx
import mongomock
import pytest
from fastapi import FastAPI, HTTPException

from services.vpn_infrastructure import resolver, secrets
from services.subscriptions import build_config, subscription_response


class Cursor:
    def __init__(self, cursor):
        self.cursor = cursor

    def limit(self, count):
        self.cursor.limit(count)
        return self

    async def to_list(self, length):
        return list(self.cursor.limit(length))


class Collection:
    def __init__(self, collection):
        self.collection = collection

    def find(self, query, projection=None, **kwargs):
        return Cursor(self.collection.find(query, projection))

    async def find_one(self, query, projection=None, **kwargs):
        return self.collection.find_one(query, projection)

    async def insert_one(self, document, **kwargs):
        return self.collection.insert_one(copy.deepcopy(document))

    async def update_one(self, query, update, **kwargs):
        return self.collection.update_one(query, update, upsert=kwargs.get("upsert", False))

    async def find_one_and_update(self, query, update, **kwargs):
        return self.collection.find_one_and_update(query, update, upsert=kwargs.get("upsert", False), return_document=kwargs.get("return_document", False))


class Database:
    def __init__(self):
        self.database = mongomock.MongoClient().teavpn_infrastructure_unit_test

    def __getattr__(self, name):
        return Collection(self.database[name])


@pytest.fixture
def db(monkeypatch, legacy_canonical_template):
    monkeypatch.setenv("TEAVPN_ROUTING_POLICIES", "true")
    monkeypatch.setenv("VPN_INFRA_SECRET_KEY", base64.b64encode(b"k" * 32).decode())
    # Subscription delivery now publishes Happ country choices. The publication
    # receipt is disposable and separate from the historical canonical snapshot
    # used to exercise the administrator-owned direct-route resolver.
    from services import mobile_profiles
    publication = {"schema_version": 1, "enabled": True, "entries": [
        {"name": name, "host": host, "port": 443, "server_name": "teavpn.cc",
         "path": mobile_profiles.MOBILE_PATH, "enabled": True, "ready": True,
         "certificate_expires_at": "2099-01-01T00:00:00+00:00",
         "countries": list(mobile_profiles.COUNTRIES)}
        for name, host in mobile_profiles.INGRESSES.items()]}
    monkeypatch.setattr(mobile_profiles, "read_entries", lambda: mobile_profiles.validate_manifest(publication))
    database = Database()
    database.database.users.insert_many([{"id": "owner", "status": "active"}, {"id": "other", "status": "active"}])
    database.database.orders.insert_one({"id": "paid", "user_id": "owner", "status": "delivered", "settled_at": "2026-01-01", "plan_id": "max"})
    for identity, country, tag in [("de", "DE", "proxy-xhttp-de"), ("nl", "NL", "proxy-xhttp"),
                                    ("ru1", "RU", "proxy-xhttp-ru1"), ("ru2", "RU", "proxy-xhttp-ru2")]:
        from services.vpn_infrastructure.registry import canonical_template_digest
        endpoint = {"protocol": "vless_xhttp_tls", "template_tag": tag}
        database.database.vpn_infra_servers.insert_one({"id": identity, "revision": 1, "status": "active", "maintenance": False,
            "roles": ["entry", "relay", "exit"], "country_code": country, "protocols": ["vless_xhttp_tls"],
            "endpoints": [endpoint], "canonical_template_digests": {"vless_xhttp_tls": canonical_template_digest("vless_xhttp_tls", endpoint)}})
    for identity in ["direct-de", "alternate-de"]:
        database.database.vpn_infra_routes.insert_one(route(identity))
    return database


def profile(owner="owner", identity="slot"):
    return {"id": identity, "uuid": "cb84953b-685d-4847-a65d-29e90159d352", "user_id": owner,
            "status": "active", "order_id": "paid", "sub_token": "synthetic-subscription", "ownership": "purchase",
            "relay_ingress_ready": ["RU3", "RU4"]}


def route(identity="direct-de", **changes):
    return {"id": identity, "revision": 1, "kind": "direct", "name": identity, "entry_node_id": "de", "exit_node_id": "de",
            "entry_protocol": "vless_xhttp_tls", "transit_protocol": None, "exit_country": "DE", "status": "active",
            "auto_failover": False, "fallback_route_ids": [], **changes}


def assign(db, identity="assigned", scope="user", target="owner", route_id="direct-de", client_type=None, country="DE"):
    db.database.vpn_infra_assignments.insert_one({"id": identity, "revision": 1, "scope": scope, "target_id": target,
        "route_id": route_id, "exit_country": country, "client_type": client_type, "enabled": True})


async def resolve(db, client=None, **kwargs):
    return await resolver.resolve(db, client or profile(), "DE", device_id=kwargs.get("device_id", "phone"),
                                  client_type=kwargs.get("client_type", "android"))


@pytest.mark.asyncio
async def test_disabled_switch_never_reads_new_collections(monkeypatch):
    monkeypatch.delenv("TEAVPN_ROUTING_POLICIES", raising=False)
    assert await resolver.resolve(object(), {}, "DE", device_id="", client_type="android") is None
    legacy = {"DE": {"code": "DE"}}
    assert await resolver.country_catalog(object(), {}, legacy, device_id="", client_type="android") is legacy


@pytest.mark.asyncio
async def test_unassigned_profile_keeps_canonical_routes_and_current_subscription(db):
    assert await resolve(db) is None
    client = profile()
    await db.xray_clients.insert_one(client)
    legacy = build_config(client)
    response = await subscription_response(db, client["sub_token"], "json")
    from services.mobile_profiles import build_mobile_config
    assert json.loads(response.body) == build_mobile_config(client, legacy)
    assert build_config(client) == legacy
    assert legacy["routing"]["balancers"][0]["strategy"]["type"] == "leastPing"
    tags = {o["tag"] for o in legacy["outbounds"]}
    assert {"proxy-ru3-de", "proxy-ru4-de", "proxy-ru3-kg", "proxy-ru4-kg"} <= tags
    assert not {"proxy-ru3-nl", "proxy-ru4-nl"} & tags


@pytest.mark.asyncio
async def test_country_assignment_preserves_existing_direct_transport(db):
    assign(db)
    result = await resolve(db)
    from services.vpn_infrastructure.protocols import compile_outbound
    canonical = compile_outbound(db.database.vpn_infra_servers.find_one({"id": "de"}),
                                 "vless_xhttp_tls", profile()["uuid"])
    canonical["tag"] = "proxy"
    assert result.outbound == canonical
    assert result.entry["id"] == result.exit["id"] == "de"


@pytest.mark.asyncio
async def test_user_and_device_assignments_do_not_bleed_between_people_or_devices(db):
    assign(db)
    assign(db, "device", "device", "router", "alternate-de", "openwrt")
    assert (await resolve(db)).route["id"] == "direct-de"
    assert (await resolve(db, device_id="router", client_type="openwrt")).route["id"] == "alternate-de"
    assert await resolve(db, profile("other", "other-slot")) is None


@pytest.mark.asyncio
async def test_exact_precedence_device_user_group_plan_global(db):
    await db.vpn_infra_groups.insert_one({"id": "staff", "user_ids": ["owner"]})
    scopes = [("global", "*"), ("plan", "max"), ("group", "staff"), ("user", "owner"), ("device", "phone")]
    for index, (scope, target) in enumerate(scopes):
        assign(db, scope, scope, target, "direct-de" if index % 2 == 0 else "alternate-de")
        assert (await resolve(db)).assignment["scope"] == scope


@pytest.mark.asyncio
async def test_plan_id_is_derived_from_settled_order(db):
    assign(db, scope="plan", target="max")
    assert await resolve(db) is not None
    db.database.orders.update_one({"id": "paid"}, {"$unset": {"settled_at": 1}})
    assert await resolve(db) is None


@pytest.mark.asyncio
async def test_conflicting_same_priority_groups_fail_closed(db):
    for index in [1, 2]:
        await db.vpn_infra_groups.insert_one({"id": "g" + str(index), "user_ids": ["owner"]})
        assign(db, "a" + str(index), "group", "g" + str(index), "direct-de" if index == 1 else "alternate-de")
    with pytest.raises(HTTPException) as failure:
        await resolve(db)
    assert failure.value.status_code == 409


async def provision(db, route_row, uuid="e5c3e132-1847-4b40-82a8-1760fc197efb"):
    from services.vpn_infrastructure.registry import route_digest
    digest = await route_digest(db, route_row)
    expires = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    await db.vpn_infra_readiness.insert_one({"route_id": route_row["id"], "config_digest": digest, "status": "verified",
        "supported_clients": ["android", "openwrt", "third_party"], "verified_at": datetime.now(timezone.utc).isoformat(), "expires_at": expires})
    purpose = f"route:{route_row['id']}:profile:slot:digest:{digest}"
    reference = await secrets.put_secret(db, {"uuid": uuid}, purpose=purpose)
    await db.vpn_infra_credentials.insert_one({"profile_id": "slot", "route_id": route_row["id"], "config_digest": digest,
        "status": "verified", "secret_ref": reference, "expires_at": expires})


@pytest.mark.asyncio
async def test_fixed_ru_relay_requires_matching_profile_and_server_receipts(db):
    relay = route("relay-de", kind="ru_relay", entry_node_id="ru1", transit_protocol="vless_xhttp_tls")
    await db.vpn_infra_routes.insert_one(relay)
    assign(db, route_id="relay-de")
    with pytest.raises(HTTPException):
        await resolve(db)
    await provision(db, relay)
    result = await resolve(db)
    assert result.entry["id"] == "ru1" and result.exit["id"] == "de"
    user = result.outbound["settings"]["vnext"][0]["users"][0]
    assert user["id"] != profile()["uuid"]
    # A node edit invalidates previous operator/peer attestations.
    db.database.vpn_infra_servers.update_one({"id": "de"}, {"$inc": {"revision": 1}})
    with pytest.raises(HTTPException):
        await resolve(db)


@pytest.mark.asyncio
async def test_disabled_fallback_never_uses_healthy_other_route(db):
    assign(db)
    db.database.vpn_infra_routes.update_one({"id": "direct-de"}, {"$set": {"fallback_route_ids": ["alternate-de"]}})
    await db.vpn_infra_health.insert_one({"scope": "route", "target_id": "direct-de", "status": "unhealthy",
        "observed_at": datetime.now(timezone.utc).isoformat(), "consecutive_failures": 3})
    with pytest.raises(HTTPException) as failure:
        await resolve(db)
    assert failure.value.status_code == 503


@pytest.mark.asyncio
async def test_only_permitted_ru2_fallback_is_issued(db):
    primary = route("relay-ru1", kind="ru_relay", entry_node_id="ru1", transit_protocol="vless_xhttp_tls",
                    auto_failover=True, fallback_route_ids=["relay-ru2"])
    backup = route("relay-ru2", kind="ru_relay", entry_node_id="ru2", transit_protocol="vless_xhttp_tls")
    for row in [primary, backup]:
        await db.vpn_infra_routes.insert_one(row)
        await provision(db, row)
    assign(db, route_id=primary["id"])
    await db.vpn_infra_health.insert_one({"scope": "route", "target_id": primary["id"], "status": "unhealthy",
        "observed_at": datetime.now(timezone.utc).isoformat(), "consecutive_failures": 2})
    result = await resolve(db)
    assert result.route["id"] == "relay-ru2" and result.entry["id"] == "ru2"
    assert result.exit["id"] == "de"
    assert db.database.vpn_infra_events.count_documents({"kind": "failover"}) == 1


@pytest.mark.asyncio
async def test_maintenance_uses_only_explicit_backup(db):
    assign(db)
    db.database.vpn_infra_routes.update_one({"id": "direct-de"}, {"$set": {"auto_failover": True, "fallback_route_ids": ["alternate-de"]}})
    # Disable only the primary route; a distinct configured route stays usable.
    db.database.vpn_infra_routes.update_one({"id": "direct-de"}, {"$set": {"status": "disabled"}})
    assert (await resolve(db)).route["id"] == "alternate-de"


@pytest.mark.asyncio
async def test_managed_subscription_contains_countries_without_legacy_balancer(db):
    client = profile()
    await db.xray_clients.insert_one(client)
    assign(db, client_type="third_party")
    response = await subscription_response(db, client["sub_token"], "json")
    value = json.loads(response.body)
    assert [o["tag"] for o in value["outbounds"]] == ["country-de", "block"]
    assert "balancers" not in value["routing"]
    assert all(o["protocol"] != "freedom" for o in value["outbounds"])
    assert response.headers["cache-control"] == "no-store"
    links = base64.b64decode((await subscription_response(db, client["sub_token"])).body).decode()
    assert links.count("vless://") == 1 and "country-de" in links
    assert "ru1" not in links


@pytest.mark.asyncio
async def test_native_never_receives_awg_or_ios_unimplemented_core(db):
    assign(db)
    for platform in ["ios"]:
        with pytest.raises(HTTPException):
            await resolve(db, client_type=platform)


@pytest.mark.asyncio
async def test_policy_never_bypasses_expiry_quota_owner_or_revocation(db):
    assign(db)
    for client in [profile() | {"status": "revoked"}, profile() | {"expires_at": "2020-01-01T00:00:00+00:00"},
                   profile() | {"traffic_limit_gb": 1, "traffic_used_bytes": 2 * 1073741824}]:
        with pytest.raises(HTTPException) as failure:
            await resolve(db, client)
        assert failure.value.status_code == 403


@pytest.mark.asyncio
async def test_customer_cannot_supply_server_protocol_or_route():
    from routes.mobile_account import router, customer
    from core.dependencies import get_current_user
    app = FastAPI()
    app.include_router(router)
    async def authorized():
        return {"sub": "owner", "role": "user"}
    app.dependency_overrides[customer] = authorized
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://unit") as api:
        response = await api.post("/mobile/v1/vpn/config", json={"country": "DE", "server_id": "ru1", "protocol": "awg", "route_id": "relay"})
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_flag_rollback_restores_legacy_output(db, monkeypatch):
    client = profile()
    await db.xray_clients.insert_one(client)
    unassigned = json.loads((await subscription_response(db, client["sub_token"], "json")).body)
    assign(db)
    assert "balancers" not in json.loads((await subscription_response(db, client["sub_token"], "json")).body)["routing"]
    monkeypatch.setenv("TEAVPN_ROUTING_POLICIES", "false")
    assert json.loads((await subscription_response(db, client["sub_token"], "json")).body) == unassigned


@pytest.mark.asyncio
async def test_native_and_router_use_existing_entitlement_before_policy(db, monkeypatch):
    from services import router_devices, mobile_account
    client = profile()
    await db.xray_clients.insert_one(client)
    db.database.orders.update_one({"id": "paid"}, {"$set": {"is_lifetime": True}})
    await db.servers.insert_one({"id": "tea-de", "status": "active", "country_code": "DE", "country": "Germany"})
    device = {"id": "router", "user_id": "owner", "xray_client_id": "slot"}
    session = {"id": "phone", "platform": "android", "expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()}
    async def authenticated(*_):
        return session
    monkeypatch.setattr(mobile_account, "require_session", authenticated)
    monkeypatch.setattr(mobile_account, "validate_session", authenticated)
    legacy_router = await router_devices.device_config(db, device, "DE")
    legacy_android = await mobile_account.vpn_config(db, {"sub": "owner"}, {"country": "DE"})
    assert "teavpn" not in legacy_android["config"]
    assign(db)
    managed_router = await router_devices.device_config(db, device, "DE")
    managed_android = await mobile_account.vpn_config(db, {"sub": "owner"}, {"country": "DE"})
    # Current legacy delivery is a country-scoped RU3/RU4 relay. An explicit
    # administrator assignment changes the transport to its pinned direct DE
    # endpoint while retaining the authorized owner and entitlement checks.
    from services.relay_routing import scoped_uuid
    assert legacy_router["outbound"]["settings"]["vnext"][0]["users"][0]["id"] == scoped_uuid(client["uuid"], "DE")
    assert legacy_android["config"]["outbounds"][0]["settings"] == legacy_router["outbound"]["settings"]
    assert managed_router["outbound"]["settings"]["vnext"][0]["users"][0]["id"] == client["uuid"]
    assert managed_android["config"]["outbounds"][0] == managed_router["outbound"]
    assert managed_android["config"]["teavpn"] == {"kill_switch": True}
    assert not any(key in managed_android for key in ["route_id", "entry_node_id", "exit_node_id", "protocol"])
    # Native and router checks still enforce a revoked entitlement with an assignment present.
    db.database.xray_clients.update_one({"id": "slot"}, {"$set": {"status": "revoked"}})
    with pytest.raises(HTTPException):
        await router_devices.device_config(db, device, "DE")
    with pytest.raises(HTTPException):
        await mobile_account.vpn_config(db, {"sub": "owner"}, {"country": "DE"})


@pytest.mark.asyncio
async def test_router_runtime_accepts_relay_credential_without_direct_dns_fallback(db, monkeypatch):
    import importlib.util
    from pathlib import Path
    core_path = Path(__file__).resolve().parents[2] / "routers/firmware/package/files/usr/lib/teavpn/core.py"
    # The deployed router loads sibling runtime modules from this directory.
    monkeypatch.syspath_prepend(str(core_path.parent))
    # Host gateway tests also load a package named pinned_ru. A physical router
    # loads the flat sibling module, so bind that module only for this fixture
    # and let monkeypatch restore the host package afterward.
    import sys
    router_spec = importlib.util.spec_from_file_location('pinned_ru', core_path.with_name('pinned_ru.py'))
    router_pinned = importlib.util.module_from_spec(router_spec)
    monkeypatch.setitem(sys.modules, 'pinned_ru', router_pinned)
    router_spec.loader.exec_module(router_pinned)
    spec = importlib.util.spec_from_file_location("infrastructure_router_runtime", core_path)
    core = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(core)
    relay = route("relay-de", kind="ru_relay", entry_node_id="ru1", transit_protocol="vless_xhttp_tls")
    await db.vpn_infra_routes.insert_one(relay)
    await provision(db, relay)
    assign(db, route_id="relay-de")
    selected = await resolve(db, device_id="router", client_type="openwrt")
    config = core.xray_config({"version": 1, "country": "DE", "outbound": selected.outbound,
        "valid_until": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()}, [])
    assert config["outbounds"][0]["settings"] == selected.outbound["settings"]
    assert config["routing"]["rules"][-1]["outboundTag"] == "proxy"
    assert config["dns"]["servers"] == ["https://1.1.1.1/dns-query"]
    assert not any(rule.get("outboundTag") == "direct" for rule in config["routing"]["rules"])


@pytest.mark.asyncio
async def test_issuance_distribution_does_not_claim_live_connections(db):
    from services.vpn_infrastructure.usage import summary
    assign(db)
    await resolve(db)
    await resolve(db)
    result = await summary(db)
    assert result["items"] == [{"route_id": "direct-de", "users": 1, "devices": 1, "issued_configurations": 1}]
    assert result["actual_connections_measured"] is False
