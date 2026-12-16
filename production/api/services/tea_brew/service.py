"""Transactional economy; one player document serializes every balance/score mutation.

MongoDB must be a replica set (the same requirement as existing billing). Never
fall back to nontransactional writes. UTC storage, Moscow game boundaries.
"""
import copy
import hashlib
import json
import math
import secrets
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from services.billing import transaction
from services.mobile_account import fail, digest, now
from .models import Settings, Taps

MSK = ZoneInfo("Europe/Moscow")
CUPS = ["TEA BASIC", "MATCHA", "SENCHA", "DARK TEA", "TEA ULTRA", "TEA LEGEND"]


def game_day(at, settings):
    return (at.astimezone(MSK) - timedelta(hours=settings["reset_hour_msk"])).date().isoformat()


def season_id(at):
    return at.astimezone(MSK).strftime("%Y-%m")


def next_reset(at, settings):
    local = at.astimezone(MSK)
    boundary = local.replace(hour=settings["reset_hour_msk"], minute=0, second=0, microsecond=0)
    if boundary <= local:
        boundary += timedelta(days=1)
    return boundary.astimezone(timezone.utc)


async def ensure_indexes(db):
    for collection, fields in {
        "brew_lots": [[("owner", 1), ("remaining", 1), ("expires_at", 1)]],
        "brew_ledger": [[("owner", 1), ("created_at", -1)]],
        "brew_days": [[("owner", 1), ("day", -1)]],
        "brew_scores": [[("season", 1), ("points", -1), ("active_days", -1), ("full_cups", -1), ("reached_at", 1), ("owner", 1)]],
        "brew_profiles": [[("merged_into", 1)]],
        "brew_leases": [[("owner", 1), ("status", 1)], [("node_id", 1), ("status", 1)]],
        "brew_notifications": [[("owner", 1), ("created_at", -1)]],
        "brew_batches": [[("owner", 1), ("created_at", -1)]],
        "brew_tap_sessions": [[("expires_at", 1)]],
        "brew_risks": [[("owner", 1), ("created_at", -1)]],
        # Materialize all namespaces before the first concurrent transaction.
        # Implicit collection creation can produce unlabelled WriteConflict on
        # MongoDB 7 and is not retried by with_transaction.
        "brew_events": [[("owner", 1), ("at_ms", 1)]],
        "brew_awards": [[("owner", 1), ("season", 1), ("source", 1)],[("owner",1),("day",1)]],
        "brew_seasons": [[("status", 1)]],
        "brew_prize_claims": [[("owner", 1), ("status", 1)]],
        "brew_settings": [[("revision", 1)]],
        "brew_identity_revocations": [[("status", 1)]],
        "brew_deletions": [[("status", 1)]],
    }.items():
        for field in fields:
            await db[collection].create_index(field)
    await db.brew_auth_requests.create_index("purge_at", expireAfterSeconds=0)
    await db.brew_signup_networks.create_index("purge_at", expireAfterSeconds=0, name="brew_signup_network_expiry")
    await db.users.create_index("apple_sub", unique=True, partialFilterExpression={"apple_sub": {"$type": "string"}})


async def settings(db, session=None):
    row = await db.brew_settings.find_one({"_id": "current"}, session=session)
    return Settings.model_validate((row or {}).get("settings", {})).model_dump(), (row or {}).get("revision", 0)


async def lock_player(db, owner, session):
    await db.brew_profiles.update_one({"_id": owner}, {"$setOnInsert": {
        "nickname": "Tea_" + digest(owner)[:8], "balance": 0, "streak": 0, "best_streak": 0,
        "public_id": secrets.token_urlsafe(12),
        "badges": [],
        "cups": ["TEA BASIC"], "selected_cup": "TEA BASIC", "created_at": now().isoformat(),
        "marketing_notifications": False, "haptics": True, "risk": 0,
    }, "$inc": {"revision": 1}}, upsert=True, session=session)
    profile = await db.brew_profiles.find_one({"_id": owner}, session=session)
    if profile.get("deleted_at"):
        fail(401, "Профиль удалён")
    if profile.get("merged_into"):
        fail(401, "Гостевой прогресс уже сохранён в аккаунт. Войдите в него.")
    return profile


async def persist(db, profile, session):
    await db.brew_profiles.update_one({"_id": profile["_id"]}, {"$set": {k: v for k, v in profile.items() if k != "_id"}}, session=session)


