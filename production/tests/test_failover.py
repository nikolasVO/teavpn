import json
from pathlib import Path
from types import SimpleNamespace
import sys

from fastapi import HTTPException
import httpx
import pytest

from services.node_registry import apply_registry
from services.subscriptions import TEMPLATE, build_config, links

OPS = Path(__file__).resolve().parents[2] / 'deploy' / 'teavpn'
sys.path.insert(0, str(OPS))
from failover_controller import Controller, atomic_json, evidence, validate_policy
from timeweb_provider import ProviderError, TimewebProvider


@pytest.fixture(autouse=True)
def legacy_topology(monkeypatch):
    # Exercise the historical provider replacement controller with its own topology.
    import services.subscriptions as subscriptions
    fixture = Path(__file__).with_name('fixtures') / 'legacy_client_template.json'
    monkeypatch.setattr(subscriptions, 'TEMPLATE', fixture)
    monkeypatch.setitem(globals(), 'TEMPLATE', fixture)


NOW = 10000
TAGS = ['proxy-xhttp-ru1', 'proxy-reality-ru1']


def template():
    return json.loads(TEMPLATE.read_text().replace('__UUID__', '00000000-0000-4000-8000-000000000001'))


def policy():
    p = json.loads((OPS / 'failover.example.json').read_text())
    p['nodes'] = {'RU1': p['nodes']['RU1']}
    return p


def samples(generation='initial', ok=False, node_id='RU1', start=NOW-120, networks=('mts', 't2')):
    tags = {'RU1': TAGS, 'RU2': ['proxy-xhttp-ru2', 'proxy-reality-ru2'],
            'DE': ['proxy-xhttp-de', 'proxy-reality-de']}[node_id]
    return [dict(node_id=node_id, generation=generation, probe_id=network, network=network,
                 outbound_tag=tag, region='moscow', sequence=i+1, received_at=start+i*60,
                 internet_ok=True, tunnel_ok=ok)
            for network in networks for tag in tags for i in range(3)]


def ready(job, node):
    return {'service_ready': True, 'overrides': {t: {'address': '8.8.4.4'} for t in node['outbound_tags']}}


def controller(tmp_path, p=None, provider=None, hook=ready, now=NOW):
    return Controller(p or policy(), tmp_path/'state.json', tmp_path/'registry.json', template(),
                      provider=provider, hook=hook, clock=lambda: now)


def standby_policy():
    p = policy()
    p['mode'] = 'standby'
    p['nodes']['RU1']['standbys'] = [{'id': 'prepared-ru3', 'server': {'id': 77, 'address': '8.8.4.4'}}]
    return p


def test_evidence_needs_repeated_independent_networks_and_real_internet():
    p = policy()
    assert evidence(samples(), 'RU1', 'initial', NOW, p)['confirmed']
    assert not evidence(samples(networks=('mts',)), 'RU1', 'initial', NOW, p)['confirmed']
    for changes in [dict(internet_ok=False), dict(received_at=0), dict(received_at=NOW+1),
                    dict(generation='old'), dict(sequence=1), dict(network='same-operator')]:
        data = [dict(s, **changes) for s in samples()]
        assert not evidence(data, 'RU1', 'initial', NOW, p)['confirmed']
    # Fast bursts cannot satisfy the minimum observation duration.
    data = [dict(s, received_at=NOW-s['sequence']) for s in samples()]
    assert not evidence(data, 'RU1', 'initial', NOW, p)['confirmed']
    # Another working operator prevents global replacement for a regional problem.
    data = samples() + samples(ok=True, networks=('beeline',))
    assert not evidence(data, 'RU1', 'initial', NOW, p)['confirmed']


def test_observe_and_protected_nodes_never_create_or_publish(tmp_path):
    class Forbidden:
        def __getattr__(self, name):
            raise AssertionError('Provider must not be touched')
    p = policy()
    c = controller(tmp_path, p, Forbidden())
    assert c.tick(samples())['nodes']['RU1']['reason'] == 'replacement_recommended'
    assert not c.registry_path.exists() and not c.state['operations']
    p['nodes']['RU1']['protected'] = True
    assert controller(tmp_path, p, Forbidden()).tick(samples())['nodes']['RU1']['reason'] == 'protected'


