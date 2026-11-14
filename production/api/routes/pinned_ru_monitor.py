"""Authenticated service diagnostics; no arbitrary URL runner or worker ingest."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from core.dependencies import get_admin_user, get_db
from services.pinned_ru import service_monitor as monitor
from services.pinned_ru.policy import PolicyError
from routes.router_devices import NoStoreRoute

router = APIRouter(prefix='/admin/pinned-ru-monitor', tags=['PINNED_RU service monitoring'], route_class=NoStoreRoute)


async def monitor_writer(admin: dict = Depends(get_admin_user)):
    if admin.get('role') != 'superadmin':
        raise HTTPException(403, 'Superadmin access required')
    return admin


class StrictBody(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class CheckBody(StrictBody):
    egress_ids: list[str] = Field(default_factory=list, max_length=20)


class CandidateBody(StrictBody):
    domain: str = Field(min_length=3, max_length=253)
    reason: str = Field(min_length=1, max_length=500)
    service_id: Optional[str] = Field(default=None, max_length=128)


class ReasonBody(StrictBody):
    reason: str = Field(min_length=1, max_length=500)


class AdminPairBody(ReasonBody):
    service_id: str = Field(max_length=128)
    egress_id: str = Field(max_length=128)
    exit_ip: str = Field(max_length=64)
    denied: bool


class RollbackBody(ReasonBody):
    revision: int = Field(ge=1)


def actor(admin):
    return admin.get('sub') or admin.get('id') or admin.get('email') or admin.get('telegram_id') or 'administrator'


async def invoke(function, *args, **kwargs):
    try:
        return await function(*args, **kwargs)
    except PolicyError as error:
        raise HTTPException(409, {'code': str(error)}) from None


@router.get('/overview')
async def overview(admin: dict = Depends(get_admin_user)):
    result = await invoke(monitor.overview, get_db())
    result['permissions']['write'] = admin.get('role') == 'superadmin'
    return result


@router.get('/services')
async def services(admin: dict = Depends(get_admin_user)):
    return {'services': await invoke(monitor.catalog, get_db())}


@router.get('/health')
async def health(service_id: Optional[str] = None, egress_id: Optional[str] = None,
                 limit: int = Query(200, ge=1, le=2000), admin: dict = Depends(get_admin_user)):
    return {'items': await invoke(monitor.health_rows, get_db(), service_id, egress_id, limit=limit)}


@router.get('/results')
async def results(service_id: Optional[str] = None, egress_id: Optional[str] = None,
                  limit: int = Query(100, ge=1, le=500), admin: dict = Depends(get_admin_user)):
    query = {k: v for k, v in [('service_id', service_id), ('egress_id', egress_id)] if v}
    rows = await get_db().pinned_ru_probe_results.find(query,
        {'_id': 0, 'purge_at': 0}).sort('checked_at', -1).to_list(limit)
    return {'items': rows}


@router.get('/audit')
async def audit(limit: int = Query(100, ge=1, le=500), admin: dict = Depends(get_admin_user)):
    return {'items': await get_db().pinned_ru_monitor_audit.find({}, {'_id': 0}).sort('revision', -1).to_list(limit)}


@router.get('/candidates')
async def candidates(limit: int = Query(200, ge=1, le=1000), admin: dict = Depends(get_admin_user)):
    return {'items': await get_db().pinned_ru_monitor_candidates.find({}, {'_id': 0}).sort('created_at', -1).to_list(limit)}


@router.post('/services/{service_id}/check')
async def check(service_id: str, body: CheckBody, admin: dict = Depends(monitor_writer)):
    result = await invoke(monitor.request_check, get_db(), service_id, body.egress_ids, force=True)
    await monitor.audit(get_db(), 'check_requested', actor(admin), {'service_id': service_id, 'egress_ids': body.egress_ids})
    return result


@router.post('/candidates')
async def create_candidate(body: CandidateBody, admin: dict = Depends(monitor_writer)):
    return await invoke(monitor.create_candidate, get_db(), body.domain, body.reason, actor(admin), body.service_id)


@router.post('/dependencies/{candidate_id}/approve')
async def approve(candidate_id: str, body: ReasonBody, admin: dict = Depends(monitor_writer)):
    return await invoke(monitor.approve_dependency, get_db(), candidate_id, actor(admin), body.reason)


@router.post('/health/admin')
async def admin_health(body: AdminPairBody, admin: dict = Depends(monitor_writer)):
    return await invoke(monitor.admin_pair, get_db(), body.service_id, body.egress_id,
        body.exit_ip, body.denied, actor(admin), body.reason)


@router.patch('/settings')
async def change_settings(body: dict, admin: dict = Depends(monitor_writer)):
    return await invoke(monitor.change_settings, get_db(), body, actor(admin))


@router.post('/rollback')
async def rollback(body: RollbackBody, admin: dict = Depends(monitor_writer)):
    return await invoke(monitor.rollback_settings, get_db(), body.revision, actor(admin), body.reason)
