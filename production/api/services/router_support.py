"""Expiring, superadmin-only service sessions over the router's outbound HTTPS.

Console commands are deliberately separate from fleet jobs and customer controls.
Only command digests enter audit events. Credentials never leave the router.
"""
from datetime import timedelta
import uuid

from pydantic import Field, field_validator
from pymongo.errors import DuplicateKeyError

from services import router_fleet as fleet

CAPABILITY = "service_console_v1"


class SessionInput(fleet.StrictModel):
    reason: str = Field(min_length=5, max_length=240)
    minutes: int = Field(default=15, ge=1, le=30)
    idempotency_key: str = Field(min_length=36, max_length=36)

    @field_validator("reason")
    @classmethod
    def reason_valid(cls, value):
        return fleet.clean_text(value)

    @field_validator("idempotency_key")
    @classmethod
    def key_valid(cls, value):
        return str(uuid.UUID(value))


class CommandInput(fleet.StrictModel):
    command: str = Field(min_length=1, max_length=2048)
    idempotency_key: str = Field(min_length=36, max_length=36)

    @field_validator("command")
    @classmethod
    def command_valid(cls, value):
        if any(ord(c) < 32 and c not in "\n\t" for c in value) or not value.strip():
            raise ValueError("Введите команду без управляющих символов")
        return value

    @field_validator("idempotency_key")
    @classmethod
    def key_valid(cls, value):
        return str(uuid.UUID(value))


class CommandResult(fleet.StrictModel):
    lease_token: str = Field(pattern=r"^tvfl_[A-Za-z0-9_-]{43}$")
    output: str = Field(max_length=32768)
    exit_code: int = Field(ge=-255, le=255)
    timed_out: bool = False
    truncated: bool = False


async def ensure_indexes(db):
    for collection in (db.router_support_sessions, db.router_support_commands):
        await collection.create_index("id", unique=True)
        await collection.create_index("purge_at", expireAfterSeconds=0)
    await db.router_support_sessions.create_index([("router_id", 1), ("created_at", -1)])
    await db.router_support_commands.create_index([("session_id", 1), ("created_at", 1)])


def require_admin(admin):
    if admin.get("role") != "superadmin":
        fleet.fail(403, "Сервисная консоль доступна только superadmin")


async def verified_admin(db, admin, session=None):
    require_admin(admin)
    principal = await db.admins.find_one({"id": admin["sub"], "role": "superadmin"}, session=session)
    if not principal or principal.get("status", "active") != "active":
        fleet.fail(403, "Администратор недоступен")
    if admin.get("admin_version", 0) != principal.get("session_version", 0):
        fleet.fail(401, "Сеанс администратора отозван")
    return principal


def public_session(row):
    result = {k: row.get(k) for k in ("id", "router_id", "admin_id", "reason", "created_at", "expires_at", "status")}
    if result["status"] == "active" and result["expires_at"] <= fleet.utcnow().isoformat():
        result["status"] = "expired"
    return result


def public_command(row):
    result = {k: row.get(k) for k in ("id", "session_id", "command", "status", "created_at", "expires_at", "finished_at", "output", "exit_code", "timed_out", "truncated")}
    if result["status"] in ("queued", "leased") and result["expires_at"] <= fleet.utcnow().isoformat():
        result["status"] = "expired" if result["status"] == "queued" else "unknown"
    return result


async def current_session(db, session_id, admin=None, session=None, gate=False):
    now = fleet.utcnow().isoformat()
    query = {"id": session_id, "status": "active", "expires_at": {"$gt": now}}
    if admin:
        query["admin_id"] = admin["sub"]
    row = await db.router_support_sessions.find_one(query, session=session)
    if not row:
        fleet.fail(409, "Сервисный сеанс закрыт, истёк или принадлежит другому администратору")
    if gate:
        changed = await db.router_support_sessions.update_one(query, {"$inc": {"generation": 1}}, session=session)
        if not changed.matched_count:
            fleet.fail(409, "Сервисный сеанс изменился")
    # Demotion/revocation of the initiating admin invalidates pending commands.
    principal = await db.admins.find_one({"id": row["admin_id"], "role": "superadmin"}, session=session)
    if not principal or principal.get("status", "active") != "active":
        fleet.fail(403, "Администратор сервисного сеанса больше не имеет доступа")
    if row.get("admin_version", 0) != principal.get("session_version", 0):
        fleet.fail(403, "Учётные данные администратора изменились")
    if admin and admin.get("admin_version", 0) != principal.get("session_version", 0):
        fleet.fail(401, "Сеанс администратора отозван")
    if gate:
        principal_query = {"id": principal["id"], "role": "superadmin",
                           "status": principal.get("status") if "status" in principal else {"$exists": False},
                           "session_version": principal.get("session_version") if "session_version" in principal else {"$exists": False}}
        changed = await db.admins.update_one(principal_query, {"$inc": {"support_generation": 1}}, session=session)
        if not changed.matched_count:
            fleet.fail(403, "Права администратора изменились")
    return row


