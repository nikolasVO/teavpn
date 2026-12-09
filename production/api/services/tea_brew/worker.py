"""Idempotent upkeep; no external notifications or unapproved prize publication."""
import asyncio
import logging
from . import service as game, league

log = logging.getLogger(__name__)


async def reminders(db):
    """Opt-in inbox reminders, at most once per event/day; no APNs side effects."""
    stamp=game.now()
    local=stamp.astimezone(game.MSK)
    hour=local.strftime("%Y-%m-%dT%H")
    query={"marketing_notifications":True,"merged_into":{"$exists":False},"reminder_checked_hour":{"$ne":hour}}
    async for row in db.brew_profiles.find(query,{"_id":1}).batch_size(100):
        async def operation(session):
            profile=await game.lock_player(db,row["_id"],session)
            if not profile.get("marketing_notifications") or profile.get("reminder_checked_hour")==hour:return
            config,_=await game.settings(db,session)
            day=game.game_day(stamp,config)
            current=await db.brew_days.find_one({"_id":profile["_id"]+":"+day},session=session)
            async def send(kind,title):
                await game.notify(db,profile["_id"],kind+":"+profile["_id"]+":"+day,title,session)
            if config["enabled"]:
                await send("new-cup","Доступна новая кружка чая_")
                yesterday=(game.datetime.fromisoformat(day)-game.timedelta(days=1)).date().isoformat()
                if local.hour>=18 and profile.get("last_active_day")==yesterday and not (current or {}).get("active"):
                    await send("streak-risk","Сохраните серию DAILY BREW до конца игрового дня_")
                    if any(reward["days"]==profile.get("streak",0)+1 for reward in config["streak_rewards"]):
                        await send("streak-reward","Сегодня доступна следующая награда DAILY BREW_")
            if config["league_enabled"] and config["rules_approved"]:
                if game.season_id(stamp+game.timedelta(days=1))!=game.season_id(stamp):
                    await send("season-end","До завершения TEA LEAGUE осталось меньше суток_")
                latest=await db.brew_seasons.find_one({"status":"approved"},sort=[("_id",-1)],session=session)
                if latest:
                    await game.notify(db,profile["_id"],"results:"+profile["_id"]+":"+latest["_id"],
                        "Опубликованы результаты TEA LEAGUE · "+latest["_id"],session)
            profile["reminder_checked_hour"]=hour
            await game.persist(db,profile,session)
        await game.transaction(db,operation)


async def tick(db):
    from .auth import revoke_pending
    await revoke_pending(db)
    config, _ = await game.settings(db)
    if config["league_enabled"] and config["rules_approved"]:
        current = game.season_id(game.now())
        await league.season(db, current, config)
        await db.brew_seasons.update_many({"_id": {"$lt": current}, "status": "open"},
            {"$set": {"status": "awaiting_review"}})
    await league.referral_rewards(db)
    await reminders(db)


async def worker(db):
    while True:
        try:
            await tick(db)
        except asyncio.CancelledError:
            raise
        except Exception:
            # Never log database documents, email codes, node credentials or tokens.
            log.warning("TEA BREW upkeep deferred; stored progress is retained")
        await asyncio.sleep(60)


async def product_workers(db):
    from services.provisioning import worker as provision
    tasks = [asyncio.create_task(provision(db)), asyncio.create_task(worker(db))]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
