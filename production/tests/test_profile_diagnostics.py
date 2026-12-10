"""Ownership, exact accounting, telemetry freshness and safe observation exports."""
from datetime import datetime, timedelta, timezone

import pytest

from test_profile_operator import database, client, headers, profile
from test_router_fleet import Collection, Cursor, matches

UUID = '01234567-89ab-4cde-8123-456789abcdef'


class Telemetry(Collection):
    def find(self, query, projection=None, **kwargs):
        return super().find(query, **kwargs)


class Daily(Telemetry):
    def aggregate(self, pipeline, **kwargs):
        assert kwargs == {'maxTimeMS': 5000}
        assert pipeline[0]['$match']['uuid'] == UUID
        assert set(pipeline[1]['$facet']) == {'totals', 'days', 'nodes'}
        condition = pipeline[0]['$match']
        rows = [r for r in self.documents if r['uuid'] == condition['uuid'] and
                ('date' not in condition or r['date'] >= condition['date']['$gte'])]
        result = {'totals': [{'_id': None, 'up': sum(r['up'] for r in rows), 'down': sum(r['down'] for r in rows)}]}
        for field in ('date', 'node'):
            groups = {}
            for row in rows:
                item = groups.setdefault(row[field], {'_id': row[field], 'up': 0, 'down': 0})
                for direction in ('up', 'down'):item[direction] += row[direction]
            result['days' if field == 'date' else 'nodes'] = list(sorted(groups.values(), key=lambda r:r['_id'], reverse=field == 'date'))
        return Cursor([result])


@pytest.fixture
def telemetry(database):
    now = datetime.now(timezone.utc)
    database.xray_traffic_daily = Daily()
    database.traffic_snapshots = Telemetry()
    database.node_health = Telemetry()
    database.client_domains = Telemetry()
    database.domain_monitor_state = Telemetry()
    database.xray_clients.documents = [profile('sales-a', uuid=UUID, traffic_used_bytes=1500,
        traffic_up_bytes=500, traffic_down_bytes=1000, relay_ingress_ready=['RU3'],
        diagnostic_events=[{'at': now.isoformat(), 'phase': 'provisioning', 'code': 'TimeoutError', 'private': 'must-not-leak'}])]
    database.xray_traffic_daily.documents = [
        {'uuid': UUID, 'date': now.strftime('%Y-%m-%d'), 'node': 'RU3', 'up': 400, 'down': 800},
        {'uuid': UUID, 'date': (now-timedelta(days=30)).strftime('%Y-%m-%d'), 'node': 'RU4', 'up': 100, 'down': 200},
        {'uuid': 'other-customer', 'date': now.strftime('%Y-%m-%d'), 'node': 'RU3', 'up': 999999, 'down': 999999}]
    database.traffic_snapshots.documents = [{'node': 'RU3', 'sampled_at': now.isoformat(), 'counters': {'private':'secret'}}]
    database.node_health.documents = [{'key': 'proxy-ru3-de', 'status': 'up', 'checked_at': now.isoformat(),
        'latency_ms': 33, 'error': 'private internal string'}, {'key': 'unrelated', 'status': 'down'}]
    database.client_domains.documents = [{'uid': UUID[:8], 'domain':f'example-{n:02d}.org', 'hits':n,
        'last_seen':'2026-11-16 10:00:00', 'nodes':['RU3'], 'private':'hidden'} for n in range(52)] + [
        {'uid': 'other-id', 'domain': 'other-customer-private.org', 'last_seen':'2099-01-01'}]
    return database


