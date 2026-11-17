"""Infrastructure exit failover preserves preference, billing and RU rules."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from services import relay_routing as relay

spec = importlib.util.spec_from_file_location('exit_monitor',
    Path(__file__).resolve().parents[2] / 'deploy/teavpn/country_failover.py')
monitor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(monitor)

OWNER = '005b4b35-78db-4e0d-9e57-494275b1c328'


def gateway(enabled=True):
    return relay.apply_relay({'inbounds': [{'tag': 'vpn', 'port': 443, 'protocol': 'vless',
        'settings': {'clients': []}}]}, [{'uuid': OWNER}], {'mode': 'ingress',
        'country_failover': enabled, 'ru_direct_domains': ['domain:vk.com', 'domain:ozon.ru'],
        'countries': {code: [{'protocol': 'vless'}] for code in ('DE', 'NL', 'PL')}})


def test_gateway_reserves_keep_original_country_identity_and_ru_exceptions():
    result = gateway()
    assert result['inbounds'] == gateway(False)['inbounds']
    assert relay.apply_relay(result, [{'uuid': OWNER}], {'mode': 'ingress', 'country_failover': True,
        'ru_direct_domains': ['domain:vk.com', 'domain:ozon.ru'],
        'countries': {code: [{'protocol': 'vless'}] for code in ('DE', 'NL', 'PL')}}) == result
    rules = result['routing']['rules']
    private = next(i for i, row in enumerate(rules) if 'ip' in row and row.get('outboundTag') == 'block')
    for country in ('de', 'nl', 'pl'):
        primary = next(b for b in result['routing']['balancers'] if b['tag'] == 'tea-country-' + country)
        assert primary['selector'] == ['tea-exit-' + country + '-0']
        fallback = next(o for o in result['outbounds'] if o['tag'] == primary['fallbackTag'])
        assert fallback['protocol'] == 'loopback'
        loop = next(r for r in rules if r.get('inboundTag') == [fallback['tag']])
        assert private < rules.index(loop)
        reserve = next(b for b in result['routing']['balancers'] if b['tag'] == loop['balancerTag'])
        assert set(reserve['selector']) == {'tea-exit-' + c + '-0' for c in ('de', 'nl', 'pl') if c != country}
        assert reserve['fallbackTag'] == 'block'
        selected = next(r for r in rules if r.get('user') == [OWNER + '_' + country.upper()])
        assert selected['balancerTag'] == primary['tag']
        ru = next(r for r in rules if r.get('domain') == ['domain:vk.com', 'domain:ozon.ru'])
        assert rules.index(ru) < rules.index(selected)


def test_two_failures_trigger_sticky_fallback_and_recovery_needs_clean_minute():
    state, choices = monitor.decide({}, {'DE': True, 'NL': True, 'PL': True}, 100)
    assert choices['DE'] == 'DE'
    state, choices = monitor.decide(state, {'DE': False, 'NL': True, 'PL': True}, 110)
    assert choices['DE'] == 'DE'
    state, choices = monitor.decide(state, {'DE': False, 'NL': True, 'PL': True}, 120)
    assert choices['DE'] == 'NL'
    for now in range(130, 190, 10):
        state, choices = monitor.decide(state, {'DE': True, 'NL': True, 'PL': True}, now)
        assert choices['DE'] == 'NL'
    state, choices = monitor.decide(state, {'DE': True, 'NL': True, 'PL': True}, 190)
    assert choices['DE'] == 'DE'
    # User's NL preference was never displaced by healthy DE or its latency.
    assert choices['NL'] == 'NL'


def test_sparse_failures_in_window_quarantine_and_all_down_blocks():
    state = {}
    for now, good in [(100, True), (110, False), (120, True), (130, False)]:
        state, choices = monitor.decide(state, {'DE': good, 'NL': True}, now)
    assert choices['DE'] == 'NL'
    state, choices = monitor.decide(state, {'DE': False, 'NL': False}, 140)
    state, choices = monitor.decide(state, {'DE': False, 'NL': False}, 150)
    assert choices == {'DE': None, 'NL': None}


def test_expired_success_and_future_evidence_are_not_used():
    state, choices = monitor.decide({'DE': {'last_success_at': 200, 'history': [[200, True]]}},
                                    {'DE': False, 'NL': True}, 100)
    assert choices['DE'] == 'NL'
    assert state['DE']['history'] == [(100, False)]


def test_known_bad_exit_stays_in_maintenance_even_after_healthy_probe():
    state, choices = monitor.decide({}, {'DE': True, 'NL': True}, 100, maintenance=['DE'])
    assert choices['DE'] == 'NL' and state['DE']['maintenance']
    assert state['DE']['history'] == [(100, True)]
    from services.country_failover import install
    # Generate a clean baseline so reserved loopback names cannot collide.
    source = gateway(False)
    actual = install(source, {c: ['tea-exit-' + c.lower() + '-0'] for c in ['NL', 'DE', 'PL']}, maintenance=['DE'])
    primary = next(b for b in actual['routing']['balancers'] if b['tag'] == 'tea-country-de')
    assert primary['selector'] == ['tea-country-de-maintenance']
    assert primary['fallbackTag'] == 'tea-country-de-fallback'
    reserve = next(b for b in actual['routing']['balancers'] if b['tag'] == 'tea-country-nl-reserve')
    assert reserve['selector'] == ['tea-exit-pl-0']
    dns = next(b for b in actual['routing']['balancers'] if b['tag'] == relay.INTERNAL_DNS_TAG)
    assert 'tea-exit-de-0' not in dns['selector'] and dns['fallbackTag'] != 'tea-exit-de-0'


@pytest.mark.parametrize('body,status,code', [('ip=45.129.242.244', '200', 0),
    ('ip=144.31.24.103', '200', 0), ('ip=45.129.242.244', '403', 0), ('', '000', 28)])
def test_probes_require_both_authenticated_https_and_expected_exit(monkeypatch, body, status, code):
    monkeypatch.setattr(monitor.subprocess, 'run', lambda *a, **kw:
        SimpleNamespace(returncode=code, stdout=body + '\n' + status))
    assert monitor.probe(1080, ['45.129.242.244']) is (code == 0 and status == '200' and '45.129.242.244' in body)


def test_canary_accepts_only_explicitly_approved_reserve_and_reports_actual_country(monkeypatch):
    spec = importlib.util.spec_from_file_location('country_canary',
        Path(__file__).resolve().parents[2] / 'deploy/teavpn/canary.py')
    canary = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(canary)
    candidate = {'tag': 'proxy-ru3-de'}
    monkeypatch.setattr(canary, 'probe', lambda _: {'up': True, 'egress_ip': '144.31.24.103',
        'domain_egress_ip': '144.31.24.103'})
    expected = {'NL': ['144.31.24.103'], 'DE': ['45.129.242.244']}
    assert not canary.collect_results([candidate], expected)[candidate['tag']]['up']
    result = canary.collect_results([candidate], expected, fallbacks={'DE': ['NL']})[candidate['tag']]
    assert result['up'] and result['failover_active']
    assert result['preferred_country'] == 'DE' and result['effective_country'] == 'NL'
    monkeypatch.setattr(canary, 'probe', lambda _: {'up': True, 'egress_ip': '8.8.8.8',
        'domain_egress_ip': '8.8.8.8'})
    assert not canary.collect_results([candidate], expected, fallbacks={'DE': ['NL']})[candidate['tag']]['up']


def test_strict_foreign_monitor_checks_its_own_hops_and_uses_recovery_hold():
    spec = importlib.util.spec_from_file_location('strict_exit_sample',
        Path(__file__).resolve().parents[2] / 'deploy/teavpn/pinned_ru_monitor.py')
    strict_monitor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(strict_monitor)
    role = {'pinned_ru': {'routing_scope': 'pinned_ru_split', 'country_failover': True,
        'egresses': [], 'foreign_egresses': [{'country_code': code, 'outbound': {'country': code},
            'probe_url': 'https://1.1.1.1/cdn-cgi/trace', 'approved_exit_ips': [address]}
            for code, address in [('DE', '1.1.1.1'), ('NL', '1.0.0.1')]]}}
    failed = set()
    def probe(hop, target, **kwargs):
        if hop['country'] in failed:
            raise TimeoutError()
        return {'measured_exit_ip': target['expected_egress_ips'][0]}
    role = strict_monitor.sample(role, probe, now=100)
    failed.add('DE')
    for now in (115, 130):
        role = strict_monitor.sample(role, probe, now=now)
    assert role['pinned_ru']['foreign_egresses'][0]['health']['status'] == 'NODE_DOWN'
    failed.clear()
    for now in (145, 160, 175, 190):
        role = strict_monitor.sample(role, probe, now=now)
        assert role['pinned_ru']['foreign_egresses'][0]['health']['status'] == 'NODE_DOWN'
    for now in (205, 220):
        role = strict_monitor.sample(role, probe, now=now)
    assert role['pinned_ru']['foreign_egresses'][0]['health']['status'] == 'UP'


def test_retired_exits_are_not_contacted_but_saved_country_still_fails_over(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(monitor.subprocess, 'run', lambda *a, **kw: SimpleNamespace(returncode=0))
    monkeypatch.setattr(monitor.subprocess, 'Popen', lambda *a, **kw: SimpleNamespace(poll=lambda: None))
    monkeypatch.setattr(monitor, 'probe', lambda port, expected: True)
    role = {'countries': {'DE': [{'protocol': 'vless'}], 'NL': [{'protocol': 'vless'}]},
            'country_failover_maintenance': ['NL']}
    tester = monitor.ExitProbes(role, {'DE': ['23.27.25.109'], 'NL': ['144.31.24.103']}, tmp_path)
    generated = json.loads(tester.path.read_text())
    assert [v['tag'] for v in generated['outbounds']] == ['block', 'tea-exit-de-0']
    samples, targets = tester.collect()
    assert samples == {'DE': True, 'NL': False} and targets['NL'] is None
    _, choices = monitor.decide({}, samples, 100, maintenance=['NL'])
    assert choices == {'DE': 'DE', 'NL': 'DE'}
