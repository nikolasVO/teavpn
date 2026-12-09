"""Real owner control state transitions, with transactional in-memory Mongo."""
import asyncio
import copy
import json
import uuid
from datetime import timedelta

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from pydantic import ValidationError

from core import dependencies
from services import router_control as control, router_devices as devices, router_fleet as fleet
from test_router_fleet import Collection, Database, NOW, managed


class OwnerCollection(Collection):
    def find(self, query, projection=None, **kwargs):
        return super().find(query, **kwargs)

    async def find_one_and_update(self, query, updates, **kwargs):
        if kwargs.get("upsert") and not await self.find_one(query):
            await self.update_one(query, updates, **kwargs)
            return await self.find_one(query)
        return await super().find_one_and_update(query, updates, **kwargs)


@pytest.fixture
def database(monkeypatch):
    db = Database()
    # These owner-control transitions use the historical DE/NL catalog below.
    from pathlib import Path
    from services import subscriptions
    monkeypatch.setattr(subscriptions, 'TEMPLATE', Path(__file__).with_name('fixtures') / 'legacy_client_template.json')
    for name in ("router_devices", "router_rate_limits", "users", "xray_clients", "orders", "servers"):
        setattr(db, name, OwnerCollection(("id",)))
    db.router_fleet_agents.unique += ("owner_device_id",)
    monkeypatch.setattr(dependencies, "_db", db)
    monkeypatch.setattr(fleet, "utcnow", lambda: NOW)
    monkeypatch.setattr(devices, "utcnow", lambda: NOW)

    async def transaction(database, operation):
        async with database.lock:
            old = {name: copy.deepcopy(value.documents) for name, value in vars(database).items() if isinstance(value, Collection)}
            try:
                return await operation(None)
            except BaseException:
                for name, rows in old.items():
                    getattr(database, name).documents = rows
                raise
    for module in (control, devices, fleet):
        monkeypatch.setattr(module, "transaction", transaction)
    db.users.documents.extend([{"id": "owner-a", "status": "active"}, {"id": "owner-b", "status": "active"}])
    return db


async def paid_device(db, owner="owner-a", suffix="a"):
    device = {"id": "paid-router-" + suffix, "user_id": owner, "status": "active", "name": "Домашний роутер",
        "model": "Xiaomi AX3000T RD23", "xray_client_id": "slot-" + suffix,
        "token_hash": fleet.digest("tvrd_" + suffix * 43), "token_expires_at": (NOW + timedelta(days=30)).isoformat()}
    await db.router_devices.insert_one(device)
    db.xray_clients.documents.append({"id": device["xray_client_id"], "uuid": str(uuid.uuid4()), "status": "active",
        "user_id": owner, "order_id": "order-" + suffix, "ownership": "purchase", "expires_at": (NOW + timedelta(days=365)).isoformat()})
    db.orders.documents.append({"id": "order-" + suffix, "user_id": owner, "status": "delivered", "settled_at": NOW.isoformat(), "duration_days": 365})
    return device


async def linked(db):
    router, registration, agent = await managed(db)
    await fleet.heartbeat(db, agent, {"capabilities": sorted(fleet.ROUTER_ACTIONS | {control.OWNER_CAPABILITY})})
    device = await paid_device(db)
    await control.link_management(db, device, {"management_token": registration["agent_token"]})
    agent = await fleet.authenticate_agent(db, registration["agent_token"])
    return device, agent, registration


def command(action="vpn_disable", **parameters):
    return {"action": action, "parameters": parameters, "idempotency_key": str(uuid.uuid4())}


@pytest.mark.asyncio
async def test_dual_proof_is_idempotent_private_and_cannot_use_a_revoked_device(database):
    device, agent, registration = await linked(database)
    before = len(database.router_fleet_audit.documents)
    assert await control.link_management(database, device, {"management_token": registration["agent_token"]}) == {
        "linked": True, "device_id": device["id"], "agent_id": agent["id"]}
    assert len(database.router_fleet_audit.documents) == before
    assert registration["agent_token"] not in json.dumps(database.router_fleet_agents.documents)
    await devices.revoke_device(database, device["user_id"], device["id"])
    with pytest.raises(HTTPException) as error:
        await control.link_management(database, device, {"management_token": registration["agent_token"]})
    assert error.value.status_code == 401


