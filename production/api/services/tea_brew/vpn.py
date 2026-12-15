"""Short node-enforced KG leases, with usage accepted only from a scoped node.

A player retains the active lease lock until a terminal node receipt arrives.
Closing the UI or losing the API cannot mint another overlapping grant. Failed
connections consume no time. Expiry is enforced by kernel nftables timeouts.
"""
import copy
import hmac
import math
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from services.billing import transaction
from services import mobile_account as mobile
from . import service as game


async def paid(db, owner):
    if owner.startswith("guest_"):
        return False
    rows = await db.xray_clients.find({"user_id": owner, "is_service": {"$ne": True}}).limit(100).to_list(100)
    return any([await mobile.allowed_profile(db, row, owner) for row in rows])


async def config(db, payload, body):
    if await paid(db, payload["sub"]):
        # Never charge game time while an existing paid entitlement applies.
        return await mobile.vpn_config(db, payload, body.model_dump())
    async def operation(session):
        owner = payload["sub"]
        profile = await game.lock_player(db, owner, session)
        settings, _ = await game.settings(db, session)
        await game.expire(db, profile, session)
        stamp = mobile.now()
        day = await game.daily(db, owner, game.game_day(stamp, settings), session)
        if not profile["balance"]:
            mobile.fail(403, "Заварите чай, чтобы получить бесплатное время VPN")
        if day["traffic_bytes"] >= settings["daily_traffic_bytes"]:
            mobile.fail(403, "Дневной лимит бесплатного трафика исчерпан")
        active = await db.brew_leases.find_one({"owner": owner, "status": {"$in": ["pending", "ready", "active", "closing"]}}, session=session)
        if active and active["device"] != payload["device"]:
            mobile.fail(409, "Бесплатный VPN уже используется на другом устройстве")
        if active and active["status"] == "closing":
            mobile.fail(409, "Дождитесь подтверждения отключения предыдущего сеанса")
        if active and active["expires_at"] <= stamp.isoformat():
            # Do not release unacknowledged usage; the node will send its final receipt.
            await db.brew_leases.update_one({"_id": active["_id"]}, {"$set": {"status": "closing"}}, session=session)
            await game.persist(db, profile, session)
            return {"pending": True, "message": "Ожидаем подтверждение завершения сеанса"}
        if not active and not settings["new_connections"]:
            mobile.fail(503, "Новые бесплатные подключения временно приостановлены")
        if active:
            node = await db.brew_nodes.find_one({"_id": active["node_id"]}, session=session)
            if active["day"] != day["day"]:
                await db.brew_leases.update_one({"_id": active["_id"]}, {"$set": {"status": "closing"}}, session=session)
                await game.persist(db, profile, session)
                return {"pending": True, "message": "Обновляем дневной лимит подключения"}
        else:
            node = await db.brew_nodes.find_one({"_id": {"$in": settings["node_pool"]}, "country": "KG", "status": "active",
                "protocol_version": 1, "last_seen_at": {"$gt": (stamp - timedelta(seconds=10)).isoformat()}}, session=session)
        if (not node or node.get("country") != "KG" or node.get("status") != "active"
                or node.get("last_seen_at", "") <= (stamp - timedelta(seconds=10)).isoformat()):
            mobile.fail(503, "Бесплатный сервер Кыргызстана недоступен. Попробуйте позже.")
        lot = await db.brew_lots.find({"owner": owner, "remaining": {"$gt": 0}}, session=session).sort("expires_at", 1).limit(1).to_list(1)
        if not lot:
            mobile.fail(503, "Баланс требует сверки. Обратитесь в поддержку.")
        deadline = min(stamp + timedelta(seconds=min(30, profile["balance"])), datetime.fromisoformat(lot[0]["expires_at"]),
                       game.next_reset(stamp, settings), datetime.fromtimestamp(payload["exp"], timezone.utc))
        if (deadline - stamp).total_seconds() < 1:
            mobile.fail(403, "Время доступа истекает. Обновите баланс.")
        if not active:
            # Touching the node serializes port allocation across all players.
            await db.brew_nodes.update_one({"_id": node["_id"]}, {"$inc": {"revision": 1}}, session=session)
            used = await db.brew_leases.find({"node_id": node["_id"], "status": {"$in": ["pending", "ready", "active", "closing"]}}, session=session).to_list(None)
            ports = {r["port"] for r in used}
            port = next((p for p in range(node["port_start"], node["port_end"] + 1) if p not in ports), None)
            if port is None:
                mobile.fail(503, "Бесплатный сервер занят. Попробуйте позже.")
            active = {"_id": "bvl_" + secrets.token_urlsafe(18), "owner": owner, "device": payload["device"],
                "node_id": node["_id"], "port": port, "uuid": str(uuid.uuid4()), "day": day["day"],
                "status": "pending", "created_at": stamp.isoformat(), "expires_at": deadline.isoformat(),
                "active_ms": 0, "charged_seconds": 0, "bytes": 0, "sequence": -1,
                "speed_mbps": settings["speed_mbps"], "byte_budget": settings["daily_traffic_bytes"] - day["traffic_bytes"]}
            await db.brew_leases.insert_one(active, session=session)
        else:
            active["expires_at"] = deadline.isoformat()
            await db.brew_leases.update_one({"_id": active["_id"]}, {"$set": {"expires_at": active["expires_at"]}}, session=session)
        await game.persist(db, profile, session)
        if active["status"] == "pending":
            return {"pending": True, "message": "Подготавливаем бесплатное подключение"}
        outbound = {"tag": "proxy", "protocol": "vless", "settings": {"vnext": [{"address": node["host"], "port": active["port"],
            "users": [{"id": active["uuid"], "encryption": "none"}]}]},
            "streamSettings": {"network": "tcp", "security": "tls", "tlsSettings": {"serverName": node["server_name"], "allowInsecure": False}}}
        return {"country": "KG", "profile_id": active["_id"], "expires_at": active["expires_at"], "refresh_after": 10,
            "config": {"outbounds": [outbound], "teavpn": {"kill_switch": True}}, "access": "tea_brew"}
    return await transaction(db, operation)


