"""Central admin fleet API and independent router/station management agents."""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.responses import FileResponse
from starlette.exceptions import HTTPException

from core.dependencies import get_admin_user, get_db, security
from services import router_fleet as service
from services import router_ota as ota
from services import router_support as support, router_installation as installation


class NoStoreRoute(APIRoute):
    def get_route_handler(self):
        original = super().get_route_handler()
        async def handler(request):
            try:
                response = await original(request)
            except HTTPException as error:
                error.headers = {**(error.headers or {}), "Cache-Control": "no-store", "Pragma": "no-cache"}
                raise
            except RequestValidationError as error:
                # Default validation details can echo input, including a token.
                response = await request_validation_exception_handler(request, RequestValidationError([
                    {"type": item.get("type", "value_error"), "loc": item.get("loc", ()), "msg": "Invalid public fleet payload"}
                    for item in error.errors()]))
            response.headers["Cache-Control"] = "no-store"
            response.headers["Pragma"] = "no-cache"
            return response
        return handler


router = APIRouter(route_class=NoStoreRoute)
admin_router = APIRouter(prefix="/admin/routers", tags=["Router fleet administration"], route_class=NoStoreRoute)
agent_router = APIRouter(prefix="/router/fleet/v1/agent", tags=["Router fleet agents"], route_class=NoStoreRoute)


async def current_agent(credentials: HTTPAuthorizationCredentials = Depends(security)):
    if not credentials or credentials.scheme.lower() != "bearer":
        service.fail(401, "Требуется отдельный ключ управления парком")
    return await service.authenticate_agent(get_db(), credentials.credentials)


@admin_router.get("")
async def routers(admin: dict = Depends(get_admin_user), state: Optional[str] = None,
                  tag: Optional[str] = Query(None, max_length=40), batch: Optional[str] = Query(None, max_length=80),
                  search: Optional[str] = Query(None, max_length=96), online: Optional[bool] = None,
                  offset: int = Query(0, ge=0, le=100000), limit: int = Query(100, ge=1, le=200)):
    return await service.list_routers(get_db(), admin, state, tag, batch, search, online, offset, limit)


@admin_router.post("/bulk")
async def add_inventory(body: service.BulkInput, admin: dict = Depends(get_admin_user)):
    return await service.add_inventory(get_db(), admin, body.model_dump())


@admin_router.post("/installation")
async def prepare_installation(body: installation.InstallationInput, admin: dict = Depends(get_admin_user)):
    return await installation.prepare(get_db(), admin, body.model_dump())


@admin_router.post("/{router_id}/support")
async def open_support(router_id: str, body: support.SessionInput, admin: dict = Depends(get_admin_user)):
    return await support.open_session(get_db(), admin, router_id, body.model_dump())


@admin_router.get("/{router_id}/support")
async def list_support(router_id: str, admin: dict = Depends(get_admin_user)):
    return await support.list_sessions(get_db(), admin, router_id)


@admin_router.get("/{router_id}/support/{session_id}")
async def get_support(router_id: str, session_id: str, admin: dict = Depends(get_admin_user)):
    return await support.get_session(get_db(), admin, router_id, session_id)


@admin_router.delete("/{router_id}/support/{session_id}")
async def close_support(router_id: str, session_id: str, admin: dict = Depends(get_admin_user)):
    return await support.close_session(get_db(), admin, router_id, session_id)


@admin_router.post("/{router_id}/support/{session_id}/commands")
async def support_command(router_id: str, session_id: str, body: support.CommandInput, admin: dict = Depends(get_admin_user)):
    return await support.create_command(get_db(), admin, router_id, session_id, body.model_dump())


@agent_router.post("/support/claim")
async def claim_support(agent: dict = Depends(current_agent)):
    return await support.claim_command(get_db(), agent)


@agent_router.post("/support/commands/{command_id}/result")
async def support_result(command_id: str, body: support.CommandResult, agent: dict = Depends(current_agent)):
    return await support.report_command(get_db(), agent, command_id, body.model_dump())


@admin_router.get("/stations")
async def stations(admin: dict = Depends(get_admin_user)):
    return await service.list_stations(get_db())


@admin_router.get("/jobs")
async def jobs(admin: dict = Depends(get_admin_user), router_id: Optional[str] = Query(None, max_length=64),
               status: Optional[str] = Query(None, max_length=32), limit: int = Query(100, ge=1, le=200)):
    return await service.list_jobs(get_db(), router_id, status, limit)


@admin_router.post("/jobs")
async def create_jobs(body: service.JobInput, admin: dict = Depends(get_admin_user)):
    return await service.create_jobs(get_db(), admin, body.model_dump())


