"""Service access is scoped to one router, admin, short lease and one execution."""
import asyncio
import uuid
from datetime import timedelta

import pytest
import httpx
from fastapi import FastAPI, HTTPException

from services import router_fleet as fleet, router_support as support, router_installation
from test_router_fleet import ADMIN, SUPPORT, NOW, database, managed


async def ready(db):
    router, _, agent = await managed(db)
    # managed() returns the authenticated agent as its second item.
    await db.router_fleet_agents.update_one({"id": agent["id"]}, {"$set": {"capabilities": [*fleet.ROUTER_ACTIONS, support.CAPABILITY]}})
    agent = await db.router_fleet_agents.find_one({"id": agent["id"]})
    return router, agent


async def opened(db):
    router, agent = await ready(db)
    row = await support.open_session(db, ADMIN, router["id"], {"reason": "VPN не подключается", "idempotency_key": str(uuid.uuid4())})
    return router, agent, row


@pytest.mark.asyncio
async def test_only_superadmin_can_open_read_write_or_close_console(database):
    router, agent, row = await opened(database)
    for action in [support.open_session(database, SUPPORT, router["id"], {"reason": "Диагностика", "idempotency_key": str(uuid.uuid4())}),
                   support.get_session(database, SUPPORT, router["id"], row["id"]),
                   support.create_command(database, SUPPORT, router["id"], row["id"], {"command": "id", "idempotency_key": str(uuid.uuid4())}),
                   support.close_session(database, SUPPORT, router["id"], row["id"])]:
        with pytest.raises(HTTPException) as error:
            await action
        assert error.value.status_code == 403


@pytest.mark.asyncio
async def test_real_session_claim_result_idempotency_and_audit_privacy(database):
    router, agent, row = await opened(database)
    request = {"command": "printf 'fixture-console-output'", "idempotency_key": str(uuid.uuid4())}
    a, b = await asyncio.gather(*[support.create_command(database, ADMIN, router["id"], row["id"], request) for _ in range(2)])
    assert a["id"] == b["id"]
    claim = (await support.claim_command(database, agent))["command"]
    assert claim["command"] == request["command"]
    assert (await support.claim_command(database, agent))["command"] is None
    result = {"lease_token": claim["lease_token"], "output": "fixture-console-output", "exit_code": 0}
    assert await support.report_command(database, agent, claim["id"], result) == {"accepted": True}
    assert await support.report_command(database, agent, claim["id"], result) == {"accepted": True}
    info = await support.get_session(database, ADMIN, router["id"], row["id"])
    assert info["commands"][0]["output"] == result["output"]
    assert "fixture-console-output" not in str(database.router_fleet_audit.documents)
    assert "lease_token" not in str(info)


@pytest.mark.asyncio
async def test_closing_session_cancels_queued_commands(database):
    router, agent, row = await opened(database)
    await support.create_command(database, ADMIN, router["id"], row["id"], {"command": "id", "idempotency_key": str(uuid.uuid4())})
    await support.close_session(database, ADMIN, router["id"], row["id"])
    assert (await support.claim_command(database, agent))["command"] is None
    assert database.router_support_commands.documents[0]["status"] == "cancelled"


@pytest.mark.asyncio
@pytest.mark.parametrize("mutation", ["expired", "demoted", "disabled", "version"])
async def test_pending_command_cannot_execute_after_access_is_lost(database, monkeypatch, mutation):
    router, agent, row = await opened(database)
    await support.create_command(database, ADMIN, router["id"], row["id"], {"command": "id", "idempotency_key": str(uuid.uuid4())})
    if mutation == "expired":
        await database.router_support_sessions.update_one({"id": row["id"]}, {"$set": {"expires_at": NOW.isoformat()}})
    else:
        patch = {"role": "support"} if mutation == "demoted" else {"status": "disabled"} if mutation == "disabled" else {"session_version": 2}
        await database.admins.update_one({"id": ADMIN["sub"]}, {"$set": patch})
    assert (await support.claim_command(database, agent))["command"] is None
    assert database.router_support_commands.documents[0]["status"] == "cancelled"


@pytest.mark.asyncio
async def test_offline_and_legacy_router_cannot_open_console(database):
    router, _, agent = await managed(database)
    body = {"reason": "Диагностика", "idempotency_key": str(uuid.uuid4())}
    with pytest.raises(HTTPException):
        await support.open_session(database, ADMIN, router["id"], body)
    await database.router_fleet_agents.update_one({"id": agent["id"]}, {"$set": {"capabilities": [support.CAPABILITY], "last_seen_at": (NOW-timedelta(minutes=5)).isoformat()}})
    with pytest.raises(HTTPException):
        await support.open_session(database, ADMIN, router["id"], body)


