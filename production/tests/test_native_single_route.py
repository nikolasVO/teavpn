"""Native Build 9 gets only attested and health-filtered encrypted country routes."""
import copy
import pytest
from fastapi import HTTPException
from services import managed_transports as delivery


def route(tag,host='193.106.175.37'):
    return {'tag':tag,'protocol':'vless','settings':{'vnext':[{'address':host,'port':443,'users':[{'id':'country-scoped-existing-id'}]}]},'streamSettings':{'network':'tcp','security':'reality','realitySettings':{'serverName':'max.ru'}}}


@pytest.mark.asyncio
async def test_native_prefers_healthy_ru4_without_changing_country_or_credential(monkeypatch):
    routes=[route('max-ru3-pl','193.106.175.39'),route('max-ru4-pl'),route('max-ru4-de')];before=copy.deepcopy(routes)
    async def filtered(*args):return routes
    monkeypatch.setattr(delivery,'managed_routes',filtered)
    selected=await delivery.native_single_route(None,{}, {},'PL',[])
    assert selected is routes[1] and selected['settings']==before[1]['settings'] and routes==before


@pytest.mark.asyncio
async def test_native_uses_other_healthy_max_but_never_guesses_or_falls_back_to_direct(monkeypatch):
    routes=[route('max-ru3-de')]
    async def filtered(*args):return routes
    monkeypatch.setattr(delivery,'managed_routes',filtered)
    assert (await delivery.native_single_route(None,{}, {},'DE',[])) is routes[0]
    routes[:]=[route('proxy-ru4-de'),route('max-ru4-pl')]
    with pytest.raises(HTTPException) as error:await delivery.native_single_route(None,{}, {},'DE',[])
    assert error.value.status_code==503


@pytest.mark.asyncio
async def test_native_observation_reports_actual_reserve_country_and_rejects_stale_receipt():
    from datetime import datetime, timezone, timedelta
    from types import SimpleNamespace
    from services.relay_routing import route_status
    receipt={'kind':'authenticated_tunnel','checked_at':datetime.now(timezone.utc).isoformat(),
        'channels':{'max-ru4-pl':{'up':True,'preferred_country':'PL','effective_country':'DE'}}}
    class Checks:
        async def find_one(self,*args):return receipt
    db=SimpleNamespace(release_checks=Checks())
    result=await route_status(db,{'tag':'max-ru4-pl'})
    assert result['preferred_country']=='PL' and result['effective_country']=='DE' and result['failover_active']
    receipt['checked_at']=(datetime.now(timezone.utc)-timedelta(seconds=181)).isoformat()
    assert await route_status(db,{'tag':'max-ru4-pl'})=={}