async def risk_signal(db, profile, identity, signal, session, weight=15):
    if await db.brew_risks.find_one({"_id": identity}, session=session):return
    await db.brew_risks.insert_one({"_id":identity,"owner":profile["_id"],"signal":signal,"created_at":now().isoformat()},session=session)
    profile["risk"]=min(100,profile.get("risk",0)+weight)


async def assess_signup_network(db,owner,network):
    async def operation(session):
        profile=await lock_player(db,owner,session)
        if profile.get("signup_network"):return
        profile["signup_network"]=network
        await db.brew_signup_networks.update_one({"_id":network},{"$inc":{"registrations":1},
            "$setOnInsert":{"purge_at":now()+timedelta(days=2)}},upsert=True,session=session)
        row=await db.brew_signup_networks.find_one({"_id":network},session=session)
        if row["registrations"]>=5:
            # NAT/shared networks are a review signal, never an automatic ban.
            await risk_signal(db,profile,"network:"+owner,"shared_signup_network",session,weight=10)
        await persist(db,profile,session)
    await transaction(db,operation)


async def ledger(db, owner, identity, kind, seconds, session, **details):
    await db.brew_ledger.insert_one({"_id": identity, "owner": owner, "kind": kind, "seconds": seconds,
        "created_at": now().isoformat(), **details}, session=session)


async def expire(db, profile, session):
    rows = await db.brew_lots.find({"owner": profile["_id"], "remaining": {"$gt": 0},
        "expires_at": {"$lte": now().isoformat()}}, session=session).to_list(None)
    for row in rows:
        await db.brew_lots.update_one({"_id": row["_id"]}, {"$set": {"remaining": 0}}, session=session)
        profile["balance"] -= row["remaining"]
        await ledger(db, profile["_id"], "expiry:" + row["_id"], "expired", -row["remaining"], session)
    if rows:
        await notify(db, profile["_id"], "expired:"+profile["_id"]+":"+now().date().isoformat(),
            "Истёк срок хранения части бесплатного времени. Новая заварка доступна в TEA BREW_", session)
    if profile["balance"] < 0:
        fail(503, "Баланс требует сверки. Обратитесь в поддержку.")


async def credit(db, profile, identity, seconds, config, session, kind="reward"):
    existing = await db.brew_ledger.find_one({"_id": identity}, session=session)
    if existing:
        return 0
    granted = min(seconds, max(0, config["balance_limit_seconds"] - profile["balance"]))
    stamp = now()
    if granted:
        await db.brew_lots.insert_one({"_id": identity, "owner": profile["_id"], "remaining": granted,
            "created_at": stamp.isoformat(), "expires_at": (stamp + timedelta(days=config["retention_days"])).isoformat()}, session=session)
        profile["balance"] += granted
    # Also record zero credits: a full wallet cannot be replayed after spending.
    await ledger(db, profile["_id"], identity, kind, granted, session, requested_seconds=seconds,day=game_day(stamp,config))
    return granted


async def consume(db, profile, seconds, identity, session):
    if await db.brew_ledger.find_one({"_id": identity}, session=session):
        return 0
    seconds = min(seconds, profile["balance"])
    remaining = seconds
    lots = await db.brew_lots.find({"owner": profile["_id"], "remaining": {"$gt": 0}}, session=session).sort(
        [("expires_at", 1), ("_id", 1)]).to_list(None)
    for row in lots:
        amount = min(remaining, row["remaining"])
        await db.brew_lots.update_one({"_id": row["_id"]}, {"$inc": {"remaining": -amount}}, session=session)
        remaining -= amount
        if not remaining:
            break
    if remaining:
        fail(503, "Баланс требует сверки")
    profile["balance"] -= seconds
    await ledger(db, profile["_id"], identity, "vpn_usage", -seconds, session)
    return seconds


async def notify(db, owner, identity, title, session):
    await db.brew_notifications.update_one({"_id": identity}, {"$setOnInsert": {
        "owner": owner, "title": title, "created_at": now().isoformat(), "read": False}}, upsert=True, session=session)


