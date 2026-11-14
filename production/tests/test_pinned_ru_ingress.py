"""The HTTPS transport preserves legacy state and rejects ambiguous ownership."""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def ingress(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'deploy/teavpn'))
    spec = importlib.util.spec_from_file_location('strict_ingress_test', ROOT / 'deploy/teavpn/pinned_ru_ingress.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def source(ingress):
    base = {'log': {'loglevel': 'none'}, 'dns': {'servers': ['1.1.1.1']},
        'inbounds': [{'tag': 'strict', 'listen': '193.106.175.39', 'port': 9443,
            'protocol': 'vless', 'settings': {'decryption': 'none', 'clients': []},
            'streamSettings': {'network': 'tcp', 'security': 'tls', 'tlsSettings': {
                'certificates': [{'certificateFile': ingress.CERTIFICATE, 'keyFile': ingress.PRIVATE_KEY}]}}},
            {'tag': 'api-in', 'listen': '127.0.0.1', 'port': 10086, 'protocol': 'dokodemo-door',
             'settings': {'address': '127.0.0.1'}}],
        'outbounds': [{'tag': 'block', 'protocol': 'blackhole'}]}
    manifest = {'dedicated_process': True, 'routing_scope': 'pinned_ru_split',
        'domain_context': 'persistent-fakedns-v1', 'inbound_tags': ['strict'], 'profiles': []}
    return base, manifest


def test_only_owned_inbound_changes_and_inputs_are_unchanged(ingress, source):
    base, manifest = source
    before = deepcopy((base, manifest))
    changed = ingress.loopback_base(base, manifest)
    assert (base, manifest) == before
    assert changed['inbounds'][1:] == base['inbounds'][1:]
    assert {k: v for k, v in changed.items() if k != 'inbounds'} == {k: v for k, v in base.items() if k != 'inbounds'}
    assert changed['inbounds'][0]['settings'] == base['inbounds'][0]['settings']
    assert changed['inbounds'][0]['listen'] == '127.0.0.1'
    assert changed['inbounds'][0]['sniffing'] == {'enabled': False}
    assert changed['inbounds'][0]['streamSettings'] == {'network': 'xhttp', 'security': 'none',
        'xhttpSettings': {'path': ingress.STRICT_PATH, 'mode': 'packet-up'}}
    with pytest.raises(ValueError):
        ingress.loopback_base(changed, manifest)


@pytest.mark.parametrize('mutation', ['profile', 'credential', 'duplicate', 'wrong_port', 'unknown_tls', 'sniff', 'private', 'wrong_scope'])
def test_rejects_live_or_unknown_sources(ingress, source, mutation):
    base, manifest = source
    inbound = base['inbounds'][0]
    if mutation == 'profile': manifest['profiles'] = [{'owner_uuid': 'synthetic'}]
    elif mutation == 'credential': inbound['settings']['clients'] = [{'id': 'synthetic'}]
    elif mutation == 'duplicate': base['inbounds'].append(deepcopy(inbound))
    elif mutation == 'wrong_port': inbound['port'] = 443
    elif mutation == 'unknown_tls': inbound['streamSettings']['tlsSettings']['rejectUnknownSni'] = True
    elif mutation == 'sniff': inbound['sniffing'] = {'enabled': True}
    elif mutation == 'private': inbound['listen'] = '127.0.0.1'
    elif mutation == 'wrong_scope': manifest['routing_scope'] = 'all_public_ru_safe'
    with pytest.raises(ValueError):
        ingress.loopback_base(base, manifest)


def test_nginx_preserves_every_existing_byte(ingress):
    original = ingress.nginx_config()
    patched = ingress.patch_config(original)
    assert patched.replace(ingress.LOCATION, '', 1) == original
    assert patched.count(ingress.LOCATION) == 1
    assert patched.index(ingress.LOCATION) < patched.index('    location / {')
    for unknown in (patched, original + '\n', original.replace('18081', '18083'), original.replace('ssl http2', 'ssl')):
        with pytest.raises(ValueError): ingress.patch_config(unknown)


def test_client_is_exact_verified_tls_transport(ingress):
    identity = 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee'
    outbound = ingress.client_outbound(identity, '193.106.175.39')
    assert outbound['settings']['vnext'] == [{'address': '193.106.175.39', 'port': 443,
        'users': [{'id': identity, 'encryption': 'none'}]}]
    assert outbound['streamSettings'] == {'network': 'xhttp', 'security': 'tls',
        'tlsSettings': {'serverName': 'teavpn.cc'},
        'xhttpSettings': {'path': ingress.STRICT_PATH, 'mode': 'packet-up'}}
    for address in ('localhost', '127.0.0.1', '10.76.0.6', '::1'):
        with pytest.raises(ValueError): ingress.client_outbound(identity, address)
    with pytest.raises(ValueError): ingress.client_outbound(identity.upper(), '193.106.175.39')


def test_reviewed_native_accepts_server_and_client_xhttp_configs(ingress, source, tmp_path):
    core = ROOT / 'artifacts/pinned-ru-stage1-20261113/core-source/xray-teavpn-26.10.31'
    if not core.exists(): pytest.skip('Reviewed native build is an operator artifact')
    lock = json.loads((ROOT / 'shared/network/persistent-fakedns/core-lock.json').read_text())
    assert hashlib.sha256(core.read_bytes()).hexdigest() == lock['artifacts'][core.name]
    server = ingress.loopback_base(*source)
    client = {'inbounds': [], 'outbounds': [ingress.client_outbound('aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee', '193.106.175.39')]}
    for label, value in [('server', server), ('client', client)]:
        path = tmp_path / (label + '.json')
        path.write_text(json.dumps(value))
        tested = subprocess.run([str(core), 'run', '-test', '-config', str(path)], capture_output=True, text=True, timeout=10)
        assert tested.returncode == 0, tested.stderr