@pytest.mark.asyncio
async def test_owner_is_paid_device_user_never_inventory_email_and_cross_user_is_hidden(database):
    device, agent, _ = await linked(database)
    database.router_fleet.documents[0]["client_email"] = "other-owner@example.test"
    assert len((await control.list_routers(database, "owner-a"))["routers"]) == 1
    assert (await control.list_routers(database, "owner-b"))["routers"] == []
    for operation in (lambda: control.get_router(database, "owner-b", device["id"]),
                      lambda: control.create_command(database, "owner-b", device["id"], command())):
        with pytest.raises(HTTPException) as error:
            await operation()
        assert error.value.status_code == 404


@pytest.mark.asyncio
async def test_unmanaged_or_legacy_agent_cannot_receive_owner_commands(database):
    device = await paid_device(database)
    state = (await control.get_router(database, "owner-a", device["id"]))["router"]
    assert state["management_available"] is False and state["observed_at"] is None and state["online"] is False
    with pytest.raises(HTTPException) as error:
        await control.create_command(database, "owner-a", device["id"], command())
    assert error.value.status_code == 409
    _, registration, agent = await managed(database)
    await control.link_management(database, device, {"management_token": registration["agent_token"]})
    with pytest.raises(HTTPException) as error:
        await control.create_command(database, "owner-a", device["id"], command())
    assert error.value.status_code == 409  # The legacy agent lacks the owner guard.


@pytest.mark.asyncio
async def test_command_idempotency_is_per_owner_and_rejects_changed_action(database):
    device, agent, _ = await linked(database)
    request = command()
    results = await asyncio.gather(*(control.create_command(database, "owner-a", device["id"], request) for _ in range(2)))
    assert results[0] == results[1] and len(database.router_fleet_jobs.documents) == 1
    with pytest.raises(HTTPException) as error:
        await control.create_command(database, "owner-a", device["id"], {**request, "action": "vpn_enable"})
    assert error.value.status_code == 409
    with pytest.raises(HTTPException) as error:
        await control.get_command(database, "owner-b", device["id"], results[0]["command"]["id"])
    assert error.value.status_code == 404
    assert set(results[0]["command"]) == {"id", "action", "status", "created_at"}


@pytest.mark.asyncio
async def test_unpair_atomically_cancels_queued_and_marks_leased_owner_writes_unknown(database):
    device, agent, _ = await linked(database)
    await control.create_command(database, "owner-a", device["id"], command())
    leased = (await fleet.claim_job(database, agent))["job"]
    await control.create_command(database, "owner-a", device["id"], command("bypass_add", domain="example.org"))
    await devices.revoke_device(database, "owner-a", device["id"])
    assert {row["status"] for row in database.router_fleet_jobs.documents} == {"unknown", "cancelled"}
    assert (await fleet.claim_job(database, agent))["job"] is None
    assert "owner_device_id" not in database.router_fleet_agents.documents[0]
    with pytest.raises(HTTPException) as error:
        await fleet.report_result(database, agent, leased["id"], {"lease_token": leased["lease_token"], "status": "succeeded", "result": {}})
    assert error.value.status_code == 409


@pytest.mark.asyncio
async def test_claim_rechecks_owner_even_if_device_was_revoked_without_link_cleanup(database):
    device, agent, _ = await linked(database)
    await control.create_command(database, "owner-a", device["id"], command())
    database.router_devices.documents[0]["status"] = "revoked"
    assert (await fleet.claim_job(database, agent))["job"] is None
    assert database.router_fleet_jobs.documents[0]["status"] == "cancelled"
    assert database.router_fleet_jobs.documents[0]["error_code"] == "OWNER_CHANGED"


