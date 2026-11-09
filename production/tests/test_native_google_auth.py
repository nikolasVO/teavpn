"""Native Google handoff: signed browser identity, consent, PKCE, revocable device."""
import asyncio
import copy
from datetime import timedelta

from fastapi import FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
import httpx
import jwt
import pytest

from core import dependencies
from services import google_auth as google, native_google_auth as native, mobile_account as mobile
from test_google_auth import setup, CLIENT, VERIFIER
from test_mobile_account import database, INSTALLATION, profile
from test_router_control import OwnerCollection


@pytest.fixture
def native_setup(setup, monkeypatch):
    db, private = setup
    db.mobile_google_auth_requests = OwnerCollection()
    monkeypatch.setattr(native, 'transaction', mobile.transaction)
    return db, private


async def begin(fixture, **claims):
    db, private = fixture
    start = await native.start(db, {'code_challenge': mobile.challenge(VERIFIER), 'platform': 'android',
        'device_name': 'Synthetic phone', 'installation_id': INSTALLATION}, '192.0.2.5')
    visible = await native.request(db, start['request_id'])
    token = jwt.encode({'iss': 'https://accounts.google.com', 'aud': CLIENT, 'sub': '9876543210',
        'iat': db.clock, 'exp': db.clock + timedelta(minutes=5), 'nonce': visible['nonce'],
        'email': 'native-google@example.test', 'email_verified': True, **claims}, private, algorithm='RS256', headers={'kid': 'synthetic'})
    confirm = {'request_id': start['request_id'], 'credential': token, 'user_code': start['user_code'], 'consent': True}
    poll = {'request_id': start['request_id'], 'device_code': start['device_code'], 'code_verifier': VERIFIER}
    return start, visible, confirm, poll


@pytest.mark.asyncio
async def test_browser_gets_no_native_authority_and_confirmation_issues_only_to_app(native_setup):
    db, _ = native_setup
    start, visible, confirm, proof = await begin(native_setup)
    assert start['verification_url'] == 'https://vpntea.store/app-login/' + start['request_id']
    assert not {'user_code', 'code_challenge', 'code_verifier', 'device_code', 'token'} & visible.keys()
    assert await native.confirm(db, confirm, '192.0.2.5') == {'confirmed': True}
    assert not db.mobile_sessions.documents
    result = await native.poll(db, proof, '192.0.2.5')
    claims = dependencies.verify_jwt_token(result['token'])
    assert claims['role'] == 'user' and claims['mobile_sid']
    assert result['status'] == 'approved' and result['user']['id'] == claims['sub']
    account = await mobile.account(db, claims)
    assert account['requires_session_upgrade'] is False and account['devices'][0]['current'] is True
    assert not db.xray_clients.documents and not db.router_operator_grants.documents
    with pytest.raises(HTTPException):
        await native.poll(db, proof, '192.0.2.5')
    with pytest.raises(HTTPException):
        await native.confirm(db, confirm, '192.0.2.5')
    await mobile.revoke_device(db, claims, result['device_id'])
    with pytest.raises(HTTPException):
        await mobile.validate_session(db, claims)


@pytest.mark.asyncio
async def test_pending_requires_both_proofs_and_does_not_issue_session(native_setup):
    db, _ = native_setup
    _, _, _, proof = await begin(native_setup)
    for altered in ({**proof, 'code_verifier': 'x' * 64}, {**proof, 'device_code': 'mdd_' + 'x' * 43}):
        with pytest.raises(HTTPException) as error:
            await native.poll(db, altered, '192.0.2.5')
        assert error.value.status_code == 401
    assert (await native.poll(db, proof, '192.0.2.5'))['status'] == 'pending'
    assert not db.mobile_sessions.documents


@pytest.mark.asyncio
async def test_wrong_human_code_is_rejected_before_signature_lookup(native_setup, monkeypatch):
    db, _ = native_setup
    _, _, confirm, _ = await begin(native_setup)
    monkeypatch.setattr(google, 'verify_credential', lambda *args: pytest.fail('Must check device code first'))
    with pytest.raises(HTTPException) as error:
        await native.confirm(db, {**confirm, 'user_code': '0000-0000' if confirm['user_code'] != '0000-0000' else '1111-1111'}, '192.0.2.5')
    assert error.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize('claims', [{'nonce': 'different-request'}, {'aud': 'another-client'}, {'email_verified': False}, {'exp': 1}])
