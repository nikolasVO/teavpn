#!/usr/bin/env python3
"""Root-only, bounded router test access. Never writes a purchase or payment.

Run on the API host using its existing virtualenv. A separate grant and a NEW
Xray identity expire after at most 24 hours; node expiry timers enforce the same
deadline independently of this process. Public APIs cannot issue these grants.
"""
import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from datetime import datetime, timedelta, timezone
import uuid

from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError

OPERATOR = Path("/etc/teavpn/mongo-operator.json")
CONTROLLER = "/usr/local/sbin/teavpn-xray-control"
MAX_MINUTES = 1440
PURPOSE = "router_firmware_test"


def now_utc():
    return datetime.now(timezone.utc)


def minutes_value(value):
    try:
        minutes = int(value)
    except (ValueError, TypeError):
        raise argparse.ArgumentTypeError("Minutes must be an integer") from None
    if not 1 <= minutes <= MAX_MINUTES:
        raise argparse.ArgumentTypeError("Test access must last 1–1440 minutes")
    return minutes


def ensure_indexes(db):
    db.router_test_grants.create_index("id", unique=True)
    db.router_test_grants.create_index("xray_client_id", unique=True)
    db.router_test_grants.create_index("active_user_key", unique=True, sparse=True)
    db.router_test_grants.create_index("purge_at", expireAfterSeconds=0)
    # Existing migration already installs these; keep fresh identity uniqueness
    # explicit rather than allowing a test grant to reuse any historical UUID.
    for field in ("id", "uuid"):
        if not any(list(index["key"].items()) == [(field, 1)] and index.get("unique")
                   for index in db.xray_clients.list_indexes()):
            db.xray_clients.create_index(field, unique=True, name="teavpn_unique_" + field,
                                         partialFilterExpression={field: {"$type": "string"}})


def node_sync():
    result = subprocess.run([CONTROLLER, "sync"], capture_output=True, text=True, timeout=420)
    if result.returncode:
        raise RuntimeError("VPN controller synchronization failed")
    try:
        nodes = json.loads(result.stdout)
    except (ValueError, TypeError):
        raise RuntimeError("VPN controller returned an invalid result") from None
    if not isinstance(nodes, dict) or not nodes or any(not isinstance(value, dict) or value.get("ready") is not True for value in nodes.values()):
        raise RuntimeError("Not every VPN node confirmed test access readiness")
    return len(nodes)


def transaction(db, operation):
    with db.client.start_session() as session:
        return session.with_transaction(operation)


def retire_records(db, grant_id, status, reason):
    """Only linked router_test identities are ever changed; customer slots stay intact."""
    now = now_utc().isoformat()

    def retire(session):
        grant = db.router_test_grants.find_one({"id": grant_id, "purpose": PURPOSE}, session=session)
        if not grant:
            raise ValueError("Router test grant not found")
        db.router_test_grants.update_one({"id": grant_id}, {
            "$set": {"status": status, "revoked_at": now, "revocation_reason": reason, "node_cleanup_pending": True},
            "$unset": {"active_user_key": ""},
        }, session=session)
        scope = {"id": grant["xray_client_id"], "user_id": grant["user_id"],
                 "ownership": "router_test", "router_test_grant_id": grant_id}
        db.xray_clients.update_one(scope, {"$set": {"status": "revoked", "revoked_at": now}}, session=session)
        db.router_devices.update_many({"user_id": grant["user_id"], "xray_client_id": grant["xray_client_id"]}, {
            "$set": {"status": "revoked", "revoked_at": now},
            "$unset": {"active_client_key": "", "token_hash": ""},
        }, session=session)

    transaction(db, retire)


def cleanup(db, synchronize=node_sync):
    now = now_utc()
    expired = list(db.router_test_grants.find({"purpose": PURPOSE, "status": {"$in": ["provisioning", "active"]},
                                              "expires_at": {"$lte": now.isoformat()}}, {"_id": 0, "id": 1}))
    for grant in expired:
        retire_records(db, grant["id"], "expired", "bounded_test_deadline")
    pending = list(db.router_test_grants.find({"purpose": PURPOSE, "node_cleanup_pending": True}, {"_id": 0, "id": 1}))
    if pending:
        synchronize()
        db.router_test_grants.update_many({"id": {"$in": [grant["id"] for grant in pending]}},
                                          {"$set": {"node_cleanup_pending": False}})
    return len(expired)