async def award_points(db, profile, identity, points, config, session, *, active=0, full=0, target_season=None, activity_day=None):
    if await db.brew_awards.find_one({"_id": identity}, session=session):
        return
    season = target_season or season_id(now())
    competition=await db.brew_seasons.find_one({"_id":season},session=session)
    sealed=competition and competition["status"] in {"review","approved"}
    if competition and not sealed:
        # Serialize late node receipts against manual review/finalization.
        await db.brew_seasons.update_one({"_id":season},{"$inc":{"revision":1}},session=session)
    await db.brew_awards.insert_one({"_id": identity, "owner": profile["_id"], "season": season,
        "points": 0 if sealed else points, "requested_points":points,"sealed":bool(sealed),
        "day":activity_day or game_day(now(),config), "created_at": now().isoformat()}, session=session)
    if sealed or not (points or active or full):return
    # Scores are private until the owner approves rules; never promise unapproved prizes.
    await db.brew_scores.update_one({"_id": season + ":" + profile["_id"]}, {"$setOnInsert": {
        "owner": profile["_id"], "participant_id": profile.get("public_id", digest(profile["_id"])[:12]),
        "season": season, "status": profile.get("moderation", "eligible")},
        "$inc": {"points": points, "active_days": active, "full_cups": full},
        "$set": {"reached_at": now().isoformat()}}, upsert=True, session=session)


async def daily(db, owner, day, session):
    identity = owner + ":" + day
    await db.brew_days.update_one({"_id": identity}, {"$setOnInsert": {
        "owner": owner, "day": day, "taps": 0, "earned_seconds": 0, "vpn_seconds": 0,
        "traffic_bytes": 0, "tasks": [], "active": False, "complete": False}}, upsert=True, session=session)
    return await db.brew_days.find_one({"_id": identity}, session=session)


async def daily_rewards(db, profile, day, config, session, *, target_season=None):
    prefix = profile["_id"] + ":" + day["day"]
    day["tap_limit"]=config["daily_tap_limit"]
    if day["taps"] >= config["active_day_taps"] and not day["active"]:
        day["active"] = True
        yesterday = (datetime.fromisoformat(day["day"]) - timedelta(days=1)).date().isoformat()
        if profile.get("last_active_day") == yesterday:
            profile["streak"] += 1
        else:
            profile["streak"] = 1
            profile["streak_anchor"] = day["day"]
        profile["last_active_day"] = day["day"]
        profile["best_streak"] = max(profile["best_streak"], profile["streak"])
        await award_points(db, profile, "active:" + prefix, 50, config, session, active=1,target_season=target_season,activity_day=day["day"])
        for reward in config["streak_rewards"]:
            if reward["days"] != profile["streak"]:
                continue
            identity = "streak:" + profile["_id"] + ":" + profile["streak_anchor"] + ":" + str(reward["days"])
            granted = await credit(db, profile, identity, reward["seconds"], config, session)
            day["earned_seconds"] += granted
            if reward["points"]:
                await award_points(db, profile, identity, reward["points"], config, session,target_season=target_season,activity_day=day["day"])
            if reward["cup"] and reward["cup"] not in profile["cups"]:
                profile["cups"].append(reward["cup"])
                await notify(db,profile["_id"],"cup:"+profile["_id"]+":"+reward["cup"],"Получена кружка "+reward["cup"],session)
            if reward.get("badge") and reward["badge"] not in profile.get("badges", []):
                profile.setdefault("badges", []).append(reward["badge"])
            await notify(db, profile["_id"], identity, f"DAILY BREW · серия {reward['days']} дней", session)
    if day["taps"] >= config["daily_tap_limit"] and not day["complete"]:
        day["complete"] = True
        await award_points(db, profile, "full:" + prefix, 100, config, session, full=1,target_season=target_season,activity_day=day["day"])
        await notify(db, profile["_id"], "full:" + prefix, "Чай слишком крепкий. Продолжим завтра_", session)
    for task in config["tasks"]:
        if day[task["metric"]] >= task["target"] and task["id"] not in day["tasks"]:
            day["tasks"].append(task["id"])
            day.setdefault("task_history",[]).append({"id":task["id"],"title":task["title"],"points":task["points"]})
            await award_points(db, profile, "task:" + prefix + ":" + task["id"], task["points"], config, session,target_season=target_season,activity_day=day["day"])
    await db.brew_days.update_one({"_id": day["_id"]}, {"$set": {k: v for k, v in day.items() if k != "_id"}}, session=session)