async def open_session(db, admin, router_id, body):
    await verified_admin(db, admin)
    data = SessionInput.model_validate(body)
    now = fleet.utcnow()
    sid = str(uuid.uuid5(uuid.NAMESPACE_URL, "teavpn-support:" + admin["sub"] + ":" + data.idempotency_key))
    request_hash = fleet.digest(fleet.canonical({"router_id": router_id, **data.model_dump()}))
    async def operation(session):
        previous = await db.router_support_sessions.find_one({"id": sid}, session=session)
        if previous:
            if previous["request_hash"] != request_hash:
                fleet.fail(409, "Ключ запроса уже использован")
            return previous
        agent = await db.router_fleet_agents.find_one({"kind": "router", "router_id": router_id, "status": "active", "token_expires_at": {"$gt": now.isoformat()}}, session=session)
        if not agent or not fleet.online(agent) or CAPABILITY not in agent.get("capabilities", []):
            fleet.fail(409, "Нужен подключённый роутер с поддержкой сервисной консоли")
        principal = await verified_admin(db, admin, session)
        row = {"id": sid, "router_id": router_id, "agent_id": agent["id"], "admin_id": admin["sub"],
               "admin_version": principal.get("session_version", 0), "reason": data.reason,
               "status": "active", "created_at": now.isoformat(), "expires_at": (now + timedelta(minutes=data.minutes)).isoformat(),
               "purge_at": now + timedelta(days=7), "request_hash": request_hash}
        await db.router_support_sessions.insert_one(row, session=session)
        await fleet.audit(db, admin, "support_session_opened", router_id, {"session_id": sid, "reason": data.reason, "minutes": data.minutes}, session)
        return row
    try:
        row = await fleet.transaction(db, operation)
    except DuplicateKeyError:
        row = await db.router_support_sessions.find_one({"id": sid, "admin_id": admin["sub"], "request_hash": request_hash})
        if not row:
            fleet.fail(409, "Ключ запроса уже использован")
    return public_session(row)


async def get_session(db, admin, router_id, session_id):
    await verified_admin(db, admin)
    row = await db.router_support_sessions.find_one({"id": session_id, "router_id": router_id, "admin_id": admin["sub"]})
    if not row:
        fleet.fail(404, "Сервисный сеанс не найден")
    commands = await db.router_support_commands.find({"session_id": session_id}).sort("created_at", 1).limit(100).to_list(100)
    return {"session": public_session(row), "commands": [public_command(c) for c in commands]}


async def list_sessions(db, admin, router_id):
    await verified_admin(db, admin)
    rows = await db.router_support_sessions.find({"router_id": router_id, "admin_id": admin["sub"]}).sort("created_at", -1).limit(20).to_list(20)
    return {"sessions": [public_session(row) for row in rows]}


async def close_session(db, admin, router_id, session_id):
    await verified_admin(db, admin)
    async def operation(session):
        query = {"id": session_id, "router_id": router_id, "admin_id": admin["sub"]}
        row = await db.router_support_sessions.find_one(query, session=session)
        if not row:
            fleet.fail(404, "Сервисный сеанс не найден")
        await db.router_support_sessions.update_one(query, {"$set": {"status": "closed"}, "$inc": {"generation": 1}}, session=session)
        await db.router_support_commands.update_many({"session_id": session_id, "status": "queued"}, {"$set": {"status": "cancelled"}}, session=session)
        await fleet.audit(db, admin, "support_session_closed", router_id, {"session_id": session_id}, session)
        return {"closed": True}
    return await fleet.transaction(db, operation)