@pytest.mark.asyncio
async def test_repairing_to_new_owner_cancels_old_jobs_and_hides_old_telemetry(database):
    device, agent, registration = await linked(database)
    await fleet.heartbeat(database, agent, {"capabilities": sorted(fleet.ROUTER_ACTIONS | {control.OWNER_CAPABILITY}),
        "telemetry": {"owner_device_id": device["id"], "bypass_domains": ["private.example.org"], "vpn": {"enabled": True, "connected": True, "country": "DE"}}})
    await control.create_command(database, "owner-a", device["id"], command())
    next_device = await paid_device(database, "owner-b", "b")
    await control.link_management(database, next_device, {"management_token": registration["agent_token"]})
    assert database.router_fleet_jobs.documents[0]["status"] == "cancelled"
    old = (await control.get_router(database, "owner-a", device["id"]))["router"]
    new = (await control.get_router(database, "owner-b", next_device["id"]))["router"]
    assert old["management_available"] is False and old["bypass_domains"] == []
    assert new["observed_at"] is None and new["bypass_domains"] == []


@pytest.mark.asyncio
async def test_success_result_updates_observed_state_but_queued_command_never_fakes_state(database):
    device, agent, _ = await linked(database)
    await fleet.heartbeat(database, agent, {"capabilities": sorted(fleet.ROUTER_ACTIONS | {control.OWNER_CAPABILITY}),
        "telemetry": {"owner_device_id": device["id"], "bypass_domains": [], "vpn": {"enabled": True, "connected": True, "country": "DE"}}})
    created = await control.create_command(database, "owner-a", device["id"], command("bypass_add", domain="  Поддомен.РФ. "))
    assert (await control.get_router(database, "owner-a", device["id"]))["router"]["bypass_domains"] == []
    job = (await fleet.claim_job(database, agent))["job"]
    assert job["owner_device_id"] == device["id"] and job["parameters"] == {"domain": "xn--d1aad1agbce.xn--p1ai"}
    with pytest.raises(HTTPException) as error:
        await fleet.report_result(database, agent, job["id"], {"lease_token": job["lease_token"], "status": "succeeded",
            "result": {"owner_device_id": "different-owner-device", "bypass_domains": ["example.org"]}})
    assert error.value.status_code == 400 and database.router_fleet_jobs.documents[0]["status"] == "leased"
    await fleet.report_result(database, agent, job["id"], {"lease_token": job["lease_token"], "status": "succeeded",
        "result": {"owner_device_id": device["id"], "bypass_domains": [job["parameters"]["domain"]], "vpn_enabled": True, "vpn_connected": True, "country": "DE"}})
    observed = (await control.get_router(database, "owner-a", device["id"]))["router"]
    assert observed["bypass_domains"] == [job["parameters"]["domain"]] and observed["online"] is True
    assert observed["observed_at"] == NOW.isoformat()
    assert (await control.get_command(database, "owner-a", device["id"], created["command"]["id"]))["command"]["status"] == "succeeded"


@pytest.mark.asyncio
async def test_enable_requires_current_paid_access_but_owner_can_disable(database):
    device, agent, _ = await linked(database)
    database.orders.documents[0]["status"] = "refunded"
    with pytest.raises(HTTPException) as error:
        await control.create_command(database, "owner-a", device["id"], command("vpn_enable"))
    assert error.value.status_code == 403
    assert (await control.create_command(database, "owner-a", device["id"], command()))["command"]["status"] == "queued"


@pytest.mark.asyncio
async def test_owner_command_queue_is_rate_limited_without_charging_or_unbounded_inserts(database):
    device, _, _ = await linked(database)
    for _ in range(30):
        await control.create_command(database, "owner-a", device["id"], command())
    with pytest.raises(HTTPException) as error:
        await control.create_command(database, "owner-a", device["id"], command())
    assert error.value.status_code == 429 and error.value.headers["Retry-After"] == "60"
    assert len(database.router_fleet_jobs.documents) == 30
    assert len(database.orders.documents) == 1 and "balance" not in database.users.documents[0]


