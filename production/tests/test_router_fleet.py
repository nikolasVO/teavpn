"""Fleet security and state transitions; in-memory transactional DB, no nodes."""
import asyncio
import copy
import json
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from pydantic import ValidationError
from pymongo.errors import DuplicateKeyError

from core import dependencies
from services import router_fleet as service

NOW = datetime(2026, 11, 6, 12, tzinfo=timezone.utc)
ADMIN = {"sub": "fleet-admin", "role": "superadmin"}
SUPPORT = {"sub": "fleet-support", "role": "support"}
BOOT_A = "00000000-1111-4222-8333-444444444444"
BOOT_B = "00000000-1111-4222-8333-555555555555"
MISSING = object()


def matches(document, query):
    for key, expected in query.items():
        if key == "$or":
            if not any(matches(document, item) for item in expected):
                return False
            continue
        if key == "$and":
            if not all(matches(document, item) for item in expected):
                return False
            continue
        actual = document.get(key, MISSING)
        if isinstance(expected, dict):
            for operation, value in expected.items():
                if operation == "$exists" and (actual is not MISSING) != value:
                    return False
                if operation == "$in" and actual not in value:
                    return False
                if operation == "$nin" and actual in value:
                    return False
                if operation == "$gt" and (actual is MISSING or actual <= value):
                    return False
                if operation == "$lte" and (actual is MISSING or actual > value):
                    return False
                if operation == "$regex" and (actual is MISSING or not re.search(value, str(actual), re.I if expected.get("$options") == "i" else 0)):
                    return False
        elif isinstance(actual, list):
            if expected not in actual:
                return False
        elif actual is MISSING or actual != expected:
            return False
    return True


class Cursor:
    def __init__(self, values):
        self.values = copy.deepcopy(values)

    def sort(self, key, direction=None):
        fields = key if isinstance(key, list) else [(key, direction)]
        for name, order in reversed(fields):
            self.values.sort(key=lambda item: item.get(name, ""), reverse=order == -1)
        return self

    def skip(self, offset):
        self.values = self.values[offset:]
        return self

    def limit(self, count):
        self.values = self.values[:count]
        return self

    async def to_list(self, count):
        return copy.deepcopy(self.values[:count])


class Collection:
    def __init__(self, unique=()):
        self.documents = []
        self.unique = ("_id", *unique)
        self.indexes = []

    def check_unique(self, document, excluding=None):
        for row in self.documents:
            if row is excluding:
                continue
            if any(field in document and field in row and document[field] == row[field] for field in self.unique):
                raise DuplicateKeyError("Synthetic unique constraint")

    async def create_index(self, field, **kwargs):
        self.indexes.append((field, kwargs))

    def find(self, query, **kwargs):
        return Cursor([row for row in self.documents if matches(row, query)])

    async def find_one(self, query, projection=None, **kwargs):
        return next((copy.deepcopy(row) for row in self.documents if matches(row, query)), None)

    async def count_documents(self, query, **kwargs):
        return sum(matches(row, query) for row in self.documents)

    async def insert_one(self, document, **kwargs):
        self.check_unique(document)
        self.documents.append(copy.deepcopy(document))

    async def update_one(self, query, updates, upsert=False, **kwargs):
        row = next((item for item in self.documents if matches(item, query)), None)
        if row is None:
            if not upsert:
                return SimpleNamespace(matched_count=0, modified_count=0)
            row = copy.deepcopy(query)
            row.update(copy.deepcopy(updates.get("$setOnInsert", {})))
            await self.insert_one(row)
            row = self.documents[-1]
        changed = copy.deepcopy(row)
        changed.update(copy.deepcopy(updates.get("$set", {})))
        for key, amount in updates.get("$inc", {}).items():
            changed[key] = changed.get(key, 0) + amount
        for key in updates.get("$unset", {}):
            changed.pop(key, None)
        self.check_unique(changed, excluding=row)
        result = SimpleNamespace(matched_count=1, modified_count=int(changed != row))
        row.clear()
        row.update(changed)
        return result

    async def update_many(self, query, updates, **kwargs):
        for row in list(self.documents):
            if matches(row, query):
                await self.update_one({"id": row["id"]}, updates, **kwargs)

    async def find_one_and_update(self, query, updates, sort=None, **kwargs):
        rows = self.find(query)
        if sort:
            rows.sort(sort)
        candidates = await rows.to_list(1)
        if not candidates:
            return None
        row = candidates[0]
        identity = {"id": row["id"]} if "id" in row else {"_id": row["_id"]}
        await self.update_one({**query, **identity}, updates, **kwargs)
        return await self.find_one(identity)


