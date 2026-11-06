#!/usr/bin/env python3
"""Root-only test account creation from JSON stdin containing a bcrypt digest.

Accepted input: {email, name, password_hash}. Plaintext passwords are never
accepted. Existing users, passwords and status are never modified. No invitation,
message, entitlement, order, receipt or wallet operation is performed.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import sys
import uuid

from email_validator import EmailNotValidError, validate_email
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError

OPERATOR = Path("/etc/teavpn/mongo-operator.json")
BCRYPT = re.compile(r"^\$2[aby]\$(?:1[0-6])\$[./A-Za-z0-9]{53}$")


def input_values(payload):
    if not isinstance(payload, dict) or set(payload) != {"email", "name", "password_hash"}:
        raise ValueError("Input must contain only email, name and password_hash")
    email, name, password_hash = payload["email"], payload["name"], payload["password_hash"]
    if not isinstance(email, str) or len(email) > 254:
        raise ValueError("A valid email address is required")
    try:
        email = validate_email(email.strip().lower(), check_deliverability=False).normalized
    except EmailNotValidError:
        raise ValueError("A valid email address is required") from None
    if not isinstance(name, str) or not 2 <= len(name.strip()) <= 100 or any(ord(char) < 32 for char in name):
        raise ValueError("Name must contain 2–100 printable characters")
    if not isinstance(password_hash, str) or not BCRYPT.fullmatch(password_hash):
        raise ValueError("A bcrypt digest with cost 10–16 is required; plaintext is not accepted")
    return email, name.strip(), password_hash


def existing_user(db, email):
    return db.users.find_one({"$or": [
        {"identity_key": "email:" + email},
        {"email": {"$regex": "^" + re.escape(email) + "$", "$options": "i"}},
    ]}, {"_id": 0, "id": 1})


def ensure_indexes(db):
    for field in ("id", "identity_key", "referral_code"):
        if any(list(index["key"].items()) == [(field, 1)] and index.get("unique")
               for index in db.users.list_indexes()):
            continue
        condition = {field: {"$type": "string"}}
        if field == "referral_code":
            condition[field]["$gt"] = ""
        db.users.create_index(field, unique=True, name="teavpn_unique_" + field, partialFilterExpression=condition)


def account_result(user, email, created):
    if not user.get("id"):
        raise ValueError("Existing account requires operator review; no changes were made")
    return {"created": created, "id": user["id"], "email": email}


def create_user(db, payload):
    email, name, password_hash = input_values(payload)
    existing = existing_user(db, email)
    if existing:
        return account_result(existing, email, False)
    ensure_indexes(db)
    for _ in range(5):
        user = {
            "id": str(uuid.uuid4()), "identity_key": "email:" + email, "email": email,
            "first_name": name, "full_name": name, "username": name,
            "password_hash": password_hash, "status": "active", "trust_level": "newcomer",
            "balance": 0, "balance_minor": 0, "balance_currency": "USD",
            "referral_code": secrets.token_hex(8).upper(), "invites_this_month": 0,
            "subscription": {"status": "inactive", "devices_limit": 0},
            "is_router_test_account": True, "created_by": "router_test_operator",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            db.users.insert_one(user)
        except DuplicateKeyError:
            existing = existing_user(db, email)
            if existing:
                return account_result(existing, email, False)
            # A referral or UUID collision creates neither an overwrite nor a
            # second identity; retry only with fresh random values.
            continue
        return account_result(user, email, True)
    raise ValueError("Unable to allocate a unique test account identity")


def main():
    if os.geteuid() != 0:
        print(json.dumps({"error": "This operator utility must run as root on the API host"}), file=sys.stderr)
        raise SystemExit(1)
    os.umask(0o077)
    try:
        raw = sys.stdin.buffer.read(16385)
        if len(raw) > 16384:
            raise ValueError("Operator input is too large")
        payload = json.loads(raw)
        input_values(payload)
        credentials = json.loads(OPERATOR.read_text())
        with MongoClient(credentials["uri"], serverSelectionTimeoutMS=10000) as client:
            result = create_user(client[credentials["database"]], payload)
        print(json.dumps(result, ensure_ascii=False))
    except Exception as error:
        # No raw input, password digest, Mongo URI or provider exception text.
        message = str(error) if isinstance(error, ValueError) and not isinstance(error, json.JSONDecodeError) else type(error).__name__
        print(json.dumps({"error": message}), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
