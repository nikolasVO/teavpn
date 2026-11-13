"""Owner-scoped mobile controls, proved by independent device and fleet keys.

These commands reuse leased fleet jobs. Linking never grants VPN entitlement or
uses inventory client_email as ownership. Every write conflicts with revocation
on the paid device document and is checked again by the physical router.
"""
import ipaddress
import re
import uuid
from datetime import timedelta
from typing import Any, Literal

from pydantic import Field, field_validator
from pymongo.errors import DuplicateKeyError

from services import router_devices as devices
from services import router_fleet as fleet
from services.billing import transaction

OWNER_ACTIONS = {"vpn_enable", "vpn_disable", "bypass_add", "bypass_remove", "set_country", "lan_vpn_enable", "lan_vpn_disable"}
OWNER_CAPABILITY = "owner_control_v1"
OWNER_COUNTRY_CAPABILITY = "owner_country_v1"
OWNER_NETWORKS_CAPABILITY = "owner_networks_v1"


def domain_name(value):
    if not isinstance(value, str):
        raise ValueError("Expected a website domain")
    raw = value.strip().lower().rstrip(".")
    if not raw or re.search(r"[\s/:@?#*\\]", raw):
        raise ValueError("Use a domain without a URL, path or wildcard")
    try:
        name = raw.encode("idna").decode("ascii")
    except UnicodeError:
        raise ValueError("Invalid domain") from None
    if (len(name) > 253 or "." not in name or name.split(".")[-1].isdigit()
            or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in name.split("."))):
        raise ValueError("Invalid domain")
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return name
    raise ValueError("IP addresses are not website domains")


class LinkInput(fleet.StrictModel):
    management_token: str = Field(min_length=40, max_length=128, pattern=r"^tvfm_r_[A-Za-z0-9_-]{43}$")


class CommandInput(fleet.StrictModel):
    action: Literal["vpn_enable", "vpn_disable", "bypass_add", "bypass_remove", "set_country", "lan_vpn_enable", "lan_vpn_disable"]
    parameters: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str = Field(min_length=36, max_length=36)

    @field_validator("idempotency_key")
    @classmethod
    def request_id(cls, value):
        return str(uuid.UUID(value))

    @field_validator("parameters")
    @classmethod
    def parameters_bounded(cls, value):
        if set(value) - {"domain", "country"}:
            raise ValueError("Unsupported command parameters")
        return value


async def ensure_indexes(db):
    await db.router_fleet_agents.create_index("owner_device_id", unique=True, sparse=True)
    await db.router_fleet_jobs.create_index([("owner_device_id", 1), ("owner_user_id", 1), ("created_at", -1)])


def active_device_query(device_id, user_id, now=None):
    return {"id": device_id, "user_id": user_id, "status": "active",
            "token_expires_at": {"$gt": (now or fleet.utcnow()).isoformat()}}


async def owned_device(db, user_id, device_id, session=None):
    device = await db.router_devices.find_one(active_device_query(device_id, user_id), session=session)
    if not device:
        fleet.fail(404, "Роутер не найден в вашем аккаунте")
    return device


async def cancel_owner_jobs(db, device_id, agent_id, session, reason="OWNER_CHANGED"):
    now = fleet.utcnow().isoformat()
    for before, after in (("queued", "cancelled"), ("leased", "unknown")):
        await db.router_fleet_jobs.update_many({"owner_device_id": device_id, "assigned_agent_id": agent_id, "status": before},
            {"$set": {"status": after, "finished_at": now, "error_code": reason}, "$unset": {"lease_token_hash": ""}}, session=session)


async def unlink_device(db, device, session):
    """Called in the paid device's revocation transaction; never revoke fleet."""
    agent_id = device.get("fleet_agent_id")
    if not agent_id:
        return
    await db.router_fleet_agents.update_one({"id": agent_id, "owner_device_id": device["id"]},
        {"$unset": {"owner_device_id": "", "owner_user_id": ""}, "$inc": {"claim_generation": 1}}, session=session)
    await cancel_owner_jobs(db, device["id"], agent_id, session, "OWNER_REVOKED")


