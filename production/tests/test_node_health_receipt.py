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
    find.assert_awaited_once_with({'id':'data-plane-canary'},{'_id':0})


@pytest.mark.asyncio
async def test_scheduled_health_passes_database_to_collector(monkeypatch):
    db=SimpleNamespace()
    collect=AsyncMock(return_value=[])
    monkeypatch.setattr(node_health,'_collect',collect)
    assert await node_health.run_health_check(db)==[]
    collect.assert_awaited_once_with(db)
