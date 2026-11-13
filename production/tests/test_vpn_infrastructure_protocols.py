import base64
from datetime import datetime, timedelta, timezone
import json
import hashlib
from pathlib import Path
import socket
import sys

import pytest

from services.vpn_infrastructure.protocols import (AWG, ProtocolError, compile_awg_config, compile_outbound,
    generate_awg_peer, supports_client, validate_awg_parameters, validate_endpoint)
from services.vpn_infrastructure.secrets import SecretUnavailable, encrypt_secret, decrypt_secret, unexpired
from services.vpn_infrastructure.connection_manager import select_route
from services.vpn_infrastructure.diagnostics import DiagnosticError, anonymous_network_report, public_addresses
from services.vpn_infrastructure.health import validate_metrics

OPS = Path(__file__).resolve().parents[2] / 'deploy' / 'teavpn'
sys.path.insert(0, str(OPS))
from infra_bindings import apply_bindings
from node_control import candidate
from infra_verify import approved_target
from infra_awg_attest import validate_evidence
import infra_awg_control
import infra_node_control

OWNER = '00000000-0000-4000-8000-000000000001'
CLIENT = '00000000-0000-4000-8000-000000000002'
ROUTE = '00000000-0000-4000-8000-000000000003'
BINDING = '00000000-0000-4000-8000-000000000004'


def server(protocol='vless_xhttp_tls', **overrides):
    endpoint = {'protocol': protocol, 'host': 'vpn.example.com', 'port': 443,
                'server_name': 'vpn.example.com', 'path': '/exchange/', **overrides}
    return {'id': ROUTE, 'protocols': [protocol], 'endpoints': [endpoint]}


def test_xhttp_h2_uses_existing_protocol_and_strict_tls():
    value = compile_outbound(server(alpn=['h2']), 'vless_xhttp_tls', CLIENT)
    assert value['streamSettings']['network'] == 'xhttp'
    assert value['streamSettings']['tlsSettings']['alpn'] == ['h2']
    assert value['streamSettings']['tlsSettings']['allowInsecure'] is False
    assert value['settings']['vnext'][0]['users'][0]['id'] == CLIENT
    with pytest.raises(ProtocolError):
        validate_endpoint('vless_xhttp_tls', server(alpn=['h3'])['endpoints'][0])


def test_reality_reuses_supported_xray_core_and_vision():
    key = base64.urlsafe_b64encode(bytes(range(32))).decode().rstrip('=')
    value = compile_outbound(server('vless_reality', public_key=key, short_id='ab12'), 'vless_reality', CLIENT)
    assert value['streamSettings']['security'] == 'reality'
    assert value['settings']['vnext'][0]['users'][0]['flow'] == 'xtls-rprx-vision'
    assert value['streamSettings']['realitySettings']['publicKey'] == key


def test_canonical_tag_cannot_override_host_or_change_protocol(legacy_canonical_template):
    node = server(template_tag='proxy-xhttp-de', host='')
    value = compile_outbound(node, 'vless_xhttp_tls', CLIENT)
    assert value['settings']['vnext'][0]['users'][0]['id'] == CLIENT
    with pytest.raises(ProtocolError):
        compile_outbound(server(template_tag='proxy-xhttp-de', host='attacker.example'), 'vless_xhttp_tls', CLIENT)
    with pytest.raises(ProtocolError):
        compile_outbound(server('vless_reality', template_tag='proxy-xhttp-de', host=''), 'vless_reality', CLIENT)


def awg_parameters():
    return {'HeaderProtectionKey': base64.b64encode(b'k' * 32).decode(),
            'S1': 12, 'S2': 16, 'S3': 20, 'S4': 24, 'H1': 1, 'H2': 2, 'H3': 3, 'H4': 4,
            'ContentPaddingAddition': '0-64', 'RandomTrailers': True}


def test_awg_config_requires_verified_external_engine_and_real_31_parameters():
    peer = {**generate_awg_peer(), 'addresses': ['10.99.0.2/32'], 'dns': ['10.99.0.1']}
    node = server(AWG, public_key=generate_awg_peer()['public_key'], awg_version='3.1', secret_ref='vault:test')
    for platform in ('android','ios','openwrt'):
        assert not supports_client(AWG, platform, config_format='awg')
        with pytest.raises(ProtocolError):
            compile_awg_config(node, peer, awg_parameters(), client_type=platform, runtime_verified=True)
    assert not supports_client(AWG, 'third_party')
    assert supports_client(AWG, 'third_party', config_format='awg')
    text = compile_awg_config(node, peer, awg_parameters(), runtime_verified=True)
    assert 'AllowedIPs = 0.0.0.0/0, ::/0' in text and 'HeaderProtectionKey = ' in text
    assert 'PostUp' not in text
    for change in ({'S4': 11}, {'PostUp': 'curl attacker'}, {'H2': '1-4'}):
        with pytest.raises(ProtocolError):
            validate_awg_parameters({**awg_parameters(), **change})


