"""Signed, explicitly targeted TeaVPN application updates, never sysupgrade.

The API does not sign releases and accepts neither upload bodies nor download
URLs. Operators publish immutable files outside the API, then register their ID.
Management authentication is independent of VPN entitlement.
"""
import base64
import hashlib
import json
import os
import re
import stat
import uuid
from pathlib import Path, PurePosixPath
from typing import Literal, Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import HTTPException
from pydantic import Field, field_validator
from pymongo.errors import DuplicateKeyError

from services import router_fleet as fleet

CAPABILITY = "runtime_update_v1"
BOARD = "xiaomi,mi-router-ax3000t"
OPENWRT = "25.12.6"
MAX_FILES = 64
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_TOTAL_BYTES = 8 * 1024 * 1024
MAX_MANIFEST_BYTES = 65536
# The local installer is bounded to 900 seconds. Do not release an assignment
# during a possible live installation immediately at manifest expiry.
EXPIRED_ASSIGNMENT_GRACE = 1200
ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$"
STATES = {"pending", "offered", "downloading", "verified", "installing", "awaiting_health", "healthy", "rolled_back", "failed", "deferred", "cancelled"}
TERMINAL = {"healthy", "rolled_back", "failed", "cancelled"}
TRANSITIONS = {
    "pending": {"offered"},
    "offered": {"downloading", "verified", "installing", "awaiting_health", "healthy", "rolled_back", "failed", "deferred"},
    # Reports describe the latest durable local state. Intermediate reports can
    # be lost during WAN/power failure, so forward jumps remain valid.
    "downloading": {"verified", "installing", "awaiting_health", "healthy", "rolled_back", "failed", "deferred"},
    "verified": {"installing", "awaiting_health", "healthy", "rolled_back", "failed", "deferred"},
    "installing": {"awaiting_health", "healthy", "rolled_back", "failed"},
    "awaiting_health": {"healthy", "rolled_back", "failed"},
    "deferred": {"offered", "downloading", "verified", "installing", "awaiting_health", "healthy", "rolled_back", "failed"},
    "healthy": set(), "rolled_back": set(), "failed": set(), "cancelled": set(),
}
RUNTIME_FILES = {"api.py", "cgi.py", "controller.uc", "core.py", "devices.py", "engine.py", "firewall-hook", "fleet_agent.py", "fleet-controller.uc", "service_console.py",
                 "luci_bridge.py", "networking.py", "portal.py", "portal-api.uc", "read-api.uc", "state.uc", "worker.py", "xray-gate.uc", "xray-launch"}


class RegisterInput(fleet.StrictModel):
    release_id: str = Field(pattern=ID_PATTERN)


class CampaignInput(fleet.StrictModel):
    release_id: str = Field(pattern=ID_PATTERN)
    router_ids: list[str] = Field(min_length=1, max_length=100)
    channel: Literal["pilot", "stable"] = "pilot"
    idempotency_key: str = Field(min_length=8, max_length=96, pattern=ID_PATTERN)
    pause_after_failures: int = Field(default=1, ge=1, le=100)

    @field_validator("router_ids")
    @classmethod
    def identifiers(cls, values):
        if any(not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) for value in values):
            raise ValueError("Invalid router identifier")
        return list(dict.fromkeys(values))


class ReportInput(fleet.StrictModel):
    campaign_id: str = Field(pattern=ID_PATTERN)
    release_id: str = Field(pattern=ID_PATTERN)
    state: Literal["downloading", "verified", "installing", "awaiting_health", "healthy", "rolled_back", "failed", "deferred"]
    error_code: Optional[str] = Field(default=None, max_length=64, pattern=r"^[A-Z][A-Z0-9_]*$")
    installed_sequence: Optional[int] = Field(default=None, ge=0, le=2147483647)


class ManifestFile(fleet.StrictModel):
    path: str = Field(min_length=1, max_length=160)
    size: int = Field(ge=1, le=MAX_FILE_BYTES)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    mode: Literal[420, 493]