@pytest.mark.asyncio
async def test_scoped_diagnostics_have_all_time_totals_domains_and_no_credentials(telemetry, client, monkeypatch):
    monkeypatch.setenv('TEAVPN_LEGACY_DNS_HISTORY_ENABLED', 'true')
    result = await client.get('/api/admin/xray/clients/sales-a/diagnostics', headers=headers())
    assert result.status_code == 200
    body=result.json();traffic=body['traffic']
    assert traffic['total_bytes'] == traffic['period']['total_bytes'] == 1500
    assert traffic['up_bytes'] == 500 and traffic['down_bytes'] == 1000
    assert len(traffic['days']) == len(traffic['nodes']) == 2 and not traffic['stale']
    assert len(body['activity']['domains']) == 50 and body['activity']['total'] == 52
    assert next(r for r in body['routes'] if r['name']=='RU3-DE')['status']=='up'
    assert all(r['name'].startswith('RU3-') for r in body['routes'])
    assert body['failures']['events'][0]['code'] == 'TimeoutError'
    for forbidden in ('sub_token','private','counters','other-customer',UUID):
        assert forbidden not in result.text
    second = (await client.get('/api/admin/xray/clients/sales-a/diagnostics?domain_offset=50&days=7',headers=headers())).json()
    assert len(second['activity']['domains']) == 2
    assert second['traffic']['period']['total_bytes'] == 1200
    assert second['traffic']['total_bytes'] == 1500


@pytest.mark.asyncio
@pytest.mark.parametrize('changes', [{'created_by':'sales-b'}, {'ownership':'purchase'}, {'status':'deleted'}])
async def test_other_profiles_are_not_enumerable(telemetry, client, changes):
    telemetry.xray_clients.documents[0].update(changes)
    result=await client.get('/api/admin/xray/clients/sales-a/diagnostics',headers=headers())
    assert result.status_code == 404


@pytest.mark.asyncio
async def test_customer_anonymous_and_revoked_operator_are_denied(telemetry, client):
    path='/api/admin/xray/clients/sales-a/diagnostics'
    assert (await client.get(path)).status_code==401
    assert (await client.get(path,headers=headers('customer','user'))).status_code==403
    telemetry.admins.documents[0]['status']='disabled'
    assert (await client.get(path,headers=headers())).status_code==401


@pytest.mark.asyncio
async def test_missing_stale_and_colliding_observations_never_claim_health(telemetry, client, monkeypatch):
    monkeypatch.setenv('TEAVPN_LEGACY_DNS_HISTORY_ENABLED', 'true')
    telemetry.traffic_snapshots.documents=[]
    telemetry.node_health.documents[0]['checked_at']='2000-01-01T00:00:00Z'
    telemetry.xray_clients.documents.append(profile('sales-b',uuid=UUID[:8]+'-2222-4222-8222-222222222222'))
    result=(await client.get('/api/admin/xray/clients/sales-a/diagnostics',headers=headers())).json()
    assert result['traffic']['stale'] and result['traffic']['sampled_at'] is None
    assert all(r['status']=='unknown' for r in result['routes'])
    assert result['activity']['ambiguous'] and result['activity']['domains']==[]


@pytest.mark.asyncio
async def test_default_diagnostics_keep_accounting_without_reading_old_domains(telemetry, client, monkeypatch):
    monkeypatch.delenv('TEAVPN_LEGACY_DNS_HISTORY_ENABLED', raising=False)
    class NoHistory:
        def __getattr__(self, name):
            raise AssertionError('Diagnostics must not read historical destinations')
    telemetry.client_domains = NoHistory()
    telemetry.domain_monitor_state = NoHistory()
    result = await client.get('/api/admin/xray/clients/sales-a/diagnostics', headers=headers())
    assert result.status_code == 200
    body = result.json()
    assert body['traffic']['total_bytes'] == 1500
    assert body['activity']['domains'] == [] and body['activity']['total'] == 0
    assert body['activity']['updated_at'] is None


@pytest.mark.asyncio
@pytest.mark.parametrize('query', ['days=-1','days=367','domain_offset=-1','domain_offset=100001'])
async def test_query_bounds(telemetry,client,query):
    assert (await client.get('/api/admin/xray/clients/sales-a/diagnostics?'+query,headers=headers())).status_code==422