class Database:
    def __init__(self):
        self.router_fleet = Collection(("id", "asset_tag", "serial", "mac"))
        self.router_fleet_agents = Collection(("id", "token_hash", "active_router_key"))
        self.router_fleet_enrollments = Collection(("id",))
        self.router_fleet_jobs = Collection(("id",))
        self.router_fleet_requests = Collection()
        self.router_fleet_audit = Collection(("id",))
        self.router_ota_releases = Collection(("id", "sequence"))
        self.router_ota_campaigns = Collection(("id", "request_key"))
        self.router_ota_assignments = Collection(("id",))
        self.router_support_sessions = Collection(("id",))
        self.router_support_commands = Collection(("id",))
        self.admins = Collection(("id",))
        self.lock = asyncio.Lock()


@pytest.fixture
def database(monkeypatch):
    db = Database()
    monkeypatch.setattr(service, "utcnow", lambda: NOW)
    monkeypatch.setattr(dependencies, "_db", db)
    db.admins.documents.extend([{"id": ADMIN["sub"], "role": "superadmin", "status": "active"},
                                {"id": SUPPORT["sub"], "role": "support", "status": "active"}])
    async def transaction(database, operation):
        async with database.lock:
            previous = {name: copy.deepcopy(collection.documents) for name, collection in vars(database).items() if isinstance(collection, Collection)}
            try:
                return await operation(None)
            except BaseException:
                for name, rows in previous.items():
                    getattr(database, name).documents = rows
                raise
    monkeypatch.setattr(service, "transaction", transaction)
    return db


async def inventory(db, tag="ROUTER-01", **values):
    return (await service.add_inventory(db, ADMIN, {"routers": [{"asset_tag": tag, **values}]}))["routers"][0]


async def managed(db, tag="ROUTER-01", kind="router", platform="macos"):
    router = await inventory(db, tag)
    issue = await service.issue_enrollment(db, ADMIN, {"kind": kind, **({"router_id": router["id"]} if kind == "router" else {"platform": platform})})
    enrollment = await service.enroll(db, {"enrollment_code": issue["enrollment_code"], "kind": kind,
        "identity": {"platform": "openwrt" if kind == "router" else platform, "model": "xiaomi-rd23" if kind == "router" else "station"}})
    agent = await service.authenticate_agent(db, enrollment["agent_token"])
    await service.heartbeat(db, agent, {"boot_id": BOOT_A, "capabilities": sorted(service.ROUTER_ACTIONS if kind == "router" else service.STATION_ACTIONS)})
    return router, enrollment, await service.authenticate_agent(db, enrollment["agent_token"])


async def create(db, router_id, action="diagnostics", **fields):
    return await service.create_jobs(db, ADMIN, {"router_ids": [router_id], "action": action,
        "idempotency_key": "job-" + action + "-test", **fields})


def persisted(db):
    return json.dumps({key: value.documents for key, value in vars(db).items() if isinstance(value, Collection)}, default=str)


@pytest.mark.asyncio
async def test_inventory_bulk_is_atomic_unique_and_not_a_paid_vpn_device(database):
    first = await inventory(database, serial="SERIAL-1", mac="02:11:22:33:44:55")
    with pytest.raises(HTTPException) as error:
        await service.add_inventory(database, ADMIN, {"routers": [{"asset_tag": "ROUTER-02"}, {"asset_tag": "ROUTER-03", "serial": "SERIAL-1"}]})
    assert error.value.status_code == 409
    assert len(database.router_fleet.documents) == 1
    assert len(database.router_fleet_audit.documents) == 1
    assert first["state"] == "stock" and not first["online"]
    # The fake DB intentionally has no orders/router_devices/grants: any access
    # to those collections would fail instead of silently fabricating access.
    with pytest.raises(HTTPException):
        await service.add_inventory(database, SUPPORT, {"routers": [{"asset_tag": "DENIED"}]})


