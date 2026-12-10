"""Deterministic monthly standings; real prizes require owner-approved rules/results."""
from datetime import datetime
import os
import secrets
from services.billing import transaction
from services.mobile_account import fail, now
from . import service as game

SORT = [("points", -1), ("active_days", -1), ("full_cups", -1), ("reached_at", 1), ("participant_id", 1), ("owner", 1)]


async def season(db, identity, config, session=None):
    await db.brew_seasons.update_one({"_id": identity}, {"$setOnInsert": {
        "status": "open", "prizes": config["prizes"], "official_rules": config["official_rules"],
        "rules_approved": config["rules_approved"], "created_at": now().isoformat()}}, upsert=True, session=session)
    return await db.brew_seasons.find_one({"_id": identity}, session=session)


async def standings(db, identity, session=None):
    return await db.brew_scores.find({"season": identity, "status": "eligible"}, session=session).sort(SORT).to_list(None)


async def public_rows(db, rows, prizes=None):
    result = []
    for place, row in enumerate(rows, 1):
        player = await db.brew_profiles.find_one({"_id": row["owner"]})
        result.append({"place": place, "participant": (player or {}).get("public_id", game.digest(row["owner"])[:12]),
            "nickname": (player or {}).get("nickname", "Tea_" + game.digest(row["owner"])[:8]),
            "points": row["points"], "active_days": row.get("active_days", 0), "full_cups": row.get("full_cups", 0),
            **({"prize": next((p for p in prizes if p["place"] == place), None)} if prizes else {})})
    return result


async def current(db, owner):
    config, _ = await game.settings(db)
    if not config["league_enabled"] or not config["rules_approved"]:
        return {"enabled": False, "message": "TEA LEAGUE готовится. Правила и призы ещё не опубликованы.", "leaderboard": []}
    identity = game.season_id(now())
    row = await season(db, identity, config)
    rows = await standings(db, identity)
    position = next((i + 1 for i, r in enumerate(rows) if r["owner"] == owner), None)
    own = next((r for r in rows if r["owner"] == owner), {})
    prize_places = max((p["place"] for p in row["prizes"]), default=0)
    threshold = rows[prize_places - 1]["points"] if prize_places and len(rows) >= prize_places else 0
    ends = (datetime.strptime(identity, "%Y-%m").replace(day=28) + game.timedelta(days=4)).replace(day=1, tzinfo=game.MSK)
    winners = await db.brew_seasons.find({"status": "approved"}, {"_id": 1, "winners": 1, "approved_at": 1}).sort("_id", -1).limit(12).to_list(12)
    # Stored winners already contain pseudonyms, never account IDs or contact data.
    history = [{"season": s["_id"], "winners": s.get("winners", []), "confirmed": True} for s in winners]
    return {"enabled": True, "season": identity, "ends_at": ends.isoformat(), "official_rules": row["official_rules"],
        "apple_disclaimer": "Apple не является спонсором и не участвует в организации соревнования.",
        "prizes": row["prizes"], "leaderboard": await public_rows(db, rows[:100]), "position": position,
        "points": own.get("points", 0), "points_to_prize": max(0, threshold - own.get("points", 0) + 1), "history": history}


