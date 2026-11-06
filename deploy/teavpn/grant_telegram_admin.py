#!/usr/bin/env python3
"""Root-only Telegram administrator and explicit lifetime VPN grant.

The numeric ID selects an account to provision; it never authenticates a client.
Telegram login must still verify the bot signature and owner consent. This tool
creates no purchase, payment, wallet credit, message or invitation. New VPN
credentials stay in MongoDB and a root-private backup, never in its receipt.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from datetime import datetime, timezone
import uuid

from bson import json_util
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError

OPERATOR = Path("/etc/teavpn/mongo-operator.json")
BACKUPS = Path("/var/backups/teavpn/telegram-admin")
LOCK = Path("/run/lock/teavpn-telegram-admin.lock")
CONTROLLER = "/usr/local/sbin/teavpn-xray-control"
CREATOR = "root_telegram_admin"
PURPOSE = "router_customer_provisioning"
PLAN_NAME = "Администратор · безлимит"


def now_utc():
    return datetime.now(timezone.utc)


def telegram_id_value(value):
    if (isinstance(value, bool) or not isinstance(value, (str, int))
            or not str(value).isascii() or not str(value).isdigit()
            or str(value).startswith("0") or not 0 < int(value) < 2 ** 52):
        raise ValueError("A canonical positive Telegram user ID is required")
    return str(value)


def reason_value(value):
    if (not isinstance(value, str) or value != value.strip() or not 3 <= len(value) <= 256
            or any(ord(char) < 32 or ord(char) == 127 for char in value)):
        raise ValueError("An audit reason of 3–256 printable characters is required")
    return value


def identity_query(telegram_id):
    return {"$or": [{"telegram_id": telegram_id}, {"telegram_id": int(telegram_id)},
                    {"identity_key": "telegram:" + telegram_id}]}


def exact_identity(db, collection, telegram_id, session=None):
    records = list(db[collection].find(identity_query(telegram_id), session=session).limit(3))
    if len(records) > 1:
        raise ValueError("Ambiguous Telegram identity; no records may be merged automatically")
    record = records[0] if records else None
    if record and (not isinstance(record.get("id"), str) or not record["id"]
                   or record.get("telegram_id") != telegram_id
                   or record.get("status") != "active"):
        raise ValueError("Existing Telegram identity is inactive or requires operator review")
    return record


def ensure_unique(collection, field):
    if any(list(index["key"].items()) == [(field, 1)] and index.get("unique")
           for index in collection.list_indexes()):
        return
    condition = {"$type": "string"}
    if field == "referral_code":
        condition["$gt"] = ""
    collection.create_index(field, unique=True, name="teavpn_unique_" + field,
                            partialFilterExpression={field: condition})


def ensure_indexes(db):
    for collection, fields in (("users", ("id", "identity_key", "referral_code")),
                              ("admins", ("id", "identity_key")),
                              ("xray_clients", ("id", "uuid", "sub_token")),
                              ("router_operator_grants", ("id", "operation_key", "xray_client_id"))):
        for field in fields:
            ensure_unique(db[collection], field)


def transaction(db, operation):
    with db.client.start_session() as session:
        return session.with_transaction(operation)


def node_sync():
    result = subprocess.run([CONTROLLER, "sync"], capture_output=True, text=True, timeout=420)
    if result.returncode:
        raise RuntimeError("VPN node synchronization is pending")
    try:
        return json.loads(result.stdout)
    except (ValueError, TypeError):
        raise RuntimeError("VPN node synchronization returned an invalid result") from None


def audit(db, admin_id, action, details, session):
    db.router_fleet_audit.insert_one({"id": str(uuid.uuid4()), "at": now_utc().isoformat(),
        "actor_id": admin_id, "action": action, "router_id": None, "details": details}, session=session)


def validate_grant(grant, client, user, admin, telegram_id):
    """Only this operator's immutable, newly allocated grant can be resumed."""
    if (not grant or not client or grant.get("created_by") != CREATOR
            or grant.get("operation_key") != "telegram-admin:" + telegram_id
            or grant.get("telegram_id") != telegram_id or grant.get("purpose") != PURPOSE
            or grant.get("issued_by") != admin["id"] or grant.get("user_id") != user["id"]
            or grant.get("xray_client_id") != client.get("id") or grant.get("subscription") != "max_forever"
            or grant.get("expires_at") is not None or not grant.get("reason")
            or client.get("operator_grant_id") != grant["id"] or client.get("user_id") != user["id"]
            or client.get("ownership") != "router_operator" or client.get("order_id") or client.get("is_service")
            or client.get("expires_at") is not None or client.get("traffic_limit_gb") is not None
            or grant.get("status") not in ("active", "provisioning") or client.get("status") != grant.get("status")):
        raise ValueError("Existing administrative VPN grant changed; operator review is required")
    try:
        created = datetime.fromisoformat(grant["created_at"].replace("Z", "+00:00"))
        if not created.tzinfo or created > now_utc():
            raise ValueError()
        uuid.UUID(client["uuid"])
        if not isinstance(client.get("sub_token"), str) or len(client["sub_token"]) < 32:
            raise ValueError()
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ValueError("Existing administrative VPN identity is invalid") from None