@pytest.mark.asyncio
async def test_inventory_metadata_changes_audited_without_values_and_state_is_derived(database):
    record = await inventory(database, client_email="nik@tea.vpn", tags=["pilot"], batch="first")
    changed = await service.update_inventory(database, ADMIN, record["id"], {"client_email": None, "notes": "owner metadata"})
    assert "client_email" not in changed["router"]
    assert changed["audit"][0]["action"] in ("inventory_created", "inventory_updated")
    assert "owner metadata" not in json.dumps(database.router_fleet_audit.documents)
    for changes in ({"state": "managed"}, {"agent_token": "forged"}, {"model": {"$ne": "x"}}):
        with pytest.raises(HTTPException):
            await service.update_inventory(database, ADMIN, record["id"], changes)


@pytest.mark.asyncio
async def test_enrollment_and_management_secrets_are_one_time_and_separate(database):
    router = await inventory(database)
    authorization = await service.issue_enrollment(database, ADMIN, {"kind": "router", "router_id": router["id"]})
    enrollment = await service.enroll(database, {"kind": "router", "enrollment_code": authorization["enrollment_code"], "identity": {"model": "xiaomi-rd23"}})
    assert enrollment["router_id"] == router["id"]
    agent = await service.authenticate_agent(database, enrollment["agent_token"])
    assert agent["router_id"] == router["id"]
    for secret in (authorization["enrollment_code"], enrollment["agent_token"]):
        assert secret not in persisted(database)
    public = await service.get_router(database, router["id"])
    assert public["router"]["state"] == "managed"
    assert "token_hash" not in json.dumps(public)
    for token in ("tvrd_" + "a" * 43, dependencies.create_jwt_token(ADMIN["sub"], "superadmin")):
        with pytest.raises(HTTPException) as error:
            await service.authenticate_agent(database, token)
        assert error.value.status_code == 401
    with pytest.raises(HTTPException):
        await service.enroll(database, {"kind": "router", "enrollment_code": authorization["enrollment_code"], "identity": {}})


@pytest.mark.asyncio
async def test_concurrent_enrollment_consumes_code_once(database):
    router = await inventory(database)
    issue = await service.issue_enrollment(database, ADMIN, {"kind": "router", "router_id": router["id"]})
    results = await asyncio.gather(*[service.enroll(database, {"kind": "router", "enrollment_code": issue["enrollment_code"], "identity": {}}) for _ in range(2)], return_exceptions=True)
    assert sum(isinstance(result, dict) for result in results) == 1
    assert sum(isinstance(result, HTTPException) and result.status_code == 409 for result in results) == 1
    assert len(database.router_fleet_agents.documents) == 1


@pytest.mark.asyncio
async def test_enrollment_identity_kind_platform_expiry_and_revocation(database, monkeypatch):
    router = await inventory(database, mac="02:11:22:33:44:55")
    issue = await service.issue_enrollment(database, ADMIN, {"kind": "router", "router_id": router["id"]})
    for changes in ({"kind": "station", "identity": {"platform": "macos"}},
                    {"identity": {"mac": "02:11:22:33:44:66"}}, {"identity": {}}):
        body = {"kind": "router", "enrollment_code": issue["enrollment_code"], "identity": {"mac": "02:11:22:33:44:55"}, **changes}
        with pytest.raises(HTTPException):
            await service.enroll(database, body)
        assert database.router_fleet_enrollments.documents[0]["status"] == "pending"
    monkeypatch.setattr(service, "utcnow", lambda: NOW + timedelta(hours=2))
    with pytest.raises(HTTPException):
        await service.enroll(database, {"kind": "router", "enrollment_code": issue["enrollment_code"], "identity": {"mac": "02:11:22:33:44:55"}})
    monkeypatch.setattr(service, "utcnow", lambda: NOW)
    await service.revoke_enrollment(database, ADMIN, issue["enrollment_id"])
    with pytest.raises(HTTPException):
        await service.enroll(database, {"kind": "router", "enrollment_code": issue["enrollment_code"], "identity": {"mac": "02:11:22:33:44:55"}})
    station = await service.issue_enrollment(database, ADMIN, {"kind": "station", "platform": "windows"})
    with pytest.raises(HTTPException):
        await service.enroll(database, {"kind": "station", "enrollment_code": station["enrollment_code"], "identity": {"platform": "macos"}})


