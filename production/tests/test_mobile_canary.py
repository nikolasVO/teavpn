"""Every published transport must prove its authorized exit, including on standby."""
from copy import deepcopy
from contextlib import nullcontext
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'deploy' / 'teavpn'))
import canary
from services import mobile_profiles as mobile, relay_routing as relay

OWNER = '005b4b35-78db-4e0d-9e57-494275b1c328'
EXPECTED = {'NL': ['144.31.24.103'], 'DE': ['45.129.242.244'], 'PL': ['191.101.184.78']}


def service():
    return {'uuid': OWNER, 'status': 'active', 'is_service': True}


def template():
    entries = [{'name': name, 'host': host, 'public_key': 'A' * 43, 'short_id': '1234'}
               for name, host in mobile.INGRESSES.items()]
    return relay.personalize(relay.build_public_template({}, entries, countries=tuple(EXPECTED)), OWNER)


def manifest(max_ready=True):
    return {'schema_version': 1, 'enabled': True, 'entries': [
        {'name': name, 'host': host, 'port': 443, 'server_name': 'teavpn.cc',
         'path': mobile.MOBILE_PATH, 'enabled': True, 'ready': True,
         'certificate_expires_at': '2099-01-01T00:00:00Z',
         'countries': list(EXPECTED), 'max_reality_ready': max_ready}
        for name, host in mobile.INGRESSES.items()]}


@pytest.fixture
def publication(tmp_path, monkeypatch):
    path = tmp_path / 'mobile-entries.json'
    actual_fstat = canary.os.fstat
    def root_owned(fd):
        value = actual_fstat(fd)
        return SimpleNamespace(st_mode=value.st_mode, st_size=value.st_size, st_uid=0)
    monkeypatch.setattr(canary.os, 'fstat', root_owned)
    def write(value):
        path.write_text(json.dumps(value))
        path.chmod(0o644)
        return path
    return path, write


def test_missing_or_disabled_publication_keeps_exact_six_baseline_routes(publication):
    path, write = publication
    baseline = [row for row in template()['outbounds'] if row['protocol'] == 'vless']
    for state, expected_state in [(None, 'absent'),
                                  ({'schema_version': 1, 'enabled': False}, 'disabled')]:
        if state is not None:
            write(state)
        candidates, metadata = canary.published_candidates(template(), service(), EXPECTED, path)
        assert candidates == baseline
        assert metadata == {'mobile_publication': expected_state}


def test_helsinki_and_singapore_require_all_attested_transports(publication, monkeypatch):
    expected = {**EXPECTED, 'FI': ['2.29.223.215'], 'SG': ['5.223.78.246']}
    monkeypatch.setitem(globals(), 'EXPECTED', expected)
    path = publication[1](manifest())
    candidates, metadata = canary.published_candidates(template(), service(), expected, path)
    assert metadata == {'mobile_publication': 'ready'}
    assert len(candidates) == 30
    for country in ('FI', 'SG'):
        routes = [row for row in candidates if row['tag'].endswith('-' + country.lower())]
        assert len(routes) == 6
        assert {canary.route_identity(row['tag'])[0] for row in routes} == {'proxy', 'mobile', 'max'}
        assert {row['settings']['vnext'][0]['users'][0]['id'] for row in routes} == {
            relay.scoped_uuid(OWNER, country)}


def test_kyrgyzstan_checks_all_transports_and_accepts_either_approved_exit(publication, monkeypatch):
    expected = {**EXPECTED, 'KG': ['195.38.165.81', '195.38.165.108']}
    monkeypatch.setitem(globals(), 'EXPECTED', expected)
    candidates, metadata = canary.published_candidates(
        template(), service(), expected, publication[1](manifest()))
    routes = [row for row in candidates if row['tag'].endswith('-kg')]
    assert len(routes) == 6 and metadata == {'mobile_publication': 'ready'}
    assert {canary.route_identity(row['tag'])[0] for row in routes} == {'proxy', 'mobile', 'max'}
    for address in expected['KG']:
        monkeypatch.setattr(canary, 'probe', lambda _, ip=address:
                            {'up': True, 'egress_ip': ip, 'domain_egress_ip': ip})
        results = canary.collect_results(routes, expected)
        assert all(row['up'] and row['effective_country'] == 'KG'
                   and not row['failover_active'] for row in results.values())
    monkeypatch.setattr(canary, 'probe', lambda _:
                        {'up': True, 'egress_ip': '8.8.8.8', 'domain_egress_ip': '8.8.8.8'})
    assert all(not row['up'] for row in canary.collect_results(routes, expected).values())


