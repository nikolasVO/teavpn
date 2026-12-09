"""Router authorization invariants, without any live database or VPN node."""
import asyncio
import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from pymongo.errors import DuplicateKeyError

from core import dependencies
from services import router_devices as service

NOW = datetime(2026, 11, 5, 12, tzinfo=timezone.utc)


def matches(document, query):
    for key, value in query.items():
        actual = document.get(key)
        if isinstance(value, dict):
            if "$in" in value and actual not in value["$in"]:
                return False
            if "$lte" in value and (actual is None or actual > value["$lte"]):
                return False
        elif actual != value:
            return False
    return True


class Cursor:
    def __init__(self, values):
        self.values = values

    async def to_list(self, length):
        return copy.deepcopy(self.values[:length])


class Collection:
    def __init__(self):
        self.documents = []

    def find(self, query, projection=None, **kwargs):
        return Cursor([d for d in self.documents if matches(d, query)])

    async def find_one(self, query, projection=None, **kwargs):
        return next((copy.deepcopy(d) for d in self.documents if matches(d, query)), None)

    async def insert_one(self, document, **kwargs):
        for existing in self.documents:
            for field in ("_id", "id", "active_client_key", "user_code_hash", "token_hash"):
                if document.get(field) is not None and existing.get(field) == document[field]:
                    raise DuplicateKeyError("Synthetic unique constraint")
        self.documents.append(copy.deepcopy(document))

    async def update_one(self, query, changes, upsert=False, **kwargs):
        document = next((d for d in self.documents if matches(d, query)), None)
        inserted = document is None
        if inserted:
            if not upsert:
                return SimpleNamespace(matched_count=0, modified_count=0)
            document = copy.deepcopy(query)
            self.documents.append(document)
        before = copy.deepcopy(document)
        if inserted:
            document.update(copy.deepcopy(changes.get("$setOnInsert", {})))
        document.update(copy.deepcopy(changes.get("$set", {})))
        for key, value in changes.get("$inc", {}).items():
            document[key] = document.get(key, 0) + value
        for key in changes.get("$unset", {}):
            document.pop(key, None)
        return SimpleNamespace(matched_count=0 if inserted else 1, modified_count=int(document != before))

    async def update_many(self, query, changes, **kwargs):
        for document in list(self.documents):
            if matches(document, query):
                identity = {"id": document["id"]} if "id" in document else {"_id": document["_id"]}
                await self.update_one(identity, changes)

    async def find_one_and_update(self, query, changes, **kwargs):
        await self.update_one(query, changes, **kwargs)
        return await self.find_one(query)


class Database:
    def __init__(self):
        for name in ("router_pairings", "router_devices", "router_rate_limits", "router_test_grants", "users", "orders", "xray_clients", "servers"):
            setattr(self, name, Collection())
        self.lock = asyncio.Lock()


@pytest.fixture
def database(monkeypatch):
    db = Database()
    # The legacy transport compatibility cases below use their explicit
    # historical template, independently of the current deployed fleet.
    from services import subscriptions
    monkeypatch.setattr(subscriptions, 'TEMPLATE', Path(__file__).with_name('fixtures') / 'legacy_client_template.json')
    monkeypatch.setattr(service, "utcnow", lambda: NOW)
    monkeypatch.setenv("WEBAPP_URL", "https://vpntea.store")

    async def transaction(database, operation):
        async with database.lock:
            snapshot = {key: copy.deepcopy(value.documents) for key, value in vars(database).items() if isinstance(value, Collection)}
            try:
                return await operation(None)
            except Exception:
                for key, documents in snapshot.items():
                    getattr(database, key).documents = documents
                raise

    monkeypatch.setattr(service, "transaction", transaction)
    db.users.documents.append({"id": "owner", "status": "active"})
    db.orders.documents.append({"id": "paid-order", "user_id": "owner", "status": "delivered", "settled_at": NOW.isoformat(), "duration_days": 365, "plan_name": "MAX 12 месяцев"})
    db.xray_clients.documents.append({"id": "paid-slot", "uuid": "cb84953b-685d-4847-a65d-29e90159d352", "status": "active", "user_id": "owner", "order_id": "paid-order", "ownership": "purchase", "expires_at": (NOW + timedelta(days=365)).isoformat()})
    db.servers.documents.extend([
        {"id": "tea-nl-main", "status": "active", "country_code": "NL", "country": "Netherlands"},
        {"id": "tea-de", "status": "active", "country_code": "DE", "country": "Germany"},
        {"id": "tea-ru1", "status": "active", "country_code": "RU", "country": "Russia"},
        {"id": "tea-ru2", "status": "active", "country_code": "RU", "country": "Russia"},
        {"id": "fictional", "status": "active", "country_code": "US", "country": "United States"},
    ])
    return db


