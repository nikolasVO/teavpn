"""
XRay VLESS+REALITY management routes
"""
import os
import asyncio
import secrets
import json
import uuid
import subprocess
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from core.dependencies import get_db, get_admin_user

router = APIRouter(prefix="/admin/xray", tags=["XRay Management"])
logger = logging.getLogger(__name__)

XRAY_CONFIG = "/usr/local/etc/xray/config.json"
XRAY_KEYS = "/root/xray-keys.txt"
SERVER_IP = os.environ.get("SERVER_IP", "167.17.182.242")
MAIN_DOMAIN = "www.cloudflare.com"
LEGACY_SNI_UNTIL = datetime(2026, 9, 6, tzinfo=timezone.utc)


def _reality_server_names():
    names = [MAIN_DOMAIN]
    if datetime.now(timezone.utc) < LEGACY_SNI_UNTIL:
        names += ["www.google.com", "google.com"]
    return names


def _load_keys():
    from pathlib import Path
    return json.loads(Path('/etc/teavpn/xray-public.json').read_text())


def _reload_xray():
    from services.node_control import control
    control('sync')
    return True


def _get_xray_stats():
    """Get per-user traffic stats from xray API"""
    try:
        result = subprocess.run(
            ["xray", "api", "statsquery", "-s", "127.0.0.1:10085"],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0:
            import json as _json
            data = _json.loads(result.stdout)
            stats = {}
            for s in data.get("stat", []):
                name = s.get("name", "")
                value = s.get("value", 0)
                if "user>>>" in name:
                    parts = name.split(">>>")
                    if len(parts) >= 4:
                        email = parts[1]
                        direction = parts[3]
                        if email not in stats:
                            stats[email] = {"uplink": 0, "downlink": 0}
                        stats[email][direction] = value
            return stats
    except Exception as e:
        logger.warning(f"Failed to get xray stats: {e}")
    return {}


def _update_xray_config(clients: list):
    from services.node_control import control
    control('sync')
    return True


def _generate_vless_link(client_uuid: str, name: str, port: int = 443, client=None):
    from services.subscriptions import links
    # Both historical admin fields now export the canonical RU ingress on 443.
    try:
        return links(client or {'uuid': client_uuid, 'name': name})[0]
    except HTTPException:
        return ''



class XrayClientCreate(BaseModel):
    name: str
    email: Optional[str] = None
    telegram_id: Optional[str] = None
    expires_days: Optional[int] = 30
    traffic_limit_gb: Optional[float] = None


# ==================== STATS ====================

@router.get("/stats")
async def xray_stats(admin: dict = Depends(get_admin_user)):
    db = get_db()
    total = await db.xray_clients.count_documents({})
    active = await db.xray_clients.count_documents({"status": "active"})
    expired = await db.xray_clients.count_documents({"status": "expired"})

    from services.node_control import control
    from services.subscriptions import build_config
    states = await asyncio.to_thread(control, 'health')
    xray_running = any(state.get('xray') == 'active' for state in states.values())
    first = next(o for o in build_config({'uuid': '00000000-0000-4000-8000-000000000000'})['outbounds'] if o['protocol'] == 'vless')
    ingress_ip = first['settings']['vnext'][0]['address']

    return {
        "total_clients": total,
        "active_clients": active,
        "expired_clients": expired,
        "xray_running": xray_running,
        "server_ip": ingress_ip,
        "ports": {"reality_443": 443}
    }


# ==================== CLIENT CRUD ====================

@router.get("/clients")
async def list_clients(admin: dict = Depends(get_admin_user), status: Optional[str] = None):
    db = get_db()
    query = {}
    if status:
        query["status"] = status
    clients = await db.xray_clients.find(query, {"_id": 0}).sort("created_at", -1).to_list(500)

    # Add vless links
    for c in clients:
        c["vless_link_443"] = _generate_vless_link(c["uuid"], c["name"], 443, client=c)
        c["happ_url"] = f"https://teavpn.cc/api/sub/{c.get('sub_token', '')}/happ"
        c["vless_link_direct"] = _generate_vless_link(c["uuid"], c["name"], 2053, client=c)

    return {"clients": clients, "total": len(clients)}


@router.post("/clients")
async def create_client(data: XrayClientCreate, admin: dict = Depends(get_admin_user)):
    db = get_db()
    now = datetime.now(timezone.utc)
    client_uuid = str(uuid.uuid4())
    sub_token = secrets.token_hex(32)

    client = {
        "id": str(uuid.uuid4()),
        "uuid": client_uuid,
        "name": data.name,
        "email": data.email,
        "telegram_id": data.telegram_id,
        "sub_token": sub_token,
        "status": "provisioning",
        "traffic_limit_gb": data.traffic_limit_gb,
        "traffic_used_bytes": 0,
        "created_at": now.isoformat(),
        "ownership": "manual_admin_grant",
        "created_by": admin["sub"],
        "expires_at": (now + timedelta(days=data.expires_days)).isoformat() if data.expires_days else None
    }

    await db.xray_clients.insert_one(client)

    # Update xray config
    all_clients = await db.xray_clients.find({"status": "active"}, {"_id": 0}).to_list(1000)
    await asyncio.to_thread(_sync_remote_servers, all_clients)

    await db.xray_clients.update_one({"id":client["id"]},{"$set":{"status":"active","ready_at":datetime.now(timezone.utc).isoformat()}})
    client = await db.xray_clients.find_one({"id": client["id"]}, {"_id": 0})
    client["status"]="active"
    client.pop("_id", None)
    client["vless_link_443"] = _generate_vless_link(client_uuid, data.name, 443, client=client)
    client["vless_link_direct"] = _generate_vless_link(client_uuid, data.name, 2053, client=client)
    client["sub_url"] = f"https://teavpn.cc/api/sub/{sub_token}"

    return client


@router.delete("/clients/{client_id}")
async def delete_client(client_id: str, admin: dict = Depends(get_admin_user)):
    db = get_db()
    result = await db.xray_clients.delete_one({"id": client_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Client not found")

    all_clients = await db.xray_clients.find({"status": "active"}, {"_id": 0}).to_list(1000)
    await asyncio.to_thread(_sync_remote_servers, all_clients)

    return {"success": True}


@router.post("/clients/{client_id}/toggle")
async def toggle_client(client_id: str, admin: dict = Depends(get_admin_user)):
    db = get_db()
    client = await db.xray_clients.find_one({"id": client_id}, {"_id": 0})
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    new_status = "disabled" if client["status"] == "active" else "active"
    await db.xray_clients.update_one({"id": client_id}, {"$set": {"status": new_status}})

    all_clients = await db.xray_clients.find({"status": "active"}, {"_id": 0}).to_list(1000)
    await asyncio.to_thread(_sync_remote_servers, all_clients)

    return {"success": True, "new_status": new_status}


@router.post("/clients/{client_id}/extend")
async def extend_client(client_id: str, days: int = 30, admin: dict = Depends(get_admin_user)):
    db = get_db()
    client = await db.xray_clients.find_one({"id": client_id}, {"_id": 0})
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    now = datetime.now(timezone.utc)
    current_expires = client.get("expires_at")
    if current_expires:
        base = max(now, datetime.fromisoformat(current_expires.replace("Z", "+00:00")))
    else:
        base = now

    new_expires = (base + timedelta(days=days)).isoformat()
    await db.xray_clients.update_one({"id": client_id}, {"$set": {
        "expires_at": new_expires,
        "status": "active"
    }})

    all_clients = await db.xray_clients.find({"status": "active"}, {"_id": 0}).to_list(1000)
    await asyncio.to_thread(_sync_remote_servers, all_clients)

    return {"success": True, "new_expires_at": new_expires}


# ==================== BULK OPERATIONS ====================

@router.get("/health")
async def xray_health(admin: dict = Depends(get_admin_user)):
    from node_health import get_status
    return await get_status(get_db())


@router.post("/health/run")
async def xray_health_run(admin: dict = Depends(get_admin_user)):
    from node_health import run_health_check, get_status
    await run_health_check(get_db())
    return await get_status(get_db())


@router.post("/sync-config")
async def sync_xray_config(admin: dict = Depends(get_admin_user)):
    from services.node_control import control
    readiness=await asyncio.to_thread(control,'sync')
    await get_db().xray_clients.update_many({'ownership':'manual_admin_grant','status':'provisioning'},{'$set':{'status':'active','ready_at':datetime.now(timezone.utc).isoformat()}})
    return {'success':True,'nodes':readiness}


@router.get("/server-info")
async def xray_server_info(admin: dict = Depends(get_admin_user)):
    from services.subscriptions import build_config
    config = build_config({'uuid': '00000000-0000-4000-8000-000000000000'})
    outbound = next(o for o in config['outbounds'] if o['protocol'] == 'vless')
    target = outbound['settings']['vnext'][0]
    reality = outbound['streamSettings']['realitySettings']
    return {'version': 'Xray 26.3.27', 'server_ip': target['address'],
            'public_key': reality['publicKey'], 'short_id': reality['shortId'],
            'ports': {'via_443': 443}, 'camouflage': reality['serverName']}





@router.get("/traffic")
async def get_traffic_stats(admin: dict = Depends(get_admin_user), days: int = 14):
    """Per-client traffic: lifetime totals (DB) + last N days breakdown by day/node, collected from all nodes"""
    from traffic_collector import traffic_overview
    db = get_db()
    clients = await db.xray_clients.find({}, {"_id": 0}).to_list(1000)
    ov = await traffic_overview(db, days)
    result = []
    for c in clients:
        p = ov["per_client"].get(c["uuid"], {"period_bytes": 0, "nodes": {}, "days": {}})
        result.append({
            "id": c["id"], "uuid": c["uuid"], "name": c["name"], "status": c["status"],
            "total_bytes": c.get("traffic_used_bytes", 0),
            "up_bytes": c.get("traffic_up_bytes", 0), "down_bytes": c.get("traffic_down_bytes", 0),
            "by_node": c.get("traffic_by_node", {}),
            "period_bytes": p["period_bytes"], "period_nodes": p["nodes"], "period_days": p["days"],
            "last_seen": c.get("traffic_last_seen"), "last_node": c.get("traffic_last_node"),
            "limit_gb": c.get("traffic_limit_gb"), "expires_at": c.get("expires_at"),
        })
    result.sort(key=lambda x: x["period_bytes"], reverse=True)
    return {"traffic": result, "per_day": ov["per_day"], "per_node": ov["per_node"], "days": days,
            "timestamp": datetime.now(timezone.utc).isoformat()}


@router.post("/traffic/save")
async def save_traffic_stats(admin: dict = Depends(get_admin_user)):
    """Collect traffic counters from all nodes now (also runs every 10 min)"""
    from traffic_collector import collect_traffic
    await collect_traffic(get_db())
    return {"success": True, "timestamp": datetime.now(timezone.utc).isoformat()}


# ==================== USER ACTIVITY & RKN MONITORING ====================

@router.post("/parse-logs")
async def parse_xray_logs(admin: dict = Depends(get_admin_user)):
    """Parse xray access log and store user activity"""
    db = get_db()
    from services.xray_log_parser import parse_and_store
    result = await parse_and_store(db)
    return result


@router.get("/clients/{client_id}/activity")
async def get_client_activity(
    client_id: str,
    admin: dict = Depends(get_admin_user),
    limit: int = 100,
    rkn_only: bool = False,
    search: Optional[str] = None,
    sort_by: str = "hit_count"
):
    """Get sites visited by a specific client"""
    db = get_db()

    client = await db.xray_clients.find_one({"id": client_id}, {"_id": 0})
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    email_prefix = client["uuid"][:8] + "_" + client.get("name", "user").replace(" ", "_")

    query = {"email": email_prefix}
    if rkn_only:
        query["is_rkn_blocked"] = True
    if search:
        query["$or"] = [
            {"domain": {"$regex": search, "$options": "i"}},
            {"dst_ip": {"$regex": search}}
        ]

    sort_field = "hit_count" if sort_by == "hits" else "last_seen" if sort_by == "recent" else "hit_count"
    sort_dir = -1

    sites = await db.xray_activity.find(query, {"_id": 0}).sort(sort_field, sort_dir).to_list(limit)

    total = await db.xray_activity.count_documents({"email": email_prefix})
    rkn_count = await db.xray_activity.count_documents({"email": email_prefix, "is_rkn_blocked": True})

    return {
        "client": {"id": client["id"], "name": client["name"], "uuid": client["uuid"][:8]},
        "sites": sites,
        "total_sites": total,
        "rkn_violations": rkn_count,
        "limit": limit
    }


@router.get("/rkn-violations")
async def get_all_rkn_violations(admin: dict = Depends(get_admin_user), limit: int = 100):
    """Get all RKN violations across all users"""
    db = get_db()

    violations = await db.xray_activity.find(
        {"is_rkn_blocked": True},
        {"_id": 0}
    ).sort("hit_count", -1).to_list(limit)

    # Enrich with client names
    clients = {}
    for v in violations:
        email = v.get("email", "")
        if email not in clients:
            uuid_prefix = email.split("_")[0] if "_" in email else email
            client = await db.xray_clients.find_one(
                {"uuid": {"$regex": f"^{uuid_prefix}"}},
                {"_id": 0, "name": 1, "id": 1}
            )
            clients[email] = client.get("name", email) if client else email
        v["client_name"] = clients[email]

    total = await db.xray_activity.count_documents({"is_rkn_blocked": True})
    unique_users = len(set(v.get("email") for v in violations))

    return {
        "violations": violations,
        "total": total,
        "unique_users": unique_users
    }


@router.get("/activity-stats")
async def get_activity_stats(admin: dict = Depends(get_admin_user)):
    """Get overall activity statistics"""
    db = get_db()

    total_sites = await db.xray_activity.count_documents({})
    rkn_violations = await db.xray_activity.count_documents({"is_rkn_blocked": True})

    # Top visited sites
    pipeline = [
        {"$group": {"_id": "$domain", "total_hits": {"$sum": "$hit_count"}, "users": {"$addToSet": "$email"}}},
        {"$sort": {"total_hits": -1}},
        {"$limit": 20},
        {"$project": {"domain": "$_id", "total_hits": 1, "user_count": {"$size": "$users"}, "_id": 0}}
    ]
    top_sites = await db.xray_activity.aggregate(pipeline).to_list(20)

    # Top users by activity
    user_pipeline = [
        {"$group": {"_id": "$email", "total_hits": {"$sum": "$hit_count"}, "unique_sites": {"$sum": 1}, "rkn_hits": {"$sum": {"$cond": ["$is_rkn_blocked", "$hit_count", 0]}}}},
        {"$sort": {"total_hits": -1}},
        {"$limit": 20}
    ]
    top_users = await db.xray_activity.aggregate(user_pipeline).to_list(20)

    # Resolve user names
    for u in top_users:
        email = u["_id"]
        uuid_prefix = email.split("_")[0] if "_" in email else email
        client = await db.xray_clients.find_one(
            {"uuid": {"$regex": f"^{uuid_prefix}"}},
            {"_id": 0, "name": 1}
        )
        u["name"] = client.get("name", email) if client else email

    return {
        "total_unique_sites": total_sites,
        "rkn_violations": rkn_violations,
        "top_sites": top_sites,
        "top_users": top_users
    }


# ==================== SUBSCRIPTION ====================
import base64
from fastapi.responses import Response as FastAPIResponse

async def _get_subscription(token: str):
    from services.subscriptions import subscription_response
    return await subscription_response(get_db(), token)


# ==================== REMOTE SERVER SYNC ====================

def _sync_remote_servers(clients: list):
    from services.node_control import control
    return control('sync')
