"""Independent router inventory and scoped, leased management jobs.

Management enrollment never creates paid VPN slots, orders or grants. Explicit
dual-credential links may authorize owner commands against existing slots. No passwords,
arbitrary shell, client-supplied download URLs or firmware paths are accepted.
"""
import copy
import hashlib
import ipaddress
import json
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Optional

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from services.billing import transaction

ROUTER_ACTIONS = {"diagnostics", "refresh", "vpn_enable", "vpn_disable", "set_country", "reboot", "bypass_add", "bypass_remove", "lan_vpn_enable", "lan_vpn_disable"}
OWNER_CAPABILITY = "owner_control_v1"
OWNER_COUNTRY_CAPABILITY = "owner_country_v1"
OWNER_NETWORKS_CAPABILITY = "owner_networks_v1"
RUNTIME_UPDATE_CAPABILITY = "runtime_update_v1"
STATION_ACTIONS = {"inspect", "prepare"}
READ_ACTIONS = {"diagnostics", "refresh", "inspect"}
TERMINAL = {"succeeded", "failed", "unknown", "cancelled"}
ONLINE_SECONDS = 90
LEASE_SECONDS = 120
RECONNECT_SECONDS = 360
TOKEN_SECONDS = 180 * 86400
MAX_AGENT_SCAN = 10000
SECRET_PREFIX = re.compile(r"(?:tvfm_|tven_|tvfl_|tvrd_|tvpd_)[A-Za-z0-9_-]{16,}")
COUNTRIES = [{"id": "DE", "name": "Германия"}, {"id": "PL", "name": "Польша"}, {"id": "GB", "name": "Великобритания · Лондон"}, {"id": "FI", "name": "Финляндия · Хельсинки"}, {"id": "SG", "name": "Сингапур"}, {"id": "KG", "name": "Кыргызстан · Бишкек"}]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def clean_text(value):
    if value is not None and (any(ord(char) < 32 or ord(char) == 127 for char in value) or SECRET_PREFIX.search(value)):
        raise ValueError("Use public metadata without control characters or credentials")
    return value


class InventoryInput(StrictModel):
    asset_tag: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    serial: Optional[str] = Field(default=None, max_length=128, pattern=r"^[A-Za-z0-9_./-]+$")
    mac: Optional[str] = Field(default=None, max_length=17)
    model: str = Field(default="Xiaomi AX3000T RD23", min_length=1, max_length=96)
    board_name: Optional[str] = Field(default=None, max_length=96)
    firmware_version: Optional[str] = Field(default=None, max_length=96)
    name: str = Field(default="", max_length=96)
    tags: list[str] = Field(default_factory=list, max_length=20)
    batch: str = Field(default="", max_length=80)
    notes: str = Field(default="", max_length=2000)
    client_email: Optional[str] = Field(default=None, max_length=254)

    @field_validator("asset_tag")
    @classmethod
    def asset(cls, value):
        return value.upper()

    @field_validator("mac")
    @classmethod
    def mac_address(cls, value):
        if value is None:
            return value
        if not re.fullmatch(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", value) or int(value[:2], 16) & 1 or value.lower() == "00:00:00:00:00:00":
            raise ValueError("Invalid unicast MAC address")
        return value.lower()

    @field_validator("client_email")
    @classmethod
    def email(cls, value):
        if value is not None and (not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value) or len(value.encode()) > 254):
            raise ValueError("Invalid client email")
        return value.lower() if value else None

    @field_validator("tags")
    @classmethod
    def tag_list(cls, values):
        if any(not 1 <= len(value) <= 40 for value in values):
            raise ValueError("Tags must contain 1–40 characters")
        return list(dict.fromkeys(clean_text(value) for value in values))

    @field_validator("serial", "model", "board_name", "firmware_version", "name", "batch", "notes", "client_email")
    @classmethod
    def public_text(cls, value):
        return clean_text(value)


class BulkInput(StrictModel):
    routers: list[InventoryInput] = Field(min_length=1, max_length=100)


class Identity(StrictModel):
    serial: Optional[str] = Field(default=None, max_length=128, pattern=r"^[A-Za-z0-9_./-]+$")
    mac: Optional[str] = Field(default=None, max_length=17)
    model: Optional[str] = Field(default=None, max_length=96)
    board_name: Optional[str] = Field(default=None, max_length=96)
    firmware_version: Optional[str] = Field(default=None, max_length=96)
    name: Optional[str] = Field(default=None, max_length=96)
    platform: Optional[Literal["macos", "windows", "openwrt", "linux"]] = None

    @field_validator("mac")
    @classmethod
    def mac_address(cls, value):
        return InventoryInput.mac_address(value)

    @field_validator("serial", "model", "board_name", "firmware_version", "name")
    @classmethod
    def public_text(cls, value):
        return clean_text(value)


class EnrollmentInput(StrictModel):
    kind: Literal["router", "station"]
    router_id: Optional[str] = Field(default=None, max_length=64)
    name: str = Field(default="", max_length=96)
    platform: Optional[Literal["macos", "windows"]] = None
    expires_in: int = Field(default=900, ge=60, le=3600)

    @field_validator("name")
    @classmethod
    def public_text(cls, value):
        return clean_text(value)


class EnrollInput(StrictModel):
    enrollment_code: str = Field(min_length=32, max_length=128)
    kind: Literal["router", "station"]
    identity: Identity


class VPNReport(StrictModel):
    enabled: bool
    connected: bool
    country: Optional[str] = Field(default=None, pattern=r"^[A-Z]{2}$")


class NetworksReport(StrictModel):
    split_configured: bool
    ssid_2g: str = Field(max_length=32)
    ssid_5g: str = Field(max_length=32)
    ssid_vpn: str = Field(max_length=32)
    lan_vpn: Optional[bool] = None

    @field_validator("ssid_2g", "ssid_5g", "ssid_vpn")
    @classmethod
    def ssid(cls, value):
        if len(value.encode()) > 32:
            raise ValueError("SSID must fit in 32 bytes")
        return clean_text(value)


