"""
DNS monitoring and RKN check routes
"""
import os
import uuid
import logging
import httpx
from datetime import datetime, timezone, timedelta
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel

from core.dependencies import require_node_hook, get_db, get_admin_user
from services.privacy import dns_history_enabled, require_browsing_history

router = APIRouter(prefix="/dns", tags=["DNS Monitoring"])
logger = logging.getLogger(__name__)

# Risk zone thresholds
RISK_ZONES = {
    "green": {"max_percent": 5, "name": "Зелёная", "color": "#22c55e"},
    "yellow": {"min_percent": 5, "max_percent": 15, "name": "Жёлтая", "color": "#eab308"},
    "red": {"min_percent": 15, "name": "Красная", "color": "#ef4444"}
}


class DNSLogEntry(BaseModel):
    user_id: Optional[str] = None
    cert_id: Optional[str] = None
    domain: str
    query_type: str = "A"
    client_ip: Optional[str] = None
    timestamp: Optional[str] = None


class DNSLogBatch(BaseModel):
    entries: List[DNSLogEntry]
    server_id: Optional[str] = None


async def check_domain_rkn(domain: str) -> dict:
    """Check if domain is blocked by Roskomnadzor"""
    db = get_db()
    try:
        domain = domain.lower().strip()
        if domain.startswith("www."):
            domain = domain[4:]

        # Check cache first
        cached = await db.rkn_cache.find_one({"domain": domain}, {"_id": 0})
        if cached:
            cached_at = datetime.fromisoformat(cached["checked_at"].replace('Z', '+00:00'))
            if datetime.now(timezone.utc) - cached_at < timedelta(hours=24):
                return cached

        # Check local blocklist
        is_blocked = await db.rkn_blocked_domains.find_one({"domain": domain}) is not None

        result = {
            "domain": domain,
            "is_blocked": is_blocked,
            "block_reason": "Listed in blocklist" if is_blocked else None,
            "checked_at": datetime.now(timezone.utc).isoformat()
        }

        # Cache result
        await db.rkn_cache.update_one(
            {"domain": domain},
            {"$set": result},
            upsert=True
        )

        return result

    except Exception as e:
        logger.warning(f"RKN check failed for {domain}: {e}")
        return {
            "domain": domain,
            "is_blocked": False,
            "error": str(e),
            "checked_at": datetime.now(timezone.utc).isoformat()
        }


async def calculate_user_risk_zone(user_id: str) -> dict:
    """Calculate user's risk zone based on blocked site visits"""
    require_browsing_history()
    db = get_db()
    total_visits = await db.dns_logs.count_documents({"user_id": user_id})

    if total_visits == 0:
        return {"zone": "green", "percent": 0, "total_visits": 0, "blocked_visits": 0}

    blocked_visits = await db.dns_logs.count_documents({
        "user_id": user_id,
        "is_blocked": True
    })

    percent = (blocked_visits / total_visits) * 100

    if percent >= RISK_ZONES["red"]["min_percent"]:
        zone = "red"
    elif percent >= RISK_ZONES["yellow"]["min_percent"]:
        zone = "yellow"
    else:
        zone = "green"

    return {
        "zone": zone,
        "percent": round(percent, 2),
        "total_visits": total_visits,
        "blocked_visits": blocked_visits,
        "zone_info": RISK_ZONES[zone]
    }


async def update_user_risk_zone(user_id: str):
    """Update user's risk zone and create alert if needed"""
    if not dns_history_enabled():
        return
    db = get_db()
    risk_data = await calculate_user_risk_zone(user_id)

    await db.users.update_one(
        {"id": user_id},
        {"$set": {
            "risk_zone": risk_data["zone"],
            "risk_percent": risk_data["percent"],
            "risk_updated_at": datetime.now(timezone.utc).isoformat()
        }}
    )


@router.post("/log")
async def log_dns_query(data: DNSLogEntry, background_tasks: BackgroundTasks, node_hook=Depends(require_node_hook)):
    """Log DNS query from VPN server"""
    if not dns_history_enabled():
        return {"success": True, "stored": False, "log_id": None, "is_blocked": False}
    db = get_db()
    now = datetime.now(timezone.utc)

    user_id = data.user_id
    if not user_id and data.cert_id:
        cert = await db.certificates.find_one({"id": data.cert_id}, {"_id": 0})
        if cert:
            user_id = cert.get("user_id")

    if not user_id and data.client_ip:
        recent_conn = await db.connection_logs.find_one(
            {"client_ip": data.client_ip},
            {"_id": 0},
            sort=[("timestamp", -1)]
        )
        if recent_conn:
            user_id = recent_conn.get("user_id")

    domain = data.domain.lower().strip()
    if domain.endswith("."):
        domain = domain[:-1]

    rkn_result = await check_domain_rkn(domain)

    log_entry = {
        "id": str(uuid.uuid4()),
        "user_id": user_id,
        "cert_id": data.cert_id,
        "domain": domain,
        "query_type": data.query_type,
        "client_ip": data.client_ip,
        "is_blocked": rkn_result.get("is_blocked", False),
        "block_reason": rkn_result.get("block_reason"),
        "timestamp": data.timestamp or now.isoformat()
    }

    await db.dns_logs.insert_one(log_entry)

    await db.domain_stats.update_one(
        {"domain": domain},
        {
            "$inc": {"visit_count": 1},
            "$set": {
                "is_blocked": rkn_result.get("is_blocked", False),
                "last_visit": now.isoformat()
            },
            "$setOnInsert": {"first_visit": now.isoformat()}
        },
        upsert=True
    )

    if user_id:
        background_tasks.add_task(update_user_risk_zone, user_id)

    return {"success": True, "log_id": log_entry["id"], "is_blocked": rkn_result.get("is_blocked", False)}