class Manifest(fleet.StrictModel):
    format: Literal[1]
    kind: Literal["teavpn-runtime"]
    release_id: str = Field(pattern=ID_PATTERN)
    sequence: int = Field(ge=1, le=2147483647)
    version: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")
    board: Literal["xiaomi,mi-router-ax3000t"]
    openwrt: Literal["25.12.6"]
    created_at: int = Field(ge=1)
    expires_at: int = Field(ge=1)
    min_updater: Literal[1]
    key_id: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    files: list[ManifestFile] = Field(min_length=1, max_length=MAX_FILES)
    total_bytes: int = Field(ge=1, le=MAX_TOTAL_BYTES)

    @field_validator("format", "min_updater", mode="before")
    @classmethod
    def integer_literal(cls, value):
        if type(value) is not int:
            raise ValueError("Expected integer literal")
        return value


def release_root():
    # /var/lib/teavpn is a root-only operational workspace on the production
    # host. Keep public signed artifacts separate; never loosen that parent.
    return Path(os.environ.get("TEAVPN_OTA_RELEASE_DIR", "/var/lib/teavpn-ota/releases"))


def key_root():
    return Path(os.environ.get("TEAVPN_OTA_KEY_DIR", "/etc/teavpn/ota-keys"))


def allowed_path(value):
    """Only application code/assets; no settings, bootstrap, updater or keys."""
    path = PurePosixPath(value)
    if str(path) != value or path.is_absolute() or any(part in (".", "..") for part in path.parts):
        return False
    if len(value) > 160 or not re.fullmatch(r"[A-Za-z0-9_./-]+", value) or any(part.startswith(".") for part in path.parts):
        return False
    if value in {"usr/sbin/teavpnd", "usr/share/teavpn/native.json"}:
        return True
    if path.parent == PurePosixPath("usr/lib/teavpn"):
        return path.name in RUNTIME_FILES
    if len(path.parts) >= 3 and path.parts[:2] == ("www", "teavpn"):
        return path.suffix in (".html", ".css", ".js", ".json", ".svg", ".png", ".jpg", ".webp", ".woff", ".woff2", ".ico")
    return value == "www/teavpn-portal/index.html"


def bounded_file(root, relative, maximum):
    """Reject symlinks and non-regular files at every artifact component."""
    current = root
    for component in ("", *PurePosixPath(relative).parts):
        current = current / component
        try:
            metadata = current.lstat()
        except OSError:
            fleet.fail(409, "Файлы подписанного релиза недоступны")
        if stat.S_ISLNK(metadata.st_mode):
            fleet.fail(409, "Символические ссылки в OTA запрещены")
    if not stat.S_ISREG(metadata.st_mode) or not 0 < metadata.st_size <= maximum:
        fleet.fail(409, "Неподдерживаемый файл OTA")
    try:
        with current.open("rb") as stream:
            content = stream.read(maximum + 1)
    except OSError:
        fleet.fail(409, "Файлы подписанного релиза недоступны")
    if not 0 < len(content) <= maximum:
        fleet.fail(409, "Превышен размер файла OTA")
    return current, content


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate manifest key")
        result[key] = value
    return result


def usign_record(content, length):
    try:
        lines = content.decode("ascii").strip().splitlines()
        if len(lines) != 2 or not lines[0].startswith("untrusted comment: "):
            raise ValueError("Invalid usign record")
        data = base64.b64decode(lines[1], validate=True)
        if len(data) != length or data[:2] != b"Ed":
            raise ValueError("Invalid usign Ed25519 record")
        return data
    except (ValueError, UnicodeError):
        fleet.fail(409, "Некорректная подпись OTA")