@pytest.mark.asyncio
async def test_list_filters_stats_online_and_read_permissions(database, monkeypatch):
    one, _, agent = await managed(database)
    await service.update_inventory(database, ADMIN, one["id"], {"tags": ["pilot"], "batch": "november"})
    await inventory(database, "SECOND")
    listed = await service.list_routers(database, SUPPORT, tag="pilot", batch="november", search="ROUTER", state="managed", is_online=True)
    assert len(listed["routers"]) == 1 and listed["total"] == 1
    assert listed["stats"] == {"total": 2, "stock": 1, "prepared": 0, "managed": 1, "online": 1, "offline": 1}
    assert listed["permissions"] == {"write": False, "diagnostics": True}
    assert listed["capabilities"]["firmware_update"] is False
    monkeypatch.setattr(service, "utcnow", lambda: NOW + timedelta(seconds=91))
    assert not (await service.get_router(database, one["id"]))["router"]["online"]


@pytest.mark.asyncio
async def test_jobs_batch_idempotency_is_atomic_under_concurrency(database):
    router, _, _ = await managed(database)
    body = {"router_ids": [router["id"]], "action": "vpn_disable", "idempotency_key": "same-batch-identity"}
    results = await asyncio.gather(*[service.create_jobs(database, ADMIN, body) for _ in range(2)])
    assert results[0]["batch_id"] == results[1]["batch_id"]
    assert len(database.router_fleet_jobs.documents) == 1
    with pytest.raises(HTTPException) as error:
        await service.create_jobs(database, ADMIN, {**body, "action": "vpn_enable"})
    assert error.value.status_code == 409
    with pytest.raises(HTTPException):
        await service.create_jobs(database, ADMIN, {**body, "router_ids": [router["id"], "missing"], "idempotency_key": "all-or-none-test"})
    assert len(database.router_fleet_jobs.documents) == 1


@pytest.mark.asyncio
async def test_only_typed_commands_and_support_diagnostics_are_accepted(database):
    router, _, _ = await managed(database)
    for action, parameters in (("shell", {"command": "reboot"}), ("diagnostics", {"path": "/etc/shadow"}),
                               ("set_country", {"country": "US"}), ("firmware_update", {"url": "https://evil.example/pilot.bin"}),
                               ("vpn_enable", {"password": "secret"})):
        with pytest.raises(HTTPException):
            await create(database, router["id"], action, parameters=parameters)
    support = await service.create_jobs(database, SUPPORT, {"router_ids": [router["id"]], "action": "diagnostics", "idempotency_key": "support-diag"})
    assert support["jobs"][0]["action"] == "diagnostics"
    for action in ("reboot", "refresh", "vpn_enable"):
        with pytest.raises(HTTPException) as error:
            await service.create_jobs(database, SUPPORT, {"router_ids": [router["id"]], "action": action, "idempotency_key": "support-deny"})
        assert error.value.status_code == 403