def test_standby_publishes_only_after_fresh_success_from_failed_networks(tmp_path, monkeypatch):
    p = standby_policy()
    c = controller(tmp_path, p)
    assert c.tick(samples())['nodes']['RU1']['reason'] == 'awaiting_independent_tunnel_checks'
    assert not c.registry_path.exists()
    job = c.state['operations'][0]
    # Initial or wrong-network successes cannot verify the candidate.
    c = controller(tmp_path, p, now=NOW+121)
    wrong = samples(job['id'], True, start=NOW+1, networks=('beeline', 'megafon'))
    assert c.tick(wrong)['nodes']['RU1']['reason'] == 'awaiting_independent_tunnel_checks'
    c = controller(tmp_path, p, now=NOW+121)
    one_transport = [s for s in samples(job['id'], True, start=NOW+1) if s['outbound_tag'] == TAGS[0]]
    assert c.tick(one_transport)['nodes']['RU1']['reason'] == 'awaiting_independent_tunnel_checks'
    c = controller(tmp_path, p, now=NOW+121)
    assert c.tick(samples(job['id'], True, start=NOW+1))['nodes']['RU1']['reason'] == 'completed'
    monkeypatch.setenv('TEAVPN_NODE_REGISTRY', str(c.registry_path))
    client = {'uuid': '00000000-0000-4000-8000-000000000099', 'name': 'Test'}
    cfg = build_config(client)
    assert '201.24.50.167' in c.registry()['retired_hosts']
    for outbound in cfg['outbounds']:
        if outbound['tag'] in TAGS:
            assert outbound['settings']['vnext'][0]['address'] == '8.8.4.4'
            assert outbound['settings']['vnext'][0]['users'][0]['id'] == client['uuid']
    assert cfg['dns']['hosts']['m1.broker01.site'] == '8.8.4.4'
    assert cfg['dns']['hosts']['msk.vpntea.store'] == '8.8.4.4'
    assert sum('@8.8.4.4:' in link for link in links(client)) == 2
    assert cfg['routing']['balancers'][0]['fallbackTag'] != 'direct'
    # Old measurements cannot start another replacement after publication.
    result = controller(tmp_path, p, now=NOW+2000).tick(samples())
    assert result['nodes']['RU1']['reason'] == 'unconfirmed_or_regional'


class FakeProvider:
    def __init__(self, timeout=False):
        self.creates = 0
        self.timeout = timeout
        self.found = None

    def quote(self, template, extra):
        return 100

    def create(self, template, operation):
        self.creates += 1
        if self.timeout:
            raise TimeoutError('must not print this')
        return {'id': self.creates, 'address': '8.8.4.4'}

    def find(self, operation):
        return self.found

    def get(self, server):
        return {'id': server, 'address': '8.8.4.4'}


def paid_policy():
    p = policy()
    p.update(mode='auto', max_new_commitment_24h_kopeks=1000, max_total_commitment_kopeks=1000)
    p['nodes']['RU1'].update(create_template={'preset_id': 1}, extra_monthly_rub='50')
    return p


def test_unknown_post_is_reconciled_without_duplicate_creation_after_restart(tmp_path):
    p = paid_policy()
    provider = FakeProvider(timeout=True)
    c = controller(tmp_path, p, provider)
    result = c.tick(samples())
    assert result['nodes']['RU1']['reason'] == 'creation_unknown_operator_reconciliation'
    assert provider.creates == 1
    for now in (NOW+60, NOW+120):
        c = controller(tmp_path, p, provider, now=now)
        c.tick(samples())
    assert provider.creates == 1
    provider.found = {'id': 123, 'address': '8.8.4.4'}
    result = controller(tmp_path, p, provider, now=NOW+180).tick(samples())
    assert result['nodes']['RU1']['reason'] == 'awaiting_independent_tunnel_checks'
    assert provider.creates == 1


def test_two_creations_per_rolling_day_and_cumulative_commitment_caps(tmp_path):
    p = paid_policy()
    for name, tags in [('RU2', ['proxy-xhttp-ru2', 'proxy-reality-ru2']),
                       ('DE', ['proxy-xhttp-de', 'proxy-reality-de'])]:
        p['nodes'][name] = dict(p['nodes']['RU1'], outbound_tags=tags)
    provider = FakeProvider()
    c = controller(tmp_path, p, provider, hook=lambda *_: {'service_ready': False})
    data = samples() + samples(node_id='RU2') + samples(node_id='DE')
    result = c.tick(data)
    assert provider.creates == 2
    assert result['nodes']['DE']['reason'] == 'budget_not_approved_or_exhausted'
    c = controller(tmp_path, p, provider, now=NOW+86401)
    assert not c.budget_ok(100, NOW+86401)  # Retained billable servers still count.


def test_missing_money_approval_prevents_even_pricing_or_post(tmp_path):
    p = paid_policy()
    p['max_total_commitment_kopeks'] = 0
    class Forbidden:
        def __getattr__(self, key):
            raise AssertionError('No approved budget')
    assert controller(tmp_path, p, Forbidden()).tick(samples())['nodes']['RU1']['reason'] == 'budget_not_approved_or_exhausted'