def issue(db, user_id, minutes=60, reason="router_firmware_test", synchronize=node_sync):
    if not isinstance(user_id, str) or not user_id or len(user_id) > 128:
        raise ValueError("An existing active user ID is required")
    minutes = minutes_value(minutes)
    if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 256 or any(ord(char) < 32 for char in reason):
        raise ValueError("An audit reason of 1–256 printable characters is required")
    ensure_indexes(db)
    cleanup(db, synchronize)
    now = now_utc()
    expiry = now + timedelta(minutes=minutes)
    grant_id, client_id = "router-test-" + uuid.uuid4().hex, "router-test-client-" + uuid.uuid4().hex
    grant = {"id": grant_id, "purpose": PURPOSE, "user_id": user_id, "xray_client_id": client_id,
             "active_user_key": user_id, "status": "provisioning", "created_at": now.isoformat(),
             "expires_at": expiry.isoformat(), "purge_at": expiry + timedelta(days=30),
             "issued_by": "root_operator", "reason": reason.strip()}
    identity = {"id": client_id, "uuid": str(uuid.uuid4()), "sub_token": secrets.token_urlsafe(32),
                "user_id": user_id, "ownership": "router_test", "router_test_grant_id": grant_id,
                "name": "Тестовый MAX · роутер", "status": "provisioning", "created_at": now.isoformat(),
                "expires_at": expiry.isoformat(), "traffic_limit_gb": 10, "traffic_used_bytes": 0}

    def prepare(session):
        if not db.users.find_one({"id": user_id, "status": "active"}, {"id": 1}, session=session):
            raise ValueError("Existing active user not found")
        if db.router_test_grants.find_one({"active_user_key": user_id}, session=session):
            raise ValueError("User already has a live router test grant; revoke it first")
        db.router_test_grants.insert_one(grant, session=session)
        db.xray_clients.insert_one(identity, session=session)

    try:
        transaction(db, prepare)
    except DuplicateKeyError:
        raise ValueError("A live test grant or identity already exists") from None
    try:
        ready_nodes = synchronize()

        def activate(session):
            if now_utc() >= expiry or not db.users.find_one({"id": user_id, "status": "active"}, {"id": 1}, session=session):
                raise RuntimeError("Test authorization expired during node synchronization")
            changed = db.router_test_grants.update_one({"id": grant_id, "status": "provisioning"},
                                                       {"$set": {"status": "active", "ready_at": now_utc().isoformat()}}, session=session)
            if changed.modified_count != 1:
                raise RuntimeError("Test grant changed during provisioning")
            client_changed = db.xray_clients.update_one({"id": client_id, "ownership": "router_test", "status": "provisioning"},
                                                        {"$set": {"status": "active", "ready_at": now_utc().isoformat()}}, session=session)
            if client_changed.modified_count != 1:
                raise RuntimeError("Test identity changed during provisioning")

        transaction(db, activate)
    except Exception:
        retire_records(db, grant_id, "failed", "node_readiness_failed")
        try:
            synchronize()
        except Exception:
            raise RuntimeError("Test access disabled in database; node cleanup needs retry. Bounded node expiry remains enforced.") from None
        db.router_test_grants.update_one({"id": grant_id}, {"$set": {"node_cleanup_pending": False}})
        raise RuntimeError("Test access failed and was revoked on VPN nodes") from None
    return {"grant_id": grant_id, "status": "active", "label": "Тестовый MAX",
            "expires_at": expiry.isoformat(), "duration_minutes": minutes, "ready_nodes": ready_nodes}


def revoke(db, grant_id, reason="operator_revoke", synchronize=node_sync):
    retire_records(db, grant_id, "revoked", reason)
    ready_nodes = synchronize()
    db.router_test_grants.update_one({"id": grant_id}, {"$set": {"node_cleanup_pending": False}})
    return {"grant_id": grant_id, "status": "revoked", "ready_nodes": ready_nodes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    create = commands.add_parser("issue")
    create.add_argument("--user-id", required=True)
    create.add_argument("--minutes", type=minutes_value, default=60)
    create.add_argument("--reason", required=True)
    remove = commands.add_parser("revoke")
    remove.add_argument("--grant-id", required=True)
    remove.add_argument("--reason", default="operator_revoke")
    commands.add_parser("cleanup")
    arguments = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("This operator utility must run as root on the API host")
    os.umask(0o077)
    try:
        credentials = json.loads(OPERATOR.read_text())
        with MongoClient(credentials["uri"], serverSelectionTimeoutMS=10000) as client:
            db = client[credentials["database"]]
            if arguments.action == "issue":
                result = issue(db, arguments.user_id, arguments.minutes, arguments.reason)
            elif arguments.action == "revoke":
                result = revoke(db, arguments.grant_id, arguments.reason)
            else:
                result = {"expired_grants_cleaned": cleanup(db)}
        print(json.dumps(result, ensure_ascii=False))
    except Exception as error:
        # Sanitized messages above contain no Mongo URI, UUID, account or token.
        permitted = isinstance(error, (ValueError, RuntimeError, argparse.ArgumentTypeError))
        print(json.dumps({"error": str(error) if permitted else type(error).__name__}), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