async def test_native_request_requires_its_own_valid_google_token(native_setup, claims):
    db, _ = native_setup
    _, _, confirm, _ = await begin(native_setup, **claims)
    before = copy.deepcopy(db.users.documents)
    with pytest.raises(HTTPException) as error:
        await native.confirm(db, confirm, '192.0.2.5')
    assert error.value.status_code == 401 and db.users.documents == before


@pytest.mark.asyncio
async def test_google_link_uses_canonical_customer_and_rechecks_alias_before_exchange(native_setup):
    db, _ = native_setup
    await profile(db)
    db.users.documents.append({'id': 'google-alias', 'status': 'active', 'canonical_user_id': 'owner-a',
        'identity_key': 'google:9876543210', 'google_sub': '9876543210'})
    _, _, confirm, proof = await begin(native_setup)
    await native.confirm(db, confirm, '192.0.2.5')
    result = await native.poll(db, proof, '192.0.2.5')
    claims = dependencies.verify_jwt_token(result['token'])
    assert claims['sub'] == 'owner-a' and claims['customer_identity_id'] == 'google-alias'
    assert (await mobile.account(db, claims))['profiles'][0]['id'] == 'profile-a'
    _, _, second, next_proof = await begin(native_setup)
    await native.confirm(db, second, '192.0.2.5')
    await db.users.update_one({'id': 'google-alias'}, {'$set': {'status': 'disabled'}})
    with pytest.raises(HTTPException):
        await native.poll(db, next_proof, '192.0.2.5')
    with pytest.raises(HTTPException):
        await dependencies.get_current_user(HTTPAuthorizationCredentials(scheme='Bearer', credentials=result['token']))


@pytest.mark.asyncio
async def test_expired_or_reconfigured_request_cannot_be_confirmed(native_setup, monkeypatch):
    db, _ = native_setup
    _, _, confirm, proof = await begin(native_setup)
    monkeypatch.setenv('GOOGLE_CLIENT_ID', '12345-other.apps.googleusercontent.com')
    with pytest.raises(HTTPException):
        await native.confirm(db, confirm, '192.0.2.5')
    monkeypatch.setenv('GOOGLE_CLIENT_ID', CLIENT)
    db.clock += timedelta(minutes=11)
    with pytest.raises(HTTPException):
        await native.confirm(db, confirm, '192.0.2.5')
    with pytest.raises(HTTPException):
        await native.poll(db, proof, '192.0.2.5')


@pytest.mark.asyncio
async def test_native_google_does_not_merge_email_and_only_one_poll_can_consume(native_setup):
    db, _ = native_setup
    _, _, collision, _ = await begin(native_setup, email='a@example.test')
    with pytest.raises(HTTPException) as error:
        await native.confirm(db, collision, '192.0.2.5')
    assert error.value.status_code == 409
    _, _, confirm, proof = await begin(native_setup)
    await native.confirm(db, confirm, '192.0.2.5')
    results = await asyncio.gather(*(native.poll(db, proof, '192.0.2.5') for _ in range(2)), return_exceptions=True)
    assert sum(isinstance(result, dict) for result in results) == 1 and len(db.mobile_sessions.documents) == 1


@pytest.mark.asyncio
async def test_http_requires_browser_origin_and_explicit_consent_and_never_caches(native_setup, monkeypatch):
    from routes.google_auth import native_router
    db, _ = native_setup
    _, _, confirm, _ = await begin(native_setup)
    app = FastAPI(); app.include_router(native_router, prefix='/api')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='https://vpntea.store') as client:
        for body, origin, code in [(confirm, 'https://untrusted.test', 403), ({**confirm, 'consent': False}, 'https://vpntea.store', 422), (confirm, 'https://vpntea.store', 200)]:
            result = await client.post('/api/mobile/v1/auth/google/confirm', json=body, headers={'Origin': origin})
            assert result.status_code == code and result.headers['cache-control'] == 'no-store'
        monkeypatch.delenv('GOOGLE_CLIENT_ID')
        result = await client.get('/api/mobile/v1/auth/providers')
        assert result.json()['google']['enabled'] is False and result.headers['cache-control'] == 'no-store'
        result = await client.post('/api/mobile/v1/auth/google/start', json={'installation_id': INSTALLATION, 'code_challenge': mobile.challenge(VERIFIER)})
        assert result.status_code == 503
        result = await client.post('/api/mobile/v1/auth/google/start', json={'installation_id': INSTALLATION, 'code_challenge': mobile.challenge(VERIFIER), 'purpose': 'admin'})
        assert result.status_code == 422