async def start(db):
    return await service.start_pairing(db, {"model": "Xiaomi AX3000T RD23", "firmware_version": "0.1.0"}, "192.0.2.5")


async def pair(db):
    authorization = await start(db)
    await service.approve_pairing(db, "owner", authorization["user_code"], "paid-slot")
    token = await service.poll_pairing(db, authorization["device_code"], "192.0.2.5")
    device = await service.authenticate_device(db, token["access_token"])
    return authorization, token, device


@pytest.mark.asyncio
async def test_pairing_tokens_are_one_time_and_only_digests_are_stored(database):
    authorization, token, device = await pair(database)
    assert authorization["verification_uri_complete"].startswith("https://vpntea.store/router/activate?code=")
    assert token["token_type"] == "Bearer"
    assert device["xray_client_id"] == "paid-slot"
    persisted = json.dumps({key: value.documents for key, value in vars(database).items() if isinstance(value, Collection)}, default=str)
    for secret in (authorization["device_code"], authorization["user_code"].replace("-", ""), token["access_token"]):
        assert secret not in persisted
    with pytest.raises(HTTPException) as exc:
        await service.poll_pairing(database, authorization["device_code"], "192.0.2.5")
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_concurrent_exchange_only_returns_one_bearer(database):
    authorization = await start(database)
    await service.approve_pairing(database, "owner", authorization["user_code"])
    results = await asyncio.gather(*[
        service.poll_pairing(database, authorization["device_code"], "192.0.2.5") for _ in range(2)
    ], return_exceptions=True)
    assert len([result for result in results if isinstance(result, dict) and "access_token" in result]) == 1
    assert len([result for result in results if isinstance(result, HTTPException) and result.status_code == 409]) == 1


@pytest.mark.asyncio
async def test_concurrent_pairing_cannot_duplicate_a_paid_slot(database):
    authorizations = [await start(database), await start(database)]
    results = await asyncio.gather(*[
        service.approve_pairing(database, "owner", item["user_code"], "paid-slot") for item in authorizations
    ], return_exceptions=True)
    assert len([result for result in results if isinstance(result, dict)]) == 1
    assert len(database.router_devices.documents) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("target,changes", [
    ("xray_clients", {"user_id": "other-owner"}),
    ("xray_clients", {"status": "provisioning"}),
    ("xray_clients", {"ownership": "service_bridge"}),
    ("xray_clients", {"expires_at": (NOW - timedelta(seconds=1)).isoformat()}),
    ("xray_clients", {"expires_at": None}),
    ("orders", {"user_id": "other-owner"}),
    ("orders", {"status": "pending"}),
    ("orders", {"settled_at": None}),
    ("orders", {"type": "balance_topup"}),
])
async def test_pairing_never_grants_access_without_a_real_owned_settled_slot(database, target, changes):
    getattr(database, target).documents[0].update(changes)
    authorization = await start(database)
    with pytest.raises(HTTPException) as exc:
        await service.approve_pairing(database, "owner", authorization["user_code"], "paid-slot")
    assert exc.value.status_code == 409
    assert not database.router_devices.documents


@pytest.mark.asyncio
async def test_expired_device_code_and_expired_pair_reservations(database, monkeypatch):
    authorization = await start(database)
    await service.approve_pairing(database, "owner", authorization["user_code"])
    monkeypatch.setattr(service, "utcnow", lambda: NOW + timedelta(seconds=601))
    with pytest.raises(HTTPException) as exc:
        await service.poll_pairing(database, authorization["device_code"], "192.0.2.5")
    assert exc.value.status_code == 410
    replacement = await start(database)
    assert (await service.approve_pairing(database, "owner", replacement["user_code"]))["status"] == "approved"
    assert database.router_devices.documents[0]["status"] == "expired"