@pytest.mark.asyncio
async def test_agent_claim_is_single_owner_and_single_active_job(database):
    router, _, agent = await managed(database)
    other, _, stranger = await managed(database, "OTHER")
    await create(database, router["id"], "diagnostics")
    await create(database, router["id"], "refresh")
    assert (await service.claim_job(database, stranger))["job"] is None
    claims = await asyncio.gather(service.claim_job(database, agent), service.claim_job(database, agent))
    jobs = [claim["job"] for claim in claims if claim["job"]]
    assert len(jobs) == 1 and jobs[0]["router_id"] == router["id"]
    assert jobs[0]["lease_token"] not in persisted(database)
    with pytest.raises(HTTPException) as error:
        await service.report_result(database, stranger, jobs[0]["id"], {"lease_token": jobs[0]["lease_token"], "status": "succeeded", "result": {}})
    assert error.value.status_code == 404


@pytest.mark.asyncio
async def test_write_lease_expiry_is_unknown_without_automatic_retry(database, monkeypatch):
    router, _, agent = await managed(database)
    await create(database, router["id"], "vpn_enable")
    claim = (await service.claim_job(database, agent))["job"]
    monkeypatch.setattr(service, "utcnow", lambda: NOW + timedelta(seconds=121))
    assert (await service.claim_job(database, agent))["job"] is None
    job = database.router_fleet_jobs.documents[0]
    assert job["status"] == "unknown" and job["attempts"] == 1
    with pytest.raises(HTTPException) as error:
        await service.report_result(database, agent, claim["id"], {"lease_token": claim["lease_token"], "status": "succeeded", "result": {}})
    assert error.value.status_code == 409


@pytest.mark.asyncio
async def test_reported_uncertain_write_is_unknown_and_never_automatically_retried(database):
    router, _, agent = await managed(database)
    await create(database, router["id"], "vpn_disable")
    job = (await service.claim_job(database, agent))["job"]
    result = {"lease_token": job["lease_token"], "status": "failed", "result": {"error_code": "OUTCOME_UNKNOWN"}}
    assert (await service.report_result(database, agent, job["id"], result))["status"] == "unknown"
    assert (await service.report_result(database, agent, job["id"], result))["replayed"] is True
    assert (await service.claim_job(database, agent))["job"] is None
    stored = database.router_fleet_jobs.documents[0]
    assert stored["status"] == "unknown" and stored["attempts"] == 1
    assert database.router_fleet_audit.documents[-1]["details"]["status"] == "unknown"


@pytest.mark.asyncio
async def test_read_lease_can_retry_with_new_nonce_and_old_result_is_rejected(database, monkeypatch):
    router, _, agent = await managed(database)
    await create(database, router["id"], "diagnostics")
    first = (await service.claim_job(database, agent))["job"]
    monkeypatch.setattr(service, "utcnow", lambda: NOW + timedelta(seconds=121))
    second = (await service.claim_job(database, agent))["job"]
    assert first["id"] == second["id"] and first["lease_token"] != second["lease_token"]
    with pytest.raises(HTTPException):
        await service.report_result(database, agent, first["id"], {"lease_token": first["lease_token"], "status": "succeeded", "result": {}})
    result = {"lease_token": second["lease_token"], "status": "succeeded", "result": {"uptime_seconds": 12}}
    assert (await service.report_result(database, agent, second["id"], result))["status"] == "succeeded"
    assert (await service.report_result(database, agent, second["id"], result))["replayed"] is True
    with pytest.raises(HTTPException):
        await service.report_result(database, agent, second["id"], {**result, "result": {"uptime_seconds": 13}})


@pytest.mark.asyncio
async def test_reboot_requires_new_boot_heartbeat_not_success_claim(database):
    router, token, agent = await managed(database)
    await create(database, router["id"], "reboot")
    job = (await service.claim_job(database, agent))["job"]
    body = {"lease_token": job["lease_token"], "status": "succeeded", "result": {"boot_id": BOOT_A}}
    with pytest.raises(HTTPException):
        await service.report_result(database, agent, job["id"], body)
    waiting = {**body, "status": "awaiting_reconnect"}
    await service.report_result(database, agent, job["id"], waiting)
    await service.heartbeat(database, agent, {"boot_id": BOOT_A, "capabilities": sorted(service.ROUTER_ACTIONS)})
    assert database.router_fleet_jobs.documents[0]["status"] == "awaiting_reconnect"
    await service.heartbeat(database, agent, {"boot_id": BOOT_B, "capabilities": sorted(service.ROUTER_ACTIONS)})
    assert database.router_fleet_jobs.documents[0]["status"] == "succeeded"
    assert database.router_fleet_jobs.documents[0]["result"] == {"boot_id": BOOT_B}
    assert (await service.report_result(database, agent, job["id"], waiting))["replayed"] is True