async def review(db, identity, actor, body, key):
    from services.admin_console.common import audit, mutate
    from services.admin_console.access import require
    require(actor, "brew.manage")
    if identity >= game.season_id(now()):
        fail(409, "Сезон ещё не завершён")
    async def operation(session):
        config, _ = await game.settings(db, session)
        row = await db.brew_seasons.find_one({"_id": identity}, session=session)
        if not row:
            fail(404, "Сезон не найден")
        # Touching the season serializes concurrent approval/moderation.
        await db.brew_seasons.update_one({"_id": identity}, {"$inc": {"revision": 1}}, session=session)
        if body.action == "review":
            if row["status"] == "approved":
                fail(409, "Итоги уже утверждены")
            start=datetime.strptime(identity,"%Y-%m").replace(tzinfo=game.MSK)
            end=(start.replace(day=28)+game.timedelta(days=4)).replace(day=1)
            pending=await db.brew_leases.find_one({"created_at":{"$gte":start.astimezone(game.timezone.utc).isoformat(),
                "$lt":end.astimezone(game.timezone.utc).isoformat()},"status":{"$in":["pending","ready","active","closing"]}},session=session)
            if pending:fail(409,"Сначала дождитесь итоговых подтверждений бесплатных VPN-сеансов сезона")
            rows = await standings(db, identity, session)
            # Scores in a past month never change through tap/usage endpoints.
            participants = rows[:100]
            risks = []
            for entry in participants:
                profile = await db.brew_profiles.find_one({"_id": entry["owner"]}, session=session)
                if profile and profile.get("risk", 0):
                    risks.append({"owner": entry["owner"], "risk": profile["risk"]})
            await db.brew_seasons.update_one({"_id": identity}, {"$set": {"status": "review",
                "provisional": participants, "risks": risks, "reviewed_at": now().isoformat()}}, session=session)
        elif body.action == "approve":
            if row["status"] != "review" or not row.get("rules_approved"):
                fail(409, "Сначала проверьте результаты и утверждённые правила")
            rows = await standings(db, identity, session)
            if rows[:100] != row.get("provisional"):
                fail(409, "Рейтинг изменился после проверки. Повторите проверку.")
            # Public results constructed without leaking user IDs.
            winners = []
            for index, entry in enumerate(rows[:100], 1):
                profile = await game.lock_player(db, entry["owner"], session)
                if "TEA ULTRA" not in profile["cups"]:
                    profile["cups"].append("TEA ULTRA")
                prize = next((p for p in row["prizes"] if p["place"] == index), None)
                if prize:
                    if "TEA LEGEND" not in profile["cups"]:
                        profile["cups"].append("TEA LEGEND")
                    claim_id = identity + ":" + str(index)
                    await db.brew_prize_claims.insert_one({"_id": claim_id, "owner": entry["owner"], "season": identity,
                        "place": index, "prize": prize, "status": "awaiting_claim", "created_at": now().isoformat(),
                        "expires_at": (now() + game.timedelta(days=config["prize_claim_days"])).isoformat()}, session=session)
                    winners.append({"place": index, "nickname": profile["nickname"], "participant": profile.get("public_id", game.digest(entry["owner"])[:12]),
                        "points": entry["points"], "prize": prize, "confirmed": True})
                    await game.notify(db, entry["owner"], "winner:" + claim_id, f"TEA LEAGUE · место {index}. Подтвердите получение приза.", session)
                await game.persist(db, profile, session)
            await db.brew_seasons.update_one({"_id": identity}, {"$set": {"status": "approved", "winners": winners,
                "approved_at": now().isoformat(), "approved_by": actor["sub"]}}, session=session)
        else:
            if row["status"] != "approved" or body.place is None:
                fail(409, "Выберите приз утверждённого сезона")
            claim = await db.brew_prize_claims.find_one({"season": identity, "place": body.place,
                "status": {"$in": ["awaiting_claim", "rejected"]}}, session=session)
            if not claim or (claim["status"] != "rejected" and claim.get("expires_at", "9999") > now().isoformat()):
                fail(409, "Приз ещё можно востребовать или он уже передан получателю")
            all_claims = await db.brew_prize_claims.find({"season": identity}, session=session).to_list(None)
            excluded = {c["owner"] for c in all_claims}
            scores = await standings(db, identity, session)
            next_player = next((p for p in scores if p["owner"] not in excluded), None)
            if not next_player:
                fail(409, "Следующего подходящего участника нет")
            profile = await game.lock_player(db, next_player["owner"], session)
            if profile.get("moderation") in {"frozen", "disqualified"}:
                fail(409, "Следующий участник требует проверки")
            await db.brew_prize_claims.update_one({"_id": claim["_id"]}, {"$set": {"status": "superseded"}}, session=session)
            replacement = {"_id": identity + ":" + str(body.place) + ":" + secrets.token_hex(8), "owner": next_player["owner"],
                "season": identity, "place": body.place, "prize": claim["prize"], "status": "awaiting_claim",
                "created_at": now().isoformat(), "expires_at": (now()+game.timedelta(days=config["prize_claim_days"])).isoformat(),
                "replaces": claim["_id"]}
            await db.brew_prize_claims.insert_one(replacement, session=session)
            winners = [w for w in row["winners"] if w["place"] != body.place]
            winners.append({"place": body.place, "nickname": profile["nickname"], "participant": profile.get("public_id", game.digest(next_player["owner"])[:12]),
                "points": next_player["points"], "prize": claim["prize"], "confirmed": True})
            await db.brew_seasons.update_one({"_id": identity}, {"$set": {"winners": sorted(winners, key=lambda w: w["place"])}}, session=session)
            if "TEA LEGEND" not in profile["cups"]:
                profile["cups"].append("TEA LEGEND")
            await game.persist(db, profile, session)
            await game.notify(db, profile["_id"], "winner:"+replacement["_id"], "TEA LEAGUE · подтвердите получение приза", session)
        await audit(db, actor, "brew.season." + body.action, "brew_season", identity, {"reason": body.reason}, session=session)
        return {"saved": True}
    return await mutate(db, actor, "brew.season:" + identity, body.model_dump(), key, operation)


