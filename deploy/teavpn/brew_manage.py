#!/usr/bin/env python3
"""Explicit database migration and dedicated KG node enrollment. Never prints secrets."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "production/api"))


async def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("migrate")
    node = sub.add_parser("register-node")
    node.add_argument("--node-id", required=True)
    node.add_argument("--host", required=True)
    node.add_argument("--server-name", required=True)
    node.add_argument("--port-start", type=int, default=20000)
    node.add_argument("--port-end", type=int, default=20019)
    node.add_argument("--secret-file", required=True)
    args = parser.parse_args()
    from motor.motor_asyncio import AsyncIOMotorClient
    from services.tea_brew.service import ensure_indexes
    client = AsyncIOMotorClient(os.environ["MONGO_URL"], serverSelectionTimeoutMS=5000)
    db = client[os.environ["DB_NAME"]]
    try:
        hello = await db.command("hello")
        if not hello.get("setName"):
            raise RuntimeError("TEA BREW requires MongoDB replica-set transactions")
        await ensure_indexes(db)
        if args.action == "register-node":
            if (not re.fullmatch(r"[A-Za-z0-9_-]{3,48}", args.node_id)
                    or not re.fullmatch(r"[A-Za-z0-9.-]{3,253}", args.host)
                    or not re.fullmatch(r"[A-Za-z0-9.-]{3,253}", args.server_name)
                    or not 1024 <= args.port_start <= args.port_end <= 35000
                    or args.port_end - args.port_start >= 500):
                raise ValueError("Invalid dedicated node endpoint/port range")
            # Fail instead of overwriting a working node's secret/port allocation.
            if await db.brew_nodes.find_one({"_id": args.node_id}):
                raise ValueError("Node already exists; use an audited maintenance procedure")
            path = Path(args.secret_file)
            with path.open("x", opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
                secret = secrets.token_urlsafe(48)
                stream.write(secret + "\n")
            await db.brew_nodes.insert_one({"_id": args.node_id, "country": "KG", "status": "active",
                "host": args.host, "server_name": args.server_name, "port_start": args.port_start, "port_end": args.port_end,
                "secret_hash": hashlib.sha256(secret.encode()).hexdigest(), "revision": 0})
            print(json.dumps({"registered": args.node_id, "country": "KG", "free_connections_enabled": False}))
        else:
            print("TEA BREW indexes created. Game connections and league remain disabled by default.")
    finally:
        client.close()


if __name__ == "__main__":
    os.umask(0o077)
    asyncio.run(main())