@pytest.mark.asyncio
async def test_late_reboot_reconnect_stays_unknown(database, monkeypatch):
    router, _, agent = await managed(database)
    await create(database, router["id"], "reboot")
    job = (await service.claim_job(database, agent))["job"]
    await service.report_result(database, agent, job["id"], {"lease_token": job["lease_token"], "status": "awaiting_reconnect", "result": {"boot_id": BOOT_A}})
    monkeypatch.setattr(service, "utcnow", lambda: NOW + timedelta(seconds=361))
    await service.heartbeat(database, agent, {"boot_id": BOOT_B, "capabilities": sorted(service.ROUTER_ACTIONS)})
    assert database.router_fleet_jobs.documents[0]["status"] == "unknown"


@pytest.mark.asyncio
async def test_station_prepare_manual_handoff_never_claims_flashing_or_prepared(database):
    router, token, station = await managed(database, kind="station")
    batch = await create(database, router["id"], "prepare", station_id=station["id"])
    job = (await service.claim_job(database, station))["job"]
    assert job["parameters"]["expected_identity"]["asset_tag"] == router["asset_tag"]
    assert token["router_id"] is None
    await service.report_result(database, station, job["id"], {"lease_token": job["lease_token"], "status": "succeeded",
        "result": {"prepared": False, "manual_required": True, "error_code": "MANUAL_FACTORY_HANDOFF", "station_state": "manual_handoff"}})
    result = await service.get_router(database, router["id"])
    assert result["router"]["state"] == "stock"
    assert result["jobs"][0]["result"]["manual_required"] is True
    assert "firmware_flashed" not in json.dumps(result)


@pytest.mark.asyncio
async def test_station_verified_workspace_can_be_prepared_with_local_operator_approval(database):
    router, _, station = await managed(database, kind="station")
    await create(database, router["id"], "prepare", station_id=station["id"])
    job = (await service.claim_job(database, station))["job"]
    checked = {"prepared": True, "backup_verified": True, "local_route_verified": True,
               "manual_required": True, "error_code": "LOCAL_OPERATOR_APPROVAL_REQUIRED", "station_state": "prepared"}
    for invalid in ({"backup_verified": False}, {"local_route_verified": False}, {"error_code": "MANUAL_FACTORY_HANDOFF"}):
        with pytest.raises(HTTPException) as error:
            await service.report_result(database, station, job["id"], {"lease_token": job["lease_token"],
                "status": "succeeded", "result": {**checked, **invalid}})
        assert error.value.status_code == 400
        assert database.router_fleet_jobs.documents[0]["status"] == "leased"
        assert (await service.get_router(database, router["id"]))["router"]["state"] == "stock"
    await service.report_result(database, station, job["id"], {"lease_token": job["lease_token"],
        "status": "succeeded", "result": checked})
    result = await service.get_router(database, router["id"])
    assert result["router"]["state"] == "prepared"
    assert result["jobs"][0]["result"]["manual_required"] is True
    assert "firmware_flashed" not in json.dumps(result)


def test_xiaomi_serial_slash_is_public_identity_metadata():
    serial = "64595/NS6U12345"
    assert service.InventoryInput(asset_tag="tea-serial", serial=serial).serial == serial
    assert service.Identity(serial=serial).serial == serial
    assert service.PublicResult(serial=serial).serial == serial


