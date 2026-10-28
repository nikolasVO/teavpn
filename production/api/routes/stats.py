"""
Statistics routes
"""
import os
import uuid
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException

from core.dependencies import get_db, get_current_user, get_admin_user

router = APIRouter(prefix="/stats", tags=["Statistics"])
logger = logging.getLogger(__name__)


@router.get("/user/vpn")
async def get_user_vpn_stats(current_user: dict = Depends(get_current_user)):
    """Get user's VPN usage statistics"""
    db = get_db()
    user_id = current_user["sub"]

    certs = await db.certificates.find({"user_id": user_id}, {"_id": 0}).to_list(100)
    active_certs = [c for c in certs if c.get("status") == "active"]
    expired_certs = [c for c in certs if c.get("status") == "expired"]

    total_days = 0
    for cert in certs:
        if cert.get("issued_at") and cert.get("expires_at"):
            issued = datetime.fromisoformat(cert["issued_at"].replace('Z', '+00:00'))
            expires = datetime.fromisoformat(cert["expires_at"].replace('Z', '+00:00'))
            total_days += (expires - issued).days

    orders = await db.orders.find(
        {"user_id": user_id, "status": "delivered"},
        {"_id": 0, "amount": 1}
    ).to_list(100)
    total_spent = sum(o.get("amount", 0) for o in orders)

    connection_logs = await db.connection_logs.find(
        {"user_id": user_id},
        {"_id": 0}
    ).sort("timestamp", -1).to_list(100)

    total_connections = len(connection_logs)
    total_data_mb = sum(log.get("data_transferred_mb", 0) for log in connection_logs)
    total_duration_hours = sum(log.get("duration_minutes", 0) for log in connection_logs) / 60

    server_usage = {}
    for log in connection_logs:
        server_id = log.get("server_id")
        if server_id:
            server_usage[server_id] = server_usage.get(server_id, 0) + 1

    favorite_server = None
    if server_usage:
        fav_server_id = max(server_usage, key=server_usage.get)
        fav_server = await db.servers.find_one({"id": fav_server_id}, {"_id": 0, "name": 1, "country": 1})
        if fav_server:
            favorite_server = {"name": fav_server["name"], "country": fav_server["country"]}

    return {
        "certificates": {"total": len(certs), "active": len(active_certs), "expired": len(expired_certs)},
        "usage": {
            "total_days": total_days,
            "total_connections": total_connections,
            "total_data_mb": round(total_data_mb, 2),
            "total_duration_hours": round(total_duration_hours, 2)
        },
        "spending": {"total_orders": len(orders), "total_spent": total_spent, "currency": "KZT"},
        "favorite_server": favorite_server,
        "recent_connections": connection_logs[:5]
    }


@router.get("/admin/vpn")
async def get_admin_vpn_stats(admin: dict = Depends(get_admin_user)):
    """Get overall VPN statistics for admin"""
    db = get_db()
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_ago = now - timedelta(days=7)

    servers = await db.servers.find({}, {"_id": 0}).to_list(100)
    total_servers = len(servers)
    active_servers = len([s for s in servers if s.get("status") == "active"])
    total_capacity = sum(s.get("max_clients", 0) for s in servers)
    total_clients = sum(s.get("current_clients", 0) for s in servers)

    total_certs = await db.certificates.count_documents({})
    active_certs = await db.certificates.count_documents({"status": "active"})

    week_later = (now + timedelta(days=7)).isoformat()
    expiring_soon = await db.certificates.count_documents({
        "status": "active",
        "expires_at": {"$lte": week_later}
    })

    total_users = await db.users.count_documents({})
    active_users = await db.users.count_documents({"status": "active"})
    users_with_certs = await db.certificates.distinct("user_id")

    total_connections = await db.connection_logs.count_documents({})
    connections_today = await db.connection_logs.count_documents({
        "timestamp": {"$gte": today_start.isoformat()}
    })
    connections_week = await db.connection_logs.count_documents({
        "timestamp": {"$gte": week_ago.isoformat()}
    })

    revenue_pipeline = [
        {"$match": {"status": "delivered"}},
        {"$group": {"_id": None, "total": {"$sum": "$amount"}}}
    ]
    revenue_stats = await db.orders.aggregate(revenue_pipeline).to_list(1)
    total_revenue = revenue_stats[0]["total"] if revenue_stats else 0

    return {
        "servers": {
            "total": total_servers,
            "active": active_servers,
            "total_capacity": total_capacity,
            "total_clients": total_clients,
            "utilization_percent": round(total_clients / total_capacity * 100, 1) if total_capacity > 0 else 0
        },
        "certificates": {
            "total": total_certs,
            "active": active_certs,
            "expiring_soon": expiring_soon
        },
        "users": {
            "total": total_users,
            "active": active_users,
            "with_certificates": len(users_with_certs)
        },
        "connections": {
            "total": total_connections,
            "today": connections_today,
            "this_week": connections_week
        },
        "revenue": {
            "total": total_revenue,
            "currency": "KZT"
        }
    }


@router.post("/admin/log-connection")
async def admin_log_connection(
    server_id: str,
    user_id: str,
    cert_id: str,
    action: str,
    data_transferred_mb: float = 0,
    duration_minutes: float = 0,
    client_ip: Optional[str] = None,
    admin: dict = Depends(get_admin_user)
):
    """Log a VPN connection event"""
    db = get_db()
    now = datetime.now(timezone.utc)

    log_entry = {
        "id": str(uuid.uuid4()),
        "server_id": server_id,
        "user_id": user_id,
        "cert_id": cert_id,
        "action": action,
        "data_transferred_mb": data_transferred_mb,
        "duration_minutes": duration_minutes,
        "client_ip": client_ip,
        "timestamp": now.isoformat()
    }

    await db.connection_logs.insert_one(log_entry)

    if action == "connect":
        await db.servers.update_one({"id": server_id}, {"$inc": {"current_clients": 1}})
    elif action == "disconnect":
        await db.servers.update_one({"id": server_id}, {"$inc": {"current_clients": -1}})
        await db.servers.update_one(
            {"id": server_id, "current_clients": {"$lt": 0}},
            {"$set": {"current_clients": 0}}
        )

    return {"success": True, "log_id": log_entry["id"]}