@pytest.mark.asyncio
async def test_unapproved_expired_code_cannot_be_approved(database, monkeypatch):
    authorization = await start(database)
    monkeypatch.setattr(service, "utcnow", lambda: NOW + timedelta(seconds=601))
    with pytest.raises(HTTPException) as exc:
        await service.approve_pairing(database, "owner", authorization["user_code"])
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_revoke_requires_ownership_and_invalidates_bearer(database):
    _, token, device = await pair(database)
    with pytest.raises(HTTPException) as exc:
        await service.revoke_device(database, "other-owner", device["id"])
    assert exc.value.status_code == 404
    await service.revoke_device(database, "owner", device["id"])
    with pytest.raises(HTTPException) as exc:
        await service.authenticate_device(database, token["access_token"])
    assert exc.value.status_code == 401
    assert "token_hash" not in database.router_devices.documents[0]
    assert "active_client_key" not in database.router_devices.documents[0]


@pytest.mark.asyncio
async def test_device_auth_expiry_account_block_and_no_user_jwt_substitution(database, monkeypatch):
    _, token, _ = await pair(database)
    with pytest.raises(HTTPException):
        await service.authenticate_device(database, dependencies.create_jwt_token("owner"))
    database.users.documents[0]["status"] = "blocked"
    with pytest.raises(HTTPException):
        await service.authenticate_device(database, token["access_token"])
    database.users.documents[0]["status"] = "active"
    monkeypatch.setattr(service, "utcnow", lambda: NOW + timedelta(seconds=service.TOKEN_SECONDS + 1))
    with pytest.raises(HTTPException):
        await service.authenticate_device(database, token["access_token"])


@pytest.mark.asyncio
async def test_real_catalog_country_selection_canonical_config_and_short_ttl(database):
    _, _, device = await pair(database)
    state = await service.device_state(database, device)
    assert [item["code"] for item in state["countries"]] == ["DE", "NL"]
    assert state["subscription"]["plan_code"] == "max_12m"
    config = await service.device_config(database, device, "NL")
    assert config["outbound"]["tag"] == "proxy-xhttp-tw"
    assert config["outbound"]["settings"]["vnext"][0]["users"][0]["id"] == database.xray_clients.documents[0]["uuid"]
    assert config["outbound"]["streamSettings"]["network"] == "xhttp"
    assert service.timestamp(config["valid_until"]) == NOW + timedelta(minutes=15)
    assert database.xray_clients.documents[0]["uuid"] not in json.dumps(state)
    assert "token_hash" not in json.dumps(state)
    with pytest.raises(HTTPException) as exc:
        await service.device_config(database, device, "US")
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_ingress_bridges_are_not_advertised_as_exit_countries(database):
    _, _, device = await pair(database)
    state = await service.device_state(database, device)
    assert "RU" not in {country["code"] for country in state["countries"]}
    with pytest.raises(HTTPException) as exc:
        await service.device_config(database, device, "RU")
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_current_fleet_exports_scoped_country_routes_through_new_russian_ingresses(database, monkeypatch):
    from services import subscriptions
    from services.relay_routing import scoped_uuid
    monkeypatch.setattr(subscriptions, 'TEMPLATE', Path(__file__).parents[1] / 'api/services/client_template.json')
    database.servers.documents = [
        {'id': 'tea-gb', 'status': 'active', 'country_code': 'GB', 'country': 'United Kingdom'},
        {'id': 'tea-de3', 'status': 'active', 'country_code': 'DE', 'country': 'Germany'},
        {'id': 'tea-pl2', 'status': 'active', 'country_code': 'PL', 'country': 'Poland'},
        {'id': 'tea-fi', 'status': 'active', 'country_code': 'FI', 'country': 'Finland · Helsinki'},
        {'id': 'tea-sg', 'status': 'active', 'country_code': 'SG', 'country': 'Singapore'},
    ]
    _, _, device = await pair(database)
    state = await service.device_state(database, device)
    assert {row['code'] for row in state['countries']} == {'GB', 'DE', 'PL', 'FI', 'SG'}
    for country in ('GB', 'DE', 'PL', 'FI', 'SG'):
        outbound = (await service.device_config(database, device, country))['outbound']
        target = outbound['settings']['vnext'][0]
        assert target['address'] in {'193.106.175.39', '193.106.175.37'}
        assert target['port'] == 443
        assert target['users'][0]['id'] == scoped_uuid(database.xray_clients.documents[0]['uuid'], country)
    with pytest.raises(HTTPException) as error:
        await service.device_config(database, device, 'EE')
    assert error.value.status_code == 422


