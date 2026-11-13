import hashlib
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from services.pinned_ru import delivery
from services.pinned_ru.policy import canonical_bytes
from services.pinned_ru.signing import verify, transport_binding
from services.pinned_ru.compiler import credential
from test_pinned_ru_policy import OWNER, keys, policy, remote_outbound


@pytest.mark.asyncio
async def test_enrolled_client_never_returns_to_legacy_on_flag_or_missing_configuration(monkeypatch):
    monkeypatch.setenv('TEAVPN_ROUTING_POLICIES', 'false')
    client = {'id': 'profile1', 'uuid': OWNER, 'pinned_ru_enrolled': True}
    with pytest.raises(HTTPException) as denied:
        await delivery.deliver(None, client, 'android', 'DE')
    assert denied.value.status_code == 426
    assert await delivery.deliver(None, {'id': 'legacy'}, 'android', 'DE') is None
    async def missing(*args): return None
    db = SimpleNamespace(pinned_ru_enrollments=SimpleNamespace(find_one=missing))
    with pytest.raises(HTTPException) as unavailable:
        await delivery.deliver(db, client, 'android', 'DE', capabilities=delivery.CAPABILITIES, client_version=6)
    assert unavailable.value.status_code == 503


@pytest.mark.asyncio
async def test_signed_delivery_needs_gateway_application_receipt_and_binds_credential(keys, monkeypatch, tmp_path):
    private, public = keys
    key = tmp_path/'key.pem'; key.write_bytes(private); key.chmod(0o600)
    monkeypatch.setenv('TEAVPN_PINNED_RU_SIGNING_KEY_FILE', str(key))
    monkeypatch.setenv('TEAVPN_PINNED_RU_KEY_ID', 'test')
    value = policy()
    receipt = {'policy_sha256': hashlib.sha256(canonical_bytes(value)).hexdigest(), 'applied_policy_version': 1,
        'source': 'operator_verified', 'domain_restoration_verified': True, 'old_connections_reset_at': 'fixture-only',
        'routing_scope': 'all_public_ru_safe'}
    row = {'policy': value, 'countries': {'DE': {'outbound': remote_outbound(), 'gateway_receipt': receipt}}}
    async def find(*args): return row
    db = SimpleNamespace(pinned_ru_enrollments=SimpleNamespace(find_one=find))
    client = {'id': 'profile1', 'uuid': OWNER, 'pinned_ru_enrolled': True}
    result = await delivery.deliver(db, client, 'android', 'DE', capabilities=delivery.CAPABILITIES, client_version=6)
    assert result['policy_application_status'] == 'published_not_applied'
    assert result['outbound']['settings']['vnext'][0]['users'][0]['id'] == credential(OWNER, 'DE')
    verify(result['pinned_ru'], {'test': public}, expected_binding=transport_binding(result['outbound'], 'DE'))
    receipt.pop('old_connections_reset_at')
    with pytest.raises(HTTPException):
        await delivery.deliver(db, client, 'android', 'DE', capabilities=delivery.CAPABILITIES, client_version=6)