@pytest.mark.parametrize('mutation', [
    lambda config: config['outbounds'].pop(0),
    lambda config: config['outbounds'].append(deepcopy(config['outbounds'][0])),
    lambda config: config['outbounds'][0].__setitem__('tag', 'proxy-ru1-nl'),
])
def test_baseline_contract_is_required_even_before_mobile_publication(publication, mutation):
    config = template()
    mutation(config)
    with pytest.raises(RuntimeError):
        canary.published_candidates(config, service(), EXPECTED, publication[0])


@pytest.mark.parametrize('max_ready, count', [(False, 12), (True, 18)])
def test_service_canary_probes_all_publication_routes_without_mutating_ack(publication, max_ready, count):
    path = publication[1](manifest(max_ready))
    identity = service()
    candidates, metadata = canary.published_candidates(template(), identity, EXPECTED, path)
    tags = [row['tag'] for row in candidates]
    assert len(tags) == len(set(tags)) == count
    assert 'relay_ingress_ready' not in identity
    assert metadata == {'mobile_publication': 'ready'}
    for row in candidates:
        family, ingress, country = canary.route_identity(row['tag'])
        assert row['settings']['vnext'][0]['users'][0]['id'] == relay.scoped_uuid(OWNER, country)
        assert ingress in canary.MANAGEMENT
    assert {tag for tag in tags if tag.startswith('proxy-')} == {
        'proxy-' + ingress + '-' + country.lower() for ingress in canary.MANAGEMENT for country in EXPECTED}


def test_disabling_one_mobile_ingress_never_removes_baseline_checks(publication):
    value = manifest()
    value['entries'][0] = {'name': 'RU3', 'enabled': False}
    candidates, metadata = canary.published_candidates(template(), service(), EXPECTED, publication[1](value))
    assert len(candidates) == 12
    assert sum(row['tag'].startswith('proxy-') for row in candidates) == 6
    assert not any(row['tag'].startswith(('mobile-ru3-', 'max-ru3-')) for row in candidates)
    assert metadata['mobile_publication'] == 'ready'


def test_emergency_profile_keeps_all_ru_transport_probes_independent(publication):
    config = template()
    foreign = deepcopy(config['outbounds'][0])
    foreign['tag'] = 'tea-foreign-de'
    config['teavpn'] = {'resilience': {
        'version': 1, 'ru_routes': [deepcopy(foreign)],
        'foreign_routes': [foreign], 'blocked_domains': ['example.com']}}
    original = deepcopy(config)
    candidates, metadata = canary.published_candidates(
        config, service(), EXPECTED, publication[1](manifest()))
    assert metadata == {'mobile_publication': 'ready'}
    assert len(candidates) == 18
    assert {canary.route_identity(row['tag'])[0] for row in candidates} == {'proxy', 'mobile', 'max'}
    assert config == original


@pytest.mark.parametrize('value', [[], {}, {'schema_version': 1, 'enabled': 'true'},
                                  {'schema_version': 1, 'enabled': True, 'entries': []}])
def test_malformed_existing_publication_reports_degraded_and_still_probes_baseline(publication, value):
    candidates, metadata = canary.published_candidates(template(), service(), EXPECTED, publication[1](value))
    assert len(candidates) == 6
    assert metadata['configuration_error'] == 'mobile_publication_invalid'
    results = {row['tag']: {'up': True, 'transport_family': 'reality'} for row in candidates}
    status = canary.receipt(results, False, metadata)
    assert status['up'] is False and status['verified_route_count'] == 6


def test_untrusted_publication_cannot_enable_probes(publication):
    path = publication[1](manifest())
    path.chmod(0o666)
    candidates, metadata = canary.published_candidates(template(), service(), EXPECTED, path)
    assert len(candidates) == 6 and metadata['mobile_publication'] == 'invalid'
    path.chmod(0o644)
    link = path.with_name('link.json')
    link.symlink_to(path)
    _, metadata = canary.published_candidates(template(), service(), EXPECTED, link)
    assert metadata['mobile_publication'] == 'invalid'


def test_enabled_manifest_cannot_silently_drop_a_published_transport(publication, monkeypatch):
    original = mobile.build_mobile_config
    def incomplete(*args, **kwargs):
        value = original(*args, **kwargs)
        value['outbounds'] = [row for row in value['outbounds'] if row['tag'] != 'max-ru4-pl']
        return value
    monkeypatch.setattr(mobile, 'build_mobile_config', incomplete)
    candidates, metadata = canary.published_candidates(template(), service(), EXPECTED, publication[1](manifest()))
    assert len(candidates) == 6 and metadata['mobile_publication'] == 'invalid'