def test_secrets_authenticated_context_and_key_never_jwt(monkeypatch):
    monkeypatch.setenv('VPN_INFRA_SECRET_KEY', base64.b64encode(b'k' * 32).decode())
    encrypted = encrypt_secret({'uuid': CLIENT}, purpose='test-route')
    assert CLIENT not in json.dumps(encrypted)
    assert decrypt_secret(encrypted, purpose='test-route')['uuid'] == CLIENT
    with pytest.raises(SecretUnavailable):
        decrypt_secret(encrypted, purpose='other-route')
    encrypted['ciphertext'] = base64.b64encode(b'x' * 50).decode()
    with pytest.raises(SecretUnavailable):
        decrypt_secret(encrypted, purpose='test-route')
    monkeypatch.delenv('VPN_INFRA_SECRET_KEY')
    with pytest.raises(SecretUnavailable):
        encrypt_secret({'uuid': CLIENT}, purpose='test-route')
    assert not unexpired(None)
    assert not unexpired('2099-01-01T00:00:00')


def test_connection_manager_forbids_unapproved_fallback_and_backoff():
    down = {'primary': {'scope': 'route', 'status': 'unhealthy', 'observed_at': 100}}
    selected = select_route('primary', ['reserve'], False, down, now=100)
    assert selected.route_id is None and selected.reason == 'fallback_forbidden'
    selected = select_route('primary', ['reserve'], True, down, now=100)
    assert selected.route_id == 'reserve'
    assert 'arbitrary' not in selected.state['routes']
    again = select_route('primary', ['reserve'], True, down, selected.state, now=101)
    assert again.state['routes']['primary']['failures'] == 1  # one observed sample only
    changed = select_route('primary', ['reserve'], True,
        {'primary': {'scope': 'route', 'status': 'unhealthy', 'observed_at': 110}}, again.state, now=110)
    assert changed.state['routes']['primary']['retry_at'] == 120
    recovered = select_route('primary', ['reserve'], True,
        {'primary': {'scope': 'route', 'status': 'healthy', 'observed_at': 121}}, changed.state, now=121)
    assert recovered.route_id == 'reserve'
    stable = select_route('primary', ['reserve'], True,
        {'primary': {'scope': 'route', 'status': 'healthy', 'observed_at': 152}}, recovered.state, now=152)
    assert stable.route_id == 'primary'
    withdrawn = select_route('primary', [], False, down, selected.state, now=101)
    assert withdrawn.route_id is None and 'reserve' not in withdrawn.state['routes']


def test_provisioning_gate_does_not_poison_later_verified_route():
    pending = select_route('primary', [], False, {}, now=100, unavailable_route_ids={'primary'})
    assert pending.route_id is None
    ready = select_route('primary', [], False, {}, pending.state, now=101)
    assert ready.route_id == 'primary'


def test_client_scope_cannot_set_server_health_or_automatic_success():
    choice = select_route('primary', ['reserve'], True,
        {'primary': {'scope': 'client', 'status': 'unhealthy', 'observed_at': 100}}, now=100)
    assert choice.route_id == 'primary'
    assert all(value is None for value in validate_metrics({}).values())
    with pytest.raises(ValueError):
        validate_metrics({'cpu_percent': 101})


def test_diagnostics_reject_private_dns_rebinding_and_require_consent():
    answer = lambda address: (socket.AF_INET, socket.SOCK_STREAM, 6, '', (address, 443))
    assert public_addresses([answer('8.8.8.8')]) == ['8.8.8.8']
    for address in ('127.0.0.1','169.254.169.254','10.0.0.1','::1'):
        with pytest.raises(DiagnosticError):
            public_addresses([answer('8.8.8.8'), answer(address)])
    payload = {'route_id': ROUTE, 'operator_asn': 12345, 'network_type': 'cellular', 'stages': {'tcp': {'status': 'error'}}}
    with pytest.raises(DiagnosticError):
        anonymous_network_report(payload, consent=False, allowed_route_ids={ROUTE})
    sanitized = anonymous_network_report(payload, consent=True, allowed_route_ids={ROUTE})
    assert sanitized['scope'] == 'client' and sanitized['status'] == 'unverified'
    with pytest.raises(DiagnosticError):
        anonymous_network_report({**payload, 'device_id': 'identity'}, consent=True, allowed_route_ids={ROUTE})


