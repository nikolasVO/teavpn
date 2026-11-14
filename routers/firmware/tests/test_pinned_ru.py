"""Real RSA/OpenSSL verification and persistent floors; no router/network access."""
import base64
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import importlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

LIB = Path(__file__).resolve().parents[1]/'package/files/usr/lib/teavpn'
sys.path.insert(0, str(LIB))
import pinned_ru as p
import core
import engine


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    monkeypatch.setattr(p, 'STATE', tmp_path/'pinned.json')
    monkeypatch.setattr(p, 'KEYS', tmp_path/'keys')
    p.KEYS.mkdir()
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    (p.KEYS/'test.pem').write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    remote = {'version': 1, 'country': 'DE', 'routing_scope': 'pinned_ru_split', 'valid_until': (datetime.now(timezone.utc)+timedelta(seconds=600)).isoformat(),
        'outbound': {'protocol': 'vless', 'settings': {'vnext': [{'address': '8.8.8.8', 'port': 443,
            'users': [{'id': '005b4b35-78db-4e0d-9e57-494275b1c328', 'encryption': 'none'}]}]},
            'streamSettings': {'network': 'tcp', 'security': 'tls', 'tlsSettings': {'serverName': 'example.com'}}}}
    policy = {'schema_version': 1, 'policy_version': 1, 'mode': 'PINNED_RU_STRICT',
        'issued_at': datetime.now(timezone.utc).isoformat(), 'mandatory_domains': p.SEED.read_text().splitlines(),
        'min_safe_policy_schema': 1, 'min_safe_client_version': 6, 'min_safe_router_version': '0.2.0', 'capabilities': p.CAPABILITIES}
    def sign(value=policy, target=remote):
        peer = target['outbound']['settings']['vnext'][0]
        binding = {'endpoint_host': peer['address'], 'endpoint_port': peer['port'], 'selected_country': target['country'],
            'routing_scope': target['routing_scope'],
            'credential_sha256': hashlib.sha256(peer['users'][0]['id'].encode()).hexdigest()}
        raw = json.dumps({'policy_b64': base64.b64encode(json.dumps(value, sort_keys=True).encode()).decode(), 'binding': binding}).encode()
        return {'key_id': 'test', 'payload_b64': base64.b64encode(raw).decode(),
            'signature_b64': base64.b64encode(key.sign(raw, padding.PKCS1v15(), hashes.SHA256())).decode()}
    remote['pinned_ru'] = sign()
    return remote, policy, sign


def test_verified_received_applied_are_separate_and_persist(fixture):
    remote, policy, sign = fixture
    p.verify(remote)
    assert p.public_status()['policy_application_status'] == 'verified_not_applied'
    assert not p.public_status().get('applied_policy_version')
    p.mark_applied()
    assert p.public_status()['applied_policy_version'] == 1
    p.verify(remote)
    assert p.public_status()['policy_application_status'] == 'applied'
    assert p.STATE.stat().st_mode & 0o777 == 0o600
    assert 'envelope' not in p.public_status()
    lower = dict(policy, policy_version=0); remote['pinned_ru'] = sign(lower)
    with pytest.raises(p.PolicyError): p.verify(remote)
    assert p.enrolled() and p.state()['verified_version'] == 1


def test_same_global_version_can_bind_another_country_but_cannot_change_policy(fixture):
    remote, policy, sign = fixture
    p.verify(remote)
    remote['country'] = 'NL'; remote['pinned_ru'] = sign(target=remote)
    p.verify(remote)
    changed = dict(policy, mandatory_domains=policy['mandatory_domains']+['extra.example'])
    remote['pinned_ru'] = sign(changed)
    with pytest.raises(p.PolicyError): p.verify(remote)


def test_corrupt_unsigned_and_transport_mismatch_fail_closed(fixture):
    remote, _, _ = fixture
    good = deepcopy(remote)
    p.verify(remote)
    for bad in [dict(remote, pinned_ru={}), dict(remote, pinned_ru=dict(remote['pinned_ru'], signature_b64='AAAA'))]:
        with pytest.raises(p.PolicyError): p.verify(bad)
    bad = deepcopy(good); bad['outbound']['settings']['vnext'][0]['port'] = 8443
    with pytest.raises(p.PolicyError): p.verify(bad)
    assert p.enrolled()
    p.STATE.write_text('{}'); p.STATE.chmod(0o600)
    assert p.enrolled()