@pytest.mark.asyncio
async def test_claim_and_unpair_race_always_leaves_no_executable_owner_write(database):
    device, agent, _ = await linked(database)
    await control.create_command(database, "owner-a", device["id"], command())
    await asyncio.gather(fleet.claim_job(database, agent), devices.revoke_device(database, "owner-a", device["id"]))
    assert database.router_fleet_jobs.documents[0]["status"] in ("cancelled", "unknown")
    assert (await fleet.claim_job(database, agent))["job"] is None
    assert database.router_devices.documents[0]["status"] == "revoked"


@pytest.mark.parametrize("domain", ["https://example.org", "example.org/a", "192.168.1.1", "8.8.8.8", "::1", "*.example.org", "user@example.org", "example.org;reboot", "example .org", "localhost", "", None])
def test_domain_input_rejects_urls_ips_shell_and_empty(domain):
    with pytest.raises((ValueError, HTTPException)):
        fleet.validate_job_parameters("bypass_add", {"domain": domain})


@pytest.mark.asyncio
async def test_customer_http_contract_authentication_validation_and_no_secret_echo(database):
    from routes.router_control import router
    app = FastAPI(); app.include_router(router, prefix="/api")
    token = dependencies.create_jwt_token("owner-a")
    device, _, _ = await linked(database)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.test") as client:
        absent = await client.get("/api/router/v1/account/routers")
        assert absent.status_code == 401 and absent.headers["cache-control"] == "no-store"
        headers = {"Authorization": "Bearer " + token}
        listed = await client.get("/api/router/v1/account/routers", headers=headers)
        assert listed.status_code == 200 and listed.json()["routers"][0]["id"] == device["id"]
        queued = await client.post("/api/router/v1/account/routers/" + device["id"] + "/commands", headers=headers, json=command())
        assert queued.status_code == 202 and queued.json()["command"]["status"] == "queued"
        private = "tvfm_r_" + "q" * 43
        invalid = await client.post("/api/router/v1/account/routers/" + device["id"] + "/commands", headers=headers,
            json={**command(), "parameters": {"management_token": private}})
        assert invalid.status_code == 422 and private not in invalid.text and invalid.headers["cache-control"] == "no-store"


async def country_linked(db):
    device, agent, registration = await linked(db)
    db.servers.documents.extend([{"id": "tea-nl", "status": "active", "country_code": "NL", "country": "Netherlands"},
                                 {"id": "tea-de", "status": "active", "country_code": "DE", "country": "Germany"}])
    await fleet.heartbeat(db, agent, {
        "capabilities": sorted(fleet.ROUTER_ACTIONS | {control.OWNER_CAPABILITY, control.OWNER_COUNTRY_CAPABILITY}),
        "telemetry": {"owner_device_id": device["id"], "bypass_domains": [],
                      "vpn": {"enabled": False, "connected": False, "country": "DE"}}})
    return device, await fleet.authenticate_agent(db, registration["agent_token"]), registration


@pytest.mark.asyncio
async def test_country_requires_new_explicit_capability_and_observed_live_router(database):
    device, agent, _ = await linked(database)
    state = (await control.get_router(database, "owner-a", device["id"]))["router"]
    assert state["can_set_country"] is False
    with pytest.raises(HTTPException) as error:
        await control.create_command(database, "owner-a", device["id"], command("set_country", country="NL"))
    assert error.value.status_code == 409 and not database.router_fleet_jobs.documents