async def claim(db, owner, identity, body):
    if owner.startswith("guest_"):
        fail(403, "Для получения приза сохраните прогресс в подтверждённый аккаунт")
    config, _ = await game.settings(db)
    if not (config["league_enabled"] and config["rules_approved"]):
        fail(409, "Выдача призов не запущена")
    from .auth import cipher
    encrypted = cipher().encrypt(body.contact.encode()).decode()
    async def operation(session):
        profile = await game.lock_player(db, owner, session)
        row = await db.brew_prize_claims.find_one({"_id": identity, "owner": owner}, session=session)
        if not row:
            fail(404, "Приз не найден")
        if row["status"] != "awaiting_claim":
            return {"status": row["status"]}
        if row.get("expires_at", "9999") <= now().isoformat():
            fail(410, "Срок востребования приза истёк")
        await db.brew_prize_claims.update_one({"_id": identity, "status": "awaiting_claim"}, {"$set": {
            "status": "claimed", "contact_encrypted": encrypted, "consented_at": now().isoformat()}}, session=session)
        return {"status": "claimed"}
    return await transaction(db, operation)


async def fulfill(db, identity, actor, body, key):
    from services.admin_console.common import audit, mutate
    from services.admin_console.access import require
    from .auth import cipher
    require(actor, "brew.manage")
    transitions = {"claimed": {"verified", "rejected"}, "verified": {"shipping", "subscription_activated", "rejected"},
        "shipping": {"delivered"}, "delivered": {"returned"}}
    async def operation(session):
        row = await db.brew_prize_claims.find_one({"_id": identity}, session=session)
        if not row:
            fail(404, "Заявка не найдена")
        hardware=row["prize"]["product"]!="SUBSCRIPTION"
        activate_bundle=(hardware and body.status=="subscription_activated" and row["status"] in {"verified","shipping","delivered"})
        if not activate_bundle and body.status not in transitions.get(row["status"], set()):
            fail(409, "Недопустимый переход статуса выдачи")
        if body.status == "subscription_activated":
            if row.get("subscription_activated_at"):
                fail(409,"Призовая подписка уже подтверждена")
            from services import mobile_account
            profile = await db.xray_clients.find_one({"id": body.entitlement_id, "user_id": row["owner"]}, session=session)
            if not profile or not await mobile_account.allowed_profile(db, profile, row["owner"]):
                fail(409, "Сначала выдайте и проверьте реальную призовую подписку через раздел подписок")
        if body.status in {"shipping", "delivered", "returned"} and row["prize"]["product"] == "SUBSCRIPTION":
            fail(409, "Для подписки не используется доставка оборудования")
        changes={"status":row["status"] if activate_bundle else body.status,"updated_at":now().isoformat()}
        if body.status=="subscription_activated":
            changes.update(entitlement_id=body.entitlement_id,subscription_activated_at=now().isoformat())
        if body.tracking:
            changes["tracking_encrypted"]=cipher().encrypt(body.tracking.encode()).decode()
        await db.brew_prize_claims.update_one({"_id": identity, "status": row["status"]}, {"$set":changes}, session=session)
        await audit(db, actor, "brew.prize." + body.status, "brew_prize", identity, {"reason": body.reason, "entitlement_id": body.entitlement_id}, session=session)
        await game.notify(db, row["owner"], "prize:"+identity+":"+body.status, "TEA LEAGUE · статус приза: "+body.status, session)
        return {"saved": True}
    return await mutate(db, actor, "brew.prize:" + identity, body.model_dump(), key, operation)


async def referral_rewards(db):
    """Use the existing inviter relationship; clients cannot submit an arbitrary inviter."""
    async for user in db.users.find({"invited_by_id": {"$exists": True}, "status": "active"}).batch_size(100):
        inviter = user.get("invited_by_id")
        if not isinstance(inviter, str) or inviter == user["id"]:
            continue
        async def operation(session):
            marker = "referral:" + user["id"]
            if await db.brew_awards.find_one({"_id": marker}, session=session):
                return
            friend = await db.brew_profiles.find_one({"_id": user["id"]}, session=session)
            if not friend or friend.get("risk", 0) >= 30 or friend.get("moderation") in {"frozen", "disqualified"}:
                return
            if await db.brew_days.count_documents({"owner": user["id"], "active": True}, session=session) < 3:
                return
            # Relationship must be backed by an accepted existing invitation.
            invite = await db.invitations.find_one({
                "$and": [{"$or": [{"inviter_id": inviter}, {"creator_id": inviter}]},
                    {"$or": [{"invitee_id": user["id"], "status": "accepted"},
                        {"used_by": {"$elemMatch": {"user_id": user["id"]}}}]}]}, session=session)
            if not invite or user.get("registration_source") == "tea_brew":
                return
            config, _ = await game.settings(db, session)
            profile = await game.lock_player(db, inviter, session)
            if profile.get("risk", 0) >= 30 or profile.get("moderation") in {"frozen", "disqualified"}:
                return
            month = game.season_id(now())
            count = await db.brew_awards.count_documents({"owner": inviter, "season": month, "source": "referral"}, session=session)
            if count >= 5:
                return
            await game.award_points(db, profile, marker, 500, config, session)
            await db.brew_awards.update_one({"_id": marker}, {"$set": {"source": "referral"}}, session=session)
        await transaction(db, operation)