async def link_management(db, device, body):
    data = LinkInput.model_validate(body)
    proved = await fleet.authenticate_agent(db, data.management_token)
    if proved["kind"] != "router":
        fleet.fail(403, "Требуется ключ физического роутера")
    now = fleet.utcnow()

    async def operation(session):
        current = await db.router_devices.find_one({**active_device_query(device["id"], device["user_id"], now),
                                                   "token_hash": device["token_hash"]}, session=session)
        agent = await db.router_fleet_agents.find_one({"id": proved["id"], "kind": "router", "status": "active",
            "token_hash": proved["token_hash"], "token_expires_at": {"$gt": now.isoformat()}}, session=session)
        if not current or not agent or not await db.users.find_one({"id": device["user_id"], "status": "active"}, session=session):
            fleet.fail(401, "Подтверждение владения истекло или отозвано")
        if current.get("fleet_agent_id") == agent["id"] and agent.get("owner_device_id") == current["id"]:
            return {"linked": True, "device_id": current["id"], "agent_id": agent["id"]}
        if current.get("fleet_agent_id") and current["fleet_agent_id"] != agent["id"]:
            await unlink_device(db, current, session)
        if agent.get("owner_device_id") and agent["owner_device_id"] != current["id"]:
            await cancel_owner_jobs(db, agent["owner_device_id"], agent["id"], session)
            await db.router_devices.update_one({"id": agent["owner_device_id"], "fleet_agent_id": agent["id"]},
                {"$unset": {"fleet_agent_id": "", "fleet_router_id": ""}, "$inc": {"control_generation": 1}}, session=session)
        # These writes serialize links, owner commands, claims and revocations.
        await db.router_devices.update_one({"id": current["id"], "status": "active", "token_hash": current["token_hash"]},
            {"$set": {"fleet_agent_id": agent["id"], "fleet_router_id": agent["router_id"]}, "$inc": {"control_generation": 1}}, session=session)
        await db.router_fleet_agents.update_one({"id": agent["id"], "status": "active", "token_hash": agent["token_hash"]},
            {"$set": {"owner_device_id": current["id"], "owner_user_id": current["user_id"], "owner_linked_at": now.isoformat()},
             "$inc": {"claim_generation": 1}, "$unset": {"telemetry": "", "telemetry_at": ""}}, session=session)
        await fleet.audit(db, {"id": current["user_id"]}, "owner_management_linked", agent["router_id"], {"device_id": current["id"]}, session)
        return {"linked": True, "device_id": current["id"], "agent_id": agent["id"]}
    return await transaction(db, operation)


async def linked_agent(db, device, session=None):
    if not device.get("fleet_agent_id"):
        return None
    return await db.router_fleet_agents.find_one({"id": device["fleet_agent_id"], "router_id": device.get("fleet_router_id"),
        "kind": "router", "status": "active", "token_expires_at": {"$gt": fleet.utcnow().isoformat()},
        "owner_device_id": device["id"], "owner_user_id": device["user_id"]}, session=session)


async def owner_country_catalog(db, device, session=None):
    """Current entitlement and router exits, independent of demo/admin catalogs."""
    client = await db.xray_clients.find_one({"id": device["xray_client_id"]}, session=session)
    access = await devices.router_access(db, client, device["user_id"], fleet.utcnow(), session)
    if not access or access.get("kind") == "operator_unpaid":
        return None
    return await devices.country_outbounds(db, devices.build_config(client))


def owner_country_ready(agent, device):
    observed_at = devices.timestamp((agent or {}).get("telemetry_at"))
    return bool(agent and OWNER_COUNTRY_CAPABILITY in agent.get("capabilities", [])
                and "set_country" in agent.get("capabilities", []) and fleet.online(agent)
                and agent.get("telemetry", {}).get("owner_device_id") == device["id"]
                and observed_at and fleet.utcnow() - timedelta(seconds=fleet.ONLINE_SECONDS) <= observed_at <= fleet.utcnow())