class Telemetry(StrictModel):
    vpn: Optional[VPNReport] = None
    networks: Optional[NetworksReport] = None
    uptime_seconds: Optional[int] = Field(default=None, ge=0, le=315360000)
    internet_online: Optional[bool] = None
    load_average_1m: Optional[float] = Field(default=None, ge=0, le=1024, allow_inf_nan=False)
    mem_available_kb: Optional[int] = Field(default=None, ge=0, le=1073741824)
    firmware_version: Optional[str] = Field(default=None, max_length=96)
    owner_device_id: Optional[str] = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    bypass_domains: Optional[list[str]] = Field(default=None, max_length=100)

    @field_validator("bypass_domains")
    @classmethod
    def domains(cls, value):
        from services.router_control import domain_name
        return list(dict.fromkeys(domain_name(item) for item in value)) if value is not None else None

    @field_validator("firmware_version")
    @classmethod
    def public_text(cls, value):
        return clean_text(value)


class HeartbeatInput(StrictModel):
    boot_id: Optional[str] = Field(default=None, max_length=36)
    identity: Optional[Identity] = None
    capabilities: list[str] = Field(default_factory=list, max_length=16)
    telemetry: Optional[Telemetry] = None

    @field_validator("boot_id")
    @classmethod
    def boot(cls, value):
        return str(uuid.UUID(value)) if value is not None else None


class JobInput(StrictModel):
    router_ids: list[str] = Field(min_length=1, max_length=100)
    action: str = Field(min_length=1, max_length=32)
    parameters: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str = Field(min_length=8, max_length=96, pattern=r"^[A-Za-z0-9_-]+$")
    station_id: Optional[str] = Field(default=None, max_length=64)

    @field_validator("router_ids")
    @classmethod
    def bounded_ids(cls, values):
        if any(not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) for value in values):
            raise ValueError("Invalid inventory identifier")
        return values


class PublicResult(StrictModel):
    diagnostic_text: Optional[str] = Field(default=None, max_length=12000)
    mem_available_kb: Optional[int] = Field(default=None, ge=0, le=1073741824)
    load_average_1m: Optional[float] = Field(default=None, ge=0, le=1024, allow_inf_nan=False)
    networks: Optional[NetworksReport] = None
    serial: Optional[str] = Field(default=None, max_length=128, pattern=r"^[A-Za-z0-9_./-]+$")
    mac: Optional[str] = Field(default=None, max_length=17)
    model: Optional[str] = Field(default=None, max_length=96)
    board_name: Optional[str] = Field(default=None, max_length=96)
    firmware_version: Optional[str] = Field(default=None, max_length=96)
    uptime_seconds: Optional[int] = Field(default=None, ge=0, le=315360000)
    vpn_enabled: Optional[bool] = None
    vpn_connected: Optional[bool] = None
    country: Optional[str] = Field(default=None, pattern=r"^[A-Z]{2}$")
    internet_online: Optional[bool] = None
    boot_id: Optional[str] = Field(default=None, max_length=36)
    error_code: Optional[str] = Field(default=None, max_length=64, pattern=r"^[A-Z][A-Z0-9_]*$")
    backup_verified: Optional[bool] = None
    prepared: Optional[bool] = None
    manual_required: Optional[bool] = None
    local_route_verified: Optional[bool] = None
    station_state: Optional[Literal["ready", "manual_handoff", "blocked", "inspected", "prepared", "factory_identified", "openwrt_identified"]] = None
    owner_device_id: Optional[str] = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    bypass_domains: Optional[list[str]] = Field(default=None, max_length=100)

    @field_validator("bypass_domains")
    @classmethod
    def domains(cls, value):
        return Telemetry.domains(value)

    @field_validator("mac")
    @classmethod
    def mac_address(cls, value):
        return InventoryInput.mac_address(value)

    @field_validator("boot_id")
    @classmethod
    def boot(cls, value):
        return str(uuid.UUID(value)) if value is not None else None

    @field_validator("serial", "model", "board_name", "firmware_version")
    @classmethod
    def public_text(cls, value):
        return clean_text(value)


class ResultInput(StrictModel):
    lease_token: str = Field(min_length=32, max_length=128)
    status: Literal["succeeded", "failed", "awaiting_reconnect"]
    result: PublicResult = Field(default_factory=PublicResult)


def utcnow():
    return datetime.now(timezone.utc)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def fail(status, message):
    raise HTTPException(status, message, headers={"Cache-Control": "no-store"})


def require_write(admin):
    if admin.get("role") != "superadmin":
        fail(403, "Требуются права superadmin")


def online(agent, now=None):
    now = now or utcnow()
    return bool(agent and agent.get("status") == "active" and agent.get("token_expires_at", "") > now.isoformat()
                and agent.get("last_seen_at", "") >= (now - timedelta(seconds=ONLINE_SECONDS)).isoformat())


async def audit(db, actor, action, router_id=None, details=None, session=None, event_id=None):
    record = {"id": event_id or str(uuid.uuid4()), "at": utcnow().isoformat(),
              "actor_id": actor.get("sub") or actor.get("id") or "system", "action": action,
              "router_id": router_id, "details": details or {}}
    await db.router_fleet_audit.insert_one(record, session=session)


