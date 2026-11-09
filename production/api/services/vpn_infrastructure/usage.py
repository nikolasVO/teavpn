"""Short-lived configuration issuance accounting, never traffic inspection.

An issued configuration is not evidence of an active VPN connection. Monitoring
keeps these values separate from measured node connections and client reports.
"""
from datetime import datetime, timedelta, timezone
import hashlib


async def record_issuance(db, context, assignment, route):
    moment = datetime.now(timezone.utc)
    identity = hashlib.sha256("\0".join([context.user_id, context.profile_id, context.device_id,
                                       context.client_type, assignment["exit_country"], context.config_format]).encode()).hexdigest()
    await db.vpn_infra_usage.update_one({"id": identity}, {"$set": {
        "id": identity, "user_id": context.user_id, "profile_id": context.profile_id,
        "device_id": context.device_id, "client_type": context.client_type,
        "country": assignment["exit_country"], "route_id": route["id"], "assignment_id": assignment["id"],
        "issued_at": moment.isoformat(), "expires_at": moment + timedelta(minutes=15),
        "source": "server_issuance", "connection_verified": False}}, upsert=True)


async def summary(db):
    moment = datetime.now(timezone.utc)
    rows = await db.vpn_infra_usage.find({"expires_at": {"$gt": moment}}, {"_id": 0}).to_list(10001)
    routes = {}
    for row in rows[:10000]:
        bucket = routes.setdefault(row["route_id"], {"users": set(), "devices": set(), "issued_configurations": 0})
        bucket["users"].add(row["user_id"])
        bucket["devices"].add((row["user_id"], row["device_id"]))
        bucket["issued_configurations"] += 1
    return {"items": [{"route_id": identity, "users": len(value["users"]), "devices": len(value["devices"]),
                       "issued_configurations": value["issued_configurations"]} for identity, value in sorted(routes.items())],
            "source": "server_issuance", "window_minutes": 15, "truncated": len(rows) > 10000,
            "actual_connections_measured": False}