def owner_networks_ready(agent, device):
    networks = (agent or {}).get("telemetry", {}).get("networks") or {}
    observed_at = devices.timestamp((agent or {}).get("telemetry_at"))
    return bool(agent and OWNER_NETWORKS_CAPABILITY in agent.get("capabilities", [])
                and {"lan_vpn_enable", "lan_vpn_disable"}.issubset(agent.get("capabilities", []))
                and fleet.online(agent) and agent.get("telemetry", {}).get("owner_device_id") == device["id"]
                and networks.get("split_configured") is True and type(networks.get("lan_vpn")) is bool
                and observed_at and fleet.utcnow() - timedelta(seconds=fleet.ONLINE_SECONDS) <= observed_at <= fleet.utcnow())


async def owner_job_current(db, job, agent, session, gate=False):
    if not job.get("owner_device_id"):
        return True
    device = await db.router_devices.find_one({**active_device_query(job["owner_device_id"], job.get("owner_user_id")),
        "fleet_agent_id": agent["id"], "fleet_router_id": job["router_id"]}, session=session)
    current_agent = await db.router_fleet_agents.find_one({"id": agent["id"], "status": "active",
        "owner_device_id": job["owner_device_id"], "owner_user_id": job.get("owner_user_id")}, session=session)
    if (not device or not current_agent or OWNER_CAPABILITY not in current_agent.get("capabilities", [])
            or not await db.users.find_one({"id": job.get("owner_user_id"), "status": "active"}, session=session)):
        return False
    if job.get("action") == "set_country":
        if not owner_country_ready(current_agent, device):
            return False
        countries = await owner_country_catalog(db, device, session)
        if not countries or job.get("parameters", {}).get("country") not in countries:
            return False
    if job.get("action") in ("lan_vpn_enable", "lan_vpn_disable") and not owner_networks_ready(current_agent, device):
        return False
    if gate:
        result = await db.router_devices.update_one({**active_device_query(device["id"], device["user_id"]),
            "fleet_agent_id": agent["id"]}, {"$inc": {"control_generation": 1}}, session=session)
        return bool(result.matched_count)
    return True


async def public_router(db, device):
    agent = await linked_agent(db, device)
    telemetry = (agent or {}).get("telemetry", {})
    observed = bool(agent and telemetry.get("owner_device_id") == device["id"])
    state = telemetry.get("vpn", {}) if observed else {}
    countries = (await devices.device_state(db, device))["countries"]
    return {"id": device["id"], "name": device.get("name", "TeaVPN Router"), "model": device.get("model", ""),
        "online": bool(observed and fleet.online(agent)),
        "management_available": bool(agent and OWNER_CAPABILITY in agent.get("capabilities", [])),
        "can_set_country": bool(agent and OWNER_CAPABILITY in agent.get("capabilities", [])
                                and OWNER_COUNTRY_CAPABILITY in agent.get("capabilities", [])
                                and "set_country" in agent.get("capabilities", []) and countries),
        "can_set_lan_vpn": bool(agent and OWNER_CAPABILITY in agent.get("capabilities", []) and owner_networks_ready(agent, device)),
        "networks": telemetry.get("networks") if observed else None,
        "enabled": bool(state.get("enabled")), "connected": bool(state.get("connected") and fleet.online(agent)),
        "country": state.get("country"), "bypass_domains": telemetry.get("bypass_domains", []) if observed else [],
        "observed_at": agent.get("telemetry_at") if observed else None,
        "countries": [{"id": country["code"], "name": country["name"]} for country in countries]}


async def list_routers(db, user_id):
    rows = await db.router_devices.find({"user_id": user_id, "status": "active",
        "token_expires_at": {"$gt": fleet.utcnow().isoformat()}}).limit(100).to_list(100)
    return {"routers": [await public_router(db, row) for row in rows]}


async def get_router(db, user_id, device_id):
    return {"router": await public_router(db, await owned_device(db, user_id, device_id))}


def public_command(job):
    visible = fleet.public_job(job)
    return {key: visible[key] for key in ("id", "action", "status", "created_at", "finished_at", "error_code") if key in visible}