async def disconnect(db, owner):
    async def operation(session):
        await game.lock_player(db, owner, session)
        rows = await db.brew_leases.find({"owner": owner, "status": {"$in": ["pending", "ready", "active"]}}, session=session).to_list(10)
        for row in rows:
            await db.brew_leases.update_one({"_id": row["_id"]}, {"$set": {"status": "closing"}}, session=session)
        return {"closing": bool(rows)}
    return await transaction(db, operation)


async def node_sync(db, node_id, secret, body):
    node = await db.brew_nodes.find_one({"_id": node_id, "country": "KG", "status": "active"})
    if not node or not secret or not hmac.compare_digest(node.get("secret_hash", ""), mobile.digest(secret)):
        mobile.fail(401, "Недействительный узел")
    stamp = mobile.now()
    for receipt in body.receipts:
        async def operation(session):
            row = await db.brew_leases.find_one({"_id": receipt.lease_id, "node_id": node_id}, session=session)
            if not row:
                mobile.fail(404, "Разрешение не найдено")
            if receipt.sequence <= row["sequence"]:
                return
            if row["status"] in {"closed", "failed"}:
                return
            if receipt.active_ms < row["active_ms"] or receipt.bytes < row["bytes"]:
                mobile.fail(409, "Счётчики узла не могут уменьшаться")
            age = max(0, (min(stamp, datetime.fromisoformat(row["expires_at"])) - datetime.fromisoformat(row["created_at"])).total_seconds())
            if receipt.active_ms > age * 1000 + 1000 or receipt.bytes > row["byte_budget"] + 65536:
                mobile.fail(422, "Счётчики превышают разрешение")
            profile = await db.brew_profiles.find_one({"_id": row["owner"]}, session=session)
            if profile and profile.get("deleted_at"):
                # The node must still receive a close acknowledgement after
                # erasure, without recreating daily play records or messages.
                await db.brew_leases.update_one({"_id": row["_id"]}, {"$set": {
                    "sequence": receipt.sequence, "active_ms": receipt.active_ms, "bytes": receipt.bytes,
                    "status": "closed" if receipt.state in {"closed", "failed"} else "closing",
                    "last_receipt_at": stamp.isoformat()}}, session=session)
                return
            profile = await game.lock_player(db, row["owner"], session)
            config, _ = await game.settings(db, session)
            day = await game.daily(db, row["owner"], row["day"], session)
            whole = math.ceil(receipt.active_ms / 1000)
            usage = max(0, whole - row["charged_seconds"])
            # A newly paid customer immediately stops spending their free wallet.
            has_paid = await paid(db, row["owner"])
            if usage and not has_paid:
                debited = await game.consume(db, profile, usage, f"usage:{row['_id']}:{receipt.sequence}", session)
                day["vpn_seconds"] += debited
            day["traffic_bytes"] += receipt.bytes - row["bytes"]
            await game.daily_rewards(db, profile, day, config, session,target_season=game.season_id(datetime.fromisoformat(row["created_at"])))
            status = receipt.state
            if row["status"] == "closing" or has_paid or profile["balance"] <= 0 or day["traffic_bytes"] >= config["daily_traffic_bytes"]:
                status = "closed" if receipt.state in {"closed", "failed"} else "closing"
            elif status not in {"closed", "failed"} and row["expires_at"] <= stamp.isoformat():
                status = "closing"
            await db.brew_leases.update_one({"_id": row["_id"]}, {"$set": {
                "sequence": receipt.sequence, "active_ms": receipt.active_ms, "charged_seconds": whole,
                "bytes": receipt.bytes, "status": status, "last_receipt_at": stamp.isoformat()}}, session=session)
            await game.persist(db, profile, session)
            if profile["balance"] == 0:
                await game.notify(db, profile["_id"], "empty:" + row["_id"], "Бесплатное время закончилось. Заварите ещё чай_", session)
            elif profile["balance"] <= 60:
                await game.notify(db,profile["_id"],"low:"+row["_id"],"Осталось меньше минуты бесплатного VPN_",session)
        await transaction(db, operation)
    await db.brew_nodes.update_one({"_id": node_id}, {"$set": {"last_seen_at": stamp.isoformat(), "protocol_version": 1}})
    rows = await db.brew_leases.find({"node_id": node_id, "status": {"$in": ["pending", "ready", "active", "closing"]}}).to_list(1000)
    grants = [{k: row[k] for k in ("_id", "port", "uuid", "expires_at", "speed_mbps", "byte_budget", "status", "created_at", "day")}
        for row in rows]
    # This endpoint is node-only. It never accepts user bearer credentials.
    return {"server_time": stamp.isoformat(), "grants": grants}