async def view(db, profile, config, day, session):
    stamp = now()
    current_day = game_day(stamp, config)
    yesterday = (datetime.fromisoformat(current_day) - timedelta(days=1)).date().isoformat()
    streak = profile["streak"] if profile.get("last_active_day") in {current_day, yesterday} else 0
    score = await db.brew_scores.find_one({"_id": season_id(stamp) + ":" + profile["_id"]}, session=session)
    referrals = await db.brew_awards.count_documents({"owner": profile["_id"], "season": season_id(stamp), "source": "referral"}, session=session)
    return {"owner": profile["_id"], "guest": profile["_id"].startswith("guest_"), "server_time": stamp.isoformat(),
        "day": current_day, "reset_at": next_reset(stamp, config).isoformat(),
        "balance_seconds": profile["balance"], "balance_limit_seconds": config["balance_limit_seconds"],
        "daily_taps": day["taps"], "daily_tap_limit": config["daily_tap_limit"],
        "seconds_per_tap": config["seconds_per_tap"], "taps_per_second": config["taps_per_second"],
        "tea_strength": min(100, day["taps"] / config["daily_tap_limit"] * 100),
        "streak": streak, "best_streak": profile["best_streak"], "points": (score or {}).get("points", 0),
        "nickname": profile["nickname"], "cups": profile["cups"], "selected_cup": profile["selected_cup"],
        "badges": profile.get("badges", []),
        "enabled": config["enabled"], "free_connections_enabled": config["new_connections"],
        "country": "KG", "speed_mbps": config["speed_mbps"], "daily_traffic_limit_bytes": config["daily_traffic_bytes"],
        "daily_traffic_bytes": day["traffic_bytes"], "haptics": profile.get("haptics", True),
        "marketing_notifications": profile.get("marketing_notifications", False),
        "tasks": [{**t, "progress": min(day[t["metric"]], t["target"]), "completed": t["id"] in day["tasks"]} for t in config["tasks"]],
        "next_reward": next((r for r in sorted(config["streak_rewards"], key=lambda r: r["days"]) if r["days"] > streak), None),
        "referrals": {"awarded": referrals, "season_limit": 5, "points": 500, "active_days_required": 3},
        "league_enabled": config["league_enabled"] and config["rules_approved"]}


async def snapshot(db, owner):
    async def operation(session):
        config, _ = await settings(db, session)
        profile = await lock_player(db, owner, session)
        await expire(db, profile, session)
        day = await daily(db, owner, game_day(now(), config), session)
        if profile.get("marketing_notifications") and profile.get("last_notified_day") != day["day"]:
            await notify(db,owner,"new-cup:"+owner+":"+day["day"],"Доступна новая кружка чая_",session)
            profile["last_notified_day"] = day["day"]
        await persist(db, profile, session)
        return await view(db, profile, config, day, session)
    return await transaction(db, operation)


async def tap_session(db, owner, device):
    async def operation(session):
        config, _ = await settings(db, session)
        profile = await lock_player(db, owner, session)
        if not config["enabled"]:
            fail(503, "Заваривание временно приостановлено")
        profile["devices"] = list(dict.fromkeys([*profile.get("devices", []), digest(device)]))[-16:]
        native=await db.mobile_sessions.find_one({"id":device,"user_id":owner},session=session)
        if native and native.get("installation_hash"):
            related=await db.mobile_sessions.find_one({"installation_hash":native["installation_hash"],"user_id":{"$ne":owner},
                "status":"active","expires_at":{"$gt":now().isoformat()}},session=session)
            if related:
                await risk_signal(db,profile,"device:"+owner+":"+game_day(now(),config),"shared_installation",session)
        await persist(db, profile, session)
        active = await db.brew_tap_sessions.find_one({"owner": owner, "expires_at": {"$gt": now().isoformat()}}, session=session)
        if active and active["device"] != device:
            fail(409, "Кружка уже открыта на другом устройстве")
        stamp = now()
        expires = min(stamp + timedelta(minutes=5), next_reset(stamp, config))
        row = {"_id": "bts_" + secrets.token_urlsafe(18), "owner": owner, "device": device,
            "day": game_day(stamp, config), "created_at": stamp.isoformat(),
            "expires_at": expires.isoformat(), "retention_at": expires}
        if active:
            row = active
        else:
            await db.brew_tap_sessions.insert_one(row, session=session)
        return {"session_id": row["_id"], "server_time": row["created_at"], "expires_at": row["expires_at"]}
    return await transaction(db, operation)