def inspect_release(release_id, verify_payload=True):
    if not re.fullmatch(ID_PATTERN, release_id):
        fleet.fail(400, "Некорректный идентификатор релиза")
    root = release_root()
    _, raw = bounded_file(root, f"{release_id}/manifest.json", MAX_MANIFEST_BYTES)
    _, signature = bounded_file(root, f"{release_id}/manifest.sig", 4096)
    try:
        manifest = Manifest.model_validate(json.loads(raw, object_pairs_hook=unique_object))
    except (ValueError, UnicodeError):
        fleet.fail(409, "Некорректный манифест OTA")
    now = int(fleet.utcnow().timestamp())
    if manifest.release_id != release_id or manifest.created_at > now + 300 or manifest.expires_at <= now or manifest.expires_at <= manifest.created_at:
        fleet.fail(409, "Релиз OTA истёк или ещё не действует")
    paths = [item.path for item in manifest.files]
    if len(set(paths)) != len(paths) or not all(allowed_path(path) for path in paths) or sum(item.size for item in manifest.files) != manifest.total_bytes:
        fleet.fail(409, "Релиз содержит запрещённые пути или размеры")
    if ("usr/sbin/teavpnd" in paths) != ("usr/share/teavpn/native.json" in paths):
        fleet.fail(409, "Нативный сервис и его метаданные должны обновляться вместе")
    if any((item.path.startswith("www/") or item.path == "usr/share/teavpn/native.json") and item.mode != 420
           or item.path == "usr/sbin/teavpnd" and item.mode != 493 for item in manifest.files):
        fleet.fail(409, "Некорректные права файлов OTA")
    _, public_key = bounded_file(key_root(), manifest.key_id + ".pub", 4096)
    key_record = usign_record(public_key, 42)
    signature_record = usign_record(signature, 74)
    if key_record[2:10] != signature_record[2:10]:
        fleet.fail(409, "Ключ подписи OTA не совпадает")
    try:
        Ed25519PublicKey.from_public_bytes(key_record[10:]).verify(signature_record[10:], raw)
    except (InvalidSignature, ValueError):
        fleet.fail(409, "Подпись OTA не прошла проверку")
    if verify_payload:
        for item in manifest.files:
            _, content = bounded_file(root, f"{release_id}/payload/{item.path}", MAX_FILE_BYTES)
            if len(content) != item.size or hashlib.sha256(content).hexdigest() != item.sha256:
                fleet.fail(409, "Целостность файлов OTA нарушена")
    return manifest, {"manifest": base64.b64encode(raw).decode(), "signature": base64.b64encode(signature).decode()}, hashlib.sha256(raw).hexdigest()


async def ensure_indexes(db):
    await db.router_ota_releases.create_index("id", unique=True)
    await db.router_ota_releases.create_index("sequence", unique=True)
    await db.router_ota_campaigns.create_index("id", unique=True)
    await db.router_ota_campaigns.create_index("request_key", unique=True)
    await db.router_ota_assignments.create_index("id", unique=True)
    await db.router_ota_assignments.create_index([("router_id", 1), ("created_at", -1)])
    await db.router_ota_assignments.create_index([("campaign_id", 1), ("state", 1)])


def public_release(row):
    return {key: row.get(key) for key in ("id", "sequence", "version", "board", "openwrt", "created_at", "expires_at", "registered_at", "total_bytes", "file_count", "manifest_sha256")}


async def register_release(db, admin, body):
    fleet.require_write(admin)
    data = RegisterInput.model_validate(body)
    manifest, envelope, checksum = inspect_release(data.release_id)
    existing = await db.router_ota_releases.find_one({"id": data.release_id})
    if existing:
        if existing["manifest_sha256"] != checksum or existing["envelope"] != envelope:
            fleet.fail(409, "Опубликованный релиз неизменяем; создайте новый идентификатор")
        return {"release": public_release(existing), "created": False}
    row = {"id": data.release_id, **manifest.model_dump(exclude={"files", "release_id", "format", "kind", "min_updater", "key_id"}),
           "file_count": len(manifest.files), "envelope": envelope, "manifest_sha256": checksum, "registered_at": fleet.utcnow().isoformat()}
    async def operation(session):
        await db.router_ota_releases.insert_one(row, session=session)
        await fleet.audit(db, admin, "ota_release_registered", details={"release_id": data.release_id, "sequence": manifest.sequence}, session=session)
    try:
        await fleet.transaction(db, operation)
    except DuplicateKeyError:
        fleet.fail(409, "Идентификатор или порядковый номер релиза уже используется")
    return {"release": public_release(row), "created": True}


async def list_releases(db):
    rows = await db.router_ota_releases.find({}).sort("sequence", -1).limit(100).to_list(100)
    return {"releases": [public_release(row) for row in rows], "runtime_update": True, "firmware_update": False}


async def registered_manifest(db, release_id):
    row = await db.router_ota_releases.find_one({"id": release_id})
    if not row:
        fleet.fail(404, "Релиз OTA не зарегистрирован")
    manifest, envelope, checksum = inspect_release(release_id, verify_payload=False)
    if checksum != row["manifest_sha256"] or envelope != row["envelope"]:
        fleet.fail(409, "Опубликованный релиз был изменён")
    return row, manifest, envelope