@pytest.mark.asyncio
async def test_router_and_result_cannot_cross_agent_or_session(database):
    router, agent, row = await opened(database)
    body = {"command": "id", "idempotency_key": str(uuid.uuid4())}
    with pytest.raises(HTTPException):
        await support.create_command(database, ADMIN, "another-router", row["id"], body)
    command = await support.create_command(database, ADMIN, router["id"], row["id"], body)
    claim = (await support.claim_command(database, agent))["command"]
    with pytest.raises(HTTPException):
        await support.report_command(database, {**agent, "id": "other-agent"}, command["id"], {"lease_token": claim["lease_token"], "output": "", "exit_code": 0})


@pytest.mark.asyncio
async def test_unknown_command_is_never_requeued_and_fresh_command_can_follow(database, monkeypatch):
    router, agent, row = await opened(database)
    await support.create_command(database, ADMIN, router["id"], row["id"], {"command": "id", "idempotency_key": str(uuid.uuid4())})
    await support.claim_command(database, agent)
    monkeypatch.setattr(fleet, "utcnow", lambda: NOW + timedelta(seconds=26))
    state = await support.get_session(database, ADMIN, router["id"], row["id"])
    assert state["commands"][0]["status"] == "unknown"
    assert (await support.claim_command(database, agent))["command"] is None
    await support.create_command(database, ADMIN, router["id"], row["id"], {"command": "date", "idempotency_key": str(uuid.uuid4())})
    assert (await support.claim_command(database, agent))["command"]["command"] == "date"


@pytest.mark.asyncio
async def test_installation_reuses_physical_inventory_and_enrollment_is_scoped(database):
    body = {"asset_tag": "RD23-FIXTURE", "identity": {"mac": "02:12:34:56:78:90", "model": "xiaomi-rd23", "platform": "openwrt"}}
    first = await router_installation.prepare(database, ADMIN, body)
    second = await router_installation.prepare(database, ADMIN, body)
    assert first["router_id"] == second["router_id"]
    assert len(database.router_fleet.documents) == 1
    assert first["enrollment_code"] != second["enrollment_code"]
    with pytest.raises(HTTPException):
        await router_installation.prepare(database, SUPPORT, body)
    with pytest.raises(HTTPException):
        await router_installation.prepare(database, ADMIN, {"asset_tag": "OTHER", "identity": {"model": "xiaomi-rd23"}})


@pytest.mark.asyncio
async def test_http_console_and_installation_require_auth_and_never_cache_responses(database):
    from routes.router_fleet import router
    app = FastAPI(); app.include_router(router, prefix='/api')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='https://fixture.invalid') as client:
        checks = [('/api/admin/routers/installation', {'asset_tag':'FIXTURE','identity':{'mac':'02:12:34:56:78:90'}}),
                  ('/api/admin/routers/fixture/support', {'reason':'Диагностика','idempotency_key':str(uuid.uuid4())}),
                  ('/api/router/fleet/v1/agent/support/claim', {})]
        for path, body in checks:
            response = await client.post(path, json=body)
            assert response.status_code == 401
            assert response.headers['cache-control'] == 'no-store'
        response = await client.get('/api/admin/routers/fixture/support')
        assert response.status_code == 401 and response.headers['cache-control'] == 'no-store'


@pytest.mark.asyncio
async def test_session_history_is_scoped_to_initiating_administrator(database):
    router, _, row = await opened(database)
    history = await support.list_sessions(database, ADMIN, router['id'])
    assert history['sessions'][0]['id'] == row['id']
    await database.admins.insert_one({'id':'another-admin','role':'superadmin','status':'active'})
    assert (await support.list_sessions(database, {**ADMIN, 'sub':'another-admin'}, router['id']))['sessions'] == []


@pytest.mark.asyncio
async def test_old_jwt_cannot_open_or_read_a_fresh_session_after_credential_revocation(database):
    router, agent = await ready(database)
    await database.admins.update_one({'id':ADMIN['sub']},{'$set':{'session_version':2}})
    fresh={**ADMIN,'admin_version':2}
    body={'reason':'Диагностика','idempotency_key':str(uuid.uuid4())}
    with pytest.raises(HTTPException) as error:
        await support.open_session(database,ADMIN,router['id'],body)
    assert error.value.status_code==401
    row=await support.open_session(database,fresh,router['id'],body)
    with pytest.raises(HTTPException):await support.get_session(database,ADMIN,router['id'],row['id'])
    with pytest.raises(HTTPException):await support.list_sessions(database,ADMIN,router['id'])
    with pytest.raises(HTTPException):await support.create_command(database,ADMIN,router['id'],row['id'],{'command':'id','idempotency_key':str(uuid.uuid4())})