async def ensure_indexes(db):
    for field in ("id", "asset_tag", "serial", "mac"):
        await db.router_fleet.create_index(field, unique=True, sparse=field in ("serial", "mac"))
    await db.router_fleet.create_index([("batch", 1), ("created_at", -1)])
    await db.router_fleet.create_index("tags")
    for field in ("id", "token_hash", "active_router_key"):
        await db.router_fleet_agents.create_index(field, unique=True, sparse=field != "id")
    await db.router_fleet_agents.create_index([("kind", 1), ("status", 1), ("last_seen_at", -1)])
    await db.router_fleet_enrollments.create_index("id", unique=True)
    await db.router_fleet_enrollments.create_index("purge_at", expireAfterSeconds=0)
    await db.router_fleet_jobs.create_index("id", unique=True)
    await db.router_fleet_jobs.create_index([("assigned_agent_id", 1), ("status", 1), ("created_at", 1)])
    await db.router_fleet_jobs.create_index([("router_id", 1), ("created_at", -1)])
    await db.router_fleet_jobs.create_index([("status", 1), ("lease_expires_at", 1)])
    await db.router_fleet_jobs.create_index([("status", 1), ("queue_expires_at", 1)])
    await db.router_fleet_audit.create_index("id", unique=True)
    await db.router_fleet_audit.create_index([("router_id", 1), ("at", -1)])
    from services.router_ota import ensure_indexes as ensure_ota_indexes
    await ensure_ota_indexes(db)
    from services.router_support import ensure_indexes as ensure_support_indexes
    await ensure_support_indexes(db)


def public_agent(agent):
    fields = ("id", "kind", "router_id", "name", "platform", "status", "created_at", "last_seen_at", "identity", "capabilities", "telemetry")
    return {**{key: agent.get(key) for key in fields if key in agent}, "online": online(agent)}


def public_router(record, agent=None):
    fields = ("id", "asset_tag", "serial", "mac", "model", "board_name", "firmware_version", "name", "tags", "batch", "notes", "client_email", "created_at", "updated_at", "prepared_at", "last_seen_at")
    result = {key: record.get(key) for key in fields if key in record}
    result.update(state="managed" if agent else "prepared" if record.get("prepared_at") else "stock", online=online(agent))
    if agent:
        result.update(agent_id=agent["id"], last_seen_at=agent.get("last_seen_at"), telemetry=agent.get("telemetry", {}))
        result["service_console_ready"] = "service_console_v1" in agent.get("capabilities", [])
        result.update(runtime_update_ready=RUNTIME_UPDATE_CAPABILITY in agent.get("capabilities", []),
                      runtime_release_id=agent.get("ota_release_id"), runtime_sequence=agent.get("ota_sequence", 0))
        for key in ("model", "board_name", "firmware_version"):
            if agent.get("identity", {}).get(key):
                result[key] = agent["identity"][key]
    return result


def public_job(job):
    fields = ("id", "batch_id", "router_id", "station_id", "action", "parameters", "status", "created_at", "started_at", "finished_at", "result", "error_code", "attempts", "lease_expires_at", "queue_expires_at")
    result = {key: job.get(key) for key in fields if key in job}
    now = utcnow().isoformat()
    if job["status"] in ("leased", "awaiting_reconnect") and job.get("lease_expires_at", now) <= now:
        result.update(status="queued" if job["action"] in READ_ACTIONS and job.get("attempts", 0) < 3 else "unknown", error_code="LEASE_EXPIRED")
    elif job["status"] == "queued" and job.get("queue_expires_at", now) <= now:
        result.update(status="failed", error_code="QUEUE_EXPIRED")
    return result


def public_audit(record):
    return {key: record.get(key) for key in ("id", "at", "actor_id", "action", "router_id", "details")}


async def active_router_agents(db):
    agents = await db.router_fleet_agents.find({"kind": "router", "status": "active", "token_expires_at": {"$gt": utcnow().isoformat()}}).to_list(MAX_AGENT_SCAN + 1)
    if len(agents) > MAX_AGENT_SCAN:
        fail(503, "Для этого размера парка требуется индексируемый обзор")
    return {agent["router_id"]: agent for agent in agents}


async def list_routers(db, admin, state=None, tag=None, batch=None, search=None, is_online=None, offset=0, limit=100):
    agents = await active_router_agents(db)
    managed = list(agents)
    online_ids = [key for key, value in agents.items() if online(value)]
    query = {}
    if state:
        if state not in ("stock", "prepared", "managed"):
            fail(400, "Неизвестное состояние роутера")
        if state == "managed":
            query["id"] = {"$in": managed}
        else:
            query.update(id={"$nin": managed}, prepared_at={"$exists": state == "prepared"})
    if is_online is not None:
        query.setdefault("$and", []).append({"id": {"$in" if is_online else "$nin": online_ids}})
    if tag:
        query["tags"] = tag
    if batch:
        query["batch"] = batch
    if search:
        pattern = {"$regex": re.escape(search), "$options": "i"}
        query["$or"] = [{key: pattern} for key in ("asset_tag", "serial", "mac", "name", "client_email")]
    count = await db.router_fleet.count_documents(query)
    records = await db.router_fleet.find(query).sort("created_at", -1).skip(offset).limit(limit).to_list(limit)
    total = await db.router_fleet.count_documents({})
    prepared = await db.router_fleet.count_documents({"id": {"$nin": managed}, "prepared_at": {"$exists": True}})
    return {"routers": [public_router(record, agents.get(record["id"])) for record in records], "total": count,
            "stats": {"total": total, "managed": len(managed), "prepared": prepared, "stock": total - len(managed) - prepared,
                      "online": len(online_ids), "offline": total - len(online_ids)},
            "permissions": {"write": admin.get("role") == "superadmin", "diagnostics": True},
            "capabilities": {"countries": COUNTRIES, "actions": sorted(ROUTER_ACTIONS), "station_actions": sorted(STATION_ACTIONS),
                             "max_batch": 100, "firmware_update": False, "runtime_update": True, "prepare": True}}


async def add_inventory(db, admin, body):
    require_write(admin)
    data = BulkInput.model_validate(body)
    records = [item.model_dump(exclude_none=True) for item in data.routers]
    for field in ("asset_tag", "serial", "mac"):
        values = [item[field] for item in records if item.get(field)]
        if len(values) != len(set(values)):
            fail(409, "Повторяющиеся метки, серийные номера или MAC в партии")
    now = utcnow().isoformat()
    for record in records:
        record.update(id=str(uuid.uuid4()), created_at=now, updated_at=now)
        record["name"] = record["name"] or record["asset_tag"]
    async def operation(session):
        for record in records:
            await db.router_fleet.insert_one(record, session=session)
            await audit(db, admin, "inventory_created", record["id"], {"asset_tag": record["asset_tag"]}, session)
    try:
        await transaction(db, operation)
    except DuplicateKeyError:
        fail(409, "Метка, серийный номер или MAC уже есть в парке; партия не добавлена")
    return {"routers": [public_router(record) for record in records], "created": len(records)}


