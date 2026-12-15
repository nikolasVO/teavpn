"""Private/no-store TEA BREW API. Guests have no customer or administrator role."""
import re
from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse
from core.dependencies import get_db, get_current_user
from services.private_api import PrivateRoute
from services import mobile_account
from services.tea_brew import auth, service, models, league, vpn

router = APIRouter(prefix="/tea-brew/v1", tags=["TEA BREW"], route_class=PrivateRoute)


def ip(request):
    return request.client.host if request.client else "unknown"


@router.get("/auth/providers")
async def providers():
    return auth.providers()


@router.post("/auth/guest")
async def guest(body: models.Guest, request: Request):
    return await auth.guest(get_db(), body.model_dump(), ip(request))


@router.post("/auth/email/start")
async def email_start(body: auth.EmailStart, request: Request):
    return await auth.email_start(get_db(), body, ip(request))


@router.post("/auth/email/complete")
async def email_complete(body: auth.EmailComplete, request: Request):
    return await auth.email_complete(get_db(), body, ip(request))


@router.post("/auth/apple/start")
async def apple_start(body: auth.AppleStart, request: Request):
    return await auth.apple_start(get_db(), body, ip(request))


@router.post("/auth/apple/complete")
async def apple_complete(body: auth.AppleComplete, request: Request):
    return await auth.apple_complete(get_db(), body, ip(request))


@router.post("/auth/apple/link/start")
async def apple_link_start(body: auth.AppleStart, request: Request, user=Depends(get_current_user)):
    return await auth.apple_start(get_db(), body, ip(request), owner=user["sub"])


@router.post("/auth/apple/link/complete")
async def apple_link_complete(body: auth.AppleComplete, request: Request, user=Depends(get_current_user)):
    return await auth.apple_complete(get_db(), body, ip(request), owner=user["sub"])


@router.post("/auth/merge")
async def merge(user=Depends(get_current_user), guest: str = Header(alias="X-Tea-Guest")):
    payload = auth.guest_payload(guest)
    return await service.merge_guest(get_db(), payload["sub"], user["sub"])


@router.delete("/auth/account")
async def delete_account(body: auth.DeleteAccount, user=Depends(auth.deletion_player)):
    return await auth.delete_account(get_db(), user)


@router.get("/state")
async def state(user=Depends(auth.player)):
    return await service.snapshot(get_db(), user["sub"])


@router.post("/tap-sessions")
async def tap_session(user=Depends(auth.player)):
    await mobile_account.router_devices.rate_limit(get_db(), "brew-session:" + user["sub"], 30)
    return await service.tap_session(get_db(), user["sub"], user["device"])


@router.post("/taps")
async def taps(body: models.Taps, user=Depends(auth.player)):
    await mobile_account.router_devices.rate_limit(get_db(), "brew-taps:" + user["sub"], 240)
    return await service.taps(get_db(), user["sub"], user["device"], body.model_dump())


@router.get("/calendar")
async def calendar(month: str = Query(pattern=r"^20[0-9]{2}-(0[1-9]|1[0-2])$"), user=Depends(auth.player)):
    return await service.calendar(get_db(), user["sub"], month)


@router.put("/profile")
async def profile(body: models.Profile, user=Depends(auth.player)):
    return await service.update_profile(get_db(), user["sub"], body.model_dump())


@router.put("/cup")
async def cup(body: models.Cup, user=Depends(auth.player)):
    return await service.update_profile(get_db(), user["sub"], body.model_dump())


@router.get("/league")
async def current(user=Depends(auth.player)):
    return await league.current(get_db(), user["sub"])


@router.post("/referral")
async def referral(user=Depends(get_current_user)):
    from routes.invitations import create_invitation
    return await create_invitation(user)


@router.get("/notifications")
async def notifications(user=Depends(auth.player)):
    return {"items": await get_db().brew_notifications.find({"owner": user["sub"]}, {"_id": 0}).sort("created_at", -1).limit(50).to_list(50)}


@router.get("/prizes")
async def prizes(user=Depends(auth.player)):
    rows = await get_db().brew_prize_claims.find({"owner": user["sub"]}, {"contact_encrypted": 0, "tracking_encrypted": 0}).sort("created_at", -1).limit(100).to_list(100)
    return {"items": rows}


@router.post("/prizes/{identity}/claim")
async def claim(identity: str, body: models.Claim, user=Depends(auth.player)):
    return await league.claim(get_db(), user["sub"], identity, body)


@router.post("/vpn/config")
async def vpn_config(body: models.VPNRequest, user=Depends(auth.vpn_player)):
    result = await vpn.config(get_db(), user, body)
    if result.get("pending"):
        return JSONResponse(result, status_code=202, headers={"Retry-After": "2"})
    return result


@router.post("/vpn/token")
async def vpn_token(user=Depends(auth.player)):
    await mobile_account.router_devices.rate_limit(get_db(),"brew-vpn-token:"+user["sub"],30)
    return auth.vpn_token(user)


@router.post("/vpn/disconnect")
async def disconnect(user=Depends(auth.vpn_player)):
    return await vpn.disconnect(get_db(), user["sub"])


@router.post("/node/{node_id}/sync")
async def node_sync(node_id: str, body: models.NodeSync, secret: str | None = Header(default=None, alias="X-Tea-Node-Secret")):
    if not re.fullmatch(r"[A-Za-z0-9_-]{3,48}", node_id):
        mobile_account.fail(404, "Узел не найден")
    return await vpn.node_sync(get_db(), node_id, secret, body)
