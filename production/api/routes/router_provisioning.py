"""Owner-authenticated account issuance for the local router wizard."""
from fastapi import APIRouter, BackgroundTasks, Depends

from core.dependencies import get_admin_user, get_db
from routes.router_fleet import NoStoreRoute
from services import router_provisioning as service

router = APIRouter(prefix="/admin/routers/provisioning", tags=["Router provisioning"], route_class=NoStoreRoute)


@router.get("/catalog")
async def catalog(admin: dict = Depends(get_admin_user)):
    return service.catalog(admin)


@router.post("/accounts")
async def create_account(body: service.AccountInput, tasks: BackgroundTasks, admin: dict = Depends(get_admin_user)):
    data, db = body.model_dump(), get_db()
    result = await service.create_account(db, admin, data, defer=True)
    if result["status"] == "provisioning":
        tasks.add_task(service.finish_in_background, db, admin, data)
    return result


@router.get("/accounts/{operation_id}")
async def account_status(operation_id: str, admin: dict = Depends(get_admin_user)):
    return await service.account_status(get_db(), admin, operation_id)


@router.get("/manual-profiles")
async def manual_profiles(admin: dict = Depends(get_admin_user)):
    return await service.list_manual_profiles(get_db(), admin)


@router.get("/manual-profiles/{client_id}/devices")
async def manual_devices(client_id: str, admin: dict = Depends(get_admin_user)):
    return await service.manual_devices(get_db(), admin, client_id)


@router.post("/manual-approve")
async def manual_approve(body: service.ManualApproveInput, admin: dict = Depends(get_admin_user)):
    return await service.approve_manual_profile(get_db(), admin, body.model_dump())


@router.delete("/manual-profiles/{client_id}/devices/{device_id}")
async def revoke_manual_device(client_id: str, device_id: str, admin: dict = Depends(get_admin_user)):
    return await service.revoke_manual_device(get_db(), admin, client_id, device_id)


@router.post("/existing-account/lookup")
async def existing_account_lookup(body: service.ExistingAccountLookup, admin: dict = Depends(get_admin_user)):
    return await service.lookup_existing_account(get_db(), admin, body.model_dump())


@router.post("/existing-account/approve")
async def existing_account_approve(body: service.ExistingAccountApprove, admin: dict = Depends(get_admin_user)):
    return await service.approve_existing_account(get_db(), admin, body.model_dump())