def public_assignment(row):
    return {key: row.get(key) for key in ("router_id", "release_id", "campaign_id", "state", "error_code", "created_at", "updated_at", "installed_sequence") if key in row}


async def public_campaign(db, row):
    targets = await db.router_ota_assignments.find({"campaign_id": row["id"]}).to_list(100)
    counts = {state: sum(item["state"] == state for item in targets) for state in sorted(STATES)}
    return {**{key: row.get(key) for key in ("id", "release_id", "channel", "status", "pause_after_failures", "created_at", "paused_at", "pause_reason") if key in row},
            "counts": counts, "targets": [public_assignment(item) for item in targets]}


async def expire_assignments(db, actor, router_id, session):
    """Release stale reservations after signed expiry plus installer grace.

    Callers hold the inventory document write fence in the same transaction.
    Paused/offline assignments must also expire so a newer release can be
    explicitly assigned without re-enrollment or destructive automatic retries.
    Terminal history is retained unchanged.
    """
    now = fleet.utcnow()
    rows = await db.router_ota_assignments.find({"router_id": router_id, "state": {"$nin": list(TERMINAL)}}, session=session).to_list(100)
    for assignment in rows:
        release = await db.router_ota_releases.find_one({"id": assignment["release_id"]}, session=session)
        if not release or release["expires_at"] + EXPIRED_ASSIGNMENT_GRACE > now.timestamp():
            continue
        changed = await db.router_ota_assignments.update_one({"id": assignment["id"], "state": assignment["state"]},
            {"$set": {"state": "cancelled", "error_code": "RELEASE_EXPIRED", "updated_at": now.isoformat()}}, session=session)
        if changed.modified_count:
            await fleet.audit(db, actor, "ota_assignment_expired", router_id,
                {"campaign_id": assignment["campaign_id"], "release_id": assignment["release_id"]}, session=session)


async def create_campaign(db, admin, body):
    fleet.require_write(admin)
    data = CampaignInput.model_validate(body)
    _, manifest, _ = await registered_manifest(db, data.release_id)
    request_key = fleet.digest((admin.get("sub") or admin.get("id") or "admin") + ":" + data.idempotency_key)
    fingerprint = fleet.digest(fleet.canonical(data.model_dump(exclude={"idempotency_key"})))
    now = fleet.utcnow().isoformat()
    row = {"id": str(uuid.uuid4()), "release_id": data.release_id, "channel": data.channel, "status": "active",
           "pause_after_failures": data.pause_after_failures, "created_at": now, "request_key": request_key, "request_fingerprint": fingerprint}
    async def operation(session):
        existing = await db.router_ota_campaigns.find_one({"request_key": request_key}, session=session)
        if existing:
            if existing["request_fingerprint"] != fingerprint:
                fleet.fail(409, "Ключ повтора использован для другой кампании")
            return existing
        for router_id in data.router_ids:
            router = await db.router_fleet.find_one({"id": router_id}, session=session)
            if not router:
                fleet.fail(404, "Один из выбранных роутеров не найден")
            if router.get("board_name") and router["board_name"] != manifest.board:
                fleet.fail(409, "Релиз несовместим с выбранным роутером")
            # Different campaigns must write the same inventory document. Mongo
            # retries one transaction on conflict; its next read sees the winner.
            await db.router_fleet.update_one({"id": router_id}, {"$inc": {"ota_generation": 1}}, session=session)
            await expire_assignments(db, admin, router_id, session)
            pending = await db.router_ota_assignments.find({"router_id": router_id, "state": {"$nin": list(TERMINAL)}}, session=session).to_list(100)
            for assignment in pending:
                campaign = await db.router_ota_campaigns.find_one({"id": assignment["campaign_id"]}, session=session)
                if not campaign or campaign["status"] == "active" or assignment["state"] != "pending":
                    fleet.fail(409, "Роутер уже участвует в незавершённой кампании")
                await db.router_ota_assignments.update_one({"id": assignment["id"], "state": "pending"},
                    {"$set": {"state": "cancelled", "updated_at": now}}, session=session)
            await db.router_ota_assignments.insert_one({"id": row["id"] + ":" + router_id, "campaign_id": row["id"],
                "router_id": router_id, "release_id": data.release_id, "state": "pending", "created_at": now, "updated_at": now}, session=session)
        await db.router_ota_campaigns.insert_one(row, session=session)
        await fleet.audit(db, admin, "ota_campaign_created", details={"campaign_id": row["id"], "release_id": data.release_id,
                          "target_count": len(data.router_ids), "channel": data.channel}, session=session)
        return row
    try:
        result = await fleet.transaction(db, operation)
    except DuplicateKeyError:
        fleet.fail(409, "Кампания уже создаётся; повторите запрос с прежним ключом")
    return {"campaign": await public_campaign(db, result)}


