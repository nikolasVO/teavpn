#!/usr/bin/env python3
"""Read-only Telegram administrator and existing entitlement policy verification.

No authentication session is minted and no database record is written. Optional
--probe sends a small HTTPS request through each already-provisioned VPN channel
using the root-private canary helper. It changes no node/service configuration.
Client UUIDs, subscription tokens, account credentials and raw configs are never
printed. A live Telegram confirmation by the owner is a separate manual check.
"""
import argparse
import asyncio
import concurrent.futures
import json
import os
from pathlib import Path
import sys
from datetime import datetime, timezone
import uuid

from dotenv import dotenv_values
from motor.motor_asyncio import AsyncIOMotorClient

OPERATOR = Path("/etc/teavpn/mongo-operator.json")
ENVIRONMENT = Path("/var/www/vpntea/.env")
API = Path("/opt/teavpn/current/api")
CANARY = Path("/usr/local/lib/teavpn")


class VerificationError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise VerificationError(message)


def canonical_id(value):
    require(isinstance(value, str) and value.isascii() and value.isdigit()
            and not value.startswith("0") and 0 < int(value) < 2 ** 52,
            "A canonical positive Telegram user ID is required")
    return value


async def verify(db, telegram_id, probe=False):
    from services import mobile_account, router_devices
    from services.subscriptions import build_config, eligible

    query = {"$or": [{"telegram_id": telegram_id}, {"telegram_id": int(telegram_id)},
                     {"identity_key": "telegram:" + telegram_id}]}
    users = await db.users.find(query).limit(3).to_list(3)
    admins = await db.admins.find(query).limit(3).to_list(3)
    require(len(users) == len(admins) == 1, "Expected exactly one customer and one administrator for this Telegram ID")
    user, admin = users[0], admins[0]
    require(user.get("id") and admin.get("id") and user["id"] != admin["id"], "Customer and administrator IDs must be distinct")
    for principal in (user, admin):
        require(principal.get("telegram_id") == telegram_id and principal.get("status") == "active",
                "Telegram identity is not canonical and active")
        require(principal.get("identity_key") == "telegram:" + telegram_id, "Telegram identity key differs")
        require("telegram" in principal.get("auth_methods", []), "Telegram authentication was not configured")
        require(not principal.get("password_hash"), "New Telegram-only identity unexpectedly has a password")
    require(admin.get("role") == "superadmin", "Administrator does not have the superadmin role")
    grants = await db.router_operator_grants.find({"operation_key": "telegram-admin:" + telegram_id}).limit(3).to_list(3)
    require(len(grants) == 1, "Expected exactly one explicit administrative lifetime grant")
    grant = grants[0]
    require(grant.get("status") == "active" and grant.get("subscription") == "max_forever"
            and grant.get("purpose") == "router_customer_provisioning"
            and grant.get("created_by") == "root_telegram_admin" and grant.get("reason")
            and grant.get("telegram_id") == telegram_id and grant.get("issued_by") == admin["id"]
            and grant.get("user_id") == user["id"] and grant.get("expires_at") is None,
            "Administrative grant is not an active explicit lifetime authorization")
    profiles = await db.xray_clients.find({"id": grant.get("xray_client_id")}).limit(3).to_list(3)
    require(len(profiles) == 1, "Expected exactly one VPN identity linked to the administrative grant")
    profile = profiles[0]
    require(profile.get("status") == "active" and profile.get("user_id") == user["id"]
            and profile.get("ownership") == "router_operator" and profile.get("operator_grant_id") == grant["id"]
            and profile.get("expires_at") is None and profile.get("traffic_limit_gb") is None
            and not profile.get("order_id") and not profile.get("is_service"),
            "Administrative VPN identity is not active, lifetime and without a traffic quota")
    try:
        uuid.UUID(profile["uuid"])
    except (ValueError, KeyError, TypeError, AttributeError):
        raise VerificationError("Administrative VPN identity has an invalid credential shape") from None
    require(isinstance(profile.get("sub_token"), str) and len(profile["sub_token"]) >= 32,
            "Administrative subscription credential shape is invalid")
    require(eligible(profile), "Canonical subscription policy rejects the administrative VPN identity")
    access = await router_devices.router_access(db, profile, user["id"])
    require(access and access.get("kind") == "operator_customer" and access["grant"]["id"] == grant["id"],
            "Existing router entitlement policy rejects the administrative grant")
    require(not await mobile_account.allowed_profile(db, profile, user["id"]),
            "Router administrative grant unexpectedly authorizes native mobile VPN")
    require(not await mobile_account.allowed_profile(db, profile, "verification-unrelated-owner"),
            "Administrative grant unexpectedly allows a different customer owner")
    config = build_config(profile)
    countries = await router_devices.country_outbounds(db, config)
    require(bool(countries), "No active mobile or router country is available")
    result = {"verified": True, "read_only": True, "auth_session_created": False,
        "telegram_id": telegram_id, "user_id": user["id"], "admin_id": admin["id"], "role": admin["role"],
        "grant_id": grant["id"], "xray_client_id": profile["id"], "subscription": "max_forever",
        "expires_at": None, "traffic_limit_gb": None, "telegram_only_new_identity": True,
        "canonical_subscription_policy": True, "router_policy": True, "native_mobile_policy": False,
        "router_only_policy": True,
        "other_owner_rejected": True, "available_countries": sorted(countries),
        "human_telegram_confirmation_tested": False, "checked_at": datetime.now(timezone.utc).isoformat()}
    if probe:
        # Import only probe(), not canary.main(): main() persists a health record.
        sys.path.insert(0, str(CANARY))
        from canary import probe as authenticated_probe
        outbounds = [outbound for outbound in config["outbounds"] if outbound.get("protocol") == "vless"]
        def one(outbound):
            checked = authenticated_probe(outbound)
            return outbound["tag"], {key: checked[key] for key in ("up", "latency_ms", "error") if key in checked}
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as workers:
            results = dict(workers.map(one, outbounds))
        result["vpn_channels"] = results
        result["authenticated_tunnels_passed"] = bool(results) and all(row.get("up") is True for row in results.values())
        require(result["authenticated_tunnels_passed"], "One or more administrative VPN tunnel probes failed")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--telegram-id", required=True)
    parser.add_argument("--probe", action="store_true")
    if os.geteuid() != 0:
        parser.error("Run read-only verification as root on the API host")
    arguments = parser.parse_args()
    os.umask(0o077)
    client = None
    try:
        telegram_id = canonical_id(arguments.telegram_id)
        for key, value in dotenv_values(ENVIRONMENT).items():
            if value is not None:
                os.environ[key] = value
        sys.path.insert(0, str(API))
        credentials = json.loads(OPERATOR.read_text())
        client = AsyncIOMotorClient(credentials["uri"], serverSelectionTimeoutMS=10000)
        result = asyncio.run(verify(client[credentials["database"]], telegram_id, arguments.probe))
        print(json.dumps(result, ensure_ascii=False))
    except Exception as error:
        message = str(error) if isinstance(error, VerificationError) else type(error).__name__
        print(json.dumps({"verified": False, "error": message}), file=sys.stderr)
        raise SystemExit(1)
    finally:
        if client is not None:
            client.close()


if __name__ == "__main__":
    main()
