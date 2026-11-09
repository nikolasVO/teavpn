#!/usr/bin/env python3
"""Root-only conversion of the exact existing pilot to explicit lifetime MAX.

No customer, administrator, purchase or new VPN identity is created. Existing
router credentials remain valid. Only the pinned expired test grant/profile
and one new operator grant are changed; root-private snapshots retain history.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from datetime import datetime, timezone
import uuid

from bson import json_util
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError

OPERATOR = Path("/etc/teavpn/mongo-operator.json")
BACKUPS = Path("/var/backups/teavpn/pilot-lifetime")
LOCK = Path("/run/lock/teavpn-pilot-lifetime.lock")
CONTROLLER = "/usr/local/sbin/teavpn-xray-control"
EMAIL = "nik@tea.vpn"
USER = "c086ed64-32ff-4dc6-bd97-9c3e1e5ba1cd"
CLIENT = "router-test-client-6b9e9acce5f44106abd80b5d1e60229b"
DEVICE = "eecdf0a2-eb28-46af-a36d-381d5b7488e7"
TEST_GRANT = "router-test-e6858ee816274cf68c8472db11aac122"
OLD_EXPIRY = "2026-11-06T22:11:28.199211+00:00"
ACTOR_TG = "406251080"
ACTOR = "f06c14ce-c5b1-4645-a46c-8fa471cd3905"
SOURCE = "root_pilot_lifetime"
OPERATION = "pilot-lifetime:" + TEST_GRANT
RETIRED_PURPOSE = "router_firmware_test_superseded"


def now_utc():
    return datetime.now(timezone.utc)


def timestamp(value):
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.tzinfo is None:
            raise ValueError()
        return result
    except (ValueError, TypeError, AttributeError):
        raise ValueError("Pinned authorization timestamp is invalid") from None


def reason_value(value):
    if (not isinstance(value, str) or value != value.strip() or not 3 <= len(value) <= 256
            or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise ValueError("An explicit printable owner-authorized audit reason is required")
    return value


def transaction(db, operation):
    with db.client.start_session() as session:
        return session.with_transaction(operation)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fingerprint(client, device):
    # Traffic and last-seen timestamps may advance during node sync. Credentials,
    # ownership and the exact physical binding must remain unchanged.
    parts = [{k: client.get(k) for k in ("id", "uuid", "sub_token", "user_id", "ownership",
             "operator_grant_id", "expires_at", "traffic_limit_gb")},
             {k: device.get(k) for k in ("id", "user_id", "xray_client_id", "status",
             "token_hash", "token_expires_at", "active_client_key", "fleet_agent_id", "fleet_router_id")}]
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def scope(db, session=None):
    user = db.users.find_one({"id": USER}, session=session)
    actor = db.admins.find_one({"id": ACTOR}, session=session)
    client = db.xray_clients.find_one({"id": CLIENT}, session=session)
    device = db.router_devices.find_one({"id": DEVICE}, session=session)
    old = db.router_test_grants.find_one({"id": TEST_GRANT}, session=session)
    require(user and user.get("email") == EMAIL and user.get("status") == "active", "Exact active pilot customer is required")
    require(actor and actor.get("telegram_id") == ACTOR_TG and actor.get("status") == "active"
            and actor.get("role") == "superadmin", "Exact active owner operator is required")
    require(client and client.get("user_id") == USER and not client.get("order_id") and not client.get("is_service"),
            "Exact pilot VPN identity is required")
    try:
        require(str(uuid.UUID(client["uuid"])) == client["uuid"], "Pilot VPN credential is invalid")
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ValueError("Pilot VPN credential is invalid") from None
    require(isinstance(client.get("sub_token"), str) and 32 <= len(client["sub_token"]) <= 4096,
            "Pilot subscription credential is invalid")
    require(device and device.get("user_id") == USER and device.get("xray_client_id") == CLIENT
            and device.get("status") == "active" and device.get("active_client_key") == CLIENT
            and device.get("owner_type") in (None, "user") and isinstance(device.get("token_hash"), str)
            and bool(device["token_hash"]) and timestamp(device.get("token_expires_at")) > now_utc(),
            "Exact existing active pilot binding is required; this utility never re-pairs a router")
    others = list(db.router_devices.find({"xray_client_id": CLIENT,
                   "status": {"$in": ["active", "pending"]}}, session=session).limit(3))
    require(len(others) == 1 and others[0].get("id") == DEVICE, "Another live binding requires operator review")
    require(old and old.get("user_id") == USER and old.get("xray_client_id") == CLIENT
            and old.get("expires_at") == OLD_EXPIRY and timestamp(OLD_EXPIRY) <= now_utc(),
            "Exact expired pilot test authorization is required")
    return user, actor, client, device, old


def validate_converted(grant, client, device, old, reason):
    require(grant and grant.get("operation_key") == OPERATION and grant.get("created_by") == SOURCE
            and grant.get("user_id") == USER and grant.get("xray_client_id") == CLIENT
            and grant.get("device_id") == DEVICE and grant.get("issued_by") == ACTOR
            and grant.get("subscription") == "max_forever" and grant.get("expires_at") is None
            and grant.get("purpose") == "router_customer_provisioning" and grant.get("reason") == reason
            and grant.get("source_test_grant_id") == TEST_GRANT
            and grant.get("status") in ("provisioning", "active"), "Existing pilot lifetime operation differs or was revoked")
    require(client.get("ownership") == "router_operator" and client.get("operator_grant_id") == grant["id"]
            and not client.get("router_test_grant_id") and client.get("expires_at") is None
            and client.get("traffic_limit_gb") is None and client.get("status") == grant["status"],
            "Converted pilot profile changed")
    require(old.get("status") == "superseded" and old.get("purpose") == RETIRED_PURPOSE
            and old.get("original_purpose") == "router_firmware_test"
            and old.get("superseded_by_operator_grant_id") == grant["id"]
            and not any(key in old for key in ("active_user_key", "purge_at", "node_cleanup_pending")),
            "Retired pilot grant is not isolated from old cleanup")
    require(grant.get("identity_fingerprint") == fingerprint(client, device), "Pilot credentials or binding changed")
    created = timestamp(grant.get("created_at"))
    require(created <= now_utc(), "Lifetime grant creation time is invalid")


def audit(db, action, grant, reason, session):
    db.router_fleet_audit.insert_one({"id": str(uuid.uuid4()), "at": now_utc().isoformat(),
        "actor_id": ACTOR, "actor_type": "root_operator", "action": action, "router_id": None,
        "details": {"user_id": USER, "device_id": DEVICE, "xray_client_id": CLIENT,
                    "grant_id": grant["id"], "source_test_grant_id": TEST_GRANT,
                    "source": SOURCE, "reason": reason, "creates_payment": False}}, session=session)


def public_result(grant, nodes=()):
    return {"email": EMAIL, "user_id": USER, "device_id": DEVICE, "xray_client_id": CLIENT,
            "grant_id": grant["id"], "source_test_grant_id": TEST_GRANT, "status": grant["status"],
            "subscription": "max_forever", "expires_at": None, "traffic_limit_gb": None,
            "existing_credentials_preserved": True, "re_pair_required": False,
            "creates_customer": False, "creates_payment": False, "ready_nodes": list(nodes),
            "retryable": grant["status"] == "provisioning", "source": SOURCE}


def node_sync():
    result = subprocess.run([CONTROLLER, "sync"], capture_output=True, text=True, timeout=420)
    if result.returncode:
        raise RuntimeError("Node readiness is pending")
    try:
        nodes = json.loads(result.stdout)
    except (ValueError, TypeError):
        raise RuntimeError("Node readiness is pending") from None
    return nodes


def grant_lifetime(db, reason, *, actor_telegram_id, actor_admin_id, synchronize=node_sync):
    reason = reason_value(reason)
    require(actor_telegram_id == ACTOR_TG and actor_admin_id == ACTOR, "Only the explicitly pinned owner operator may authorize this pilot")
    # Fail before creating indexes or modifying documents.
    scope(db)

    def prepare(session):
        user, actor, client, device, old = scope(db, session)
        prior = db.router_operator_grants.find_one({"operation_key": OPERATION}, session=session)
        if prior:
            validate_converted(prior, client, device, old, reason)
            return prior
        require(old.get("purpose") == "router_firmware_test" and old.get("status") in ("active", "expired")
                and client.get("ownership") == "router_test" and client.get("router_test_grant_id") == TEST_GRANT
                and not client.get("operator_grant_id") and client.get("status") == "expired"
                and client.get("expires_at") == OLD_EXPIRY and client.get("traffic_limit_gb") == 10,
                "Only the exact expired bounded pilot test can be converted")
        require(not db.router_operator_grants.find_one({"xray_client_id": CLIENT}, session=session),
                "Pilot already has another operator grant")
        at = now_utc().isoformat()
        grant = {"id": str(uuid.uuid4()), "operation_key": OPERATION, "user_id": USER,
                 "email": EMAIL, "xray_client_id": CLIENT, "device_id": DEVICE,
                 "subscription": "max_forever", "purpose": "router_customer_provisioning",
                 "created_by": SOURCE, "created_at": at, "issued_by": ACTOR, "reason": reason,
                 "source_test_grant_id": TEST_GRANT, "expires_at": None, "status": "provisioning"}
        changed = db.xray_clients.update_one({"id": CLIENT, "user_id": USER, "ownership": "router_test",
                    "router_test_grant_id": TEST_GRANT, "status": "expired", "expires_at": OLD_EXPIRY},
                    {"$set": {"ownership": "router_operator", "operator_grant_id": grant["id"],
                              "status": "provisioning", "expires_at": None, "traffic_limit_gb": None,
                              "migrated_from_router_test_grant_id": TEST_GRANT},
                     "$unset": {"router_test_grant_id": ""}}, session=session)
        require(changed.modified_count == 1, "Pilot profile changed before conversion")
        retired = db.router_test_grants.update_one({"id": TEST_GRANT, "purpose": "router_firmware_test",
                    "status": old["status"], "user_id": USER, "xray_client_id": CLIENT, "expires_at": OLD_EXPIRY},
                    {"$set": {"status": "superseded", "purpose": RETIRED_PURPOSE,
                              "original_purpose": "router_firmware_test", "superseded_at": at,
                              "superseded_by_operator_grant_id": grant["id"]},
                     "$unset": {"active_user_key": "", "purge_at": "", "node_cleanup_pending": ""}}, session=session)
        require(retired.modified_count == 1, "Pilot test authorization changed before retirement")
        migrated = db.xray_clients.find_one({"id": CLIENT}, session=session)
        grant["identity_fingerprint"] = fingerprint(migrated, device)
        db.router_operator_grants.insert_one(grant, session=session)
        audit(db, "pilot.lifetime_prepared", grant, reason, session)
        return grant

    # API startup already maintains these unique constraints. Reassert only
    # this grant collection's constraints, after scope validation.
    for field in ("id", "operation_key", "xray_client_id"):
        db.router_operator_grants.create_index(field, unique=True)
    try:
        grant = transaction(db, prepare)
    except DuplicateKeyError:
        raise ValueError("Pilot lifetime operation already exists; retry after review") from None
    if grant["status"] == "active":
        return public_result(grant, grant.get("ready_nodes", []))
    try:
        nodes = synchronize()
        if (not isinstance(nodes, dict) or not nodes
                or any(not isinstance(v, dict) or v.get("ready") is not True for v in nodes.values())):
            raise RuntimeError("Node readiness is pending")
    except Exception:
        db.router_operator_grants.update_one({"id": grant["id"], "status": "provisioning"},
                   {"$set": {"last_error": "NODE_READINESS_PENDING", "last_attempt_at": now_utc().isoformat()}})
        return public_result(grant)

    def activate(session):
        user, actor, client, device, old = scope(db, session)
        current = db.router_operator_grants.find_one({"id": grant["id"]}, session=session)
        validate_converted(current, client, device, old, reason)
        if current["status"] == "active":
            return current
        at = now_utc().isoformat()
        for collection, identity in ((db.router_operator_grants, grant["id"]), (db.xray_clients, CLIENT)):
            changed = collection.update_one({"id": identity, "status": "provisioning"},
                       {"$set": {"status": "active", "ready_at": at},
                        "$unset": {"last_error": ""}}, session=session)
            require(changed.modified_count == 1, "Pilot lifetime authorization changed before activation")
        db.router_operator_grants.update_one({"id": grant["id"]}, {"$set": {"ready_nodes": sorted(nodes)}}, session=session)
        audit(db, "pilot.lifetime_activated", current, reason, session)
        current.update(status="active", ready_nodes=sorted(nodes))
        return current
    return public_result(transaction(db, activate), sorted(nodes))


def backup_before(db):
    BACKUPS.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = BACKUPS.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid() and not info.st_mode & 0o077,
            "Pilot snapshot directory must be owner-private")
    folder = BACKUPS / (now_utc().strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8])
    folder.mkdir(mode=0o700)
    snapshot = {"at": now_utc().isoformat(), "source": SOURCE,
        "users": list(db.users.find({"id": USER})), "admins": list(db.admins.find({"id": ACTOR})),
        "xray_clients": list(db.xray_clients.find({"id": CLIENT})),
        "router_devices": list(db.router_devices.find({"id": DEVICE})),
        "router_test_grants": list(db.router_test_grants.find({"id": TEST_GRANT})),
        "router_operator_grants": list(db.router_operator_grants.find({"operation_key": OPERATION}))}
    path = folder / "before.json"
    with path.open("x", encoding="utf-8") as handle:
        path.chmod(0o600)
        handle.write(json_util.dumps(snapshot))
        handle.flush()
        os.fsync(handle.fileno())
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-pilot-email", required=True)
    parser.add_argument("--actor-telegram-id", required=True)
    parser.add_argument("--actor-admin-id", required=True)
    parser.add_argument("--reason", required=True)
    if os.geteuid() != 0:
        parser.error("Run only as root on the API host")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        require(args.confirm_pilot_email == EMAIL and args.actor_telegram_id == ACTOR_TG
                and args.actor_admin_id == ACTOR, "Explicit pilot and owner operator pins are required")
        reason = reason_value(args.reason)
        credentials = json.loads(OPERATOR.read_text())
        with LOCK.open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with MongoClient(credentials["uri"], serverSelectionTimeoutMS=10000) as client:
                db = client[credentials["database"]]
                scope(db)
                backup = backup_before(db)
                result = grant_lifetime(db, reason, actor_telegram_id=args.actor_telegram_id, actor_admin_id=args.actor_admin_id)
                result["backup_path"] = str(backup)
                path = backup.with_name("receipt.json")
                path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
                path.chmod(0o600)
        print(json.dumps(result, ensure_ascii=False))
        if result["status"] != "active":
            raise SystemExit(2)
    except Exception as error:
        message = str(error) if type(error) is ValueError else type(error).__name__
        print(json.dumps({"error": message}), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
