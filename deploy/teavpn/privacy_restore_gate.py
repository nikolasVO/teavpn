#!/usr/bin/env python3
"""Keep a restored database closed until independent current deletion intents are replayed.

Use only with the latest ledger/hash obtained outside the restored backup.
Apply operates on the specified isolated restored DB, never selects the live DB by default.
"""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "production/api"))
from services.erasure_registry import Registry, suppress_restored_accounts, check_restore_gate


async def run(args):
    from motor.motor_asyncio import AsyncIOMotorClient
    # No production URI discovery/fallback: restoration must stay isolated.
    if urlsplit(args.mongo_uri).hostname not in {"localhost", "127.0.0.1"}:
        raise ValueError("Use an isolated loopback restore instance")
    if not args.database.startswith("teavpn_restore_"):
        raise ValueError("Restore namespace must start with teavpn_restore_")
    registry = Registry(args.registry)
    client = AsyncIOMotorClient(args.mongo_uri, serverSelectionTimeoutMS=5000)
    db = client[args.database]
    try:
        if args.action == "apply":
            return await suppress_restored_accounts(db, registry, args.current_ledger_sha256)
        return await check_restore_gate(db, registry, args.current_ledger_sha256)
    finally:
        client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["apply", "check"])
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--current-ledger-sha256", required=True)
    parser.add_argument("--mongo-uri", required=True)
    parser.add_argument("--database", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    print(json.dumps(asyncio.run(run(args))))


if __name__ == "__main__":
    main()