@pytest.mark.asyncio
async def test_new_estonia_exit_is_available_to_an_existing_paid_router(database):
    database.servers.documents.append({"id": "tea-ee", "status": "active", "country_code": "EE", "country": "Estonia"})
    _, _, device = await pair(database)
    state = await service.device_state(database, device)
    assert [item["code"] for item in state["countries"]] == ["DE", "EE", "NL"]
    config = await service.device_config(database, device, "EE")
    outbound = config["outbound"]
    assert outbound["tag"] == "proxy-reality-ee"
    assert outbound["settings"]["vnext"][0]["address"] == "144.31.178.194"
    assert outbound["settings"]["vnext"][0]["users"][0]["id"] == database.xray_clients.documents[0]["uuid"]
    assert outbound["streamSettings"]["security"] == "reality"


@pytest.mark.asyncio
async def test_second_netherlands_exit_joins_existing_country_only_when_active(database):
    node = {"id": "tea-nl2", "status": "provisioning", "country_code": "NL", "country": "Netherlands"}
    database.servers.documents.append(node)
    config = service.build_config(database.xray_clients.documents[0])
    countries = await service.country_outbounds(database, config)
    assert "proxy-reality-nl2" not in [o["tag"] for o in countries["NL"]["outbounds"]]
    node["status"] = "active"
    countries = await service.country_outbounds(database, config)
    assert set(countries) == {"DE", "NL"}
    assert [o["tag"] for o in countries["NL"]["outbounds"]] == ["proxy-xhttp-tw", "proxy-reality-main", "proxy-reality-nl2"]


@pytest.mark.asyncio
async def test_expired_subscription_returns_unpaid_and_no_config(database):
    _, _, device = await pair(database)
    database.xray_clients.documents[0]["expires_at"] = (NOW - timedelta(seconds=1)).isoformat()
    state = await service.device_state(database, device)
    assert state["subscription"]["plan_code"] == "max_unpaid"
    assert state["subscription"]["purchase_url"] == "https://vpntea.store"
    assert state["countries"] == []
    with pytest.raises(HTTPException) as exc:
        await service.device_config(database, device, "NL")
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_deleted_vpn_slot_returns_unpaid_without_an_exception(database):
    _, _, device = await pair(database)
    database.xray_clients.documents.clear()
    state = await service.device_state(database, device)
    assert state["subscription"]["plan_code"] == "max_unpaid"
    assert state["countries"] == []
    with pytest.raises(HTTPException) as exc:
        await service.device_config(database, device, "NL")
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_revocation_or_entitlement_loss_before_exchange_never_releases_a_token(database):
    authorization = await start(database)
    approval = await service.approve_pairing(database, "owner", authorization["user_code"])
    await service.revoke_device(database, "owner", approval["device_id"])
    with pytest.raises(HTTPException) as exc:
        await service.poll_pairing(database, authorization["device_code"], "192.0.2.5")
    assert exc.value.status_code == 403
    assert "token_hash" not in database.router_devices.documents[0]

    second = await start(database)
    await service.approve_pairing(database, "owner", second["user_code"])
    database.orders.documents[0]["status"] = "refunded"
    with pytest.raises(HTTPException) as exc:
        await service.poll_pairing(database, second["device_code"], "192.0.2.5")
    assert exc.value.status_code == 403
    assert all("token_hash" not in item for item in database.router_devices.documents)


@pytest.mark.asyncio
async def test_lifetime_is_only_shown_for_explicit_settled_lifetime_order(database):
    database.orders.documents[0]["duration_type"] = "lifetime"
    database.xray_clients.documents[0]["expires_at"] = None
    _, _, device = await pair(database)
    state = await service.device_state(database, device)
    assert state["subscription"]["label"] == "MAX навсегда"
    assert state["subscription"]["plan_code"] == "max_forever"
    config = await service.device_config(database, device, "NL")
    assert service.timestamp(config["valid_until"]) == NOW + timedelta(minutes=15)


