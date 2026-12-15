#!/usr/bin/env python3
"""Prepare an exact history-only deletion manifest; apply only its approved SHA-256.

No live accounts, profiles, entitlements, wallet or router settings are mutated.
Replica propagation uses Mongo majority writes. Files/backups need separate approval.
"""
import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from bson import json_util
from pymongo import MongoClient
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

HISTORY = ("client_domains", "xray_activity", "dns_logs", "dns_queries")
PROTECTED = ("users", "xray_clients", "certificates", "retail_entitlements", "wallet_ledger",
             "brew_profiles", "brew_lots", "brew_ledger", "xhub_subscriptions", "router_devices")


def sha(value):
    return hashlib.sha256(value).hexdigest()


def encode(value):
    return json_util.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def inventory(collection, session=None):
    rows = [{"id": json_util.dumps(row["_id"]), "sha256": sha(encode(row))}
            for row in collection.find({}, session=session)]
    return sorted(rows, key=lambda row: row["id"])


def protected_snapshot(db, session=None):
    return {name: sha(encode(inventory(db[name], session))) for name in PROTECTED}


def plan(db):
    return {"version": 1, "database": db.name, "created_at": datetime.now(timezone.utc).isoformat(),
            "scope": "historical_browsing_records_only", "collections": {n: inventory(db[n]) for n in HISTORY},
            "protected": protected_snapshot(db), "files_and_backups_included": False}


def apply(db, manifest, *, legal_hold_reviewed=False):
    if not legal_hold_reviewed:
        raise ValueError("Owner approval and legal-hold review are required")
    if (manifest.get("version") != 1 or manifest.get("database") != db.name
            or manifest.get("scope") != "historical_browsing_records_only"
            or set(manifest.get("collections", {})) != set(HISTORY)
            or set(manifest.get("protected", {})) != set(PROTECTED)):
        raise ValueError("Unexpected database or deletion scope")
    with db.client.start_session() as session:
        with session.start_transaction(read_concern=ReadConcern("snapshot"), write_concern=WriteConcern("majority", j=True)):
            # Live traffic/balances may legitimately change after planning.
            # Protect their current state, without freezing active customers.
            protected_before = protected_snapshot(db, session)
            for name in HISTORY:
                if inventory(db[name], session) != manifest["collections"][name]:
                    raise ValueError("History changed: prepare and approve a fresh manifest")
            removed = {}
            for name in HISTORY:
                ids = [json_util.loads(row["id"]) for row in manifest["collections"][name]]
                removed[name] = 0
                for start in range(0, len(ids), 500):
                    removed[name] += db[name].delete_many({"_id": {"$in": ids[start:start + 500]}}, session=session).deleted_count
                if removed[name] != len(ids):
                    raise ValueError("Deletion count mismatch")
            if protected_snapshot(db, session) != protected_before:
                raise ValueError("Protected-data invariant failed")
    return {"removed": removed, "protected_unchanged": True, "files_and_backups_erased": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["plan", "apply"])
    parser.add_argument("--operator", type=Path, default=Path("/etc/teavpn/mongo-operator.json"))
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--approval-sha256")
    parser.add_argument("--legal-hold-reviewed", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    operator = json.loads(args.operator.read_text())
    with MongoClient(operator["uri"], serverSelectionTimeoutMS=5000) as client:
        db = client[operator["database"]]
        if args.action == "plan":
            manifest = plan(db)
            raw = json.dumps(manifest, sort_keys=True, indent=2).encode() + b"\n"
            # Never overwrite an earlier approval artifact silently.
            with args.manifest.open("xb") as output:
                output.write(raw)
            print(json.dumps({"manifest_sha256": sha(raw), "counts": {n: len(v) for n, v in manifest["collections"].items()}, "applied": False}))
        else:
            raw = args.manifest.read_bytes()
            if not args.approval_sha256 or sha(raw) != args.approval_sha256:
                raise ValueError("The owner's exact manifest SHA-256 approval is required")
            print(json.dumps(apply(db, json.loads(raw), legal_hold_reviewed=args.legal_hold_reviewed)))


if __name__ == "__main__":
    main()
