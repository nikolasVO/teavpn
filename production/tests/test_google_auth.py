"""Real RSA signatures with synthetic keys; no Google/network/customer writes."""
import asyncio
import copy
from datetime import timedelta
from types import SimpleNamespace

from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
import httpx
import jwt
import pytest

from core import dependencies
from services import google_auth as google, mobile_account as mobile
from test_mobile_account import database
from test_router_control import OwnerCollection

CLIENT = '123456789-synthetic.apps.googleusercontent.com'
VERIFIER = 'v' * 64
OWNER = {'sub': 'owner-a', 'role': 'user'}


@pytest.fixture
def setup(database, monkeypatch):
    database.google_auth_requests = OwnerCollection()
    monkeypatch.setenv('GOOGLE_CLIENT_ID', CLIENT)
    monkeypatch.setattr(google, 'transaction', mobile.transaction)
    monkeypatch.setattr(google, 'now', lambda: database.clock)
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(google.JWKS, 'get_signing_key_from_jwt', lambda _: SimpleNamespace(key=private.public_key()))
    return database, private


async def attempt(setup, owner=None, **claims):
    db, private = setup
    request = await google.start(db, {'code_challenge': google.challenge(VERIFIER)}, '192.0.2.1', owner)
    values = {'iss': 'https://accounts.google.com', 'aud': CLIENT, 'sub': '1234567890',
              'iat': db.clock, 'exp': db.clock + timedelta(minutes=5), 'nonce': request['nonce'],
              'email': 'google@example.test', 'email_verified': True, 'name': 'Test Customer', **claims}
    return {'request_id': request['request_id'], 'code_verifier': VERIFIER,
            'credential': jwt.encode(values, private, algorithm='RS256', headers={'kid': 'synthetic'})}


@pytest.mark.asyncio
async def test_new_google_customer_has_no_vpn_or_admin_grants_and_replay_fails(setup):
    db, _ = setup
    body = await attempt(setup)
    result = await google.complete(db, body, '192.0.2.1')
    payload = dependencies.verify_jwt_token(result['token'])
    assert payload['role'] == 'user' and result['user']['id'] == payload['sub']
    customer = await db.users.find_one({'id': payload['sub']})
    assert customer['identity_key'] == 'google:1234567890'
    assert customer['balance_minor'] == 0 and customer['subscription']['status'] == 'inactive'
    assert not db.xray_clients.documents and not db.router_operator_grants.documents
    with pytest.raises(HTTPException) as error:
        await google.complete(db, body, '192.0.2.1')
    assert error.value.status_code == 401
    again = await google.complete(db, await attempt(setup), '192.0.2.1')
    assert again['user']['id'] == customer['id'] and len(db.users.documents) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize('claims', [
    {'aud': 'another-client'}, {'azp': 'another-client'}, {'aud': [CLIENT, 'other']},
    {'iss': 'https://attacker.test'}, {'nonce': 'another-request'}, {'nonce': 1},
    {'email_verified': False}, {'email_verified': 'true'}, {'email': 'invalid'},
    {'sub': ''}, {'sub': 123}, {'exp': 1}, {'iat': 9999999999},
])
async def test_wrong_audience_issuer_nonce_expiry_or_unverified_identity_is_refused(setup, claims):
    db, _ = setup
    before = copy.deepcopy(db.users.documents)
    with pytest.raises(HTTPException) as error:
        await google.complete(db, await attempt(setup, **claims), '192.0.2.1')
    assert error.value.status_code == 401 and db.users.documents == before


@pytest.mark.asyncio
async def test_signature_is_verified_and_credential_never_echoed(setup):
    db, _ = setup
    body = await attempt(setup)
    parts = body['credential'].split('.')
    parts[2] = ('A' if parts[2][0] != 'A' else 'B') + parts[2][1:]
    body['credential'] = '.'.join(parts)
    with pytest.raises(HTTPException) as error:
        await google.complete(db, body, '192.0.2.1')
    assert error.value.status_code == 401 and body['credential'] not in str(error.value)