@pytest.mark.asyncio
async def test_pair_rate_limit_and_poll_interval(database):
    authorization = await start(database)
    pending = await service.poll_pairing(database, authorization["device_code"], "192.0.2.5")
    assert pending == {"status": "authorization_pending", "interval": 5}
    with pytest.raises(HTTPException) as exc:
        await service.poll_pairing(database, authorization["device_code"], "192.0.2.5")
    assert exc.value.status_code == 429
    for _ in range(9):
        await start(database)
    with pytest.raises(HTTPException) as exc:
        await start(database)
    assert exc.value.status_code == 429


@pytest.mark.asyncio
async def test_http_routes_require_separate_auth_and_hide_credentials(database, monkeypatch):
    from routes import router_devices as route

    monkeypatch.setattr(route, "get_db", lambda: database)
    monkeypatch.setattr(dependencies, "_db", database)
    app = FastAPI()
    app.include_router(route.router, prefix="/api")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test") as client:
        assert (await client.get("/api/router/v1/state")).status_code == 401
        assert (await client.post("/api/router/v1/pair/approve", json={"user_code": "1234-ABCD"})).status_code == 401
        start_response = await client.post("/api/router/v1/pair/start", json={"model": "Xiaomi AX3000T RD23"})
        assert start_response.status_code == 200
        assert start_response.headers["cache-control"] == "no-store"
        user_headers = {"Authorization": "Bearer " + dependencies.create_jwt_token("owner")}
        approval = await client.post("/api/router/v1/pair/approve", json={"user_code": start_response.json()["user_code"], "xray_client_id": "paid-slot"}, headers=user_headers)
        assert approval.status_code == 200
        token = await client.post("/api/router/v1/pair/token", json={"device_code": start_response.json()["device_code"]})
        assert token.status_code == 200
        device_headers = {"Authorization": "Bearer " + token.json()["access_token"]}
        assert (await client.get("/api/router/v1/state", headers=user_headers)).status_code == 401
        assert (await client.get("/api/router/v1/account/clients", headers=device_headers)).status_code == 401
        response = await client.get("/api/router/v1/state", headers=device_headers)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert "access_token" not in response.text and "token_hash" not in response.text


@pytest.mark.asyncio
async def test_router_authentication_and_validation_errors_always_disable_caching():
    from routes import router_devices as route

    app = FastAPI()
    app.include_router(route.router, prefix="/api")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test") as client:
        requests = [
            ("GET", "/account/clients", None, 401), ("GET", "/account/devices", None, 401),
            ("POST", "/pair/approve", {"user_code": "1234-ABCD"}, 401),
            ("GET", "/state", None, 401), ("GET", "/config?country=NL", None, 401),
            ("DELETE", "/device", None, 401),
            ("POST", "/pair/start", {"model": "bad\nmodel"}, 422),
        ]
        for method, path, body, status in requests:
            response = await client.request(method, "/api/router/v1" + path, json=body)
            assert response.status_code == status
            assert response.headers["cache-control"] == "no-store", path
            assert response.headers["pragma"] == "no-cache", path


@pytest.mark.asyncio
async def test_device_can_revoke_only_itself_with_its_device_bearer_and_release_slot(database, monkeypatch):
    from routes import router_devices as route

    _, token, device = await pair(database)
    monkeypatch.setattr(route, "get_db", lambda: database)
    monkeypatch.setattr(dependencies, "_db", database)
    app = FastAPI()
    app.include_router(route.router, prefix="/api")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://test") as client:
        assert (await client.delete("/api/router/v1/device")).status_code == 401
        user_headers = {"Authorization": "Bearer " + dependencies.create_jwt_token("owner")}
        assert (await client.delete("/api/router/v1/device", headers=user_headers)).status_code == 401
        headers = {"Authorization": "Bearer " + token["access_token"]}
        response = await client.delete("/api/router/v1/device", headers=headers)
        assert response.status_code == 200
        assert response.json() == {"status": "revoked", "device_id": device["id"]}
        assert response.headers["cache-control"] == "no-store"
        assert "active_client_key" not in database.router_devices.documents[0]
        assert "token_hash" not in database.router_devices.documents[0]
        assert (await client.delete("/api/router/v1/device", headers=headers)).status_code == 401
        assert (await client.get("/api/router/v1/config?country=NL", headers=headers)).status_code == 401

    replacement = await start(database)
    assert (await service.approve_pairing(database, "owner", replacement["user_code"], "paid-slot"))["status"] == "approved"