@pytest.mark.parametrize('tag', ['mobile-ru1-nl', 'max-ru4-us', 'mobile-ru3-nl-extra', 'direct'])
def test_canary_rejects_unknown_ingress_country_or_tag_family(tag):
    with pytest.raises(ValueError):
        canary.route_identity(tag)


@pytest.mark.parametrize('overlay', [False, True])
def test_all_three_families_use_verified_country_and_preserve_sni_on_overlay(publication, monkeypatch, overlay):
    candidates, metadata = canary.published_candidates(template(), service(), EXPECTED, publication[1](manifest()))
    captured = {}
    def authenticated(outbound):
        family, ingress, country = canary.route_identity(outbound['tag'])
        captured[outbound['tag']] = deepcopy(outbound)
        return {'up': True, 'egress_ip': EXPECTED[country][0],
                'domain_egress_ip': EXPECTED[country][0], 'domain_resolution_verified': True, 'latency_ms': 42}
    monkeypatch.setattr(canary, 'probe', authenticated)
    result = canary.collect_results(candidates, EXPECTED, overlay)
    status = canary.receipt(result, overlay, metadata)
    assert status['up'] is True and status['verified_route_count'] == status['published_route_count'] == 18
    assert status['transport_family_counts'] == {'reality': 6, 'xhttp_tls': 6, 'reality_max': 6}
    for original in candidates:
        actual = captured[original['tag']]
        _, ingress, _ = canary.route_identity(original['tag'])
        expected_host = canary.MANAGEMENT[ingress] if overlay else original['settings']['vnext'][0]['address']
        assert actual['settings']['vnext'][0]['address'] == expected_host
        assert actual['streamSettings'] == original['streamSettings']
        assert actual['settings']['vnext'][0]['users'] == original['settings']['vnext'][0]['users']
    assert status['probe_transport'] == ('management_overlay' if overlay else 'public_ingress')


@pytest.mark.parametrize('family', ['proxy', 'mobile', 'max'])
def test_any_transport_with_wrong_egress_degrades_entire_receipt(publication, monkeypatch, family):
    candidates, metadata = canary.published_candidates(template(), service(), EXPECTED, publication[1](manifest()))
    target = family + '-ru3-nl'
    def authenticated(outbound):
        _, _, country = canary.route_identity(outbound['tag'])
        return {'up': True, 'egress_ip': '193.106.175.39' if outbound['tag'] == target else EXPECTED[country][0],
                'domain_egress_ip': EXPECTED[country][0], 'domain_resolution_verified': True}
    monkeypatch.setattr(canary, 'probe', authenticated)
    result = canary.collect_results(candidates, EXPECTED)
    assert result[target]['up'] is False and result[target]['error'] == 'unexpected_exit_country'
    status = canary.receipt(result, False, metadata)
    assert status['up'] is False and status['verified_route_count'] == 17


def stub_probe_runtime(monkeypatch, responses):
    calls = []
    remaining = iter(responses)
    def run(args, **kwargs):
        if args[0] != 'curl':
            return SimpleNamespace(returncode=0)
        assert args[args.index('--write-out') + 1] == (
            '\n%{http_code}\t%{time_appconnect}\t%{time_starttransfer}\t%{time_total}')
        calls.append(args[-1])
        code, body = next(remaining)
        return SimpleNamespace(returncode=code, stdout=body)
    monkeypatch.setattr(canary.subprocess, 'run', run)
    monkeypatch.setattr(canary.subprocess, 'Popen', lambda *a, **k: SimpleNamespace(
        terminate=lambda: None, wait=lambda **kwargs: None, kill=lambda: None))
    monkeypatch.setattr(canary.socket, 'create_connection', lambda *a, **k: nullcontext())
    return calls


def test_probe_requires_authenticated_literal_and_generic_domain_http_200(monkeypatch):
    calls = stub_probe_runtime(monkeypatch, [
        (0, 'fl=123\nip=144.31.24.103\nloc=NL\n\n200'),
        (0, 'fl=456\nip=144.31.24.103\nloc=NL\n\n200')])
    result = canary.probe({'protocol': 'blackhole'})
    assert result['up'] and result['domain_resolution_verified']
    assert result['egress_ip'] == result['domain_egress_ip'] == '144.31.24.103'
    assert calls == ['https://1.1.1.1/cdn-cgi/trace', 'https://www.cloudflare.com/cdn-cgi/trace']


@pytest.mark.parametrize('response', [
    (28, '\n000'), (0, 'ip=144.31.24.103\n\n301'), (0, 'not-a-trace\n200')])