@pytest.mark.asyncio
async def test_country_queue_is_dynamic_owner_scoped_idempotent_and_preserves_observed_state(database):
    device, agent, _ = await country_linked(database)
    before = (await control.get_router(database, "owner-a", device["id"]))["router"]
    assert before["can_set_country"] is True and {c["id"] for c in before["countries"]} == {"DE", "NL"}
    request = command("set_country", country="NL")
    first = await control.create_command(database, "owner-a", device["id"], request)
    assert await control.create_command(database, "owner-a", device["id"], request) == first
    assert len(database.router_fleet_jobs.documents) == 1
    observed = (await control.get_router(database, "owner-a", device["id"]))["router"]
    assert observed["country"] == "DE" and observed["enabled"] is False
    with pytest.raises(HTTPException) as error:
        await control.create_command(database, "owner-a", device["id"], {**request, "parameters": {"country": "DE"}})
    assert error.value.status_code == 409
    with pytest.raises(HTTPException) as error:
        await control.create_command(database, "owner-b", device["id"], command("set_country", country="NL"))
    assert error.value.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("parameters", [{}, {"country": "nl"}, {"country": "US"}, {"country": "NL;reboot"},
    {"country": "NL", "domain": "example.org"}, {"domain": "example.org"}, {"country": True}])
async def test_country_rejects_unavailable_or_malformed_parameters_without_job(database, parameters):
    device, _, _ = await country_linked(database)
    with pytest.raises(HTTPException) as error:
        await control.create_command(database, "owner-a", device["id"], {**command("set_country"), "parameters": parameters})
    assert error.value.status_code == 400 and not database.router_fleet_jobs.documents


@pytest.mark.asyncio
async def test_country_uses_current_router_catalog_instead_of_admin_static_catalog(database, monkeypatch):
    device, _, _ = await country_linked(database)
    async def dynamic(*args, **kwargs):
        return {"FI": {"code": "FI", "name": "Finland"}}
    monkeypatch.setattr(devices, "country_outbounds", dynamic)
    queued = await control.create_command(database, "owner-a", device["id"], command("set_country", country="FI"))
    assert queued["command"]["status"] == "queued"


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["subscription", "catalog", "capability", "observation"])
async def test_country_claim_rechecks_entitlement_catalog_capability_and_fresh_observation(database, change):
    device, agent, _ = await country_linked(database)
    await control.create_command(database, "owner-a", device["id"], command("set_country", country="NL"))
    if change == "subscription":
        database.orders.documents[0]["status"] = "refunded"
    elif change == "catalog":
        database.servers.documents[0]["status"] = "inactive"
    elif change == "capability":
        database.router_fleet_agents.documents[0]["capabilities"].remove(control.OWNER_COUNTRY_CAPABILITY)
    else:
        database.router_fleet_agents.documents[0]["telemetry_at"] = (NOW - timedelta(minutes=2)).isoformat()
    assert (await fleet.claim_job(database, agent))["job"] is None
    assert database.router_fleet_jobs.documents[0]["status"] == "cancelled"


@pytest.mark.asyncio
async def test_country_result_must_confirm_requested_country_and_updates_only_observation(database):
    device, agent, _ = await country_linked(database)
    await control.create_command(database, "owner-a", device["id"], command("set_country", country="NL"))
    job = (await fleet.claim_job(database, agent))["job"]
    assert job["owner_device_id"] == device["id"]
    result = {"owner_device_id": device["id"], "country": "DE", "vpn_enabled": False, "vpn_connected": False}
    with pytest.raises(HTTPException) as error:
        await fleet.report_result(database, agent, job["id"], {"lease_token": job["lease_token"], "status": "succeeded", "result": result})
    assert error.value.status_code == 400
    await fleet.report_result(database, agent, job["id"], {"lease_token": job["lease_token"], "status": "succeeded",
                              "result": {**result, "country": "NL"}})
    observed = (await control.get_router(database, "owner-a", device["id"]))["router"]
    assert observed["country"] == "NL" and observed["enabled"] is False


@pytest.mark.asyncio
async def test_country_queue_requires_current_access_without_enabling_or_issuing_access(database):
    device, _, _ = await country_linked(database)
    before = copy.deepcopy(database.orders.documents)
    database.orders.documents[0]["status"] = "refunded"
    with pytest.raises(HTTPException) as error:
        await control.create_command(database, "owner-a", device["id"], command("set_country", country="NL"))
    assert error.value.status_code == 403 and not database.router_fleet_jobs.documents
    assert len(database.orders.documents) == len(before)