@router.post("/log-batch")
async def log_dns_batch(data: DNSLogBatch, background_tasks: BackgroundTasks, node_hook=Depends(require_node_hook)):
    """Log multiple DNS queries at once"""
    if not dns_history_enabled():
        return {"success": True, "stored": False, "processed": 0, "blocked_found": 0}
    processed = 0
    blocked_count = 0

    for entry in data.entries:
        result = await log_dns_query(entry, background_tasks)
        processed += 1
        if result.get("is_blocked"):
            blocked_count += 1

    return {
        "success": True,
        "processed": processed,
        "blocked_found": blocked_count
    }


@router.get("/check/{domain}")
async def check_domain(domain: str, admin: dict = Depends(get_admin_user)):
    require_browsing_history()
    """Check if a specific domain is blocked"""
    result = await check_domain_rkn(domain)
    return result


@router.get("/top-blocked")
async def get_top_blocked_domains(limit: int = 50, admin: dict = Depends(get_admin_user)):
    """Get top blocked domains by visit count"""
    require_browsing_history()
    db = get_db()
    pipeline = [
        {"$match": {"is_blocked": True}},
        {"$group": {"_id": "$domain", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}},
        {"$limit": limit}
    ]

    domains = await db.dns_logs.aggregate(pipeline).to_list(limit)
    return {"domains": [{"domain": d["_id"], "visits": d["count"]} for d in domains]}


@router.get("/user-stats/{user_id}")
async def get_user_dns_stats(user_id: str, admin: dict = Depends(get_admin_user)):
    """Get DNS stats for a specific user"""
    require_browsing_history()
    db = get_db()
    risk_data = await calculate_user_risk_zone(user_id)

    pipeline = [
        {"$match": {"user_id": user_id}},
        {"$group": {"_id": "$domain", "count": {"$sum": 1}, "is_blocked": {"$first": "$is_blocked"}}},
        {"$sort": {"count": -1}},
        {"$limit": 50}
    ]
    top_domains = await db.dns_logs.aggregate(pipeline).to_list(50)

    user = await db.users.find_one({"id": user_id}, {"_id": 0, "full_name": 1, "first_name": 1})

    return {
        "user_id": user_id,
        "user_name": user.get("full_name") or user.get("first_name") if user else "Unknown",
        "risk_zone": risk_data,
        "top_domains": top_domains
    }


@router.post("/import-blocklist")
async def import_rkn_blocklist(admin: dict = Depends(get_admin_user)):
    """Import RKN blocklist from public sources"""
    db = get_db()
    try:
        logger.info("Starting blocklist import...")

        async with httpx.AsyncClient(timeout=60.0) as client:
            sources = [
                "https://reestr.rublacklist.net/api/v3/domains/",
            ]

            for source_url in sources:
                try:
                    response = await client.get(source_url)
                    if response.status_code == 200:
                        data = response.json()
                        domains = data if isinstance(data, list) else data.get("domains", [])

                        if domains:
                            now = datetime.now(timezone.utc).isoformat()
                            imported = 0

                            for domain_entry in domains[:5000]:
                                domain = domain_entry.lower().strip() if isinstance(domain_entry, str) else domain_entry.get("domain", "").lower().strip()
                                if domain and "." in domain:
                                    await db.rkn_blocked_domains.update_one(
                                        {"domain": domain},
                                        {"$set": {"domain": domain, "imported_at": now}},
                                        upsert=True
                                    )
                                    imported += 1

                            logger.info(f"Blocklist import completed: {imported} domains")
                            return {"success": True, "imported": imported}
                except Exception as e:
                    logger.warning(f"Failed to fetch from {source_url}: {e}")
                    continue

        return {"success": False, "error": "All sources failed"}

    except Exception as e:
        logger.error(f"Blocklist import failed: {e}")
        return {"success": False, "error": str(e)}