def test_candidate_failure_timeout_and_same_ip_preserve_existing_topology(tmp_path):
    p = standby_policy()
    c = controller(tmp_path, p, hook=lambda *_: {'service_ready': False})
    c.tick(samples())
    c = controller(tmp_path, p, now=NOW+p['candidate_timeout_seconds']+1)
    assert c.tick([])['nodes']['RU1']['reason'] == 'candidate_timeout_resource_retained'
    assert not c.registry_path.exists()
    c.state['operations'] = []
    c.save()
    c = controller(tmp_path, p, hook=lambda *_: {'service_ready': True, 'overrides': {
        t: {'address': '201.24.50.167'} for t in TAGS}})
    assert c.tick(samples())['nodes']['RU1']['reason'] == 'controller_error'
    assert not c.registry_path.exists()


def test_publication_crash_is_recovered_idempotently(tmp_path):
    p = standby_policy()
    c = controller(tmp_path, p)
    c.tick(samples())
    job = c.state['operations'][0]
    job['phase'] = 'publishing'
    c.save()
    atomic_json(c.registry_path, {'version': 1, 'overrides': job['overrides']})
    c = controller(tmp_path, p, now=NOW+10000)
    assert c.tick([])['nodes']['RU1']['reason'] == 'completed'
    assert len(c.state['operations']) == 1


def test_unpublished_switch_cannot_resume_with_stale_success_after_restart(tmp_path):
    p = standby_policy()
    c = controller(tmp_path, p)
    c.tick(samples())
    job = c.state['operations'][0]
    job['phase'] = 'publishing'
    c.save()
    c = controller(tmp_path, p, now=NOW+1100)
    assert c.tick(samples(job['id'], True, start=NOW+1))['nodes']['RU1']['reason'] == 'awaiting_independent_tunnel_checks'
    assert not c.registry_path.exists()


def test_rollback_restores_only_its_node_and_never_overwrites_a_newer_publication(tmp_path):
    p = standby_policy()
    c = controller(tmp_path, p)
    c.tick(samples())
    operation = c.state['operations'][0]['id']
    c = controller(tmp_path, p, now=NOW+121)
    c.tick(samples(operation, True, start=NOW+1))
    registry = c.registry()
    registry['overrides']['proxy-xhttp-ru2'] = {'address': '1.1.1.1', 'operation_id': 'other'}
    atomic_json(c.registry_path, registry)
    assert c.rollback(operation)['reason'] == 'rolled_back'
    assert set(c.registry()['overrides']) == {'proxy-xhttp-ru2'}
    assert '201.24.50.167' not in c.registry()['retired_hosts']
    assert '8.8.4.4' in c.registry()['retired_hosts']
    with pytest.raises(ValueError):
        c.rollback(operation)


def test_prepared_standby_hook_checks_access_expiry_stats_and_fresh_reality_keys():
    from failover_standby_hook import prepare
    p = standby_policy()
    standby = p['nodes']['RU1']['standbys'][0]
    standby.update(controller_name='RU3-STANDBY', overrides={t: {'address': '8.8.4.4'} for t in TAGS})
    called = []
    def operation(action, name):
        assert name == 'RU3-STANDBY'
        called.append(action)
        return {'sync': {'ready': True},
                'health': {'xray': 'active', 'nginx': 'active', 'teavpn-expiry.timer': 'active'},
                'stats': {'generation': 'new-process', 'xray': {}},
                'info': {'PUBLIC_KEY': 'A'*43, 'SHORT_ID': 'aabb'}}[action]
    request = {'operation': {'standby_id': standby['id']}, 'node': p['nodes']['RU1']}
    inventory = [{'name': 'RU3-STANDBY', 'host': '8.8.4.4'}]
    result = prepare(request, operation, inventory)
    assert result['service_ready'] and called == ['sync', 'health', 'stats', 'info']
    assert result['overrides'][TAGS[1]]['public_key'] == 'A'*43
    with pytest.raises(ValueError):
        prepare(request, operation, [{'name': 'RU3-STANDBY', 'host': '1.1.1.1'}])
    request['operation'] = {'standby_id': None}
    assert not prepare(request, operation, inventory)['service_ready']


def test_retired_nodes_cannot_block_new_orders_but_remain_explicitly_accessible():
    from xray_control import selected_nodes
    nodes = [{'name': 'RU', 'host': '201.24.50.167'}, {'name': 'RU3', 'host': '8.8.4.4'}]
    registry = {'retired_hosts': ['201.24.50.167']}
    assert selected_nodes(nodes, registry, 'all') == nodes[1:]
    assert selected_nodes(nodes, registry, 'RU') == nodes


@pytest.mark.parametrize('entry', [dict(address='127.0.0.1'), dict(address='10.0.0.1'),
                                  dict(address='169.254.169.254'), dict(address='8.8.4.4', privateKey='secret'),
                                  dict(address='8.8.4.4', port=0), dict(address='8.8.4.4', public_key='bad')])