async def create_command(db, admin, router_id, session_id, body):
    require_admin(admin)
    data = CommandInput.model_validate(body)
    cid = str(uuid.uuid5(uuid.NAMESPACE_URL, session_id + ":" + data.idempotency_key))
    now = fleet.utcnow()
    async def operation(session):
        row = await current_session(db, session_id, admin, session, gate=True)
        if row["router_id"] != router_id:
            fleet.fail(404, "Роутер не совпадает с сеансом")
        previous = await db.router_support_commands.find_one({"id": cid}, session=session)
        if previous:
            if previous["command"] != data.command:
                fleet.fail(409, "Ключ команды уже использован")
            return previous
        if await db.router_support_commands.count_documents({"session_id": session_id}, session=session) >= 100:
            fleet.fail(429, "Откройте новый сервисный сеанс")
        if await db.router_support_commands.find_one({"agent_id": row["agent_id"], "status": {"$in": ["queued", "leased"]}, "expires_at": {"$gt": now.isoformat()}}, session=session):
            fleet.fail(409, "Дождитесь завершения предыдущей команды")
        # Serialize command submission across concurrent sessions for one router.
        gate = await db.router_fleet_agents.update_one({"id": row["agent_id"], "status": "active", "token_expires_at": {"$gt": now.isoformat()}}, {"$inc": {"support_generation": 1}}, session=session)
        if not gate.matched_count:
            fleet.fail(409, "Агент управления недоступен")
        command = {"id": cid, "session_id": session_id, "agent_id": row["agent_id"], "router_id": router_id,
                   "command": data.command, "created_at": now.isoformat(), "status": "queued",
                   "expires_at": min(row["expires_at"], (now + timedelta(seconds=90)).isoformat()), "purge_at": now + timedelta(days=7)}
        await db.router_support_commands.insert_one(command, session=session)
        await fleet.audit(db, admin, "support_command_queued", router_id, {"session_id": session_id, "command_id": cid, "command_sha256": fleet.digest(data.command)}, session)
        return command
    try:
        row = await fleet.transaction(db, operation)
    except DuplicateKeyError:
        await current_session(db, session_id, admin)
        row = await db.router_support_commands.find_one({"id": cid, "session_id": session_id, "router_id": router_id, "command": data.command})
        if not row:
            fleet.fail(409, "Ключ команды уже использован")
    return public_command(row)


async def claim_command(db, agent):
    if agent.get("kind") != "router" or CAPABILITY not in agent.get("capabilities", []):
        return {"command": None}
    now = fleet.utcnow()
    async def operation(session):
        gate = await db.router_fleet_agents.update_one({"id": agent["id"], "status": "active", "token_hash": agent["token_hash"], "token_expires_at": {"$gt": now.isoformat()}}, {"$inc": {"support_generation": 1}}, session=session)
        if not gate.matched_count:
            fleet.fail(401, "Агент отозван")
        row = await db.router_support_commands.find_one({"agent_id": agent["id"], "status": "queued", "expires_at": {"$gt": now.isoformat()}}, session=session)
        if not row:
            return {"command": None}
        try:
            service = await current_session(db, row["session_id"], session=session, gate=True)
        except fleet.HTTPException:
            await db.router_support_commands.update_one({"id": row["id"]}, {"$set": {"status": "cancelled"}}, session=session)
            return {"command": None}
        if service["agent_id"] != agent["id"] or service["router_id"] != agent["router_id"]:
            fleet.fail(409, "Сеанс привязан к другому агенту")
        if await db.router_support_commands.find_one({"agent_id": agent["id"], "status": "leased", "expires_at": {"$gt": now.isoformat()}}, session=session):
            return {"command": None}
        import secrets
        token = "tvfl_" + secrets.token_urlsafe(32)
        expires = min(service["expires_at"], (now + timedelta(seconds=25)).isoformat())
        await db.router_support_commands.update_one({"id": row["id"], "status": "queued"}, {"$set": {"status": "leased", "lease_hash": fleet.digest(token), "expires_at": expires}}, session=session)
        await fleet.audit(db, agent, "support_command_claimed", agent["router_id"], {"command_id": row["id"], "session_id": row["session_id"]}, session)
        return {"command": {"id": row["id"], "session_id": row["session_id"], "router_id": row["router_id"], "command": row["command"], "expires_at": expires, "lease_token": token, "timeout_seconds": 15}}
    return await fleet.transaction(db, operation)


async def report_command(db, agent, command_id, body):
    data = CommandResult.model_validate(body)
    now = fleet.utcnow().isoformat()
    async def operation(session):
        live = await db.router_fleet_agents.find_one({"id": agent["id"], "status": "active", "token_hash": agent["token_hash"], "token_expires_at": {"$gt": now}}, session=session)
        if not live:
            fleet.fail(401, "Агент отозван")
        row = await db.router_support_commands.find_one({"id": command_id, "agent_id": agent["id"], "lease_hash": fleet.digest(data.lease_token)}, session=session)
        if not row or row["status"] not in ("leased", "finished") or row["expires_at"] <= now:
            fleet.fail(409, "Команда истекла или не принадлежит агенту")
        value = data.model_dump(exclude={"lease_token"})
        if row["status"] == "finished":
            if any(row.get(k) != v for k, v in value.items()):
                fleet.fail(409, "Результат команды уже принят")
            return {"accepted": True}
        await db.router_support_commands.update_one({"id": row["id"], "status": "leased"}, {"$set": {**value, "status": "finished", "finished_at": now}}, session=session)
        await fleet.audit(db, agent, "support_command_finished", agent["router_id"], {"command_id": command_id, "exit_code": data.exit_code, "timed_out": data.timed_out}, session)
        return {"accepted": True}
    return await fleet.transaction(db, operation)