async def taps(db, owner, device, body):
    body = Taps.model_validate(body)
    fingerprint = digest(json.dumps(body.model_dump(), sort_keys=True))
    batch_key = owner + ":" + body.batch_id
    async def operation(session):
        profile = await lock_player(db, owner, session)
        existing = await db.brew_batches.find_one({"_id": batch_key}, session=session)
        if existing:
            if existing["fingerprint"] != fingerprint:
                fail(409, "Идентификатор пакета уже использован")
            return existing["response"]
        config, _ = await settings(db, session)
        stamp = now()
        current_day = game_day(stamp, config)
        tap = await db.brew_tap_sessions.find_one({"_id": body.session_id, "owner": owner, "device": device}, session=session)
        if not config["enabled"]:
            fail(503, "Заваривание временно приостановлено")
        if not tap or tap["expires_at"] <= stamp.isoformat() or tap["day"] != current_day:
            fail(410, "Начните новую сессию заваривания")
        origin = datetime.fromisoformat(tap["created_at"]).timestamp() * 1000
        if origin + body.events[-1].offset_ms > stamp.timestamp() * 1000 + 500:
            fail(422, "События ещё не произошли")
        day = await daily(db, owner, current_day, session)
        await expire(db, profile, session)
        accepted = 0
        previous_taps = day["taps"]
        recent = profile.get("recent_taps", [])
        last_ms = profile.get("last_tap_ms", -1)
        intervals = profile.get("tap_intervals", [])
        event_keys=[owner+":"+event.id for event in body.events]
        known={row["_id"] for row in await db.brew_events.find({"_id":{"$in":event_keys}}, {"_id":1}, session=session).to_list(64)}
        records=[]
        for event in body.events:
            event_key = owner + ":" + event.id
            if event_key in known:
                continue
            ms = int(origin + event.offset_ms)
            recent = [t for t in recent if t > ms - 1000]
            allowed = ms >= last_ms and len(recent) < config["taps_per_second"] and day["taps"] < config["daily_tap_limit"]
            records.append({"_id": event_key, "owner": owner, "batch": batch_key,
                "accepted": allowed, "at_ms": ms, "retention_at": now()})
            if allowed:
                if last_ms >= 0 and ms >= last_ms:
                    intervals.append(ms-last_ms)
                accepted += 1
                day["taps"] += 1
                recent.append(ms)
                last_ms = ms
        if records:
            await db.brew_events.insert_many(records,session=session)
        profile["recent_taps"] = recent[-8:]
        profile["last_tap_ms"] = last_ms
        profile["tap_intervals"] = intervals[-64:]
        # A signal, never an automatic ban. Reviews combine several signals.
        signal_key = owner+":"+current_day+":uniform"
        if len(intervals) >= 64 and len(set(intervals[-64:])) <= 2 and not await db.brew_risks.find_one({"_id": signal_key}, session=session):
            await risk_signal(db,profile,signal_key,"uniform_intervals",session)
        granted = await credit(db, profile, "taps:" + batch_key, accepted * config["seconds_per_tap"], config, session, kind="taps")
        day["earned_seconds"] += granted
        points = day["taps"] // 9 - previous_taps // 9
        if points:
            await award_points(db, profile, "points:" + batch_key, points, config, session,target_season=season_id(stamp),activity_day=current_day)
        await daily_rewards(db, profile, day, config, session,target_season=season_id(stamp))
        await persist(db, profile, session)
        response = {"accepted": accepted, "credited_seconds": granted, "state": await view(db, profile, config, day, session)}
        await db.brew_batches.insert_one({"_id": batch_key, "owner": owner, "fingerprint": fingerprint,
            "response": response, "created_at": stamp.isoformat()}, session=session)
        return response
    return await transaction(db, operation)