def binding():
    return {'id': BINDING, 'route_id': ROUTE, 'profile_id': 'profile-id', 'owner_uuid': OWNER,
            'client_uuid': CLIENT, 'inbound_tag': 'xhttp-in', 'protocol': 'vless_xhttp_tls',
            'outbound': {'protocol': 'freedom', 'settings': {}}, 'config_digest': 'a'*64,
            'expires_at': (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()}


def base_config():
    return {'inbounds': [{'tag': 'xhttp-in', 'protocol': 'vless', 'streamSettings': {'network':'xhttp'},
                          'settings': {'clients': [{'id': OWNER, 'email': OWNER}]}}],
            'outbounds': [{'tag': 'legacy', 'protocol': 'freedom'}],
            'routing': {'rules': [{'type':'field','network':'tcp,udp','balancerTag':'legacy-balancer'}],
                        'balancers': [{'tag':'legacy-balancer','selector':['legacy']}]}}


def test_fixed_exit_overlay_survives_entitlement_sync_and_revokes_with_owner():
    base = base_config()
    entitlement = {'uuid': OWNER, 'status': 'active'}
    pinned = candidate(base, [entitlement], bindings=[binding()])
    clients = pinned['inbounds'][0]['settings']['clients']
    assert {item['id'] for item in clients} == {OWNER, CLIENT}
    assert pinned['routing']['balancers'] == base['routing']['balancers']
    rules = pinned['routing']['rules']
    assert rules[0]['ruleTag'] == 'teavpn-private-isolation'
    assert rules[1]['user'] == ['teavpn-infra-' + BINDING]
    assert rules[1]['outboundTag'] == 'teavpn-infra-' + BINDING
    assert rules[-1]['balancerTag'] == 'legacy-balancer'
    again = candidate(pinned, [entitlement], bindings=[binding()])
    assert len(again['inbounds'][0]['settings']['clients']) == 2
    revoked = candidate(pinned, [{'uuid': OWNER, 'status': 'disabled'}], bindings=[binding()])
    assert not revoked['inbounds'][0]['settings']['clients']
    assert not any(item.get('tag','').startswith('teavpn-infra-') for item in revoked['outbounds'])
    removed = candidate(pinned, [entitlement], bindings=[])
    assert removed['inbounds'][0]['settings']['clients'] == [{'id': OWNER, 'email': OWNER}]


def test_binding_rejects_cleartext_transit_and_duplicate_legacy_identity():
    with pytest.raises(ValueError):
        apply_bindings(base_config(), [{**binding(), 'outbound': {'protocol':'vless', 'settings':{}, 'streamSettings':{'security':'none'}}}], {OWNER})
    with pytest.raises(ValueError):
        apply_bindings(base_config(), [{**binding(), 'client_uuid': OWNER}], {OWNER})
    expired = {**binding(), 'expires_at': '2000-01-01T00:00:00+00:00'}
    result = apply_bindings(base_config(), [expired], {OWNER})
    assert len(result['inbounds'][0]['settings']['clients']) == 1


def test_operator_probe_target_cannot_be_arbitrary_url(monkeypatch):
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *args, **kwargs: [(socket.AF_INET,socket.SOCK_STREAM,6,'',('8.8.8.8',443))])
    value = {'url': 'https://probe.example/ip', 'expected_egress_ips':['1.1.1.1']}
    assert approved_target(value)[1] == '8.8.8.8'
    for url in ('http://probe.example/ip','https://user:password@probe.example/ip','https://probe.example:8443/ip','https://probe.example/ip?url=internal'):
        with pytest.raises(ValueError):
            approved_target({**value, 'url': url})