def test_core_ignores_but_retains_saved_public_bypass(fixture):
    remote, _, _ = fixture
    saved = ['ozon.ru', 'other.example']
    config = core.xray_config(remote, saved)
    assert saved == ['ozon.ru', 'other.example']
    assert not any(o.get('protocol') == 'freedom' for o in config['outbounds'])
    assert config['dns']['servers'] == ['fakedns']
    assert config['inbounds'][0]['sniffing']['destOverride'] == ['fakedns']
    assert config['inbounds'][0]['sniffing']['metadataOnly'] is True
    assert config['inbounds'][0]['sniffing']['routeOnly'] is False
    assert config['routing']['rules'][1]['outboundTag'] == 'block'
    # Lost backend policy cannot select legacy mode once enrolled; cached signed
    # policy remains bound to exactly the same transport.
    cached = deepcopy(remote); cached.pop('pinned_ru')
    assert core.xray_config(cached, saved)['fakedns'] == config['fakedns']
    assert core.vpn_guard_enabled({'enabled': False, 'allow_vpn_direct': True})


def test_strict_firewall_narrows_lan_and_retains_drop_when_core_stops():
    for intercept in (True, False):
        rules = engine.nft_rules('br-teavpn', intercept=intercept, strict=True)
        assert 'ip daddr '+engine.PRIVATE+' return' not in rules
        assert 'fib daddr type local tcp dport { 22, 80, 443 } return' in rules
        assert 'iifname "br-teavpn" counter drop' in rules
        assert 'meta nfproto ipv6 counter drop' in rules


def test_strict_captive_portal_never_allows_client_wan_garden():
    options = {'portal': {'supported': True, 'enabled': True},
               'garden': ['8.8.8.8'], 'garden_seconds': 60}
    legacy = engine.nft_rules('br-teavpn', **options)
    assert 'ip daddr @portal_web_v4 tcp dport 443 return' in legacy
    assert 'udp dport 53 redirect to :53' in legacy
    assert 'th dport 53 return' in legacy
    strict = engine.nft_rules('br-teavpn', strict=True, **options)
    assert 'portal_web_v4' not in strict
    assert '8.8.8.8' not in strict
    assert 'dport 53 redirect to :53' not in strict
    assert 'th dport 53 return' not in strict
    assert 'th dport 53 drop' in strict
    # Captivity still exposes the local portal and retains the forwarding guard.
    assert 'tcp dport 80 redirect to :2080' in strict
    assert 'ct status dnat fib daddr type local tcp dport 2080 return' in strict
    assert 'iifname "br-teavpn" counter drop' in strict


def test_runtime_preflight_rejects_unsupported_versions_and_flow_offload(tmp_path, monkeypatch):
    (tmp_path/'etc').mkdir(); release = tmp_path/'etc/openwrt_release'
    release.write_text("DISTRIB_RELEASE='25.12.6'\n")
    binary = tmp_path/'usr/bin/xray'; binary.parent.mkdir(parents=True); binary.write_bytes(b'reviewed fixture core')
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    monkeypatch.setattr(p, 'CORE_SHA256', digest)
    metadata = tmp_path/'usr/share/teavpn/strict-core.json'; metadata.parent.mkdir(parents=True)
    metadata.write_text(json.dumps({'sha256': digest}))
    observed = {'version': 'Xray 26.10.21-teavpn-persistent-fakedns-v1', 'ruleset': {'nftables': []}}
    def command(args):
        return SimpleNamespace(stdout=observed['version'] if args[0] == 'xray' else json.dumps(observed['ruleset']))
    monkeypatch.setattr(engine, 'command', command)
    engine.strict_preflight(tmp_path)
    binary.write_bytes(b'tampered core')
    with pytest.raises(core.Error): engine.strict_preflight(tmp_path)
    binary.write_bytes(b'reviewed fixture core')
    observed['version'] = 'Xray 26.10.21'
    with pytest.raises(core.Error): engine.strict_preflight(tmp_path)
    observed['version'] = 'Xray 26.10.21-teavpn-persistent-fakedns-v1'
    observed['ruleset']['nftables'] = [{'flowtable': {'family': 'inet', 'table': 'fw4', 'name': 'ft'}}]
    with pytest.raises(core.Error): engine.strict_preflight(tmp_path)
    observed['ruleset']['nftables'] = []; observed['version'] = 'Xray 1.8.0'
    with pytest.raises(core.Error): engine.strict_preflight(tmp_path)
    release.write_text("DISTRIB_RELEASE='24.10.0'\n")
    with pytest.raises(core.Error): engine.strict_preflight(tmp_path)