@pytest.mark.asyncio
async def test_revocation_invalidates_agent_and_blocks_outstanding_writes(database):
    router, enrollment, agent = await managed(database)
    await create(database, router["id"], "vpn_disable")
    job = (await service.claim_job(database, agent))["job"]
    await create(database, router["id"], "diagnostics")
    await service.revoke_agent(database, agent, agent["id"], own=True)
    with pytest.raises(HTTPException) as error:
        await service.authenticate_agent(database, enrollment["agent_token"])
    assert error.value.status_code == 401
    assert {item["status"] for item in database.router_fleet_jobs.documents} == {"unknown", "cancelled"}
    assert "token_hash" not in database.router_fleet_agents.documents[0]
    assert "active_router_key" not in database.router_fleet_agents.documents[0]
    assert (await service.get_router(database, router["id"]))["router"]["state"] == "stock"


@pytest.mark.asyncio
async def test_agent_report_rejects_private_untyped_or_forged_payloads(database):
    router, _, agent = await managed(database)
    await create(database, router["id"])
    job = (await service.claim_job(database, agent))["job"]
    for result in ({"stdout": "private log"}, {"password": "secret"}, {"firmware_version": "tvfm_r_" + "a" * 43},
                   {"uptime_seconds": -1}, {"vpn_enabled": "yes"}):
        with pytest.raises(ValidationError):
            await service.report_result(database, agent, job["id"], {"lease_token": job["lease_token"], "status": "succeeded", "result": result})
    assert database.router_fleet_jobs.documents[0]["status"] == "leased"


@pytest.mark.asyncio
async def test_agent_token_expiry_and_reenrollment_cannot_silently_takeover(database, monkeypatch):
    router, enrollment, agent = await managed(database)
    second = await service.issue_enrollment(database, ADMIN, {"kind": "router", "router_id": router["id"]})
    with pytest.raises(HTTPException):
        await service.enroll(database, {"kind": "router", "enrollment_code": second["enrollment_code"], "identity": {}})
    monkeypatch.setattr(service, "utcnow", lambda: NOW + timedelta(days=181))
    with pytest.raises(HTTPException) as error:
        await service.authenticate_agent(database, enrollment["agent_token"])
    assert error.value.status_code == 401


@pytest.mark.asyncio
async def test_http_roles_scopes_cache_and_validation_never_echo_credentials(database):
    from routes.router_fleet import router
    app = FastAPI()
    app.include_router(router, prefix="/api")
    transport = httpx.ASGITransport(app=app)
    admin_headers = {"Authorization": "Bearer " + dependencies.create_jwt_token(ADMIN["sub"], "superadmin")}
    support_headers = {"Authorization": "Bearer " + dependencies.create_jwt_token(SUPPORT["sub"], "support")}
    router_record, enrollment, _ = await managed(database)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        assert (await client.get("/api/admin/routers")).status_code == 401
        response = await client.get("/api/admin/routers", headers=support_headers)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        assert response.json()["permissions"]["write"] is False
        assert (await client.post("/api/admin/routers/bulk", headers=support_headers, json={"routers": [{"asset_tag": "DENIED"}]})).status_code == 403
        assert (await client.post("/api/router/fleet/v1/agent/heartbeat", headers=admin_headers, json={})).status_code == 401
        assert (await client.get("/api/admin/routers", headers={"Authorization": "Bearer " + enrollment["agent_token"]})).status_code == 401
        secret = "tven_" + "a" * 43
        response = await client.post("/api/router/fleet/v1/agent/enroll", json={"enrollment_code": secret, "kind": "router", "identity": {}, "password": "should-not-echo"})
        assert response.status_code == 422 and response.headers["cache-control"] == "no-store"
        assert secret not in response.text and "should-not-echo" not in response.text


@pytest.mark.asyncio
async def test_indexes_include_physical_uniqueness_scoped_agents_and_job_leases(database):
    await service.ensure_indexes(database)
    assert ("asset_tag", {"unique": True, "sparse": False}) in database.router_fleet.indexes
    assert ("mac", {"unique": True, "sparse": True}) in database.router_fleet.indexes
    assert ("active_router_key", {"unique": True, "sparse": True}) in database.router_fleet_agents.indexes
    assert ("purge_at", {"expireAfterSeconds": 0}) in database.router_fleet_enrollments.indexes