NETWORKS = {'split_configured': True, 'ssid_2g': 'tea_2.4', 'ssid_5g': 'tea_5', 'ssid_vpn': 'teavpn_5', 'lan_vpn': False}

async def network_linked(db):
    device, agent, registration = await linked(db)
    await fleet.heartbeat(db, agent, {'capabilities': sorted(fleet.ROUTER_ACTIONS | {control.OWNER_CAPABILITY, control.OWNER_NETWORKS_CAPABILITY}),
        'telemetry': {'owner_device_id': device['id'], 'networks': NETWORKS, 'vpn': {'enabled': False, 'connected': False}}})
    return device, await fleet.authenticate_agent(db, registration['agent_token'])

@pytest.mark.asyncio
async def test_lan_command_requires_network_capability_and_fresh_owner_report(database):
    device, agent, _ = await linked(database)
    assert (await control.get_router(database, 'owner-a', device['id']))['router']['networks'] is None
    with pytest.raises(HTTPException) as error:
        await control.create_command(database, 'owner-a', device['id'], command('lan_vpn_enable'))
    assert error.value.status_code == 409
    assert not database.router_fleet_jobs.documents

@pytest.mark.asyncio
async def test_lan_command_is_idempotent_does_not_fake_state_and_requires_matching_result(database):
    device, agent = await network_linked(database)
    state = (await control.get_router(database, 'owner-a', device['id']))['router']
    assert state['networks'] == NETWORKS and state['can_set_lan_vpn'] is True
    request = command('lan_vpn_enable')
    first = await control.create_command(database, 'owner-a', device['id'], request)
    assert first == await control.create_command(database, 'owner-a', device['id'], request)
    assert (await control.get_router(database, 'owner-a', device['id']))['router']['networks']['lan_vpn'] is False
    job = (await fleet.claim_job(database, agent))['job']
    result = {'owner_device_id': device['id'], 'networks': NETWORKS}
    with pytest.raises(HTTPException) as error:
        await fleet.report_result(database, agent, job['id'], {'lease_token': job['lease_token'], 'status': 'succeeded', 'result': result})
    assert error.value.status_code == 400
    await fleet.report_result(database, agent, job['id'], {'lease_token': job['lease_token'], 'status': 'succeeded',
        'result': {**result, 'networks': {**NETWORKS, 'lan_vpn': True}}})
    observed = (await control.get_router(database, 'owner-a', device['id']))['router']
    assert observed['networks']['lan_vpn'] is True
    assert observed['enabled'] is False  # Choosing LAN never enables VPN or grants a subscription.

@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['owner', 'stale', 'capability', 'unsupported'])
async def test_lan_claim_rechecks_current_owner_and_network_support(database, change):
    device, agent = await network_linked(database)
    await control.create_command(database, 'owner-a', device['id'], command('lan_vpn_enable'))
    current = database.router_fleet_agents.documents[0]
    if change == 'owner': current['telemetry']['owner_device_id'] = 'someone-else'
    if change == 'stale': current['telemetry_at'] = (NOW - timedelta(minutes=2)).isoformat()
    if change == 'capability': current['capabilities'].remove(control.OWNER_NETWORKS_CAPABILITY)
    if change == 'unsupported': current['telemetry']['networks']['lan_vpn'] = None
    assert (await fleet.claim_job(database, agent))['job'] is None
    assert database.router_fleet_jobs.documents[0]['status'] == 'cancelled'

@pytest.mark.asyncio
async def test_lan_mode_is_owner_only_and_accepts_no_parameters(database):
    device, _ = await network_linked(database)
    with pytest.raises(HTTPException) as error:
        await control.create_command(database, 'owner-b', device['id'], command('lan_vpn_enable'))
    assert error.value.status_code == 404
    with pytest.raises(HTTPException) as error:
        await control.create_command(database, 'owner-a', device['id'], command('lan_vpn_enable', country='NL'))
    assert error.value.status_code == 400
