"""Owner-scoped game operations reuse console idempotency, RBAC and audit."""
from datetime import timedelta
from services.admin_console.access import require
from services.admin_console.common import audit, mutate
from services.mobile_account import fail, now
from . import service as game


async def overview(db, actor):
    require(actor, "brew.read")
    config, revision = await game.settings(db)
    today = game.game_day(now(), config)
    rows = await db.brew_days.find({"day": today}).to_list(None)
    active = [r for r in rows if r["taps"]]
    week = (now() - timedelta(days=7)).date().isoformat()
    month = (now() - timedelta(days=30)).date().isoformat()
    history = await db.brew_days.find({"day": {"$gte": month}, "taps": {"$gt": 0}}).to_list(None)
    metrics = {"daily_players": len(active), "weekly_players": len({r["owner"] for r in history if r["day"] >= week}),
        "monthly_players": len({r["owner"] for r in history}), "daily_taps": sum(r["taps"] for r in rows),
        "average_taps": sum(r["taps"] for r in rows) / max(1, len(active)), "full_cups": sum(r["complete"] for r in rows),
        "credited_seconds": sum(r["earned_seconds"] for r in rows), "used_seconds": sum(r["vpn_seconds"] for r in rows),
        "traffic_bytes": sum(r["traffic_bytes"] for r in rows), "completed_tasks": sum(len(r["tasks"]) for r in rows)}
    players = await db.brew_profiles.find({"merged_into": {"$exists": False}}).sort("risk", -1).limit(100).to_list(100)
    leases = await db.brew_leases.find({"status": {"$in": ["ready", "active", "pending", "closing"]}}).to_list(None)
    metrics["concurrent_connections"] = sum(r["status"] == "active" for r in leases)
    nodes = await db.brew_nodes.find({}, {"secret_hash": 0}).to_list(100)
    seasons = await db.brew_seasons.find({}).sort("_id", -1).limit(24).to_list(24)
    claims = await db.brew_prize_claims.find({}, {"contact_encrypted": 0, "tracking_encrypted": 0}).sort("created_at", -1).limit(100).to_list(100)
    return {"settings": config, "revision": revision, "metrics": metrics, "players": players,
        "nodes": nodes, "seasons": seasons, "claims": claims,
        "measurement_notes": "Стоимость обслуживания, конверсия и пиковая нагрузка требуют привязки счетов и метрик инфраструктуры. Неизмеренные показатели не подменяются нулями."}


async def save_settings(db, actor, body, key):
    require(actor, "brew.manage")
    async def operation(session):
        before, revision = await game.settings(db, session)
        if revision != body.revision:
            fail(409, "Настройки изменились. Обновите страницу.")
        values = body.settings.model_dump()
        if body.settings.new_connections:
            for identity in body.settings.node_pool:
                node = await db.brew_nodes.find_one({"_id": identity, "country": "KG", "status": "active"}, session=session)
                if not node or node.get("protocol_version") != 1:
                    fail(409, "Бесплатный пул должен содержать проверенные узлы Кыргызстана с агентом ограничений")
            if not body.settings.node_pool:
                fail(409, "Сначала настройте кыргызстанский пул")
        await db.brew_settings.update_one({"_id": "current"}, {"$set": {"settings": values, "revision": revision + 1}}, upsert=True, session=session)
        await audit(db, actor, "brew.settings", "brew_settings", "current", {"reason": body.reason, "before": before, "changes": values}, session=session)
        return {"saved": True, "revision": revision + 1}
    return await mutate(db, actor, "brew.settings", body.model_dump(), key, operation)


async def moderate(db, owner, actor, body, key):
    require(actor, "brew.manage")
    async def operation(session):
        profile = await game.lock_player(db, owner, session)
        config, _ = await game.settings(db, session)
        await game.expire(db, profile, session)
        action = body.action
        if action in {"freeze", "restore", "disqualify"}:
            value = {"freeze": "frozen", "restore": "eligible", "disqualify": "disqualified"}[action]
            profile["moderation"] = value
            if action=="restore":
                profile["risk"]=0
                await db.brew_risks.update_many({"owner":owner},{"$set":{"reviewed_at":now().isoformat(),"reviewed_by":actor["sub"]}},session=session)
            # Past, unapproved seasons can be re-reviewed after moderation.
            rows = await db.brew_scores.find({"owner": owner}, session=session).to_list(None)
            for score in rows:
                season = await db.brew_seasons.find_one({"_id": score["season"]}, session=session)
                if not season or season["status"] != "approved":
                    await db.brew_scores.update_one({"_id": score["_id"]}, {"$set": {"status": value}}, session=session)
                    if season:
                        await db.brew_seasons.update_one({"_id": season["_id"]}, {"$inc": {"revision": 1}}, session=session)
        elif action == "credit":
            if body.seconds <= 0:
                fail(422, "Укажите положительную награду")
            await game.credit(db, profile, "manual:" + actor["sub"] + ":" + key, body.seconds, config, session)
        else:
            lot = await db.brew_lots.find_one({"_id": body.grant_id, "owner": owner}, session=session)
            if not lot:
                fail(404, "Начисление не найдено")
            # Never erase immutable history or create a negative prepaid balance.
            amount = lot["remaining"]
            await db.brew_lots.update_one({"_id": lot["_id"]}, {"$set": {"remaining": 0, "reversed": True}}, session=session)
            profile["balance"] -= amount
            await game.ledger(db, owner, "reverse:" + lot["_id"], "manual_reversal", -amount, session, reason=body.reason)
        await game.persist(db, profile, session)
        await audit(db, actor, "brew." + action, "brew_player", owner, {"reason": body.reason, "seconds": body.seconds, "grant_id": body.grant_id}, session=session)
        return {"saved": True}
    return await mutate(db, actor, "brew.moderate:" + owner, body.model_dump(), key, operation)