def test_registry_rejects_private_targets_secrets_and_invalid_parameters(entry):
    with pytest.raises(ValueError):
        apply_registry(template(), {'version': 1, 'overrides': {TAGS[1]: entry}})


def test_corrupt_registry_fails_closed_and_rotation_preserves_routes(tmp_path, monkeypatch):
    path = tmp_path/'registry.json'
    monkeypatch.setenv('TEAVPN_NODE_REGISTRY', str(path))
    path.write_text('{invalid')
    with pytest.raises(HTTPException) as exc:
        build_config({'uuid': 'test'})
    assert exc.value.status_code == 503
    original = template()
    document = {'version': 1, 'overrides': {t: {'address': '8.8.4.4'} for t in TAGS}}
    document['overrides'][TAGS[1]].update(public_key='A'*43, short_id='aabbccdd')
    updated = apply_registry(original, document)
    assert original == template()
    assert updated['routing'] == original['routing']
    assert updated['outbounds'][2]['streamSettings']['realitySettings']['publicKey'] == 'A'*43


def test_timeweb_wire_format_pagination_pricing_and_secret_filtering():
    seen = []
    def handler(request):
        seen.append(request)
        if request.url.path.endswith('/presets/servers'):
            return httpx.Response(200, json={'server_presets': [{'id': 99, 'price': '123.45'}]})
        server = {'id': 10, 'root_pass': 'PRIVATE', 'vnc_pass': 'PRIVATE', 'cloud_init': 'PRIVATE',
                  'networks': [{'type': 'public', 'ips': [{'ip': '8.8.4.4'}]}]}
        return httpx.Response(201, json={'server': server})
    provider = TimewebProvider('PRIVATE', httpx.Client(transport=httpx.MockTransport(handler)))
    assert provider.quote({'preset_id': 99}, '50') == 17345
    result = provider.create({'preset_id': 99, 'ssh_keys_ids': [7], 'image_id': 'golden'}, 'operation')
    assert 'PRIVATE' not in json.dumps(result) and result['address'] == '8.8.4.4'
    payload = json.loads(seen[-1].content)
    assert payload['comment'] == 'teavpn-failover:operation'
    assert seen[-1].headers['authorization'] == 'Bearer PRIVATE'


def test_timeweb_errors_never_expose_provider_secrets():
    def handler(request):
        return httpx.Response(403, json={'message': 'PRIVATE'})
    provider = TimewebProvider('PRIVATE', httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(ProviderError) as exc:
        provider.get(1)
    assert 'PRIVATE' not in str(exc.value)


@pytest.mark.asyncio
async def test_probe_report_auth_replay_and_trusted_operator_identity(monkeypatch):
    from routes import infrastructure as route
    monkeypatch.setenv('TEAVPN_PROBES_JSON', json.dumps({'probe-1': {
        'token': 'test-only-' + 'x'*32, 'network': 'mts', 'region': 'moscow'}}))
    report = route.ProbeReport(node_id='RU1', generation='initial', outbound_tag=TAGS[0],
                               sequence=1, internet_ok=True, tunnel_ok=False)
    with pytest.raises(HTTPException):
        await route.report_probe(report, 'probe-1', 'invalid')
    seen = {}
    class Collection:
        async def update_one(self, query, update, upsert):
            fresh = query['_id'] not in seen
            seen.setdefault(query['_id'], update['$setOnInsert'])
            return SimpleNamespace(upserted_id=query['_id'] if fresh else None)
    monkeypatch.setattr(route, 'get_db', lambda: SimpleNamespace(failover_samples=Collection()))
    assert (await route.report_probe(report, 'probe-1', 'test-only-'+'x'*32))['accepted']
    assert not (await route.report_probe(report, 'probe-1', 'test-only-'+'x'*32))['accepted']
    assert next(iter(seen.values()))['network'] == 'mts'


def test_probe_http_boundary_requires_auth_and_rejects_forged_network_and_loose_types(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from routes.infrastructure import router
    app = FastAPI()
    app.include_router(router, prefix='/api')
    with TestClient(app) as client:
        data = dict(node_id='RU1', generation='initial', outbound_tag=TAGS[0],
                    sequence=1, internet_ok=True, tunnel_ok=False)
        assert client.post('/api/infrastructure/probe-reports', json=data).status_code == 401
        assert client.post('/api/infrastructure/probe-reports', json=data | {'network': 'forged'}).status_code == 422
        assert client.post('/api/infrastructure/probe-reports', json=data | {'tunnel_ok': 'false'}).status_code == 422
        assert client.get('/api/infrastructure/status').status_code == 401


def test_unsafe_policy_is_rejected():
    for changes in [dict(quorum=1), dict(max_new_servers_per_24h=3), dict(minimum_span_seconds=0),
                    dict(max_total_commitment_kopeks=-1)]:
        with pytest.raises(ValueError):
            validate_policy(policy() | changes)
