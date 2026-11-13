"""Device authorization and private configuration endpoints for TeaVPN routers."""
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException

from core.dependencies import get_current_user, get_db, security
from services import router_devices as service


async def no_store(response: Response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"


class NoStoreRoute(APIRoute):
    def get_route_handler(self):
        original = super().get_route_handler()

        async def handle(request: Request):
            try:
                response = await original(request)
            except HTTPException as error:
                error.headers = {**(error.headers or {}), "Cache-Control": "no-store", "Pragma": "no-cache"}
                raise
            except RequestValidationError as error:
                response = await request_validation_exception_handler(request, error)
            response.headers["Cache-Control"] = "no-store"
            response.headers["Pragma"] = "no-cache"
            return response

        return handle


router = APIRouter(prefix="/router/v1", tags=["Router devices"], route_class=NoStoreRoute, dependencies=[Depends(no_store)])


class PairStart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(default="Xiaomi AX3000T RD23", min_length=1, max_length=96, pattern=r"^[ -~]+$")
    name: str = Field(default="TeaVPN Router", min_length=1, max_length=64, pattern=r"^[^\x00-\x1f\x7f]+$")
    firmware_version: str = Field(default="", max_length=64, pattern=r"^[ -~]*$")


class PairToken(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_code: str = Field(min_length=1, max_length=128)


class PairApprove(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_code: str = Field(min_length=8, max_length=16)
    xray_client_id: Optional[str] = Field(default=None, max_length=96)


def client_ip(request):
    # Deliberately do not trust an arbitrary X-Forwarded-For header. Uvicorn's
    # trusted proxy policy is responsible for resolving request.client.host.
    return request.client.host if request.client else "unknown"


async def current_device(credentials: HTTPAuthorizationCredentials = Depends(security)):
    if not credentials or credentials.scheme.lower() != "bearer":
        service.fail(401, "Router authentication required")
    return await service.authenticate_device(get_db(), credentials.credentials)


@router.post("/pair/start")
async def pair_start(data: PairStart, request: Request):
    return await service.start_pairing(get_db(), data.model_dump(), client_ip(request))


@router.post("/pair/token")
async def pair_token(data: PairToken, request: Request):
    return await service.poll_pairing(get_db(), data.device_code, client_ip(request))


@router.post("/pair/approve")
async def pair_approve(data: PairApprove, user: dict = Depends(get_current_user)):
    return await service.approve_pairing(get_db(), user["sub"], data.user_code, data.xray_client_id)


@router.get("/account/clients")
async def account_clients(user: dict = Depends(get_current_user)):
    return await service.account_clients(get_db(), user["sub"])


@router.get("/account/devices")
async def account_devices(user: dict = Depends(get_current_user)):
    return await service.list_devices(get_db(), user["sub"])


@router.delete("/account/devices/{device_id}")
async def revoke_device(device_id: str, user: dict = Depends(get_current_user)):
    return await service.revoke_device(get_db(), user["sub"], device_id)


@router.get("/state")
async def state(device: dict = Depends(current_device)):
    return await service.device_state(get_db(), device)


@router.delete("/device")
async def unpair_device(device: dict = Depends(current_device)):
    """A router can revoke only its own credential and release its paid slot."""
    return await service.revoke_device(get_db(), device["user_id"], device["id"])


@router.get("/config")
async def config(country: str = Query(pattern=r"^[A-Z]{2}$"), device: dict = Depends(current_device),
                 capabilities: str = Query(default='', max_length=512), router_version: str = Query(default='', max_length=32)):
    return await service.device_config(get_db(), device, country, capabilities=capabilities.split(','), router_version=router_version)


from services.pinned_ru.delivery import ApplicationReport, record_application


@router.post('/policy-status')
async def policy_status(body: ApplicationReport, device: dict = Depends(current_device)):
    return await record_application(get_db(), device['id'], 'openwrt', body.model_dump())
