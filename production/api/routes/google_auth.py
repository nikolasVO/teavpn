"""Same-origin browser authentication and explicit Google account linking."""
import os
from urllib.parse import urlsplit
from fastapi import APIRouter, Depends, HTTPException, Request
from core.dependencies import get_current_user, get_db
from routes.router_fleet import NoStoreRoute
from services import google_auth as service
from services import native_google_auth as native

router = APIRouter(prefix='/auth', tags=['Google authentication'], route_class=NoStoreRoute)
native_router = APIRouter(prefix='/mobile/v1/auth', tags=['Native Google authentication'], route_class=NoStoreRoute)


def browser(request: Request):
    from services.router_devices import site_url
    site = urlsplit(site_url())
    default_origins = site.scheme + '://' + site.netloc + ',https://teavpn.cc,https://vpn-free.org'
    configured = os.environ.get('GOOGLE_AUTH_ORIGINS', default_origins)
    origins = {value.strip() for value in configured.split(',') if value.strip()}
    origin = request.headers.get('origin', '')
    parsed = urlsplit(origin)
    if (origin not in origins or parsed.scheme != 'https' or parsed.path or parsed.query or parsed.fragment
            or request.headers.get('sec-fetch-site') == 'cross-site'):
        raise HTTPException(403, 'Откройте вход на официальном сайте TeaVPN.')
    return request.client.host if request.client else 'unknown'


@router.get('/providers')
async def providers():
    return service.providers()


@router.post('/google/start')
async def start(body: service.Start, address: str = Depends(browser)):
    return await service.start(get_db(), body.model_dump(), address)


@router.post('/google/complete')
async def complete(body: service.Complete, address: str = Depends(browser)):
    return await service.complete(get_db(), body.model_dump(), address)


@router.get('/google/link')
async def linked(owner: dict = Depends(get_current_user)):
    return await service.linked_identity(get_db(), owner)


@router.post('/google/link/start')
async def link_start(body: service.Start, address: str = Depends(browser), owner: dict = Depends(get_current_user)):
    return await service.start(get_db(), body.model_dump(), address, owner)


@router.post('/google/link/complete')
async def link_complete(body: service.Complete, address: str = Depends(browser), owner: dict = Depends(get_current_user)):
    return await service.complete(get_db(), body.model_dump(), address, owner)


@native_router.get('/providers')
async def native_providers():
    return service.providers()


@native_router.post('/google/start')
async def native_start(body: native.Start, request: Request):
    return await native.start(get_db(), body.model_dump(), request.client.host if request.client else 'unknown')


@native_router.get('/google/request/{request_id}')
async def native_request(request_id: str):
    return await native.request(get_db(), request_id)


@native_router.post('/google/confirm')
async def native_confirm(body: native.Confirm, address: str = Depends(browser)):
    return await native.confirm(get_db(), body.model_dump(), address)


@native_router.post('/google/poll')
async def native_poll(body: native.Poll, request: Request):
    return await native.poll(get_db(), body.model_dump(), request.client.host if request.client else 'unknown')