async def get_router(db, router_id):
    record = await db.router_fleet.find_one({"id": router_id})
    if not record:
        fail(404, "Роутер не найден")
    agent = await db.router_fleet_agents.find_one({"kind": "router", "router_id": router_id, "status": "active", "token_expires_at": {"$gt": utcnow().isoformat()}})
    jobs = await db.router_fleet_jobs.find({"router_id": router_id}).sort("created_at", -1).limit(50).to_list(50)
    events = await db.router_fleet_audit.find({"router_id": router_id}).sort("at", -1).limit(50).to_list(50)
    return {"router": public_router(record, agent), "jobs": [public_job(job) for job in jobs], "audit": [public_audit(event) for event in events]}


async def update_inventory(db, admin, router_id, changes):
    require_write(admin)
    allowed = set(InventoryInput.model_fields)
    if not changes or set(changes) - allowed:
        fail(400, "Можно менять только сведения инвентарной карточки")
    async def operation(session):
        record = await db.router_fleet.find_one({"id": router_id}, session=session)
        if not record:
            fail(404, "Роутер не найден")
        original = {key: record[key] for key in allowed if key in record}
        try:
            normalized = InventoryInput.model_validate({**original, **changes}).model_dump(exclude_none=True)
        except ValidationError:
            fail(422, "Некорректные публичные сведения инвентарной карточки")
        if any(key in changes and normalized.get(key) != record.get(key) for key in ("serial", "mac")):
            if await db.router_fleet_agents.find_one({"router_id": router_id, "status": "active"}, session=session):
                fail(409, "Отзовите управление перед изменением физической идентичности")
        normalized["updated_at"] = utcnow().isoformat()
        unset = {key: "" for key in ("serial", "mac", "client_email", "board_name", "firmware_version") if key in changes and key not in normalized}
        await db.router_fleet.update_one({"id": router_id}, {"$set": normalized, "$unset": unset}, session=session)
        await audit(db, admin, "inventory_updated", router_id, {"fields": sorted(changes)}, session)
    try:
        await transaction(db, operation)
    except DuplicateKeyError:
        fail(409, "Метка, серийный номер или MAC уже используются")
    return await get_router(db, router_id)


async def issue_enrollment(db, admin, body):
    require_write(admin)
    data = EnrollmentInput.model_validate(body)
    if data.kind == "router" and not data.router_id:
        fail(400, "Выберите роутер для кода подключения")
    if data.kind == "station" and (data.router_id or data.platform not in ("macos", "windows")):
        fail(400, "Для станции выберите macOS или Windows без router_id")
    code = "tven_" + secrets.token_urlsafe(32)
    now = utcnow()
    record = {"_id": digest(code), "id": str(uuid.uuid4()), "kind": data.kind, "router_id": data.router_id,
              "name": data.name, "platform": data.platform, "created_at": now.isoformat(),
              "expires_at": (now + timedelta(seconds=data.expires_in)).isoformat(), "status": "pending",
              "purge_at": now + timedelta(days=7)}
    async def operation(session):
        if data.kind == "router" and not await db.router_fleet.find_one({"id": data.router_id}, session=session):
            fail(404, "Роутер не найден")
        await db.router_fleet_enrollments.insert_one(record, session=session)
        await audit(db, admin, "enrollment_issued", data.router_id, {"enrollment_id": record["id"], "kind": data.kind}, session)
    await transaction(db, operation)
    return {"enrollment_id": record["id"], "enrollment_code": code, "kind": data.kind, "router_id": data.router_id, "expires_at": record["expires_at"]}


async def list_enrollments(db):
    rows = await db.router_fleet_enrollments.find({}).sort("created_at", -1).limit(100).to_list(100)
    return {"enrollments": [{key: row.get(key) for key in ("id", "kind", "router_id", "name", "platform", "status", "created_at", "expires_at")}
                            for row in rows]}


async def revoke_enrollment(db, admin, enrollment_id):
    require_write(admin)
    async def operation(session):
        row = await db.router_fleet_enrollments.find_one_and_update({"id": enrollment_id, "status": "pending"},
            {"$set": {"status": "revoked", "revoked_at": utcnow().isoformat()}}, return_document=ReturnDocument.AFTER, session=session)
        if not row:
            fail(409, "Код уже использован, отозван или не найден")
        await audit(db, admin, "enrollment_revoked", row.get("router_id"), {"enrollment_id": enrollment_id}, session)
    await transaction(db, operation)
    return {"revoked": True}


def check_identity(record, identity):
    matched = False
    expected = False
    for field in ("serial", "mac"):
        if record.get(field):
            expected = True
            if identity.get(field):
                if record[field] != identity[field]:
                    fail(409, "Физическая идентичность не совпадает с инвентарной карточкой")
                matched = True
    if expected and not matched:
        fail(409, "Устройство должно подтвердить серийный номер или MAC из карточки")


