"""Bridge verified retail VPN purchases to durable provisioning and shared quotas."""
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from services.billing import transaction

GIB = 1073741824


def period_at(started_at, months, now=None):
    start = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
    elapsed = ((now or datetime.now(timezone.utc)) - start).total_seconds()
    return max(0, min(months - 1, int(elapsed // (30 * 86400))))


def quota_bytes(monthly_gb, extra_gb, period):
    return (monthly_gb + (extra_gb if period == 0 else 0)) * GIB


async def enqueue(db, order, paid_at, session):
    """Called inside the same transaction that records the verified payment."""
    if order["kind"] != "vpn" or order["quote"]["physical"]:
        raise HTTPException(409, "Для этого заказа сначала необходимо согласовать поставку и активацию с поддержкой")
    lines = order["quote"]["lines"]
    vpn = next(line for line in lines if line["code"].startswith("vpn_"))
    devices = vpn["devices"] + sum(line.get("quantity", 0) for line in lines if line["code"] == "extra_device_month")
    extra = sum(line.get("traffic_gb", 0) for line in lines if line["code"] == "extra_100gb")
    server = await db.servers.find_one({"status": "active", "protocol": "VLESS"}, session=session)
    if not server:
        raise HTTPException(503, "Активация ожидает доступного VPN-сервера")
    shadow_id = "retail:" + order["id"]
    await db.orders.update_one({"id": shadow_id}, {"$setOnInsert": {
        "id": shadow_id, "user_id": order["user_id"], "commerce_order_id": order["id"],
        "server_id": server["id"], "devices": devices, "duration_days": 30 * vpn["months"], "access_scope": "mobile",
        "plan_name": "VPN TEA", "amount": order["quote"]["amount_minor"] / 100, "currency": "RUB",
        "status": "paid", "created_at": paid_at, "paid_at": paid_at, "settled_at": paid_at,
        "payment_method": "xhub", "retail_terms": {"months": vpn["months"],
            "monthly_gb": vpn["monthly_traffic_gb"], "extra_gb": extra},
    }}, upsert=True, session=session)
    await db.provisioning_jobs.update_one({"_id": shadow_id}, {"$setOnInsert": {
        "order_id": shadow_id, "status": "pending", "attempts": 0, "created_at": paid_at,
    }}, upsert=True, session=session)


async def prepare_quota(db, order, now, session):
    if not order.get("retail_terms"):
        return None
    group = await db.retail_entitlements.find_one({"_id": order["id"]}, session=session)
    if not group:
        terms = order["retail_terms"]
        group = {"_id": order["id"], "user_id": order["user_id"], **terms,
            "started_at": now.isoformat(), "expires_at": (now + timedelta(days=order["duration_days"])).isoformat(),
            "period": 0, "used_bytes": 0, "status": "provisioning"}
        await db.retail_entitlements.insert_one(group, session=session)
    return group


async def record_usage(db, order_id, total, now, session):
    group = await db.retail_entitlements.find_one({"_id": order_id}, session=session)
    if not group:
        return
    period = period_at(group["started_at"], group["months"], now)
    if period != group["period"]:
        await db.retail_entitlements.update_one({"_id": order_id},
            {"$set": {"period": period, "used_bytes": total}}, session=session)
    else:
        await db.retail_entitlements.update_one({"_id": order_id}, {"$inc": {"used_bytes": total}}, session=session)


async def enforce_one(db, order_id, now=None):
    now = now or datetime.now(timezone.utc)
    async def apply(session):
        group = await db.retail_entitlements.find_one({"_id": order_id}, session=session)
        if not group or group.get("status") in ("refunded", "expired", "provisioning", "admin_disabled"):
            return
        period = period_at(group["started_at"], group["months"], now)
        used = group["used_bytes"] if period == group["period"] else 0
        limit = quota_bytes(group["monthly_gb"], group["extra_gb"], period)
        expired = datetime.fromisoformat(group["expires_at"]) <= now
        status = "expired" if expired else "quota_exceeded" if used >= limit else "active"
        await db.retail_entitlements.update_one({"_id": order_id}, {"$set": {
            "period": period, "used_bytes": used, "limit_bytes": limit, "status": status}}, session=session)
        # Each device's lifetime ceiling reflects the SAME remaining account pool.
        # Recompute after each sample; no quota is independently granted per device.
        clients = await db.xray_clients.find({"order_id": order_id}, session=session).to_list(10)
        for client in clients:
            if client.get("status") not in ("active", "quota_exceeded"):
                continue
            ceiling = client.get("traffic_used_bytes", 0) + max(0, limit - used)
            await db.xray_clients.update_one({"id": client["id"]}, {"$set": {
                "status": status, "traffic_limit_gb": max(1, ceiling) / GIB,
                "retail_period": period, "retail_group_limit_bytes": limit,
                "retail_group_used_bytes": used}}, session=session)
            await db.certificates.update_many({"xray_client_id": client["id"]}, {"$set": {"status": status}}, session=session)
    await transaction(db, apply)


async def tick(db):
    rows = await db.retail_entitlements.find({"status": {"$in": ["active", "quota_exceeded"]}}, {"_id": 1}).to_list(1000)
    for row in rows:
        await enforce_one(db, row["_id"])
    if rows:
        import asyncio
        from services.node_control import control
        await asyncio.to_thread(control, "sync")


async def completed(db, order, session):
    if not order.get("commerce_order_id"):
        return
    current = await db.orders.find_one({"id": order["id"]}, session=session)
    if not current or current.get("status") != "delivered":
        return
    await db.retail_entitlements.update_one({"_id": order["id"]}, {"$set": {"status": "active"}}, session=session)
    await db.commerce_orders.update_one({"id": order["commerce_order_id"], "status": "paid"}, {"$set": {
        "status": "fulfilled", "fulfillment_status": "fulfilled"}}, session=session)


async def revoke(db, order, session):
    await db.xhub_subscriptions.update_many({"order_id": order["id"]}, {"$set": {
        "cancel_requested": True, "next_check_at": datetime.now(timezone.utc).isoformat()}}, session=session)
    shadow = "retail:" + order["id"]
    await db.orders.update_one({"id": shadow}, {"$set": {"status": "refunded"}}, session=session)
    await db.provisioning_jobs.update_one({"_id": shadow}, {"$set": {"status": "cancelled"}}, session=session)
    await db.retail_entitlements.update_one({"_id": shadow}, {"$set": {"status": "refunded"}}, session=session)
    await db.xray_clients.update_many({"order_id": shadow}, {"$set": {"status": "refunded"}}, session=session)
    await db.certificates.update_many({"order_id": shadow}, {"$set": {"status": "refunded"}}, session=session)
