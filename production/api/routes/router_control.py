"""Mobile owner APIs use customer JWTs; dual-key link uses device credentials."""
from fastapi import APIRouter, Depends

from core.dependencies import get_current_user, get_db
from routes.router_devices import current_device
from routes.router_fleet import NoStoreRoute
from services import router_control as service

router = APIRouter(prefix="/router/v1", tags=["Router owner controls"], route_class=NoStoreRoute)


@router.post("/management/link")
async def link_management(body: service.LinkInput, device: dict = Depends(current_device)):
    return await service.link_management(get_db(), device, body.model_dump())


@router.get("/account/routers")
async def routers(user: dict = Depends(get_current_user)):
    return await service.list_routers(get_db(), user["sub"])


@router.get("/account/routers/{device_id}")
async def router_details(device_id: str, user: dict = Depends(get_current_user)):
    return await service.get_router(get_db(), user["sub"], device_id)


@router.post("/account/routers/{device_id}/commands", status_code=202)
async def command(device_id: str, body: service.CommandInput, user: dict = Depends(get_current_user)):
    return await service.create_command(get_db(), user["sub"], device_id, body.model_dump())


@router.get("/account/routers/{device_id}/commands/{command_id}")
async def command_status(device_id: str, command_id: str, user: dict = Depends(get_current_user)):
    return await service.get_command(get_db(), user["sub"], device_id, command_id)