def operator_test_grant(database, seconds=3600):
    expiry = (NOW + timedelta(seconds=seconds)).isoformat()
    database.orders.documents.clear()
    client = database.xray_clients.documents[0]
    client.update(ownership="router_test", router_test_grant_id="operator-grant", expires_at=expiry, name="Тестовый MAX · роутер")
    client.pop("order_id")
    grant = {"id": "operator-grant", "purpose": "router_firmware_test", "user_id": "owner",
             "xray_client_id": client["id"], "status": "active", "created_at": NOW.isoformat(),
             "expires_at": expiry, "issued_by": "root_operator"}
    database.router_test_grants.documents.append(grant)
    return client, grant


@pytest.mark.asyncio
async def test_explicit_bounded_operator_grant_pairs_without_fabricating_a_paid_order(database):
    client, grant = operator_test_grant(database, seconds=120)
    assert await service.paid_client(database, client, "owner") is None
    listed = await service.account_clients(database, "owner")
    assert listed["clients"][0]["access_type"] == "operator_test"
    assert listed["clients"][0]["access_label"] == "Тестовый MAX"
    _, _, device = await pair(database)
    state = await service.device_state(database, device)
    assert state["subscription"]["plan_code"] == "max_test"
    assert state["subscription"]["label"] == "Тестовый MAX"
    assert state["subscription"]["status"] == "active"
    assert state["subscription"]["expires_at"] == grant["expires_at"]
    config = await service.device_config(database, device, "NL")
    assert config["valid_until"] == grant["expires_at"], "Config lease cannot outlive operator test access"
    assert not database.orders.documents
    assert "lifetime" not in json.dumps(state) and "max_12m" not in json.dumps(state)


@pytest.mark.asyncio
@pytest.mark.parametrize("target,changes", [
    ("grant", {"status": "revoked"}),
    ("grant", {"status": "provisioning"}),
    ("grant", {"user_id": "other-owner"}),
    ("grant", {"xray_client_id": "other-client"}),
    ("grant", {"purpose": "some_other_purpose"}),
    ("grant", {"expires_at": (NOW - timedelta(seconds=1)).isoformat()}),
    ("grant", {"expires_at": (NOW + timedelta(days=2)).isoformat()}),
    ("grant", {"created_at": (NOW + timedelta(seconds=1)).isoformat()}),
    ("client", {"ownership": "service_bridge", "is_service": True}),
    ("client", {"is_service": True}),
    ("client", {"user_id": "other-owner"}),
    ("client", {"order_id": "fake-paid-order"}),
    ("client", {"router_test_grant_id": "other-grant"}),
    ("client", {"expires_at": (NOW + timedelta(hours=2)).isoformat()}),
    ("client", {"uuid": "invalid-uuid"}),
])
async def test_operator_grants_cannot_be_expired_revoked_unowned_unbounded_or_reuse_service_slots(database, target, changes):
    client, grant = operator_test_grant(database)
    (grant if target == "grant" else client).update(changes)
    assert await service.router_access(database, client, "owner") is None
    authorization = await start(database)
    with pytest.raises(HTTPException) as exc:
        await service.approve_pairing(database, "owner", authorization["user_code"], "paid-slot")
    assert exc.value.status_code == 409
    assert not database.router_devices.documents


@pytest.mark.asyncio
async def test_operator_grant_expiry_and_revocation_stop_config_without_affecting_paid_flow(database, monkeypatch):
    client, grant = operator_test_grant(database, seconds=120)
    _, _, device = await pair(database)
    grant["status"] = "revoked"
    with pytest.raises(HTTPException) as exc:
        await service.device_config(database, device, "NL")
    assert exc.value.status_code == 403
    grant["status"] = "active"
    monkeypatch.setattr(service, "utcnow", lambda: NOW + timedelta(seconds=121))
    assert (await service.device_state(database, device))["subscription"]["status"] == "unpaid"
    assert await service.router_test_grant(database, client, "owner") is None


@pytest.mark.asyncio
async def test_blocked_owner_cannot_use_an_operator_grant(database):
    client, _ = operator_test_grant(database)
    database.users.documents[0]["status"] = "blocked"
    assert await service.router_access(database, client, "owner") is None
    assert (await service.account_clients(database, "owner"))["clients"] == []