def test_allocator_initializes_once_and_missing_state_never_reuses_ips(fixture):
    remote, _, _ = fixture
    p.verify(remote)
    environment = p.runtime_env()
    directory = Path(environment['TEAVPN_FAKEDNS_STATE_DIR'])
    assert p.state()['allocator_initialized'] is True
    assert directory.stat().st_mode & 0o777 == 0o700
    assert sorted(file.suffix for file in directory.iterdir()) == ['.checkpoint', '.journal']
    assert 'TEAVPN_FAKEDNS_SAFE_RU_ONLY' not in environment
    assert p.runtime_env() == environment
    for file in directory.iterdir(): file.unlink()
    directory.rmdir()
    with pytest.raises(p.PolicyError, match='allocator_state_missing'): p.runtime_env()


def test_scope_is_signed_and_unsigned_safe_flag_cannot_relax_guard(fixture, monkeypatch):
    remote, _, sign = fixture
    monkeypatch.setenv('TEAVPN_FAKEDNS_SAFE_RU_ONLY', '1')
    p.verify(remote)
    assert 'TEAVPN_FAKEDNS_SAFE_RU_ONLY' not in p.runtime_env()
    remote['routing_scope'] = 'all_public_ru_safe'
    with pytest.raises(p.PolicyError): p.verify(remote)
    remote['pinned_ru'] = sign(target=remote)
    p.verify(remote)
    assert p.runtime_env()['TEAVPN_FAKEDNS_SAFE_RU_ONLY'] == '1'


def test_enrolled_ota_rejects_legacy_recovery_before_touching_runtime(tmp_path, monkeypatch):
    import importlib.util
    import hashlib
    source = LIB.parents[3]/'libexec/teavpn-ota/updater.py'
    source = Path(__file__).resolve().parents[1]/'package/files/usr/libexec/teavpn-ota/updater.py'
    spec = importlib.util.spec_from_file_location('strict_ota_gate_fixture', source)
    ota = importlib.util.module_from_spec(spec); spec.loader.exec_module(ota)
    monkeypatch.setattr(ota, 'ROOT', tmp_path)
    installed = tmp_path/'usr/lib/teavpn'; installed.mkdir(parents=True)
    critical = ['core.py', 'engine.py', 'worker.py', 'pinned_ru.py', 'pinned_ru_domains.txt',
                'controller.uc', 'xray-gate.uc', 'xray-launch', 'firewall-hook']
    for name in critical: (installed/name).write_bytes((LIB/name).read_bytes())
    contract = {'policy_schema': 1, 'runtime_files': {name: hashlib.sha256((installed/name).read_bytes()).hexdigest() for name in critical}}
    (installed/'pinned_ru_contract.json').write_text(json.dumps(contract))
    enrollment = tmp_path/'etc/teavpn/pinned-ru-state.json'; enrollment.parent.mkdir(parents=True); enrollment.write_text('{"enrolled":true}')
    ota.strict_recovery_gate({})
    with pytest.raises(ota.OTAError, match='PINNED_RU_UNSAFE_ROLLBACK'):
        ota.strict_recovery_gate({'usr/lib/teavpn/core.py': b'# legacy no policy support'})
    with pytest.raises(ota.OTAError, match='PINNED_RU_UNSAFE_ROLLBACK'):
        ota.strict_recovery_gate({'usr/lib/teavpn/pinned_ru.py': None})
