from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import os
from types import SimpleNamespace

from services import gost_transport as gost


def config():
    return {'outbounds': [{'protocol': 'vless', 'tag': 'proxy',
        'settings': {'vnext': [{'address': '195.38.165.81', 'port': 443,
            'users': [{'id': '11111111-1111-4111-8111-111111111111', 'flow': 'xtls-rprx-vision'}]}]},
        'streamSettings': {'network': 'tcp', 'security': 'reality', 'realitySettings': {'serverName': 'example.org'}}}],
        'teavpn': {'kill_switch': True}}


def publication(now):
    return {'schema_version': 1, 'enabled': True, 'entries': [{'host': '195.38.165.81', 'port': 24443,
        'upstream_port': 443, 'server_name': 'gost.teavpn.cc', 'authenticated_probe_passed': True,
        'runtime_sha256': 'a' * 64, 'certificate_expires_at': (now + timedelta(days=1)).isoformat(),
        'checked_at': now.isoformat(), 'server_certificate_pem': '-----BEGIN CERTIFICATE-----\n' + 'a' * 100 + '\n-----END CERTIFICATE-----\n'}]}


def test_authorized_node_credentials_routing_and_guard_survive_envelope():
    source = config(); original = deepcopy(source)
    descriptor = {'host': '195.38.165.81', 'port': 24443, 'version': 1}
    result = gost.attach(source, [gost.CAPABILITY], published=[descriptor])
    assert source == original and result['outbounds'] == original['outbounds']
    assert result['teavpn']['kill_switch'] is True
    assert result['teavpn']['gost_tls'] == descriptor
    descriptor['port'] = 1
    assert result['teavpn']['gost_tls']['port'] == 24443


def test_no_implicit_capability_no_new_endpoint_and_no_signed_policy_downgrade():
    source = config()
    candidate = [{'host': '195.38.165.81'}]
    assert gost.attach(source, [], published=candidate) is source
    assert gost.attach(source, [gost.CAPABILITY], published=[]) is source
    assert gost.attach(source, [gost.CAPABILITY], published=[{'host': '8.8.8.8'}]) is source
    for policy in ('pinned_ru', 'resilience'):
        value = config(); value['teavpn'][policy] = {}
        assert gost.attach(value, [gost.CAPABILITY], published=candidate) is value
    source['outbounds'][0]['streamSettings']['security'] = 'tls'
    assert gost.attach(source, [gost.CAPABILITY], published=candidate) is source


def test_v2_wraps_resilient_routes_without_changing_russian_domain_isolation():
    source = config()
    alternate = deepcopy(source['outbounds'][0])
    alternate['settings']['vnext'][0]['address'] = '193.106.175.39'
    source['teavpn']['resilience'] = {'version': 1, 'ru_routes': [source['outbounds'][0]],
        'foreign_routes': [alternate], 'blocked_domains': ['ozon.ru']}
    original = deepcopy(source)
    published = [{'version': 1, 'host': '195.38.165.81'}, {'version': 1, 'host': '193.106.175.39'}]
    assert gost.attach(source, [gost.CAPABILITY], published=published) is source
    result = gost.attach(source, [gost.MULTI_CAPABILITY], published=published)
    assert result['teavpn']['gost_tls'] == {'version': 2, 'entries': list(reversed(published))}
    assert result['outbounds'] == original['outbounds']
    assert result['teavpn']['resilience'] == original['teavpn']['resilience']
    assert source == original


def test_port_443_requires_its_capability_to_preserve_published_v1_clients():
    source = config(); published = [{'version': 1, 'host': '195.38.165.81', 'port': 443}]
    assert gost.attach(source, [gost.CAPABILITY], published=published) is source
    result = gost.attach(source, [gost.PORT443_CAPABILITY], published=published)
    assert result['teavpn']['gost_tls'] == published[0]
    assert gost.attach(source, [gost.MULTI_CAPABILITY], published=published)['teavpn']['gost_tls']['version'] == 2


def test_publication_requires_current_probe_certificate_and_root_owned_regular_file(tmp_path, monkeypatch):
    now = datetime.now(timezone.utc); path = tmp_path / 'entries.json'
    document = publication(now)
    path.write_text(json.dumps(document)); path.chmod(0o644)
    original = os.fstat
    def metadata(fd):
        value = original(fd)
        return SimpleNamespace(st_mode=value.st_mode, st_uid=0, st_size=value.st_size)
    monkeypatch.setattr(gost.os, 'fstat', metadata)
    assert len(gost.entries(path, now)) == 1
    for field, value in [('checked_at', (now - timedelta(minutes=16)).isoformat()),
                         ('checked_at', (now + timedelta(seconds=1)).isoformat()),
                         ('certificate_expires_at', now.isoformat()), ('authenticated_probe_passed', False),
                         ('host', '127.0.0.1'), ('port', True), ('upstream_port', 22)]:
        changed = deepcopy(document); changed['entries'][0][field] = value
        path.write_text(json.dumps(changed)); assert gost.entries(path, now) == []
    path.write_text(json.dumps(document)); path.chmod(0o666)
    assert gost.entries(path, now) == []
    link = tmp_path / 'link'; link.symlink_to(path)
    assert gost.entries(link, now) == []