async def enroll(db, body):
    data = EnrollInput.model_validate(body)
    if not re.fullmatch(r"tven_[A-Za-z0-9_-]{43}", data.enrollment_code):
        fail(401, "Недействительный код подключения")
    now = utcnow()
    token = "tvfm_" + ("r_" if data.kind == "router" else "s_") + secrets.token_urlsafe(32)
    agent_id = str(uuid.uuid4())
    identity = data.identity.model_dump(exclude_none=True)
    async def operation(session):
        authorization = await db.router_fleet_enrollments.find_one_and_update(
            {"_id": digest(data.enrollment_code), "status": "pending", "kind": data.kind, "expires_at": {"$gt": now.isoformat()}},
            {"$set": {"status": "used", "used_at": now.isoformat(), "agent_id": agent_id}}, return_document=ReturnDocument.AFTER, session=session)
        if not authorization:
            fail(409, "Код истёк, отозван, уже использован или предназначен для другого типа агента")
        router_id = authorization.get("router_id")
        if data.kind == "station" and (identity.get("platform") != authorization.get("platform") or identity.get("platform") not in ("macos", "windows")):
            fail(409, "Платформа станции не совпадает с кодом подключения")
        if data.kind == "router":
            record = await db.router_fleet.find_one({"id": router_id}, session=session)
            if not record:
                fail(404, "Роутер не найден")
            check_identity(record, identity)
            if await db.router_fleet_agents.find_one({"active_router_key": router_id}, session=session):
                fail(409, "Роутер уже подключён к управлению; сначала отзовите прежний ключ")
            discovered = {key: value for key, value in identity.items() if key in ("serial", "mac", "model", "board_name", "firmware_version") and value}
            discovered["updated_at"] = now.isoformat()
            await db.router_fleet.update_one({"id": router_id}, {"$set": discovered}, session=session)
        agent = {"id": agent_id, "kind": data.kind, "router_id": router_id, "status": "active", "identity": identity,
                 "name": authorization.get("name") or identity.get("name") or ("TeaVPN router" if data.kind == "router" else "TeaVPN station"),
                 "platform": identity.get("platform"), "created_at": now.isoformat(), "capabilities": [],
                 "token_hash": digest(token), "token_expires_at": (now + timedelta(seconds=TOKEN_SECONDS)).isoformat()}
        if data.kind == "router":
            agent["active_router_key"] = router_id
        await db.router_fleet_agents.insert_one(agent, session=session)
        await audit(db, {"id": agent_id}, "agent_enrolled", router_id, {"agent_id": agent_id, "kind": data.kind}, session)
        return router_id
    try:
        router_id = await transaction(db, operation)
    except DuplicateKeyError:
        fail(409, "Код, устройство или физическая идентичность уже использованы")
    return {"agent_id": agent_id, "agent_token": token, "router_id": router_id, "kind": data.kind, "poll_after": 30}


async def authenticate_agent(db, token):
    if not isinstance(token, str) or not re.fullmatch(r"tvfm_[rs]_[A-Za-z0-9_-]{43}", token):
        fail(401, "Требуется отдельный ключ управления парком")
    agent = await db.router_fleet_agents.find_one({"token_hash": digest(token), "status": "active", "token_expires_at": {"$gt": utcnow().isoformat()}})
    if not agent or not token.startswith("tvfm_" + ("r_" if agent["kind"] == "router" else "s_")):
        fail(401, "Ключ управления истёк или отозван")
    return agent


async def heartbeat(db, agent, body):
    data = HeartbeatInput.model_validate(body)
    allowed = ROUTER_ACTIONS | {OWNER_CAPABILITY, OWNER_COUNTRY_CAPABILITY, OWNER_NETWORKS_CAPABILITY, RUNTIME_UPDATE_CAPABILITY, "service_console_v1"} if agent["kind"] == "router" else STATION_ACTIONS
    if set(data.capabilities) - allowed:
        fail(400, "Агент заявил неподдерживаемые возможности")
    now = utcnow()
    async def operation(session):
        current = await db.router_fleet_agents.find_one({"id": agent["id"], "status": "active", "token_hash": agent["token_hash"], "token_expires_at": {"$gt": now.isoformat()}}, session=session)
        if not current:
            fail(401, "Ключ управления отозван или истёк")
        # Renew only a currently authenticated, unexpired key. Keeping the same
        # bearer avoids stranding an offline router if a rotation reply is lost.
        updates = {"last_seen_at": now.isoformat(), "capabilities": list(dict.fromkeys(data.capabilities)),
                   "token_expires_at": (now + timedelta(seconds=TOKEN_SECONDS)).isoformat()}
        if data.boot_id:
            updates["boot_id"] = data.boot_id
        if data.identity:
            identity = {**current.get("identity", {}), **data.identity.model_dump(exclude_none=True)}
            if agent["kind"] == "router":
                record = await db.router_fleet.find_one({"id": agent["router_id"]}, session=session)
                if not record:
                    fail(404, "Роутер не найден")
                check_identity(record, identity)
            elif identity.get("platform") != current.get("platform"):
                fail(409, "Платформа станции не может измениться")
            updates["identity"] = identity
        if data.telemetry:
            updates["telemetry"] = data.telemetry.model_dump(exclude_none=True)
            updates["telemetry_at"] = now.isoformat()
        result = await db.router_fleet_agents.update_one({"id": agent["id"], "status": "active", "token_hash": agent["token_hash"]}, {"$set": updates}, session=session)
        if not result.matched_count:
            fail(401, "Ключ управления отозван")
        if agent["kind"] == "router":
            await db.router_fleet.update_one({"id": agent["router_id"]}, {"$set": {"last_seen_at": now.isoformat()}}, session=session)
            if data.boot_id:
                waiting = await db.router_fleet_jobs.find({"assigned_agent_id": agent["id"], "action": "reboot", "status": "awaiting_reconnect", "lease_expires_at": {"$gt": now.isoformat()}}, session=session).to_list(100)
                for job in waiting:
                    if job.get("boot_id_before") and job["boot_id_before"] != data.boot_id:
                        changed = await db.router_fleet_jobs.update_one({"id": job["id"], "status": "awaiting_reconnect", "lease_token_hash": job.get("lease_token_hash")},
                            {"$set": {"status": "succeeded", "finished_at": now.isoformat(), "result": {"boot_id": data.boot_id}}, "$unset": {"lease_token_hash": ""}}, session=session)
                        if changed.modified_count:
                            await audit(db, agent, "reboot_confirmed", job["router_id"], {"job_id": job["id"]}, session)
    await transaction(db, operation)
    await expire_jobs(db)
    return {"accepted": True, "poll_after": 30, "token_expires_at": (now + timedelta(seconds=TOKEN_SECONDS)).isoformat()}