async def calendar(db, owner, month):
    config, _ = await settings(db)
    first = datetime.strptime(month + "-01", "%Y-%m-%d").date()
    end = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    rows = await db.brew_days.find({"owner": owner, "day": {"$gte": first.isoformat(), "$lt": end.isoformat()}}, {"_id": 0}).sort("day", 1).to_list(32)
    rewards = await db.brew_ledger.find({"owner": owner, "kind": "reward", "day":{"$gte":first.isoformat(),"$lt":end.isoformat()}}, {"_id": 0}).sort("created_at", -1).limit(100).to_list(100)
    points=await db.brew_awards.aggregate([{"$match":{"owner":owner,"day":{"$gte":first.isoformat(),"$lt":end.isoformat()}}},
        {"$group":{"_id":"$day","points":{"$sum":"$points"}}}]).to_list(32)
    by_day={entry["_id"]:entry["points"] for entry in points}
    rewarded={entry.get("day") for entry in rewards}
    for day in rows:
        day["points"]=by_day.get(day["day"],0)
        day["tea_strength"]=min(100,day["taps"]/day.get("tap_limit",config["daily_tap_limit"])*100)
        day["rewarded"]=day["day"] in rewarded
    completed = await db.brew_days.count_documents({"owner": owner, "complete": True})
    return {"month": month, "days": rows, "rewards": rewards, "completed_cups": completed, "streak_rewards": config["streak_rewards"]}


async def update_profile(db, owner, values):
    async def operation(session):
        profile = await lock_player(db, owner, session)
        if "cup" in values:
            if values["cup"] not in profile["cups"]:
                fail(403, "Эта кружка ещё не получена")
            profile["selected_cup"] = values["cup"]
        else:
            profile.update(values)
        await persist(db, profile, session)
        return {"saved": True}
    return await transaction(db, operation)