async def list_campaigns(db):
    rows = await db.router_ota_campaigns.find({}).sort("created_at", -1).limit(100).to_list(100)
    return {"campaigns": [await public_campaign(db, row) for row in rows]}


async def pause_campaign(db, admin, campaign_id):
    fleet.require_write(admin)
    async def operation(session):
        row = await db.router_ota_campaigns.find_one({"id": campaign_id}, session=session)
        if not row:
            fleet.fail(404, "Кампания не найдена")
        if row["status"] == "active":
            await db.router_ota_campaigns.update_one({"id": campaign_id, "status": "active"}, {"$set": {"status": "paused", "paused_at": fleet.utcnow().isoformat(), "pause_reason": "operator"}}, session=session)
            await fleet.audit(db, admin, "ota_campaign_paused", details={"campaign_id": campaign_id}, session=session)
    await fleet.transaction(db, operation)
    return {"campaign": await public_campaign(db, await db.router_ota_campaigns.find_one({"id": campaign_id}))}


def require_router(agent):
    if agent.get("kind") != "router" or not agent.get("router_id"):
        fleet.fail(403, "Обновление доступно только агенту роутера")


async def offer(db, agent):
    require_router(agent)
    async def operation(session):
        current = await db.router_fleet_agents.find_one({"id": agent["id"], "status": "active", "token_expires_at": {"$gt": fleet.utcnow().isoformat()}}, session=session)
        if not current or CAPABILITY not in current.get("capabilities", []):
            return {"offer": None, "poll_after": 300}
        await db.router_fleet.update_one({"id": agent["router_id"]}, {"$inc": {"ota_generation": 1}}, session=session)
        await expire_assignments(db, agent, agent["router_id"], session)
        targets = await db.router_ota_assignments.find({"router_id": agent["router_id"], "state": {"$nin": list(TERMINAL)}}, session=session).sort("created_at", -1).to_list(100)
        for target in targets:
            release = await db.router_ota_releases.find_one({"id": target["release_id"]}, session=session)
            if release and release["expires_at"] <= fleet.utcnow().timestamp():
                # Keep a possible live installation reserved during its grace
                # period, but never offer an already expired signed manifest.
                continue
            campaign = await db.router_ota_campaigns.find_one({"id": target["campaign_id"], "status": "active"}, session=session)
            if not campaign:
                continue
            try:
                _, manifest, envelope = await registered_manifest(db, target["release_id"])
            except HTTPException as error:
                # Expiry may cross the second boundary during file validation.
                if error.status_code == 409 and release and release["expires_at"] <= fleet.utcnow().timestamp():
                    continue
                raise
            identity = current.get("identity", {})
            if identity.get("board_name") != manifest.board or identity.get("platform") != "openwrt":
                return {"offer": None, "poll_after": 300, "reason": "incompatible_board"}
            if manifest.sequence <= current.get("ota_sequence", 0):
                return {"offer": None, "poll_after": 300, "reason": "already_installed"}
            await db.router_ota_campaigns.update_one({"id": campaign["id"], "status": "active"}, {"$inc": {"offer_generation": 1}}, session=session)
            if target["state"] in {"pending", "deferred"}:
                await db.router_ota_assignments.update_one({"id": target["id"], "state": target["state"]}, {"$set": {"state": "offered", "updated_at": fleet.utcnow().isoformat(), "agent_id": agent["id"]}}, session=session)
            return {"offer": {"campaign_id": campaign["id"], "release_id": target["release_id"], "channel": campaign["channel"], **envelope}, "poll_after": 300}
        return {"offer": None, "poll_after": 300}
    return await fleet.transaction(db, operation)


