#!/usr/bin/env python3
"""Backfill usage retention timestamps from historical session, event and counter dates.

Dry-run by default; this command leaves history collections to the reviewed privacy purge tool.
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path

from pymongo import MongoClient, UpdateMany
from pymongo.write_concern import WriteConcern

# Existing rows predate retention_at. Use the original stored date so migration
# time does not extend the retention window.
RETENTION = {
    "vpn_sessions": ("disconnected_at", "last_seen", "connected_at"),
    "brew_tap_sessions": ("expires_at",),
    "brew_events": ("at_ms",),
    "xray_traffic_daily": ("date",),
    "node_traffic_daily": ("date",),
}
CONFIRM = "BACKFILL-RETENTION"

def load_env_file(path):
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def retention_stamp(row, fields):
    for field in fields:
        value = row.get(field)
        try:
            if field == "at_ms":
                if type(value) is int and value > 0:
                    return datetime.fromtimestamp(value / 1_000, timezone.utc)
                continue
            if isinstance(value, str):
                stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
            elif isinstance(value, datetime):
                stamp = value
            else:
                continue
            stamp = stamp.replace(tzinfo=timezone.utc) if stamp.tzinfo is None else stamp.astimezone(timezone.utc)
            return stamp + timedelta(days=1) if field == "date" else stamp
        except (ValueError, OverflowError, OSError):
            continue
    return None


def backfill_collection(collection, fields, apply):
    missing = {"$exists": False}
    stats = {"dated": 0, "missing_source_date": 0, "updated": 0}
    writes = []
    with collection.find({"retention_at": missing}, dict.fromkeys(fields, 1)) as rows:
        for row in rows:
            stamp = retention_stamp(row, fields)
            if stamp is None:
                stats["missing_source_date"] += 1
                continue
            stats["dated"] += 1
            if apply:
                writes.append(UpdateMany(
                    {"_id": row["_id"], "retention_at": missing},
                    {"$set": {"retention_at": stamp}},
                ))
                if len(writes) == 1_000:
                    stats["updated"] += collection.bulk_write(writes, ordered=False).modified_count
                    writes.clear()
    if writes:
        stats["updated"] += collection.bulk_write(writes, ordered=False).modified_count
    return stats

def run(db, apply=False):
    existing = set(db.list_collection_names())
    report = {"database": db.name, "mode": "apply" if apply else "dry-run", "backfill": {}}
    for name, fields in RETENTION.items():
        if name in existing:
            collection = db.get_collection(name, write_concern=WriteConcern("majority"))
            report["backfill"][name] = backfill_collection(collection, fields, apply)
    return report

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="apply the timestamp backfill (default: dry-run)")
    parser.add_argument("--dry-run", action="store_true", help="report only (default)")
    parser.add_argument("--confirm", default="", help="must equal " + CONFIRM + " together with --apply")
    parser.add_argument("--env-file", help="e.g. /var/www/vpntea/.env")
    args = parser.parse_args()
    if args.env_file:
        load_env_file(args.env_file)
    if args.apply and args.dry_run:
        parser.error("--apply and --dry-run are mutually exclusive")
    if args.apply and args.confirm != CONFIRM:
        raise SystemExit("Refusing to write: pass --apply --confirm " + CONFIRM)
    client = MongoClient(os.environ["MONGO_URL"], serverSelectionTimeoutMS=10000)
    try:
        report = run(client[os.environ["DB_NAME"]], apply=args.apply)
    finally:
        client.close()
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
