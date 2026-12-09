"""Optional TEA BREW administration, deployed with the administration console."""
import re
from fastapi import APIRouter,Depends,Header
from core.dependencies import get_db
from services.private_api import PrivateRoute
from services.admin_console.access import administrator,require
from services import mobile_account
from services.tea_brew import admin,auth,models,league

console=APIRouter(prefix="/admin/console/brew",tags=["TEA BREW administration"],route_class=PrivateRoute)

@console.get("")
async def overview(actor=Depends(administrator)):
    return await admin.overview(get_db(), actor)


@console.put("/settings")
async def settings(body: models.SettingsChange, actor=Depends(administrator), key: str | None = Header(default=None, alias="Idempotency-Key")):
    return await admin.save_settings(get_db(), actor, body, key)


@console.get("/players/{owner}")
async def player_details(owner: str, actor=Depends(administrator)):
    require(actor, "brew.read")
    db = get_db()
    return {"profile": await db.brew_profiles.find_one({"_id": owner}),
        "ledger": await db.brew_ledger.find({"owner": owner}).sort("created_at", -1).limit(200).to_list(200),
        "risk_events": await db.brew_risks.find({"owner": owner}).sort("created_at", -1).limit(100).to_list(100)}


@console.post("/players/{owner}")
async def moderate(owner: str, body: models.Moderation, actor=Depends(administrator), key: str | None = Header(default=None, alias="Idempotency-Key")):
    return await admin.moderate(get_db(), owner, actor, body, key)


@console.post("/seasons/{identity}")
async def season_review(identity: str, body: models.SeasonAction, actor=Depends(administrator), key: str | None = Header(default=None, alias="Idempotency-Key")):
    if not re.fullmatch(r"20[0-9]{2}-(0[1-9]|1[0-2])", identity):
        mobile_account.fail(422, "Некорректный сезон")
    return await league.review(get_db(), identity, actor, body, key)


@console.post("/prizes/{identity}")
async def prize_fulfillment(identity: str, body: models.Fulfillment, actor=Depends(administrator), key: str | None = Header(default=None, alias="Idempotency-Key")):
    return await league.fulfill(get_db(), identity, actor, body, key)


@console.get("/prizes/{identity}/contact")
async def prize_contact(identity: str, actor=Depends(administrator)):
    from services.admin_console.common import audit
    require(actor, "brew.manage")
    row = await get_db().brew_prize_claims.find_one({"_id": identity})
    if not row or not row.get("contact_encrypted"):
        mobile_account.fail(404, "Контакт не предоставлен")
    await audit(get_db(), actor, "brew.prize.contact_viewed", "brew_prize", identity)
    return {"contact": auth.cipher().decrypt(row["contact_encrypted"].encode()).decode()}