async def revoke_agent(db, actor, agent_id, own=False):
    if not own:
        require_write(actor)
    elif actor.get("id") != agent_id:
        fail(403, "Можно отозвать только собственный ключ")
    now = utcnow().isoformat()
    async def operation(session):
        agent = await db.router_fleet_agents.find_one_and_update({"id": agent_id, "status": "active"},
            {"$set": {"status": "revoked", "revoked_at": now}, "$unset": {"token_hash": "", "active_router_key": ""}}, return_document=ReturnDocument.AFTER, session=session)
        if not agent:
            fail(404, "Активный агент не найден")
        await db.router_fleet_jobs.update_many({"assigned_agent_id": agent_id, "status": "queued"}, {"$set": {"status": "cancelled", "finished_at": now, "error_code": "AGENT_REVOKED"}}, session=session)
        await db.router_fleet_jobs.update_many({"assigned_agent_id": agent_id, "status": {"$in": ["leased", "awaiting_reconnect"]}},
            {"$set": {"status": "unknown", "finished_at": now, "error_code": "AGENT_REVOKED"}, "$unset": {"lease_token_hash": ""}}, session=session)
        await audit(db, actor, "agent_revoked", agent.get("router_id"), {"agent_id": agent_id, "kind": agent["kind"]}, session)
    await transaction(db, operation)
    return {"revoked": True}


async def revoke_router_agent(db, admin, router_id):
    require_write(admin)
    agent = await db.router_fleet_agents.find_one({"kind": "router", "router_id": router_id, "status": "active"})
    if not agent:
        fail(404, "Активный агент роутера не найден")
    return await revoke_agent(db, admin, agent["id"])


async def list_stations(db):
    records = await db.router_fleet_agents.find({"kind": "station"}).sort("created_at", -1).limit(200).to_list(200)
    return {"stations": [public_agent(record) for record in records]}


