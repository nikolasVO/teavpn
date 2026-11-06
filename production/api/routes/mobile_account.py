"""Customer APIs and purpose-bound Telegram handoffs, all private/no-store.

The public administrator handoff issues an existing admin grant only after
private bot consent and PKCE exchange. Customer resources remain user-only.
"""
from fastapi import APIRouter, Depends, Request

from core.dependencies import get_current_user, get_db
from routes.router_fleet import NoStoreRoute
from services import mobile_account as service

router = APIRouter(prefix="/mobile/v1", tags=["Native mobile account"], route_class=NoStoreRoute)


def client_ip(request):
    return request.client.host if request.client else "unknown"


async def customer(payload: dict = Depends(get_current_user)):
    if payload.get("role") != "user":
        service.fail(403, "Используйте пользовательский аккаунт")
    return payload


@router.post("/auth/email")
async def email(body: service.EmailLogin, request: Request):
    return await service.email_login(get_db(), body.model_dump(), client_ip(request))


@router.post("/auth/telegram/start")
async def telegram_start(body: service.TelegramStart, request: Request):
    return await service.telegram_start(get_db(), body.model_dump(), client_ip(request))


@router.get("/auth/telegram/request/{request_id}")
async def telegram_request(request_id: str):
    return await service.telegram_request(get_db(), request_id)


@router.get("/auth/telegram/open/{request_id}")
async def telegram_open(request_id: str):
    from fastapi.responses import RedirectResponse
    return RedirectResponse(await service.telegram_open(get_db(), request_id), status_code=302,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.post("/auth/telegram/confirm")
async def telegram_confirm(body: service.TelegramConfirm, request: Request):
    from urllib.parse import urlsplit
    origin = request.headers.get("Origin")
    expected = urlsplit(service.router_devices.site_url())
    expected = expected.scheme + "://" + expected.netloc
    if origin != expected or request.headers.get("Sec-Fetch-Site") == "cross-site":
        service.fail(403, "Подтверждение доступно в мини-приложении TeaVPN")
    return await service.telegram_confirm(get_db(), body.model_dump(), client_ip(request))


@router.post("/auth/telegram/poll")
async def telegram_poll(body: service.TelegramPoll, request: Request):
    return await service.telegram_poll(get_db(), body.model_dump(), client_ip(request))


@router.post("/auth/telegram/webhook")
async def telegram_webhook(request: Request):
    import json
    if not service.valid_webhook_secret(request.headers.get("X-Telegram-Bot-Api-Secret-Token")):
        service.fail(403, "Недействительная подпись Telegram")
    raw = await request.body()
    if len(raw) > 65536:
        service.fail(413, "Обновление Telegram слишком большое")
    try:
        update = json.loads(raw)
    except (ValueError, UnicodeError):
        service.fail(400, "Некорректное обновление Telegram")
    return await service.telegram_webhook(get_db(), update)


@router.get("/account")
async def account(payload: dict = Depends(customer)):
    return await service.account(get_db(), payload)


@router.post("/vpn/config")
async def config(body: service.VPNConfig, payload: dict = Depends(customer)):
    return await service.vpn_config(get_db(), payload, body.model_dump())


@router.delete("/devices/{device_id}")
async def revoke(device_id: str, payload: dict = Depends(customer)):
    return await service.revoke_device(get_db(), payload, device_id)


@router.post("/devices/heartbeat")
async def heartbeat(body: service.DeviceHeartbeat, payload: dict = Depends(customer)):
    return await service.device_heartbeat(get_db(), payload, body.model_dump())