async def authorized_release(db, agent, release_id):
    require_router(agent)
    target = await db.router_ota_assignments.find_one({"router_id": agent["router_id"], "release_id": release_id,
        "agent_id": agent["id"], "state": {"$in": ["offered", "downloading", "verified", "installing", "awaiting_health", "deferred"]}})
    if not target:
        fleet.fail(403, "Релиз не назначен этому агенту")
    # A pause stops new offers; already accepted installations may finish and
    # report their outcome. Revocation still rejects their bearer credential.
    return await registered_manifest(db, release_id)


async def manifest_envelope(db, agent, release_id):
    _, _, envelope = await authorized_release(db, agent, release_id)
    return envelope


async def payload_file(db, agent, release_id, index):
    _, manifest, _ = await authorized_release(db, agent, release_id)
    if not 0 <= index < len(manifest.files):
        fleet.fail(404, "Файл релиза не найден")
    item = manifest.files[index]
    path, content = bounded_file(release_root(), f"{release_id}/payload/{item.path}", MAX_FILE_BYTES)
    if len(content) != item.size or hashlib.sha256(content).hexdigest() != item.sha256:
        fleet.fail(409, "Целостность файла релиза нарушена")
    return path, item.sha256


async def report(db, agent, body):
    require_router(agent)
    data = ReportInput.model_validate(body)
    now = fleet.utcnow().isoformat()
    async def operation(session):
        current = await db.router_fleet_agents.find_one({"id": agent["id"], "status": "active", "token_expires_at": {"$gt": now}}, session=session)
        if not current:
            fleet.fail(401, "Ключ управления отозван или истёк")
        await db.router_fleet_agents.update_one({"id": agent["id"]}, {"$inc": {"ota_report_generation": 1}}, session=session)
        target = await db.router_ota_assignments.find_one({"campaign_id": data.campaign_id, "router_id": agent["router_id"],
            "release_id": data.release_id, "agent_id": agent["id"]}, session=session)
        if not target:
            fleet.fail(403, "Отчёт не соответствует назначению агента")
        release = await db.router_ota_releases.find_one({"id": data.release_id}, session=session)
        if not release:
            fleet.fail(404, "Релиз не найден")
        if data.state != target["state"] and data.state not in TRANSITIONS[target["state"]]:
            fleet.fail(409, "Недопустимый переход состояния OTA")
        if data.state == "healthy" and data.installed_sequence != release["sequence"]:
            fleet.fail(409, "Версия установленного релиза не подтверждена")
        updates = {"state": data.state, "updated_at": now}
        if data.error_code:
            updates["error_code"] = data.error_code
        if data.installed_sequence is not None:
            updates["installed_sequence"] = data.installed_sequence
        await db.router_ota_assignments.update_one({"id": target["id"], "state": target["state"]}, {"$set": updates}, session=session)
        if data.state == "healthy":
            if release["sequence"] > current.get("ota_sequence", 0):
                await db.router_fleet_agents.update_one({"id": agent["id"]}, {"$set": {"ota_sequence": release["sequence"], "ota_release_id": data.release_id}}, session=session)
        campaign = await db.router_ota_campaigns.find_one({"id": data.campaign_id}, session=session)
        if campaign:
            # Serialize reports before counting failures; otherwise concurrent
            # failures could each see a count below the pause threshold.
            await db.router_ota_campaigns.update_one({"id": campaign["id"]}, {"$inc": {"report_generation": 1}}, session=session)
        failures = await db.router_ota_assignments.count_documents({"campaign_id": data.campaign_id, "state": {"$in": ["failed", "rolled_back"]}}, session=session)
        if campaign and campaign["status"] == "active" and failures >= campaign["pause_after_failures"]:
            await db.router_ota_campaigns.update_one({"id": campaign["id"], "status": "active"}, {"$set": {"status": "paused", "paused_at": now, "pause_reason": "failure_threshold"}}, session=session)
            await fleet.audit(db, agent, "ota_campaign_auto_paused", details={"campaign_id": campaign["id"], "failures": failures}, session=session)
        if data.state != target["state"]:
            await fleet.audit(db, agent, "ota_state_reported", agent["router_id"], {"campaign_id": data.campaign_id, "release_id": data.release_id, "state": data.state,
                              **({"error_code": data.error_code} if data.error_code else {})}, session=session)
    await fleet.transaction(db, operation)
    return {"accepted": True, "poll_after": 300}