def test_awg_evidence_cannot_enable_native_or_unchecked_leak_protection():
    moment = datetime.now(timezone.utc)
    config = 'private operator test config'
    evidence = {'protocol_version':'3.1','route_id':ROUTE,'profile_id':'profile','config_digest':'a'*64,
                'server_id':'server','client_type':'third_party','client_engine_version':'amneziawg-tools 3.1.20260812',
                'peer_public_key':'public-peer','handshake_at':moment.isoformat(),'egress_ip':'8.8.8.8',
                'configuration_sha256':hashlib.sha256(config.encode()).hexdigest(),
                'dns_protection':True,'ipv6_protection':True,'kill_switch':True,
                'kernel_runtime_verified':True,'observed_at':moment.isoformat()}
    arguments = {'route':{'id':ROUTE,'entry_node_id':'server'},'profile':{'id':'profile'},'digest':'a'*64,
                 'credential':{'public_key':'public-peer'},'config':config,'expected_egress_ips':['8.8.8.8'],'now':moment}
    assert validate_evidence(evidence,**arguments)
    for changes in ({'client_type':'android'},{'kill_switch':False},{'dns_protection':False},
                    {'ipv6_protection':False},{'kernel_runtime_verified':False},
                    {'configuration_sha256':'b'*64},{'egress_ip':'1.1.1.1'},
                    {'handshake_at':(moment-timedelta(minutes=3)).isoformat()}):
        with pytest.raises(ValueError):
            validate_evidence({**evidence,**changes},**arguments)


def test_awg_node_runtime_requires_actual31_fields_and_current_kernel(monkeypatch):
    from types import SimpleNamespace
    key = base64.b64encode(b'x'*32).decode()
    monkeypatch.setattr(infra_awg_control,'_read',lambda path: {
        'interface':'awg-tea0','protocol_version':'3.1','kernel_release':__import__('os').uname().release,
        'firewall_verified_until':(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),'isolated':True})
    def command(args,**kwargs):
        if args[1]=='--version':
            return SimpleNamespace(stdout='amneziawg-tools v3.1.20260812')
        return SimpleNamespace(stdout='[Interface]\nHeaderProtectionKey = '+key+'\nS1 = 12\nS2 = 16\nS3 = 20\nS4 = 24\n')
    monkeypatch.setattr(infra_awg_control.subprocess,'run',command)
    assert infra_awg_control.runtime()[0]=='awg-tea0'
    monkeypatch.setattr(infra_awg_control.subprocess,'run',lambda *args,**kwargs: SimpleNamespace(stdout='amneziawg-tools v2.0.2025'))
    with pytest.raises(ValueError):
        infra_awg_control.runtime()


def test_node_helper_validation_keeps_live_state_and_rolls_back_restart_failure(tmp_path,monkeypatch):
    from types import SimpleNamespace
    import subprocess
    config_path,legacy_path,manifest_path = tmp_path/'config.json',tmp_path/'clients.json',tmp_path/'bindings.json'
    original = json.dumps(base_config()).encode()
    config_path.write_bytes(original)
    legacy_path.write_text(json.dumps([{'uuid':OWNER,'status':'active'}]))
    monkeypatch.setattr(infra_node_control,'CONFIG',config_path)
    monkeypatch.setattr(infra_node_control,'LEGACY',legacy_path)
    monkeypatch.setattr(infra_node_control,'MANIFEST',manifest_path)
    monkeypatch.setattr(infra_node_control,'PENDING',tmp_path/'pending.json')
    monkeypatch.setattr(infra_node_control,'read_manifest',lambda: [])
    monkeypatch.setattr(infra_node_control.os,'geteuid',lambda:0)
    real_path = Path
    monkeypatch.setattr(infra_node_control,'Path',lambda value: tmp_path/'backup' if str(value)=='/var/backups/teavpn/infra' else real_path(value))
    calls=[]
    def command(args,**kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(infra_node_control.subprocess,'run',command)
    request = {'action':'validate','binding':binding(),'expected_config_sha256':hashlib.sha256(original).hexdigest()}
    assert infra_node_control.install(request)=={'validated':True,'installed':False}
    assert config_path.read_bytes()==original and not manifest_path.exists()
    assert not any(args[0]=='systemctl' for args in calls)
    def fail_restart(args,**kwargs):
        if args[:2]==['systemctl','restart'] and kwargs.get('check'):
            raise subprocess.CalledProcessError(1,args)
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(infra_node_control.subprocess,'run',fail_restart)
    with pytest.raises(RuntimeError,match='previous configuration restored'):
        infra_node_control.install({**request,'action':'install'})
    assert json.loads(config_path.read_text())==json.loads(original)
    assert not manifest_path.exists()
    assert list((tmp_path/'backup').glob('*-config.json'))
    with pytest.raises(ValueError,match='changed'):
        infra_node_control.install({**request,'expected_config_sha256':'b'*64})