def test_literal_success_cannot_hide_domain_timeout_redirect_or_missing_trace(monkeypatch, response):
    stub_probe_runtime(monkeypatch, [(0, 'ip=144.31.24.103\n\n200'), response])
    result = canary.probe({'protocol': 'blackhole'})
    assert not result['up'] and not result['domain_resolution_verified']
    assert result['error'] == 'authenticated_dns_probe_failed'
    assert result['dns_probe_code'] == response[0]
    assert result['egress_ip'] == '144.31.24.103'
    assert 'https://' not in json.dumps(result)


def test_literal_failure_still_fails_before_domain_probe(monkeypatch):
    calls = stub_probe_runtime(monkeypatch, [(28, '\n000')])
    result = canary.probe({'protocol': 'blackhole'})
    assert not result['up'] and not result['domain_resolution_verified']
    assert result['error'] == 'authenticated_data_probe_failed' and result['probe_code'] == 28
    assert result['rtt_ms'] is None
    assert result['route_probe_duration_ms'] >= 0
    assert result['https_probes'] == {'literal_ip': dict.fromkeys(canary.HTTPS_TIMING_FIELDS)}
    assert len(calls) == 1


def test_route_duration_is_two_request_scenario_not_ping_or_one_http_timing(monkeypatch):
    stub_probe_runtime(monkeypatch, [
        (0, 'ip=144.31.24.103\nprivate_token=must-not-publish\n\n200\t0.100\t0.150\t0.600'),
        (0, 'ip=144.31.24.103\n\n200\t0.300\t0.900\t1.200')])
    clock = iter((10, 12.5))
    monkeypatch.setattr(canary.time, 'monotonic', lambda: next(clock))
    result = canary.probe({'protocol': 'blackhole'})
    assert result['up'] is True
    assert result['route_probe_duration_ms'] == result['latency_ms'] == 2500
    assert result['rtt_ms'] is None
    assert result['latency_measurement'] == 'authenticated_route_probe_duration'
    assert result['https_probes'] == {
        'literal_ip': {'tls_ready_after_ms': 100, 'first_byte_after_ms': 150, 'request_duration_ms': 600},
        'domain': {'tls_ready_after_ms': 300, 'first_byte_after_ms': 900, 'request_duration_ms': 1200}}
    assert 'must-not-publish' not in json.dumps(result)


@pytest.mark.parametrize('trailer', [
    '200', '200\t1\t2', '200\t1\t2\t3\textra', '200\tnan\t2\t3',
    '200\t-inf\t2\t3', '200\t-1\t2\t3', '200\t2\t1\t3',
    '200\t0\t4\t3', '200\t1\t2\t61', '200\tsecret-token\t2\t3'])
def test_missing_or_invalid_timing_metadata_is_not_published(monkeypatch, trailer):
    stub_probe_runtime(monkeypatch, [
        (0, 'ip=144.31.24.103\n\n' + trailer),
        (0, 'ip=144.31.24.103\n\n200')])
    result = canary.probe({'protocol': 'blackhole'})
    assert result['up'] is True  # Authenticated HTTP health is independent of timing metadata.
    assert result['https_probes']['literal_ip'] == dict.fromkeys(canary.HTTPS_TIMING_FIELDS)
    assert result['rtt_ms'] is None
    assert 'secret-token' not in json.dumps(result)


@pytest.mark.parametrize('body,status', [('not-a-trace', '200'), ('ip=144.31.24.103', '403')])
def test_valid_timing_metadata_never_replaces_authenticated_http_checks(monkeypatch, body, status):
    stub_probe_runtime(monkeypatch, [(0, body + '\n' + status + '\t0.01\t0.02\t0.03')])
    result = canary.probe({'protocol': 'blackhole'})
    assert result['up'] is False
    assert result['domain_resolution_verified'] is False
    assert result['error'] == 'authenticated_data_probe_failed'
    assert result['https_probes']['literal_ip']['request_duration_ms'] == 30


@pytest.mark.parametrize('domain_ip, allowed, up', [
    ('193.106.175.39', ['144.31.24.103'], False),
    ('144.31.24.104', ['144.31.24.103', '144.31.24.104'], True)])
def test_domain_trace_must_match_country_allowlist_allowing_multiple_country_exits(monkeypatch, domain_ip, allowed, up):
    outbound = next(row for row in template()['outbounds'] if row.get('tag') == 'proxy-ru3-nl')
    monkeypatch.setattr(canary, 'probe', lambda _: {
        'up': True, 'egress_ip': '144.31.24.103', 'domain_egress_ip': domain_ip,
        'domain_resolution_verified': True})
    result = canary.collect_results([outbound], {'NL': allowed})['proxy-ru3-nl']
    assert result['up'] is up
    if not up:
        assert result['error'] == 'unexpected_dns_exit_country'
        assert not result['domain_resolution_verified'] and result['dns_probe_code'] == 0
