"""Isolated RBAC administrative surface; no customer-write endpoints."""
from typing import Literal, Optional
from fastapi import APIRouter, Depends, Query
from pydantic import Field
from core.dependencies import get_admin_user, get_db
from .router_devices import NoStoreRoute
from services.vpn_infrastructure import admin_service,assignments,registry
from services.vpn_infrastructure.models import (ApplyInput,AssignmentPreviewInput,GroupInput,
    Protocol,RollbackInput,RouteInput,ServerInput,StrictModel)

router=APIRouter(prefix='/admin/vpn-infrastructure',tags=['VPN Infrastructure'],route_class=NoStoreRoute)

@router.get('/capabilities')
async def capabilities(admin:dict=Depends(get_admin_user)):
    return await admin_service.capabilities(admin)

@router.get('/overview')
async def overview(admin:dict=Depends(get_admin_user)):
    return await admin_service.overview(get_db())

# Register static routes before resource IDs to avoid path ambiguity.
@router.post('/assignments/preview')
async def preview(body:AssignmentPreviewInput,admin:dict=Depends(get_admin_user)):
    return await assignments.preview(get_db(),admin,body.model_dump())

@router.post('/assignments/apply')
async def apply(body:ApplyInput,admin:dict=Depends(get_admin_user)):
    return await assignments.apply(get_db(),admin,body.preview_id)

@router.post('/assignments/rollback')
async def rollback(body:RollbackInput,admin:dict=Depends(get_admin_user)):
    return await assignments.rollback(get_db(),admin,body.audit_id)

@router.get('/{resource}')
async def list_resource(resource:Literal['servers','routes','assignments','groups','audit'],
    offset:int=Query(default=0,ge=0,le=100000),limit:int=Query(default=100,ge=1,le=200),
    country:Optional[str]=Query(default=None,pattern=r'^[A-Z]{2}$'),admin:dict=Depends(get_admin_user)):
    return await admin_service.list_objects(get_db(),resource,offset,limit,country)

@router.post('/servers')
async def create_server(body:ServerInput,admin:dict=Depends(get_admin_user)):
    return await registry.save(get_db(),admin,'vpn_infra_servers',body.model_dump())

@router.put('/servers/{identity}')
async def update_server(identity:str,body:ServerInput,expected_revision:int=Query(ge=1),admin:dict=Depends(get_admin_user)):
    return await registry.save(get_db(),admin,'vpn_infra_servers',body.model_dump(),identity,expected_revision)

@router.post('/routes')
async def create_route(body:RouteInput,admin:dict=Depends(get_admin_user)):
    return await registry.save(get_db(),admin,'vpn_infra_routes',body.model_dump())

@router.put('/routes/{identity}')
async def update_route(identity:str,body:RouteInput,expected_revision:int=Query(ge=1),admin:dict=Depends(get_admin_user)):
    return await registry.save(get_db(),admin,'vpn_infra_routes',body.model_dump(),identity,expected_revision)

@router.get('/routes/{identity}/readiness')
async def route_readiness(identity:str,admin:dict=Depends(get_admin_user)):
    return await admin_service.readiness(get_db(),identity)

@router.post('/groups')
async def create_group(body:GroupInput,admin:dict=Depends(get_admin_user)):
    return await registry.save(get_db(),admin,'vpn_infra_groups',body.model_dump())

@router.put('/groups/{identity}')
async def update_group(identity:str,body:GroupInput,expected_revision:int=Query(ge=1),admin:dict=Depends(get_admin_user)):
    return await registry.save(get_db(),admin,'vpn_infra_groups',body.model_dump(),identity,expected_revision)

@router.delete('/assignments/{identity}')
async def disable_assignment(identity:str,expected_revision:int=Query(ge=1),admin:dict=Depends(get_admin_user)):
    return await assignments.disable(get_db(),admin,identity,expected_revision)

class DiagnosticInput(StrictModel):
    server_id:str=Field(min_length=1,max_length=100)
    protocol:Protocol

@router.post('/diagnostics')
async def diagnostics(body:DiagnosticInput,admin:dict=Depends(get_admin_user)):
    return await admin_service.diagnostics(get_db(),admin,body.server_id,body.protocol)


@router.delete('/servers/{identity}')
async def retire_server(identity:str,expected_revision:int=Query(ge=1),admin:dict=Depends(get_admin_user)):
    current=await registry.get_document(get_db(),'vpn_infra_servers',identity)
    body=ServerInput.model_validate({key:current[key] for key in ServerInput.model_fields if key in current}).model_dump()
    body['status']='retired'
    return await registry.save(get_db(),admin,'vpn_infra_servers',body,identity,expected_revision)

@router.delete('/routes/{identity}')
async def disable_route(identity:str,expected_revision:int=Query(ge=1),admin:dict=Depends(get_admin_user)):
    current=await registry.get_document(get_db(),'vpn_infra_routes',identity)
    body=RouteInput.model_validate({key:current[key] for key in RouteInput.model_fields if key in current}).model_dump()
    body['status']='disabled'
    return await registry.save(get_db(),admin,'vpn_infra_routes',body,identity,expected_revision)


class DiagnosticStage(StrictModel):
    status:Literal['ok','error','not_tested']
    rtt_ms:Optional[float]=Field(default=None,ge=0,le=60000)

class DiagnosticResultInput(StrictModel):
    route_id:str=Field(min_length=1,max_length=100)
    operator_asn:Optional[int]=Field(default=None,ge=1,le=4294967295)
    network_type:Literal['wifi','cellular','ethernet','unknown']
    consent:Literal[True]
    stages:dict[Literal['dns','tcp','tls','vpn_handshake','transit'],DiagnosticStage]=Field(min_length=1,max_length=5)

@router.post('/diagnostics/results')
async def diagnostic_result(body:DiagnosticResultInput,admin:dict=Depends(get_admin_user)):
    return await admin_service.diagnostic_result(get_db(),admin,body.model_dump())
