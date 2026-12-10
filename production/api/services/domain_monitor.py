"""Client domain monitoring: Xray access logs from all nodes checked against the RKN registry."""
import asyncio
import logging
from datetime import datetime, timezone, timedelta

import httpx
from pymongo import UpdateOne, UpdateMany
from services.privacy import dns_history_enabled

logger = logging.getLogger(__name__)

RKN_URL = "https://antifilter.download/list/domains.lst"
RKN_SOURCE = "antifilter"
RKN_MIN_EXPECTED = 100000
RETENTION_DAYS = 90
_import_lock = asyncio.Lock()


def import_running():
    return _import_lock.locked()


def domain_suffixes(domain):
    parts = domain.lower().strip(".").split(".")
    return [".".join(parts[i:]) for i in range(len(parts) - 1)]


async def rkn_matches(db, domains):
    candidates = list({s for d in domains for s in domain_suffixes(d)})
    found = set()
    for i in range(0, len(candidates), 5000):
        async for doc in db.rkn_blocked_domains.find({"domain": {"$in": candidates[i:i + 5000]}}, {"_id": 0, "domain": 1}):
            found.add(doc["domain"])
    return {d: next((s for s in domain_suffixes(d) if s in found), None) for d in domains}


async def _dedupe_rkn(db):
    pipeline = [{"$group": {"_id": "$domain", "ids": {"$push": "$_id"}, "n": {"$sum": 1}}}, {"$match": {"n": {"$gt": 1}}}]
    async for dup in db.rkn_blocked_domains.aggregate(pipeline, allowDiskUse=True):
        await db.rkn_blocked_domains.delete_many({"_id": {"$in": dup["ids"][1:]}})


async def recheck_client_domains(db):
    if not dns_history_enabled():
        return 0
    domains = await db.client_domains.distinct("domain")
    matches = await rkn_matches(db, domains)
    ops = [UpdateMany({"domain": d}, {"$set": {"is_rkn": bool(m), "rkn_match": m}}) for d, m in matches.items()]
    for i in range(0, len(ops), 2000):
        await db.client_domains.bulk_write(ops[i:i + 2000], ordered=False)
    return len(domains)


async def import_rkn(db):
    if _import_lock.locked():
        return {"success": False, "error": "Импорт уже идёт"}
    async with _import_lock:
        started = datetime.now(timezone.utc).isoformat()
        total = 0
        try:
            await _dedupe_rkn(db)
            await db.rkn_blocked_domains.create_index("domain", unique=True)
            batch = []
            async with httpx.AsyncClient(timeout=httpx.Timeout(180.0)) as client:
                async with client.stream("GET", RKN_URL) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        d = line.strip().lower().strip(".")
                        if not d or d.startswith("#") or "." not in d or " " in d:
                            continue
                        batch.append(UpdateOne(
                            {"domain": d},
                            {"$set": {"source": RKN_SOURCE, "imported_at": started},
                             "$setOnInsert": {"domain": d, "reason": "Реестр Роскомнадзора", "added_at": started}},
                            upsert=True))
                        if len(batch) >= 5000:
                            await db.rkn_blocked_domains.bulk_write(batch, ordered=False)
                            total += len(batch)
                            batch = []
            if batch:
                await db.rkn_blocked_domains.bulk_write(batch, ordered=False)
                total += len(batch)
            if total < RKN_MIN_EXPECTED:
                raise RuntimeError(f"Registry too small: {total}")
            # Drop domains no longer in the registry; manually added entries have no source.
            removed = await db.rkn_blocked_domains.delete_many(
                {"source": {"$exists": True}, "imported_at": {"$ne": started}})
            rechecked = await recheck_client_domains(db)
            await db.rkn_import_logs.insert_one({
                "created_at": datetime.now(timezone.utc).isoformat(), "imported_count": total,
                "removed_count": removed.deleted_count, "source": RKN_URL, "status": "success"})
            logger.info(f"RKN import: {total} domains, {removed.deleted_count} removed, {rechecked} client domains rechecked")
            return {"success": True, "imported": total}
        except Exception as e:
            logger.error(f"RKN import failed: {e}", exc_info=True)
            await db.rkn_import_logs.insert_one({
                "created_at": datetime.now(timezone.utc).isoformat(), "imported_count": total,
                "source": RKN_URL, "status": "failed", "error": str(e)[:300]})
            return {"success": False, "error": str(e)[:300]}


async def collect_domains(db):
    if not dns_history_enabled():
        return {"pairs": 0, "nodes": {}, "disabled": True}
    from services.node_control import control
    result = await asyncio.to_thread(control, "domains")
    now = datetime.now(timezone.utc).isoformat()
    pairs, status = {}, {}
    for node, data in result.items():
        if not isinstance(data, dict) or "pairs" not in data:
            status[node] = {"ok": False, "error": (data or {}).get("error") if isinstance(data, dict) else None, "at": now}
            continue
        status[node] = {"ok": True, "lines": data.get("lines", 0), "pairs": len(data["pairs"]), "at": now}
        for uid, domain, hits, first, last in data["pairs"]:
            p = pairs.setdefault((uid, domain), [0, first, last, set()])
            p[0] += hits
            p[1] = min(p[1], first)
            p[2] = max(p[2], last)
            p[3].add(node)
    if pairs:
        await db.client_domains.create_index([("uid", 1), ("domain", 1)], unique=True)
        await db.client_domains.create_index("is_rkn")
        await db.client_domains.create_index("last_seen")
        matches = await rkn_matches(db, {d for _, d in pairs})
        ops = [UpdateOne({"uid": uid, "domain": d}, {
            "$inc": {"hits": hits}, "$min": {"first_seen": first}, "$max": {"last_seen": last},
            "$addToSet": {"nodes": {"$each": sorted(nodes)}},
            "$set": {"is_rkn": bool(matches[d]), "rkn_match": matches[d], "updated_at": now}}, upsert=True)
            for (uid, d), (hits, first, last, nodes) in pairs.items()]
        for i in range(0, len(ops), 2000):
            await db.client_domains.bulk_write(ops[i:i + 2000], ordered=False)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    await db.client_domains.delete_many({"last_seen": {"$lt": cutoff}})
    await db.domain_monitor_state.update_one({"_id": "nodes"}, {"$set": {"nodes": status, "updated_at": now}}, upsert=True)
    return {"pairs": len(pairs), "nodes": status}