def identity_fingerprint(grant, client):
    frozen_grant = {key: value for key, value in grant.items()
                    if key not in ("_id", "last_error", "last_attempt_at", "ready_at")}
    frozen_client = {key: client.get(key) for key in ("id", "uuid", "sub_token", "user_id", "ownership",
        "operator_grant_id", "status", "expires_at", "traffic_limit_gb", "order_id", "is_service")}
    return hashlib.sha256(json.dumps([frozen_grant, frozen_client], sort_keys=True).encode()).hexdigest()


def public_result(grant, user, admin, created, ready_nodes=()):
    return {"telegram_id": grant["telegram_id"], "user_id": user["id"], "admin_id": admin["id"],
        "role": admin["role"], "authentication": "telegram", "grant_id": grant["id"],
        "xray_client_id": grant["xray_client_id"], "status": grant["status"],
        "subscription": "max_forever", "expires_at": None, "traffic_limit_gb": None,
        "created": created, "ready_nodes": list(ready_nodes),
        "retryable": grant["status"] == "provisioning", "creates_payment": False}


def issue(db, telegram_id, reason, synchronize=node_sync):
    telegram_id, reason = telegram_id_value(telegram_id), reason_value(reason)
    # Read-only rejection precedes index creation and every account mutation.
    exact_identity(db, "users", telegram_id)
    exact_identity(db, "admins", telegram_id)
    ensure_indexes(db)
    operation_key = "telegram-admin:" + telegram_id
    created = {"user": False, "admin": False, "vpn_grant": False}

    def prepare(session):
        # Transaction callbacks can retry, so do not retain a previous attempt's flags.
        created.update(user=False, admin=False, vpn_grant=False)
        user = exact_identity(db, "users", telegram_id, session)
        admin = exact_identity(db, "admins", telegram_id, session)
        now = now_utc().isoformat()
        if not user:
            user = {"id": str(uuid.uuid4()), "identity_key": "telegram:" + telegram_id,
                "telegram_id": telegram_id, "first_name": "Администратор TeaVPN", "status": "active",
                "trust_level": "elder", "balance": 0, "balance_minor": 0, "balance_currency": "USD",
                "referral_code": secrets.token_hex(8).upper(), "invites_this_month": 0,
                "auth_methods": ["telegram"], "created_by": CREATOR, "created_by_operation": operation_key,
                "created_at": now, "subscription": {"status": "inactive", "devices_limit": 0}}
            db.users.insert_one(user, session=session)
            created["user"] = True
        if not admin:
            if db.admins.find_one({"username": "telegram_" + telegram_id}, session=session):
                raise ValueError("Administrator label already belongs to another identity")
            admin = {"id": str(uuid.uuid4()), "identity_key": "telegram:" + telegram_id,
                "telegram_id": telegram_id, "username": "telegram_" + telegram_id, "role": "superadmin",
                "status": "active", "auth_methods": ["telegram"], "created_by": CREATOR, "created_at": now}
            db.admins.insert_one(admin, session=session)
            created["admin"] = True
        elif admin.get("role") != "superadmin":
            changed = db.admins.update_one({"id": admin["id"]},
                                {"$set": {"role": "superadmin", "role_updated_at": now}}, session=session)
            if changed.modified_count != 1:
                raise ValueError("Administrator changed before role assignment")
            admin["role"] = "superadmin"
        prior = db.router_operator_grants.find_one({"operation_key": operation_key}, session=session)
        if prior:
            client = db.xray_clients.find_one({"id": prior["xray_client_id"]}, session=session)
            validate_grant(prior, client, user, admin, telegram_id)
            return prior, client, user, admin
        grant_id, client_id = str(uuid.uuid4()), str(uuid.uuid4())
        grant = {"id": grant_id, "operation_key": operation_key, "telegram_id": telegram_id,
            "user_id": user["id"], "xray_client_id": client_id, "email": user.get("email"), "subscription": "max_forever",
            "plan_name": PLAN_NAME, "purpose": PURPOSE, "issued_by": admin["id"],
            "reason": reason, "created_by": CREATOR, "created_at": now, "expires_at": None, "status": "provisioning"}
        client = {"id": client_id, "uuid": str(uuid.uuid4()), "sub_token": secrets.token_urlsafe(32),
            "user_id": user["id"], "ownership": "router_operator", "operator_grant_id": grant_id,
            "name": "Администратор TeaVPN", "status": "provisioning", "created_at": now,
            "expires_at": None, "traffic_limit_gb": None, "traffic_used_bytes": 0}
        db.router_operator_grants.insert_one(grant, session=session)
        db.xray_clients.insert_one(client, session=session)
        created["vpn_grant"] = True
        audit(db, admin["id"], "account.telegram_admin_grant_created", {"telegram_id": telegram_id,
              "user_id": user["id"], "grant_id": grant_id, "reason": reason}, session)
        return grant, client, user, admin

    try:
        grant, client, user, admin = transaction(db, prepare)
    except DuplicateKeyError:
        raise ValueError("Telegram identity or operation already exists; retry after operator review") from None
    if grant["status"] == "active":
        return public_result(grant, user, admin, created)
    fingerprint = identity_fingerprint(grant, client)
    try:
        readiness = synchronize()
        if (not isinstance(readiness, dict) or not readiness
                or any(not isinstance(value, dict) or value.get("ready") is not True for value in readiness.values())):
            raise RuntimeError("VPN nodes are not all ready")
    except Exception:
        db.router_operator_grants.update_one({"id": grant["id"], "status": "provisioning"},
            {"$set": {"last_error": "NODE_READINESS_PENDING", "last_attempt_at": now_utc().isoformat()}})
        return public_result(grant, user, admin, created)

    def activate(session):
        current_user = exact_identity(db, "users", telegram_id, session)
        current_admin = exact_identity(db, "admins", telegram_id, session)
        current_grant = db.router_operator_grants.find_one({"id": grant["id"]}, session=session)
        current_client = db.xray_clients.find_one({"id": client["id"]}, session=session)
        if (not current_user or not current_admin or current_admin.get("role") != "superadmin"
                or current_user["id"] != user["id"] or current_admin["id"] != admin["id"]):
            raise ValueError("Administrative authorization changed during node synchronization")
        validate_grant(current_grant, current_client, current_user, current_admin, telegram_id)
        if identity_fingerprint(current_grant, current_client) != fingerprint:
            raise ValueError("Administrative grant changed during node synchronization")
        now = now_utc().isoformat()
        for collection, identifier in (("router_operator_grants", grant["id"]), ("xray_clients", client["id"])):
            changed = db[collection].update_one({"id": identifier, "status": "provisioning"},
                {"$set": {"status": "active", "ready_at": now}, "$unset": {"last_error": ""}}, session=session)
            if changed.modified_count != 1:
                raise ValueError("Administrative grant changed before activation")
        # Keep an existing customer's historical subscription summary intact.
        db.users.update_one({"id": user["id"], "created_by": CREATOR, "created_by_operation": operation_key},
            {"$set": {"subscription": {"status": "active", "plan_name": PLAN_NAME, "source": "operator_grant",
                "devices_limit": 1, "started_at": grant["created_at"], "expires_at": None,
                "traffic_limit_gb": None}}}, session=session)
        audit(db, admin["id"], "account.telegram_admin_grant_activated", {"telegram_id": telegram_id,
            "user_id": user["id"], "grant_id": grant["id"], "ready_nodes": sorted(readiness)}, session)
        current_grant["status"] = "active"
        return current_grant

    active = transaction(db, activate)
    return public_result(active, user, admin, created, sorted(readiness))


