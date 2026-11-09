"""Browser Google sign-in: signed ID token + single-use nonce + PKCE proof.

Google credentials never enter URLs/logs/storage. Email alone never links an
existing customer. Linking requires an existing customer session and creates
an explicit identity alias, retaining the revocation checks shared by Telegram.
"""
import asyncio
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
import re
import secrets
import uuid

from fastapi import HTTPException
import jwt
from pydantic import BaseModel, ConfigDict, Field
from pymongo.errors import DuplicateKeyError

from core.dependencies import create_jwt_token
from services.billing import transaction
from services.customer_identity import canonical_customer
from services.router_devices import rate_limit

JWKS = jwt.PyJWKClient('https://www.googleapis.com/oauth2/v3/certs', timeout=8, lifespan=300)
TTL = 600


class Start(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    code_challenge: str = Field(pattern=r'^[A-Za-z0-9_-]{43}$')


class Complete(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    request_id: str = Field(pattern=r'^gga_[A-Za-z0-9_-]{24}$')
    code_verifier: str = Field(pattern=r'^[A-Za-z0-9._~-]{43,128}$')
    credential: str = Field(min_length=64, max_length=16384)


def now():
    return datetime.now(timezone.utc)


def client_id():
    value = os.environ.get('GOOGLE_CLIENT_ID', '').strip()
    return value if re.fullmatch(r'[0-9]+-[A-Za-z0-9_-]+\.apps\.googleusercontent\.com', value) else None


def providers():
    return {'telegram': {'enabled': bool(os.environ.get('TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN') or os.environ.get('TELEGRAM_BOT_TOKEN'))},
            'google': {'enabled': bool(client_id())}}


def challenge(value):
    return base64.urlsafe_b64encode(hashlib.sha256(value.encode()).digest()).decode().rstrip('=')


async def ensure_indexes(db):
    await db.google_auth_requests.create_index('purge_at', expireAfterSeconds=0)
    await db.mobile_google_auth_requests.create_index('purge_at', expireAfterSeconds=0)


def require_config():
    value = client_id()
    if not value:
        raise HTTPException(503, 'Вход через Google пока недоступен. Используйте Telegram или email.')
    return value


async def start(db, data, address, owner=None):
    body = Start.model_validate(data)
    audience = require_config()
    await rate_limit(db, 'google-start:' + address, 15)
    request_id = 'gga_' + secrets.token_urlsafe(18)
    nonce = secrets.token_urlsafe(32)
    expiry = now() + timedelta(seconds=TTL)
    await db.google_auth_requests.insert_one({'_id': request_id, 'challenge': body.code_challenge,
        'nonce': nonce, 'client_id': audience, 'purpose': 'link' if owner else 'login',
        'owner_id': owner['sub'] if owner else None, 'status': 'pending',
        'created_at': now().isoformat(), 'expires_at': expiry.isoformat(), 'purge_at': expiry})
    return {'request_id': request_id, 'nonce': nonce, 'client_id': audience, 'expires_at': expiry.isoformat()}


def verify_credential(credential, audience, nonce):
    try:
        key = JWKS.get_signing_key_from_jwt(credential)
        claims = jwt.decode(credential, key.key, algorithms=['RS256'], audience=audience,
            issuer=['https://accounts.google.com', 'accounts.google.com'],
            options={'require': ['iss', 'aud', 'sub', 'iat', 'exp', 'nonce', 'email', 'email_verified']})
        subject, email = claims['sub'], claims['email']
        if (not isinstance(subject, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,255}', subject)
                or claims['aud'] != audience or claims.get('azp', audience) != audience
                or claims['email_verified'] is not True or not isinstance(email, str)
                or len(email) > 254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email)
                or not isinstance(claims['nonce'], str) or not hmac.compare_digest(claims['nonce'], nonce)):
            raise ValueError()
        return {'sub': subject, 'email': email.strip().lower(), 'name': str(claims.get('name') or 'Участник TeaVPN')[:100]}
    except (jwt.PyJWKClientError, jwt.InvalidTokenError, ValueError, TypeError, KeyError):
        pass
    raise HTTPException(401, 'Не удалось подтвердить аккаунт Google. Начните вход заново.')


def check_request(row, body, audience, owner):
    if (not row or row.get('status') != 'pending' or row.get('expires_at', '') <= now().isoformat()
            or row.get('client_id') != audience or row.get('purpose') != ('link' if owner else 'login')
            or row.get('owner_id') != (owner['sub'] if owner else None)
            or not hmac.compare_digest(row.get('challenge', ''), challenge(body.code_verifier))):
        raise HTTPException(401, 'Запрос входа истёк, использован или открыт в другой вкладке.')


async def resolve_identity(db, verified, session, owner=None):
    """Resolve only a verified Google subject, preserving explicit customer aliases."""
    identity_key = 'google:' + verified['sub']
    identities = await db.users.find({'$or': [{'identity_key': identity_key}, {'google_sub': verified['sub']}]}, session=session).limit(2).to_list(2)
    if len(identities) > 1:
        raise HTTPException(409, 'Связь с Google требует проверки поддержки.')
    identity = identities[0] if identities else None
    if identity and (identity.get('identity_key') != identity_key or identity.get('google_sub') != verified['sub']):
        raise HTTPException(409, 'Связь с Google требует проверки поддержки.')
    customer = await canonical_customer(db, identity, session=session)
    if owner:
        target = await canonical_customer(db, await db.users.find_one({'id': owner['sub']}, session=session), session=session)
        if not target or target['id'] != owner['sub']:
            raise HTTPException(401, 'Войдите в аккаунт снова.')
        if customer and customer['id'] != target['id']:
            raise HTTPException(409, 'Этот Google уже связан с другим аккаунтом TeaVPN.')
    elif not identity and await db.users.find_one({'$or': [{'email': verified['email']},
            {'identity_key': 'email:' + verified['email']}]}, session=session):
        raise HTTPException(409, 'Этот email уже есть в TeaVPN. Войдите прежним способом и привяжите Google в настройках.')
    if not identity:
        identity = {'id': str(uuid.uuid4()), 'identity_key': identity_key, 'google_sub': verified['sub'],
            'google_email': verified['email'], 'status': 'active', 'first_name': verified['name'],
            'full_name': verified['name'], 'trust_level': 'newcomer', 'auth_methods': ['google'],
            'balance': 0, 'balance_minor': 0, 'balance_currency': 'USD',
            'subscription': {'status': 'inactive', 'devices_limit': 0},
            'created_at': now().isoformat(), 'created_by': 'google_auth'}
        if owner:
            identity['canonical_user_id'] = owner['sub']
        else:
            identity['email'] = verified['email']
            identity['referral_code'] = uuid.uuid4().hex[:12].upper()
        await db.users.insert_one(identity, session=session)
        customer = target if owner else identity
    for user_id in dict.fromkeys([identity['id'], customer['id']]):
        changed = await db.users.update_one({'id': user_id, 'status': 'active'},
            {'$inc': {'google_auth_generation': 1}}, session=session)
        if not changed.matched_count:
            raise HTTPException(401, 'Аккаунт недоступен.')
    return identity, customer


async def complete(db, data, address, owner=None):
    body = Complete.model_validate(data)
    audience = require_config()
    await rate_limit(db, 'google-complete:' + address, 30)
    row = await db.google_auth_requests.find_one({'_id': body.request_id})
    check_request(row, body, audience, owner)
    verified = await asyncio.to_thread(verify_credential, body.credential, audience, row['nonce'])
    async def operation(session):
        current = await db.google_auth_requests.find_one({'_id': body.request_id}, session=session)
        check_request(current, body, audience, owner)
        if current['nonce'] != row['nonce']:
            raise HTTPException(401, 'Запрос входа изменился. Начните заново.')
        identity, customer = await resolve_identity(db, verified, session, owner)
        changed = await db.google_auth_requests.update_one({'_id': body.request_id, 'status': 'pending'},
            {'$set': {'status': 'consumed', 'consumed_at': now().isoformat()}, '$unset': {'nonce': '', 'challenge': ''}}, session=session)
        if not changed.modified_count:
            raise HTTPException(401, 'Этот запрос уже использован.')
        if owner:
            return {'linked': True, 'email': verified['email']}
        return {'token': create_jwt_token(customer['id'], customer_identity_id=identity['id']),
                'user': {k: customer[k] for k in ('id', 'email', 'first_name', 'full_name', 'username') if k in customer}}
    try:
        return await transaction(db, operation)
    except DuplicateKeyError:
        raise HTTPException(409, 'Аккаунт изменился. Повторите вход.') from None


async def linked_identity(db, owner):
    rows = await db.users.find({'$or': [{'id': owner['sub']}, {'canonical_user_id': owner['sub']}]},
                               {'id': 1, 'google_sub': 1, 'google_email': 1, 'status': 1}).limit(101).to_list(101)
    return {'linked': any(row.get('google_sub') and row.get('status') == 'active' for row in rows)}
