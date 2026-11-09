#!/usr/bin/env python3
"""Root-only, explicitly authorized Telegram administrator assignment.

This utility changes only the selected administrator and its audit entry. It
never creates a customer, VPN profile, subscription, grant, order or session.
A numeric Telegram ID selects the administrator; normal Telegram consent is
still required to sign in. Existing credentials are never reset or copied.
"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import stat
import sys
from datetime import datetime, timezone
import uuid

from bson import json_util
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError

OPERATOR = Path("/etc/teavpn/mongo-operator.json")
BACKUPS = Path("/var/backups/teavpn/telegram-operator")
LOCK = Path("/run/lock/teavpn-telegram-operator.lock")
CREATOR = "root_telegram_operator"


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


def canonical_uuid(value):
    try:
        if not isinstance(value, str) or str(uuid.UUID(value)) != value:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise ValueError("A canonical existing administrator UUID is required") from None
    return value


def identity_query(telegram_id):
    return {"$or": [{"telegram_id": telegram_id}, {"telegram_id": int(telegram_id)},
                    {"identity_key": "telegram:" + telegram_id}]}


def exact_admin(db, telegram_id, session=None):
    records = list(db.admins.find(identity_query(telegram_id), session=session).limit(3))
    if len(records) > 1:
        raise ValueError("Ambiguous Telegram administrator; no identities may be merged")
    record = records[0] if records else None
    if record is None:
        return None
    canonical_uuid(record.get("id"))
    if record.get("telegram_id") != telegram_id or record.get("status") != "active":
        raise ValueError("Existing administrator is inactive or requires identity review")
    identity = record.get("identity_key")
    if identity is not None and identity != "telegram:" + telegram_id:
        email = record.get("email")
        if (not isinstance(email, str) or not email or identity != "email:" + email.strip().lower()):
            raise ValueError("Existing administrator has a conflicting identity")
    if record.get("role") not in ("support", "superadmin"):
        raise ValueError("Existing administrator role requires operator review")
    return record


def validate_selection(admin, expected_admin_id, promote_existing):
    if expected_admin_id and (not admin or admin["id"] != expected_admin_id):
        raise ValueError("Existing administrator does not match the explicit UUID")
    if admin and admin["role"] != "superadmin" and not (promote_existing and expected_admin_id):
        raise ValueError("Promotion requires --promote-existing and --expected-admin-id")
    if promote_existing and not admin:
        raise ValueError("Promotion requires an existing exact Telegram administrator")


def ensure_indexes(db):
    # These constraints apply only to administrators. No customer or VPN
    # collection is even accessed, including during index setup.
    for field in ("id", "identity_key"):
        if any(list(index["key"].items()) == [(field, 1)] and index.get("unique")
               for index in db.admins.list_indexes()):
            continue
        db.admins.create_index(field, unique=True, name="teavpn_unique_" + field,
                              partialFilterExpression={field: {"$type": "string"}})


def transaction(db, operation):
    with db.client.start_session() as session:
        return session.with_transaction(operation)


def public_result(admin, *, created, promoted):
    return {"telegram_id": admin["telegram_id"], "admin_id": admin["id"],
            "role": admin["role"], "status": admin["status"], "authentication": "telegram",
            "created": created, "promoted": promoted, "customer_created": False,
            "vpn_grant_created": False, "creates_payment": False,
            "telegram_consent_required": True, "source": CREATOR}


def grant(db, telegram_id, reason, *, role, expected_admin_id=None, promote_existing=False):
    telegram_id, reason = telegram_id_value(telegram_id), reason_value(reason)
    if role != "superadmin":
        raise ValueError("Explicit role superadmin is required by current router provisioning APIs")
    if expected_admin_id is not None:
        canonical_uuid(expected_admin_id)
    if type(promote_existing) is not bool:
        raise ValueError("Promotion must be explicit")
    # Reject identity conflicts before index setup or any document mutation.
    prior = exact_admin(db, telegram_id)
    validate_selection(prior, expected_admin_id, promote_existing)
    username = "telegram_" + telegram_id
    if prior is None and db.admins.find_one({"username": username}):
        raise ValueError("Administrator label already belongs to another identity")
    if prior is None or prior["role"] != "superadmin":
        ensure_indexes(db)

    def operation(session):
        current = exact_admin(db, telegram_id, session)
        validate_selection(current, expected_admin_id, promote_existing)
        created = promoted = False
        at = now_utc().isoformat()
        if current is None:
            if db.admins.find_one({"username": username}, session=session):
                raise ValueError("Administrator label already belongs to another identity")
            current = {"id": str(uuid.uuid4()), "telegram_id": telegram_id,
                       "identity_key": "telegram:" + telegram_id, "username": username,
                       "role": role, "status": "active", "auth_methods": ["telegram"],
                       "created_by": CREATOR, "created_at": at}
            db.admins.insert_one(current, session=session)
            created = True
        elif current["role"] != role:
            changed = db.admins.update_one({"id": current["id"], "telegram_id": telegram_id,
                                           "status": "active", "role": current["role"]},
                                          {"$set": {"role": role, "role_updated_at": at}}, session=session)
            if changed.modified_count != 1:
                raise ValueError("Administrator changed before explicit promotion")
            current["role"] = role
            promoted = True
        if created or promoted:
            db.router_fleet_audit.insert_one({"id": str(uuid.uuid4()), "at": at,
                "actor_id": "root", "actor_type": "root_operator", "router_id": None,
                "action": "administrator.telegram_operator_" + ("created" if created else "promoted"),
                "details": {"telegram_id": telegram_id, "admin_id": current["id"],
                            "role": role, "reason": reason, "source": CREATOR,
                            "creates_customer": False, "creates_vpn_grant": False}}, session=session)
        return public_result(current, created=created, promoted=promoted)

    try:
        return transaction(db, operation)
    except DuplicateKeyError:
        raise ValueError("Administrator identity already exists; repeat after operator review") from None


def backup_before(db, telegram_id):
    """Only selected admin rows; may contain historical password hashes."""
    BACKUPS.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = BACKUPS.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError("Administrator backup directory must be owner-private")
    folder = BACKUPS / (now_utc().strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8])
    folder.mkdir(mode=0o700)
    snapshot = {"telegram_id": telegram_id, "at": now_utc().isoformat(), "source": CREATOR,
                "admins": list(db.admins.find(identity_query(telegram_id)))}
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
    parser.add_argument("--confirm-telegram-id", required=True)
    parser.add_argument("--role", choices=("superadmin",), required=True)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--expected-admin-id")
    parser.add_argument("--promote-existing", action="store_true")
    if os.geteuid() != 0:
        parser.error("This operator utility must run as root on the API host")
    arguments = parser.parse_args()
    os.umask(0o077)
    try:
        telegram_id = telegram_id_value(arguments.telegram_id)
        if telegram_id_value(arguments.confirm_telegram_id) != telegram_id:
            raise ValueError("The explicit Telegram identity confirmation differs")
        reason = reason_value(arguments.reason)
        if arguments.expected_admin_id is not None:
            canonical_uuid(arguments.expected_admin_id)
        credentials = json.loads(OPERATOR.read_text())
        with LOCK.open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with MongoClient(credentials["uri"], serverSelectionTimeoutMS=10000) as client:
                db = client[credentials["database"]]
                # Snapshot precedes all administrator/index writes.
                backup = backup_before(db, telegram_id)
                result = grant(db, telegram_id, reason, role=arguments.role,
                               expected_admin_id=arguments.expected_admin_id,
                               promote_existing=arguments.promote_existing)
                result["backup_path"] = str(backup)
                receipt = backup.with_name("receipt.json")
                receipt.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
                receipt.chmod(0o600)
        print(json.dumps(result, ensure_ascii=False))
    except Exception as error:
        # Database/driver failures can contain URIs; only our validation errors
        # are safe to render. Never print credentials, records or tracebacks.
        message = str(error) if type(error) is ValueError else type(error).__name__
        print(json.dumps({"error": message}), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