@pytest.mark.asyncio
async def test_pkce_expiry_and_purpose_are_required_before_google_verification(setup, monkeypatch):
    db, _ = setup
    body = await attempt(setup)
    def forbidden(*args):
        raise AssertionError('Must reject local proof before contacting Google')
    monkeypatch.setattr(google, 'verify_credential', forbidden)
    for altered, owner in (({**body, 'code_verifier': 'x' * 64}, None), (body, OWNER)):
        with pytest.raises(HTTPException):
            await google.complete(db, altered, '192.0.2.1', owner)
    db.clock += timedelta(minutes=11)
    with pytest.raises(HTTPException):
        await google.complete(db, body, '192.0.2.1')


@pytest.mark.asyncio
async def test_matching_email_never_silently_merges_existing_account(setup):
    db, _ = setup
    before = copy.deepcopy(db.users.documents)
    with pytest.raises(HTTPException) as error:
        await google.complete(db, await attempt(setup, email='a@example.test'), '192.0.2.1')
    assert error.value.status_code == 409 and db.users.documents == before


@pytest.mark.asyncio
async def test_explicit_link_keeps_same_customer_and_alias_revocation_applies(setup):
    db, _ = setup
    result = await google.complete(db, await attempt(setup, OWNER, email='a@example.test'), '192.0.2.1', OWNER)
    assert result['linked'] is True and 'token' not in result
    assert (await google.linked_identity(db, OWNER))['linked'] is True
    login = await google.complete(db, await attempt(setup, email='a@example.test'), '192.0.2.1')
    token = dependencies.verify_jwt_token(login['token'])
    assert token['sub'] == 'owner-a' and token['customer_identity_id'] != 'owner-a'
    credentials = HTTPAuthorizationCredentials(scheme='Bearer', credentials=login['token'])
    assert (await dependencies.get_current_user(credentials))['sub'] == 'owner-a'
    await db.users.update_one({'id': token['customer_identity_id']}, {'$set': {'status': 'disabled'}})
    with pytest.raises(HTTPException):
        await dependencies.get_current_user(credentials)


@pytest.mark.asyncio
async def test_link_cannot_take_google_account_from_another_customer(setup):
    db, _ = setup
    await google.complete(db, await attempt(setup), '192.0.2.1')
    before = copy.deepcopy(db.users.documents)
    with pytest.raises(HTTPException) as error:
        await google.complete(db, await attempt(setup, OWNER), '192.0.2.1', OWNER)
    assert error.value.status_code == 409 and db.users.documents == before


@pytest.mark.asyncio
async def test_duplicate_binding_and_inactive_owner_are_refused(setup):
    db, _ = setup
    db.users.documents.extend([{'id': 'a', 'google_sub': '1234567890'}, {'id': 'b', 'identity_key': 'google:1234567890'}])
    with pytest.raises(HTTPException):
        await google.complete(db, await attempt(setup), '192.0.2.1')
    del db.users.documents[2:]
    db.users.documents[0]['status'] = 'disabled'
    with pytest.raises(HTTPException):
        await google.complete(db, await attempt(setup, OWNER), '192.0.2.1', OWNER)


@pytest.mark.asyncio
async def test_concurrent_exchange_is_single_use(setup):
    db, _ = setup
    body = await attempt(setup)
    results = await asyncio.gather(*(google.complete(db, body, '192.0.2.1') for _ in range(2)), return_exceptions=True)
    assert sum(isinstance(value, dict) for value in results) == 1
    assert len(db.users.documents) == 3


@pytest.mark.asyncio
async def test_http_origin_no_store_unconfigured_and_link_auth(setup, monkeypatch):
    from routes.google_auth import router
    app = FastAPI(); app.include_router(router, prefix='/api')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='https://vpn-free.org') as http:
        for headers in ({}, {'Origin': 'https://evil.test'}, {'Origin': 'https://vpn-free.org', 'Sec-Fetch-Site': 'cross-site'}):
            response = await http.post('/api/auth/google/start', headers=headers, json={'code_challenge': google.challenge(VERIFIER)})
            assert response.status_code == 403 and response.headers['cache-control'] == 'no-store'
        headers = {'Origin': 'https://vpn-free.org'}
        assert (await http.post('/api/auth/google/link/start', headers=headers, json={'code_challenge': google.challenge(VERIFIER)})).status_code == 401
        monkeypatch.delenv('GOOGLE_CLIENT_ID')
        assert (await http.get('/api/auth/providers')).json()['google']['enabled'] is False
        response = await http.post('/api/auth/google/start', headers=headers, json={'code_challenge': google.challenge(VERIFIER)})
        assert response.status_code == 503