@admin_router.get("/ota/releases")
async def ota_releases(admin: dict = Depends(get_admin_user)):
    return await ota.list_releases(get_db())


@admin_router.post("/ota/releases")
async def ota_register(body: ota.RegisterInput, admin: dict = Depends(get_admin_user)):
    return await ota.register_release(get_db(), admin, body.model_dump())


@admin_router.get("/ota/campaigns")
async def ota_campaigns(admin: dict = Depends(get_admin_user)):
    return await ota.list_campaigns(get_db())


@admin_router.post("/ota/campaigns")
async def ota_create_campaign(body: ota.CampaignInput, admin: dict = Depends(get_admin_user)):
    return await ota.create_campaign(get_db(), admin, body.model_dump())


@admin_router.post("/ota/campaigns/{campaign_id}/pause")
async def ota_pause(campaign_id: str, admin: dict = Depends(get_admin_user)):
    return await ota.pause_campaign(get_db(), admin, campaign_id)


@admin_router.get("/audit")
async def events(admin: dict = Depends(get_admin_user), router_id: Optional[str] = Query(None, max_length=64), limit: int = Query(100, ge=1, le=200)):
    return await service.list_audit(get_db(), router_id, limit)


@admin_router.get("/enrollments")
async def enrollments(admin: dict = Depends(get_admin_user)):
    return await service.list_enrollments(get_db())


@admin_router.post("/enrollments")
async def issue_enrollment(body: service.EnrollmentInput, admin: dict = Depends(get_admin_user)):
    return await service.issue_enrollment(get_db(), admin, body.model_dump())


@admin_router.post("/enrollments/{enrollment_id}/revoke")
async def revoke_enrollment(enrollment_id: str, admin: dict = Depends(get_admin_user)):
    return await service.revoke_enrollment(get_db(), admin, enrollment_id)


@admin_router.delete("/agents/{agent_id}")
async def revoke_agent(agent_id: str, admin: dict = Depends(get_admin_user)):
    return await service.revoke_agent(get_db(), admin, agent_id)


@admin_router.post("/stations/{agent_id}/revoke")
async def revoke_station(agent_id: str, admin: dict = Depends(get_admin_user)):
    return await service.revoke_agent(get_db(), admin, agent_id)


@admin_router.post("/{router_id}/revoke-management")
async def revoke_router(router_id: str, admin: dict = Depends(get_admin_user)):
    return await service.revoke_router_agent(get_db(), admin, router_id)


@admin_router.get("/{router_id}")
async def router_details(router_id: str, admin: dict = Depends(get_admin_user)):
    return await service.get_router(get_db(), router_id)


@admin_router.patch("/{router_id}")
async def update_inventory(router_id: str, body: dict, admin: dict = Depends(get_admin_user)):
    return await service.update_inventory(get_db(), admin, router_id, body)


@agent_router.post("/enroll")
async def enroll(body: service.EnrollInput):
    return await service.enroll(get_db(), body.model_dump())


@agent_router.post("/heartbeat")
async def heartbeat(body: service.HeartbeatInput, agent: dict = Depends(current_agent)):
    return await service.heartbeat(get_db(), agent, body.model_dump())


@agent_router.post("/jobs/claim")
async def claim(agent: dict = Depends(current_agent)):
    return await service.claim_job(get_db(), agent)


@agent_router.post("/jobs/{job_id}/result")
async def result(job_id: str, body: service.ResultInput, agent: dict = Depends(current_agent)):
    return await service.report_result(get_db(), agent, job_id, body.model_dump())


@agent_router.get("/ota/offer")
async def ota_offer(agent: dict = Depends(current_agent)):
    return await ota.offer(get_db(), agent)


@agent_router.get("/ota/releases/{release_id}/manifest")
async def ota_manifest(release_id: str, agent: dict = Depends(current_agent)):
    return await ota.manifest_envelope(get_db(), agent, release_id)


@agent_router.get("/ota/releases/{release_id}/files/{index}")
async def ota_file(release_id: str, index: int, agent: dict = Depends(current_agent)):
    path, checksum = await ota.payload_file(get_db(), agent, release_id, index)
    return FileResponse(path, media_type="application/octet-stream", headers={"ETag": '"' + checksum + '"', "X-Content-Type-Options": "nosniff"})


@agent_router.post("/ota/report")
async def ota_report(body: ota.ReportInput, agent: dict = Depends(current_agent)):
    return await ota.report(get_db(), agent, body.model_dump())


@agent_router.post("/revoke")
async def self_revoke(agent: dict = Depends(current_agent)):
    return await service.revoke_agent(get_db(), agent, agent["id"], own=True)


router.include_router(admin_router)
router.include_router(agent_router)