async def merge_guest(db, guest, user):
    """Both signed identities required. Transfer, never copy, under both profile locks.

    Preserve both wallets and combine days within the existing daily/wallet caps.
    Ambiguous bonus or finalized-season conflicts retain both profiles for review.
    A guest with an unresolved node lease must wait
    for its signed close receipt: otherwise the same seconds could be spent twice.
    """
    if not guest.startswith("guest_") or user.startswith("guest_"):
        fail(403, "Недействительный перенос")
    async def operation(session):
        old = await db.brew_profiles.find_one({"_id": guest}, session=session)
        if old and old.get("merged_into") == user:
            return {"merged": True}
        source = await lock_player(db, guest, session)
        target = await lock_player(db, user, session)
        if await db.brew_leases.find_one({"owner": {"$in": [guest, user]}, "status": {"$in": ["pending", "ready", "active", "closing"]}}, session=session):
            fail(409, "Отключите бесплатный VPN и дождитесь подтверждения перед переносом")
        config, _ = await settings(db, session)
        await expire(db, source, session)
        await expire(db, target, session)
        # Both signed identities may already have progress. Preserve confirmed
        # time and expiry lots; refuse only combinations that exceed real caps.
        if source["balance"] + target["balance"] > config["balance_limit_seconds"]:
            fail(409, "Общий баланс превышает лимит. Используйте часть времени; оба баланса сохранены.")
        source_days = await db.brew_days.find({"owner": guest}, session=session).to_list(None)
        target_days = {row["day"]: row for row in await db.brew_days.find({"owner": user}, session=session).to_list(None)}
        for row in source_days:
            other = target_days.get(row["day"])
            if other and row["taps"] + other["taps"] > config["daily_tap_limit"]:
                fail(409, "Сумма нажатий за день превышает лимит. Оба профиля сохранены; обратитесь в поддержку.")
        source_rewards = await db.brew_ledger.find({"owner": guest, "kind": "reward", "seconds": {"$gt": 0}}, session=session).to_list(None)
        target_rewards = await db.brew_ledger.find({"owner": user, "kind": "reward", "seconds": {"$gt": 0}}, session=session).to_list(None)
        if {row.get("day") for row in source_rewards} & {row.get("day") for row in target_rewards}:
            fail(409, "Бонусные начисления пересекаются. Оба профиля сохранены; обратитесь в поддержку.")
        had_progress = bool(target["balance"] or any(row["taps"] or row["vpn_seconds"] for row in target_days.values()))
        duplicate_points = {}
        # Canonical milestone IDs prevent claiming the same task twice after
        # transfer. Keep the original duplicate as a zero-point audit record.
        awards = await db.brew_awards.find({"owner": guest}, session=session).to_list(None)
        for award in awards:
            canonical = award["_id"].replace(guest, user)
            other = await db.brew_awards.find_one({"_id": canonical}, session=session) if canonical != award["_id"] else None
            if other:
                points = award.get("points", 0)
                duplicate_points[award["season"]] = duplicate_points.get(award["season"], 0) + points
                await db.brew_awards.update_one({"_id": award["_id"]}, {"$set": {
                    "owner": user, "points": 0, "merged_duplicate_of": canonical}}, session=session)
            else:
                await db.brew_awards.delete_one({"_id": award["_id"]}, session=session)
                await db.brew_awards.insert_one({**award, "_id": canonical, "owner": user}, session=session)
        for row in source_days:
            other = target_days.get(row["day"])
            merged = {**row, "_id": user + ":" + row["day"], "owner": user}
            if other:
                merged = {**other}
                for key in ("taps", "earned_seconds", "vpn_seconds", "traffic_bytes"):
                    merged[key] = row.get(key, 0) + other.get(key, 0)
                for key in ("active", "complete"):
                    merged[key] = bool(row.get(key) or other.get(key))
                merged["tasks"] = list(dict.fromkeys([*other.get("tasks", []), *row.get("tasks", [])]))
                history = {entry["id"]: entry for entry in [*other.get("task_history", []), *row.get("task_history", [])]}
                merged["task_history"] = list(history.values())
            await db.brew_days.replace_one({"_id": merged["_id"]}, merged, upsert=True, session=session)
            await db.brew_days.delete_one({"_id": row["_id"]}, session=session)
        scores = await db.brew_scores.find({"owner": guest}, session=session).to_list(None)
        for row in scores:
            key = row["season"] + ":" + user
            other = await db.brew_scores.find_one({"_id": key}, session=session)
            competition = await db.brew_seasons.find_one({"_id": row["season"]}, session=session)
            if other and competition and competition.get("status") in {"review", "approved"}:
                fail(409, "Результаты сезона зафиксированы. Оба профиля сохранены; обратитесь в поддержку.")
            merged = {**row, "_id": key, "owner": user}
            if other:
                merged = {**other}
                merged["points"] = other.get("points", 0) + row.get("points", 0) - duplicate_points.get(row["season"], 0)
                overlaps = [day for day in source_days if day["day"][:7] == row["season"] and day["day"] in target_days]
                for metric, flag in [("active_days", "active"), ("full_cups", "complete")]:
                    duplicated = sum(bool(day.get(flag) and target_days[day["day"]].get(flag)) for day in overlaps)
                    merged[metric] = other.get(metric, 0) + row.get(metric, 0) - duplicated
                merged["reached_at"] = now().isoformat()
            else:
                merged["points"] = row.get("points", 0) - duplicate_points.get(row["season"], 0)
            await db.brew_scores.replace_one({"_id": key}, merged, upsert=True, session=session)
            await db.brew_scores.delete_one({"_id": row["_id"]}, session=session)
        for collection in ("brew_lots", "brew_ledger", "brew_notifications", "brew_risks", "brew_prize_claims"):
            await db[collection].update_many({"owner": guest}, {"$set": {"owner": user}}, session=session)
        transferred = source["balance"]
        target["balance"] += transferred
        target["cups"] = list(dict.fromkeys([*target["cups"], *source["cups"]]))
        target["badges"] = list(dict.fromkeys([*target.get("badges", []), *source.get("badges", [])]))
        if not had_progress:
            target["selected_cup"] = source["selected_cup"]
            target["public_id"] = source.get("public_id", digest(guest)[:12])
        # Reconstruct the streak from the combined active days, without issuing
        # rewards during merge or overwriting account preferences/nickname.
        days = sorted({row["day"] for row in await db.brew_days.find({"owner": user, "active": True}, session=session).to_list(None)})
        streak = best = 0; previous = None; anchor = None
        for day in days:
            if previous and (datetime.fromisoformat(day) - datetime.fromisoformat(previous)).days == 1:
                streak += 1
            else:
                streak = 1; anchor = day
            best = max(best, streak); previous = day
        if days:
            target.update(streak=streak, last_active_day=days[-1], streak_anchor=anchor)
        target["best_streak"] = max(target.get("best_streak", 0), source.get("best_streak", 0), best)
        target["devices"] = list(dict.fromkeys([*target.get("devices", []), *source.get("devices", [])]))
        target["risk"] = max(target.get("risk", 0), source.get("risk", 0))
        source["balance"] = 0
        source["merged_into"] = user
        await persist(db, source, session)
        await persist(db, target, session)
        await ledger(db, user, "merge:" + guest, "guest_merge", 0, session, guest=guest, transferred_seconds=transferred)
        return {"merged": True}
    return await transaction(db, operation)