async def create_command(db, user_id, device_id, body):
    data = CommandInput.model_validate(body)
    if data.action == "set_country":
        if (set(data.parameters) != {"country"} or not isinstance(data.parameters.get("country"), str)
                or not re.fullmatch(r"[A-Z]{2}", data.parameters["country"])):
            fleet.fail(400, "Выберите доступную страну роутера")
        parameters = {"country": data.parameters["country"]}
    else:
        parameters = fleet.validate_job_parameters(data.action, data.parameters)
    await devices.rate_limit(db, "owner-control:" + user_id, 30)
    key = fleet.digest("owner:" + user_id + ":" + data.idempotency_key)
    request_digest = fleet.digest(fleet.canonical({"device_id": device_id, "action": data.action, "parameters": parameters}))
    now = fleet.utcnow()

    async def operation(session):
        device = await owned_device(db, user_id, device_id, session)
        previous = await db.router_fleet_requests.find_one({"_id": key}, session=session)
        if previous:
            if previous["request_digest"] != request_digest:
                fleet.fail(409, "Ключ запроса уже использован для другой команды")
            return await db.router_fleet_jobs.find_one({"id": previous["job_ids"][0], "owner_device_id": device_id, "owner_user_id": user_id}, session=session)
        agent = await linked_agent(db, device, session)
        if not agent or OWNER_CAPABILITY not in agent.get("capabilities", []) or data.action not in agent.get("capabilities", []):
            fleet.fail(409, "Удалённое управление этим роутером пока недоступно")
        if data.action in ("lan_vpn_enable", "lan_vpn_disable") and not owner_networks_ready(agent, device):
            fleet.fail(409, "Для выбора LAN нужны обновлённая прошивка, три сети и актуальный отчёт роутера")
        if data.action == "set_country":
            if not owner_country_ready(agent, device):
                fleet.fail(409, "Для выбора страны нужен обновлённый агент и актуальное состояние роутера")
            countries = await owner_country_catalog(db, device, session)
            if countries is None:
                fleet.fail(403, "Нужна активная подписка TeaVPN")
            if parameters["country"] not in countries:
                fleet.fail(400, "Выбранная страна недоступна этому роутеру")
        if data.action == "vpn_enable":
            client = await db.xray_clients.find_one({"id": device["xray_client_id"]}, session=session)
            access = await devices.router_access(db, client, user_id, now, session)
            if not access or access.get("kind") == "operator_unpaid":
                fleet.fail(403, "Нужна оплаченная подписка TeaVPN")
        await db.router_devices.update_one({**active_device_query(device_id, user_id, now), "fleet_agent_id": agent["id"]},
            {"$inc": {"control_generation": 1}}, session=session)
        await db.router_fleet_agents.update_one({"id": agent["id"], "status": "active", "owner_device_id": device_id},
            {"$inc": {"claim_generation": 1}}, session=session)
        job = {"id": str(uuid.uuid4()), "batch_id": str(uuid.uuid4()), "router_id": agent["router_id"],
            "assigned_agent_id": agent["id"], "owner_device_id": device_id, "owner_user_id": user_id,
            "action": data.action, "parameters": parameters, "status": "queued", "created_by": user_id,
            "created_at": now.isoformat(), "queue_expires_at": (now + timedelta(minutes=5)).isoformat(), "attempts": 0}
        await db.router_fleet_jobs.insert_one(job, session=session)
        await db.router_fleet_requests.insert_one({"_id": key, "request_digest": request_digest, "job_ids": [job["id"]], "created_at": now.isoformat()}, session=session)
        await fleet.audit(db, {"id": user_id}, "owner_command_created", agent["router_id"], {"job_id": job["id"], "action": data.action}, session)
        return job
    try:
        job = await transaction(db, operation)
    except DuplicateKeyError:
        # Re-enter the same ownership/idempotency checks after a concurrent insert.
        job = await transaction(db, operation)
    if not job:
        fleet.fail(409, "Команда больше недоступна")
    return {"command": public_command(job)}


async def get_command(db, user_id, device_id, command_id):
    await owned_device(db, user_id, device_id)
    await fleet.expire_jobs(db)
    job = await db.router_fleet_jobs.find_one({"id": command_id, "owner_device_id": device_id, "owner_user_id": user_id})
    if not job:
        fleet.fail(404, "Команда не найдена")
    return {"command": public_command(job)}
