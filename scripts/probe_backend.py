#!/usr/bin/env python3
"""Read-only health check by default. --write-status opts into a test database write."""
from __future__ import annotations
import argparse
import json
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
import uuid


def request(base: str, path: str, data: dict | None = None):
    body = json.dumps(data).encode() if data is not None else None
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    with urlopen(Request(base + path, data=body, headers=headers), timeout=10) as response:
        if response.status != 200:
            raise ValueError(f"Unexpected HTTP status {response.status}")
        return json.loads(response.read())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8001")
    parser.add_argument("--write-status", action="store_true", help="Write one diagnostic row and verify it through MongoDB. Use ONLY your local/test database.")
    args = parser.parse_args()
    base = args.url.rstrip("/")
    parsed = urlsplit(base)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or parsed.username or parsed.password:
        parser.error("URL must be http(s) without embedded credentials")
    try:
        result = request(base, "/api/")
        if result != {"message": "Hello World"}:
            raise ValueError("/api/ does not match the supplied backend")
        print("PASS: /api/ responds. This is liveness, NOT a VPN/auth check.")
        if args.write_status:
            label = "tea-monorepo-probe-" + uuid.uuid4().hex
            created = request(base, "/api/status", {"client_name": label})
            if created.get("client_name") != label or not created.get("id"):
                raise ValueError("POST /api/status returned an unexpected result")
            records = request(base, "/api/status")
            if not isinstance(records, list) or not any(row.get("id") == created["id"] for row in records):
                raise ValueError("New row absent from /api/status (the supplied API returns at most 1000 rows; use a fresh local test database)")
            print("PASS: status row written and read. One diagnostic row remains in your test database; there is no delete endpoint.")
        return 0
    except (OSError, HTTPError, URLError, ValueError, KeyError) as exc:
        print(f"Backend probe failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
