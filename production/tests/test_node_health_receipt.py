"""API monitoring consumes the published observation without reading root files."""
from datetime import datetime,timedelta,timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import node_health
from services import subscriptions


@pytest.mark.asyncio
@pytest.mark.parametrize('age,present,expected',[(0,True,True),(301,True,False),(0,False,False)])
async def test_api_uses_fresh_shared_canary_without_private_file_access(monkeypatch,age,present,expected):
    tag='proxy-ru3-de'
    monkeypatch.setattr(subscriptions,'build_config',lambda _: {'outbounds':[{'tag':tag}]})
    def private_file(*args,**kwargs):
        raise AssertionError('API attempted to read root-only canary file')
    monkeypatch.setattr(Path,'read_text',private_file)
    observation={'checked_at':(datetime.now(timezone.utc)-timedelta(seconds=age)).isoformat(),
                 'channels':{tag:{'up':True,'latency_ms':42}}} if present else None
    find=AsyncMock(return_value=observation)
    db=SimpleNamespace(release_checks=SimpleNamespace(find_one=find))
    rows=await node_health._collect(db)
    assert rows[0]['up'] is expected
    assert rows[0]['latency_ms']==(42 if expected else None)
    assert rows[0]['route_probe_duration_ms']==(42 if expected else None)
    assert rows[0]['latency_measurement']=='authenticated_route_probe_duration'
    assert rows[0]['rtt_ms'] is None
    find.assert_awaited_once_with({'id':'data-plane-canary'},{'_id':0})


@pytest.mark.asyncio
async def test_scheduled_health_passes_database_to_collector(monkeypatch):
    db=SimpleNamespace()
    collect=AsyncMock(return_value=[])
    monkeypatch.setattr(node_health,'_collect',collect)
    assert await node_health.run_health_check(db)==[]
    collect.assert_awaited_once_with(db)


@pytest.mark.asyncio
async def test_named_route_measurements_and_effective_country_survive_health_storage(monkeypatch):
    tag='proxy-ru3-de'
    monkeypatch.setattr(subscriptions,'build_config',lambda _: {'outbounds':[{'tag':tag}]})
    timings={'literal_ip':{'tls_ready_after_ms':100,'first_byte_after_ms':150,'request_duration_ms':250},
             'domain':{'tls_ready_after_ms':200,'first_byte_after_ms':300,'request_duration_ms':500}}
    observation={'checked_at':datetime.now(timezone.utc).isoformat(),'channels':{tag:{
        'up':True,'latency_ms':1200,'route_probe_duration_ms':1200,'rtt_ms':5,
        'https_probes':timings,'effective_country':'GB','failover_active':True}}}
    health=SimpleNamespace(find_one=AsyncMock(return_value={'status':'down'}),update_one=AsyncMock())
    db=SimpleNamespace(release_checks=SimpleNamespace(find_one=AsyncMock(return_value=observation)),
                       node_health=health)
    alert=AsyncMock()
    monkeypatch.setattr(node_health,'_alert',alert)
    result=(await node_health.run_health_check(db))[0]
    stored=health.update_one.call_args.args[1]['$set']
    for row in (result,stored):
        assert row['latency_ms']==row['route_probe_duration_ms']==1200
        assert row['https_probes']==timings and row['rtt_ms'] is None
        assert row['effective_country']=='GB' and row['failover_active'] is True
        assert row['latency_measurement']=='authenticated_route_probe_duration'
    assert 'проверка маршрута 1200 мс' in alert.call_args.args[0]
    assert '5 мс' not in alert.call_args.args[0]


@pytest.mark.parametrize('bad',[True,'123',float('nan'),float('inf'),-1,120001,10**1000])
def test_health_receipt_excludes_bad_timings_and_unknown_private_fields(bad):
    state={'latency_ms':bad,'rtt_ms':3,'https_probes':{
        'literal_ip':{'tls_ready_after_ms':bad,'first_byte_after_ms':150,'request_duration_ms':200,
                      'body':'secret-token'},
        'https://private.example/secret-token':{'request_duration_ms':4}},'body':'secret-token'}
    result=node_health._route_measurements(state)
    assert result['latency_ms'] is None and result['route_probe_duration_ms'] is None
    assert result['rtt_ms'] is None
    assert result['https_probes']=={'literal_ip':dict.fromkeys(node_health.HTTPS_TIMING_FIELDS)}
    assert 'secret-token' not in str(result)


def test_health_receipt_rejects_out_of_order_cumulative_timings():
    result=node_health._route_measurements({'route_probe_duration_ms':42,'latency_ms':99,
        'https_probes':{'domain':{'tls_ready_after_ms':200,'first_byte_after_ms':150,'request_duration_ms':300}}})
    assert result['latency_ms']==result['route_probe_duration_ms']==42
    assert result['https_probes']=={'domain':dict.fromkeys(node_health.HTTPS_TIMING_FIELDS)}


@pytest.mark.asyncio
async def test_public_status_identifies_legacy_duration_without_claiming_rtt(monkeypatch):
    tag='proxy-ru3-de'
    monkeypatch.setattr(subscriptions,'build_config',lambda _: {'outbounds':[{'tag':tag}]})
    stored={'key':tag,'name':'RU3-DE','status':'up','latency_ms':900,'checked_at':'2026-12-01T00:00:00Z',
            'error':'private detail','effective_country':'GB','failover_active':True}
    query=SimpleNamespace(to_list=AsyncMock(return_value=[stored]))
    db=SimpleNamespace(node_health=SimpleNamespace(find=lambda *args:query))
    result=(await node_health.get_status(db,public=True))['channels'][0]
    assert result['latency_ms']==result['route_probe_duration_ms']==900
    assert result['latency_measurement']=='authenticated_route_probe_duration'
    assert result['rtt_ms'] is None
    assert result['effective_country']=='GB' and result['failover_active'] is True
    assert 'error' not in result