def validate_job_parameters(action, parameters):
    if action == "firmware_update":
        fail(409, "OTA недоступно: нет проверенного общего релиза. Персональные пилотные образы запрещены")
    if action not in ROUTER_ACTIONS | STATION_ACTIONS:
        fail(400, "Неподдерживаемое действие; произвольные команды запрещены")
    if action == "set_country":
        if set(parameters) != {"country"} or parameters.get("country") not in {item["id"] for item in COUNTRIES}:
            fail(400, "Выберите доступную страну из списка")
    elif action in ("bypass_add", "bypass_remove"):
        from services.router_control import domain_name
        if set(parameters) != {"domain"}:
            fail(400, "Исключение принимает только домен сайта")
        try:
            parameters = {"domain": domain_name(parameters["domain"])}
        except ValueError:
            fail(400, "Укажите домен без URL, пути, IP-адреса или маски")
    elif action == "prepare":
        if set(parameters) - {"release_id"} or ("release_id" in parameters and (not isinstance(parameters["release_id"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,96}", parameters["release_id"]) or SECRET_PREFIX.search(parameters["release_id"]))):
            fail(400, "Подготовка принимает только идентификатор релиза, без путей и URL")
    elif parameters:
        fail(400, "Это действие не принимает дополнительных параметров")
    return copy.deepcopy(parameters)


async def create_jobs(db, admin, body):
    data = JobInput.model_validate(body)
    if admin.get("role") != "superadmin" and not (admin.get("role") == "support" and data.action == "diagnostics"):
        fail(403, "Изменения доступны superadmin; support может запрашивать диагностику")
    parameters = validate_job_parameters(data.action, data.parameters)
    ids = list(dict.fromkeys(data.router_ids))
    if len(ids) != len(data.router_ids):
        fail(400, "Повторяющиеся роутеры в партии")
    if (data.action in STATION_ACTIONS) != bool(data.station_id):
        fail(400, "Для локальной операции выберите станцию; удалённые операции выполняет агент роутера")
    request_key = digest(str(admin["sub"]) + ":" + data.idempotency_key)
    request_digest = digest(canonical(data.model_dump()))
    now = utcnow()
    batch_id = str(uuid.uuid4())
    async def operation(session):
        previous = await db.router_fleet_requests.find_one({"_id": request_key}, session=session)
        if previous:
            if previous["request_digest"] != request_digest:
                fail(409, "Этот idempotency_key уже использован для другой операции")
            return previous
        station = None
        if data.station_id:
            station = await db.router_fleet_agents.find_one({"id": data.station_id, "kind": "station", "status": "active", "token_expires_at": {"$gt": now.isoformat()}}, session=session)
            if not station or data.action not in station.get("capabilities", []):
                fail(409, "Станция не подключена или не поддерживает эту операцию")
        jobs = []
        for router_id in ids:
            record = await db.router_fleet.find_one({"id": router_id}, session=session)
            if not record:
                fail(404, "Роутер из партии не найден")
            agent = station or await db.router_fleet_agents.find_one({"kind": "router", "router_id": router_id, "status": "active", "token_expires_at": {"$gt": now.isoformat()}}, session=session)
            if not agent or data.action not in agent.get("capabilities", []):
                fail(409, "Один из роутеров не подключён к управлению или не поддерживает действие")
            job_parameters = copy.deepcopy(parameters)
            if station:
                job_parameters["expected_identity"] = {key: record[key] for key in ("asset_tag", "serial", "mac", "model", "board_name") if record.get(key)}
            job = {"id": str(uuid.uuid4()), "batch_id": batch_id, "router_id": router_id,
                   "assigned_agent_id": agent["id"], "action": data.action, "parameters": job_parameters,
                   "status": "queued", "created_at": now.isoformat(), "queue_expires_at": (now + timedelta(hours=24)).isoformat(),
                   "attempts": 0, "created_by": admin["sub"]}
            if station:
                job["station_id"] = station["id"]
            await db.router_fleet_jobs.insert_one(job, session=session)
            await audit(db, admin, "job_created", router_id, {"job_id": job["id"], "action": data.action}, session)
            jobs.append(job)
        reservation = {"_id": request_key, "request_digest": request_digest, "batch_id": batch_id, "job_ids": [job["id"] for job in jobs], "created_at": now.isoformat()}
        await db.router_fleet_requests.insert_one(reservation, session=session)
        return reservation
    try:
        reservation = await transaction(db, operation)
    except DuplicateKeyError:
        reservation = await db.router_fleet_requests.find_one({"_id": request_key})
        if not reservation or reservation["request_digest"] != request_digest:
            fail(409, "Партия уже создана другим запросом")
    jobs = await db.router_fleet_jobs.find({"id": {"$in": reservation["job_ids"]}}).to_list(100)
    return {"batch_id": reservation["batch_id"], "jobs": [public_job(job) for job in jobs]}


async def expire_jobs(db):
    now = utcnow().isoformat()
    # Bound one maintenance transaction; further heartbeats finish larger backlogs.
    expired = await db.router_fleet_jobs.find({"$or": [
        {"status": "queued", "queue_expires_at": {"$lte": now}},
        {"status": {"$in": ["leased", "awaiting_reconnect"]}, "lease_expires_at": {"$lte": now}}]}).limit(100).to_list(100)
    if not expired:
        return
    async def operation(session):
        for job in expired:
            condition = {"id": job["id"], "status": job["status"]}
            if job["status"] == "queued":
                condition["queue_expires_at"] = {"$lte": now}
                updates = {"status": "failed", "finished_at": now, "error_code": "QUEUE_EXPIRED"}
            else:
                condition.update(lease_token_hash=job.get("lease_token_hash"), lease_expires_at=job["lease_expires_at"])
                retry = job["status"] == "leased" and job["action"] in READ_ACTIONS and job.get("attempts", 0) < 3 and job.get("queue_expires_at", "") > now
                updates = {"status": "queued" if retry else "unknown", "error_code": "LEASE_EXPIRED"}
                if not retry:
                    updates["finished_at"] = now
            changed = await db.router_fleet_jobs.update_one(condition, {"$set": updates, "$unset": {"lease_token_hash": ""}}, session=session)
            if changed.modified_count:
                await audit(db, {"id": "fleet-timeout"}, "job_timed_out", job["router_id"],
                            {"job_id": job["id"], "status": updates["status"], "error_code": updates["error_code"]}, session)
    await transaction(db, operation)


async def claim_job(db, agent):
    await expire_jobs(db)
    now = utcnow()
    # Never run multiple commands on the same router/station simultaneously.
    if await db.router_fleet_jobs.find_one({"assigned_agent_id": agent["id"], "status": {"$in": ["leased", "awaiting_reconnect"]}, "lease_expires_at": {"$gt": now.isoformat()}}):
        return {"job": None}
    lease_token = "tvfl_" + secrets.token_urlsafe(32)
    async def operation(session):
        # The transaction conflicts on this agent document across API workers,
        # serializing the empty-active-check and claim, not just one job row.
        gate = await db.router_fleet_agents.update_one({"id": agent["id"], "status": "active", "token_hash": agent["token_hash"], "token_expires_at": {"$gt": now.isoformat()}}, {"$inc": {"claim_generation": 1}}, session=session)
        if not gate.matched_count:
            fail(401, "Агент отозван")
        if await db.router_fleet_jobs.find_one({"assigned_agent_id": agent["id"], "status": {"$in": ["leased", "awaiting_reconnect"]}, "lease_expires_at": {"$gt": now.isoformat()}}, session=session):
            return None
        job = await db.router_fleet_jobs.find_one_and_update(
            {"assigned_agent_id": agent["id"], "status": "queued", "queue_expires_at": {"$gt": now.isoformat()}, "action": {"$in": agent.get("capabilities", [])}},
            {"$set": {"status": "leased", "started_at": now.isoformat(), "lease_expires_at": (now + timedelta(seconds=LEASE_SECONDS)).isoformat(),
                      "lease_token_hash": digest(lease_token), "boot_id_before": agent.get("boot_id")}, "$inc": {"attempts": 1}, "$unset": {"error_code": ""}},
            sort=[("created_at", 1), ("id", 1)], return_document=ReturnDocument.AFTER, session=session)
        if job:
            if job.get("owner_device_id"):
                from services.router_control import owner_job_current
                if not await owner_job_current(db, job, agent, session, gate=True):
                    await db.router_fleet_jobs.update_one({"id": job["id"], "status": "leased"},
                        {"$set": {"status": "cancelled", "finished_at": now.isoformat(), "error_code": "OWNER_CHANGED"},
                         "$unset": {"lease_token_hash": ""}}, session=session)
                    return None
            if job["action"] == "reboot" and not agent.get("boot_id"):
                await db.router_fleet_jobs.update_one({"id": job["id"]}, {"$set": {"status": "failed", "error_code": "BOOT_ID_REQUIRED", "finished_at": now.isoformat()}, "$unset": {"lease_token_hash": ""}}, session=session)
                return None
            await audit(db, agent, "job_claimed", job["router_id"], {"job_id": job["id"], "attempt": job["attempts"]}, session)
        return job
    job = await transaction(db, operation)
    if not job:
        return {"job": None}
    return {"job": {"id": job["id"], "action": job["action"], "parameters": job["parameters"], "router_id": job["router_id"],
                    "lease_token": lease_token, "expires_at": job["lease_expires_at"],
                    **({"owner_device_id": job["owner_device_id"]} if job.get("owner_device_id") else {})}}


async def report_result(db, agent, job_id, body):
    data = ResultInput.model_validate(body)
    if not re.fullmatch(r"tvfl_[A-Za-z0-9_-]{43}", data.lease_token):
        fail(409, "Недействительный ключ выполнения")
    public_result = data.result.model_dump(exclude_none=True)
    if public_result.get("error_code") == "OUTCOME_UNKNOWN" and data.status != "failed":
        fail(400, "Неопределённый результат не подтверждает выполнение")
    result_status = "unknown" if public_result.get("error_code") == "OUTCOME_UNKNOWN" else data.status
    result_hash = digest(canonical({"status": data.status, "result": public_result}))
    now = utcnow()
    async def operation(session):
        if not await db.router_fleet_agents.find_one({"id": agent["id"], "status": "active", "token_hash": agent["token_hash"], "token_expires_at": {"$gt": now.isoformat()}}, session=session):
            fail(401, "Ключ управления отозван или истёк")
        job = await db.router_fleet_jobs.find_one({"id": job_id, "assigned_agent_id": agent["id"]}, session=session)
        if not job:
            fail(404, "Задание агента не найдено")
        if job.get("owner_device_id"):
            from services.router_control import owner_job_current
            if not await owner_job_current(db, job, agent, session, gate=True):
                fail(409, "Владение роутером изменилось")
            if data.status == "succeeded" and public_result.get("owner_device_id") != job["owner_device_id"]:
                fail(400, "Результат должен подтвердить текущего владельца роутера")
            if (data.status == "succeeded" and job["action"] == "set_country"
                    and public_result.get("country") != job["parameters"]["country"]):
                fail(400, "Результат должен подтвердить выбранную страну роутера")
            if (data.status == "succeeded" and job["action"] in ("lan_vpn_enable", "lan_vpn_disable")
                    and (public_result.get("networks") or {}).get("lan_vpn") is not (job["action"] == "lan_vpn_enable")):
                fail(400, "Результат должен подтвердить выбранный режим LAN")
        lease_hash = digest(data.lease_token)
        if job.get("last_result_lease_hash") == lease_hash and job.get("result_digest") == result_hash:
            return {"accepted": True, "status": job["status"], "replayed": True}
        if job["status"] != "leased" or job.get("lease_token_hash") != lease_hash or job.get("lease_expires_at", "") <= now.isoformat():
            fail(409, "Аренда задания истекла или результат уже принят")
        if data.status == "awaiting_reconnect" and job["action"] != "reboot":
            fail(400, "Ожидание новой загрузки допустимо только для перезагрузки")
        if data.status == "succeeded" and job["action"] == "reboot":
            fail(409, "Перезагрузку подтверждает только heartbeat с новым boot_id")
        updates = {"status": result_status, "result": public_result, "result_digest": result_hash, "last_result_lease_hash": lease_hash}
        if data.status == "awaiting_reconnect":
            updates["lease_expires_at"] = (now + timedelta(seconds=RECONNECT_SECONDS)).isoformat()
        else:
            updates["finished_at"] = now.isoformat()
        if public_result.get("error_code"):
            updates["error_code"] = public_result["error_code"]
        changed = await db.router_fleet_jobs.update_one({"id": job_id, "assigned_agent_id": agent["id"], "status": "leased", "lease_token_hash": lease_hash, "lease_expires_at": {"$gt": now.isoformat()}}, {"$set": updates}, session=session)
        if not changed.modified_count:
            fail(409, "Состояние задания изменилось")
        if data.status == "succeeded" and agent["kind"] == "router" and public_result.get("owner_device_id"):
            current = await db.router_fleet_agents.find_one({"id": agent["id"], "owner_device_id": public_result["owner_device_id"]}, session=session)
            if current:
                telemetry = copy.deepcopy(current.get("telemetry", {}))
                telemetry["owner_device_id"] = public_result["owner_device_id"]
                vpn = telemetry.setdefault("vpn", {})
                for source, target in (("vpn_enabled", "enabled"), ("vpn_connected", "connected"), ("country", "country")):
                    if source in public_result:
                        vpn[target] = public_result[source]
                if "bypass_domains" in public_result:
                    telemetry["bypass_domains"] = public_result["bypass_domains"]
                if "networks" in public_result:
                    telemetry["networks"] = public_result["networks"]
                await db.router_fleet_agents.update_one({"id": agent["id"]},
                    {"$set": {"telemetry": telemetry, "telemetry_at": now.isoformat()}}, session=session)
        if agent["kind"] == "station" and job["action"] == "prepare" and data.status == "succeeded" and public_result.get("prepared") is True:
            manual_approval = (public_result.get("manual_required") is True
                               and public_result.get("error_code") == "LOCAL_OPERATOR_APPROVAL_REQUIRED")
            if (public_result.get("backup_verified") is not True or public_result.get("local_route_verified") is not True
                    or (public_result.get("manual_required") and not manual_approval)):
                fail(400, "Подготовка требует проверенной резервной копии и локального подключения")
            # Prepared means a verified per-unit workspace, never flashed. A
            # factory write may still require the operator at the local station.
            await db.router_fleet.update_one({"id": job["router_id"]}, {"$set": {"prepared_at": now.isoformat(), "updated_at": now.isoformat()}}, session=session)
        await audit(db, agent, "job_result", job["router_id"], {"job_id": job_id, "status": result_status, "error_code": public_result.get("error_code")}, session)
        return {"accepted": True, "status": result_status}
    return await transaction(db, operation)


async def list_jobs(db, router_id=None, status=None, limit=100):
    query = {}
    if router_id:
        query["router_id"] = router_id
    if status:
        if status not in TERMINAL | {"queued", "leased", "awaiting_reconnect"}:
            fail(400, "Неизвестное состояние задания")
        query["status"] = status
    jobs = await db.router_fleet_jobs.find(query).sort("created_at", -1).limit(limit).to_list(limit)
    return {"jobs": [public_job(job) for job in jobs]}


async def list_audit(db, router_id=None, limit=100):
    records = await db.router_fleet_audit.find({"router_id": router_id} if router_id else {}).sort("at", -1).limit(limit).to_list(limit)
    return {"audit": [public_audit(record) for record in records]}