def backup_before(db, telegram_id):
    """Full scoped rows can contain credentials; this file never enters Git/stdout."""
    BACKUPS.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = BACKUPS / (now_utc().strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8])
    folder.mkdir(mode=0o700)
    users = list(db.users.find(identity_query(telegram_id)))
    snapshot = {"telegram_id": telegram_id, "created_at": now_utc().isoformat(), "users": users,
        "admins": list(db.admins.find(identity_query(telegram_id))),
        "router_operator_grants": list(db.router_operator_grants.find({"operation_key": "telegram-admin:" + telegram_id})),
        "xray_clients": list(db.xray_clients.find({"user_id": {"$in": [user["id"] for user in users]}}))}
    target = folder / "before.json"
    with target.open("x", encoding="utf-8") as handle:
        target.chmod(0o600)
        handle.write(json_util.dumps(snapshot))
        handle.flush()
        os.fsync(handle.fileno())
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--telegram-id", required=True)
    parser.add_argument("--reason", required=True)
    if os.geteuid() != 0:
        parser.error("This operator utility must run as root on the API host")
    arguments = parser.parse_args()
    os.umask(0o077)
    try:
        telegram_id, reason = telegram_id_value(arguments.telegram_id), reason_value(arguments.reason)
        credentials = json.loads(OPERATOR.read_text())
        with LOCK.open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with MongoClient(credentials["uri"], serverSelectionTimeoutMS=10000) as client:
                db = client[credentials["database"]]
                backup = backup_before(db, telegram_id)
                result = issue(db, telegram_id, reason)
                result["backup_path"] = str(backup)
                receipt = backup.with_name("receipt.json")
                receipt.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
                receipt.chmod(0o600)
        print(json.dumps(result, ensure_ascii=False))
        if result["status"] != "active":
            raise SystemExit(2)
    except Exception as error:
        message = str(error) if isinstance(error, (ValueError, RuntimeError)) and not isinstance(error, json.JSONDecodeError) else type(error).__name__
        print(json.dumps({"error": message}), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
