"""Admin views of the domains Xray clients visit, with RKN registry matches."""
import re
from typing import Optional

from fastapi import APIRouter, Depends

from core.dependencies import get_db, get_admin_user
from services.privacy import require_browsing_history

router = APIRouter(prefix="/admin/xray/domains", tags=["XRay Domains"],
                   dependencies=[Depends(get_admin_user), Depends(require_browsing_history)])


async def _clients(db):
    rows = await db.xray_clients.find({}, {"_id": 0, "uuid": 1, "name": 1, "id": 1, "is_service": 1, "status": 1}).to_list(10000)
    return {c["uuid"][:8]: c for c in rows}


async def _service_uids(db):
    return [uid for uid, c in (await _clients(db)).items() if c.get("is_service")]


def _named(row, clients):
    c = clients.get(row.get("uid"), {})
    row["client_name"] = c.get("name") or f"неизвестный ({row.get('uid')})"
    row["client_id"] = c.get("id")
    row["client_status"] = c.get("status")
    return row


@router.get("/summary")
async def summary(admin: dict = Depends(get_admin_user)):
    db = get_db()
    skip = {"uid": {"$nin": await _service_uids(db)}}
    state = await db.domain_monitor_state.find_one({"_id": "nodes"}, {"_id": 0}) or {}
    rkn = {**skip, "is_rkn": True}
    hits = await db.client_domains.aggregate([{"$match": skip}, {"$group": {"_id": None, "h": {"$sum": "$hits"}}}]).to_list(1)
    rkn_hits = await db.client_domains.aggregate([{"$match": rkn}, {"$group": {"_id": None, "h": {"$sum": "$hits"}}}]).to_list(1)
    return {
        "total_hits": hits[0]["h"] if hits else 0,
        "rkn_hits": rkn_hits[0]["h"] if rkn_hits else 0,
        "unique_domains": len(await db.client_domains.distinct("domain", skip)),
        "rkn_domains": len(await db.client_domains.distinct("domain", rkn)),
        "clients": len(await db.client_domains.distinct("uid", skip)),
        "rkn_clients": len(await db.client_domains.distinct("uid", rkn)),
        "nodes": state.get("nodes", {}),
        "updated_at": state.get("updated_at"),
    }


@router.get("/violations")
async def violations(admin: dict = Depends(get_admin_user), limit: int = 300):
    db = get_db()
    clients = await _clients(db)
    rows = await db.client_domains.find({"is_rkn": True, "uid": {"$nin": await _service_uids(db)}}, {"_id": 0}) \
        .sort("last_seen", -1).to_list(min(limit, 2000))
    return [_named(r, clients) for r in rows]


@router.get("/top")
async def top(admin: dict = Depends(get_admin_user), limit: int = 100, search: Optional[str] = None, rkn_only: bool = False):
    db = get_db()
    match = {"uid": {"$nin": await _service_uids(db)}}
    if search:
        match["domain"] = {"$regex": re.escape(search.strip().lower())}
    if rkn_only:
        match["is_rkn"] = True
    pipeline = [
        {"$match": match},
        {"$group": {"_id": "$domain", "hits": {"$sum": "$hits"}, "clients": {"$addToSet": "$uid"},
                    "last_seen": {"$max": "$last_seen"}, "is_rkn": {"$max": "$is_rkn"}, "rkn_match": {"$max": "$rkn_match"}}},
        {"$sort": {"hits": -1}}, {"$limit": min(limit, 1000)},
        {"$project": {"_id": 0, "domain": "$_id", "hits": 1, "client_count": {"$size": "$clients"},
                      "last_seen": 1, "is_rkn": 1, "rkn_match": 1}},
    ]
    return await db.client_domains.aggregate(pipeline, allowDiskUse=True).to_list(None)


@router.get("/clients")
async def clients_overview(admin: dict = Depends(get_admin_user)):
    db = get_db()
    clients = await _clients(db)
    pipeline = [
        {"$match": {"uid": {"$nin": await _service_uids(db)}}},
        {"$group": {"_id": "$uid", "domains": {"$sum": 1}, "hits": {"$sum": "$hits"},
                    "rkn_domains": {"$sum": {"$cond": ["$is_rkn", 1, 0]}},
                    "rkn_hits": {"$sum": {"$cond": ["$is_rkn", "$hits", 0]}}, "last_seen": {"$max": "$last_seen"}}},
        {"$sort": {"rkn_domains": -1, "hits": -1}},
    ]
    rows = await db.client_domains.aggregate(pipeline).to_list(None)
    result = []
    for r in rows:
        r["uid"] = r.pop("_id")
        r["rkn_percent"] = round(100 * r["rkn_hits"] / r["hits"], 1) if r["hits"] else 0
        result.append(_named(r, clients))
    return result


@router.get("/client/{uid}")
async def client_domains(uid: str, admin: dict = Depends(get_admin_user), search: Optional[str] = None,
                         rkn_only: bool = False, limit: int = 500):
    db = get_db()
    query = {"uid": uid[:8]}
    if search:
        query["domain"] = {"$regex": re.escape(search.strip().lower())}
    if rkn_only:
        query["is_rkn"] = True
    rows = await db.client_domains.find(query, {"_id": 0}).sort([("is_rkn", -1), ("hits", -1)]).to_list(min(limit, 5000))
    return {"client": _named({"uid": uid[:8]}, await _clients(db)), "domains": rows}


@router.post("/collect")
async def collect_now(admin: dict = Depends(get_admin_user)):
    from services.domain_monitor import collect_domains
    return await collect_domains(get_db())
