"""Google browser consent exchanges into a PKCE-bound native device session.

Only the request identifier enters the browser URL. The application retains
its verifier and device code. The browser never receives a native credential.
"""
import asyncio
from datetime import timedelta
import hmac
import re
import secrets
from typing import Literal

from pydantic import Field
from pymongo.errors import DuplicateKeyError

from services import google_auth as google, mobile_account as mobile
from services.billing import transaction
from services.customer_identity import canonical_customer


class Start(mobile.DeviceInfo):
    code_challenge: str = Field(pattern=r'^[A-Za-z0-9_-]{43}$')


class Poll(mobile.TelegramPoll):
    request_id: str = Field(pattern=r'^mga_[A-Za-z0-9_-]{24}$')


class Confirm(mobile.StrictBody):
    request_id: str = Field(pattern=r'^mga_[A-Za-z0-9_-]{24}$')
    credential: str = Field(min_length=64, max_length=16384)
    user_code: str = Field(pattern=r'^[A-F0-9]{4}-[A-F0-9]{4}$')
    consent: Literal[True]


async def start(db, data, address):
    body = Start.model_validate(data)
    audience = google.require_config()
    await mobile.router_devices.rate_limit(db, 'native-google-start:' + address, 10)
    request_id = 'mga_' + secrets.token_urlsafe(18)
    device_code = 'mdd_' + secrets.token_urlsafe(32)
    code = secrets.token_hex(4).upper()
    user_code = code[:4] + '-' + code[4:]
    expiry = mobile.now() + timedelta(seconds=mobile.AUTH_SECONDS)
    await db.mobile_google_auth_requests.insert_one({'_id': request_id,
        'code_hash': mobile.digest(device_code), 'challenge': body.code_challenge,
        'nonce': secrets.token_urlsafe(32), 'client_id': audience, 'provider': 'google',
        'device': body.model_dump(exclude={'code_challenge'}), 'user_code_hash': mobile.digest(user_code),
        'status': 'pending', 'created_at': mobile.now().isoformat(),
        'expires_at': expiry.isoformat(), 'purge_at': expiry + timedelta(hours=1)})
    return {'request_id': request_id, 'device_code': device_code, 'user_code': user_code,
        'verification_url': mobile.router_devices.site_url() + '/app-login/' + request_id,
        'expires_at': expiry.isoformat(), 'interval': mobile.POLL_SECONDS, 'provider': 'google'}


def active(row):
    if (not row or row.get('provider') != 'google' or row.get('status') not in {'pending', 'approved'}
            or row.get('expires_at', '') <= mobile.now().isoformat()):
        mobile.fail(410, 'Запрос входа истёк или использован. Начните заново в приложении.')


async def request(db, request_id):
    if not re.fullmatch(r'mga_[A-Za-z0-9_-]{24}', request_id):
        mobile.fail(404, 'Запрос не найден')
    row = await db.mobile_google_auth_requests.find_one({'_id': request_id})
    active(row)
    if row['client_id'] != google.require_config():
        mobile.fail(410, 'Настройки входа изменились. Начните заново в приложении.')
    # The human code is deliberately unavailable to someone who only has the URL.
    return {'request_id': request_id, 'client_id': row['client_id'], 'nonce': row['nonce'],
        'device_name': row['device']['device_name'], 'platform': row['device']['platform'],
        'expires_at': row['expires_at'], 'status': row['status'], 'provider': 'google'}


async def confirm(db, data, address):
    body = Confirm.model_validate(data)
    audience = google.require_config()
    await mobile.router_devices.rate_limit(db, 'native-google-confirm:' + address, 20)
    await mobile.router_devices.rate_limit(db, 'native-google-request:' + body.request_id, 10)
    row = await db.mobile_google_auth_requests.find_one({'_id': body.request_id})
    active(row)
    if (row['status'] != 'pending' or row['client_id'] != audience
            or not hmac.compare_digest(row['user_code_hash'], mobile.digest(body.user_code))):
        mobile.fail(403, 'Проверьте код в приложении или начните вход заново.')
    verified = await asyncio.to_thread(google.verify_credential, body.credential, audience, row['nonce'])
    async def operation(session):
        current = await db.mobile_google_auth_requests.find_one({'_id': body.request_id}, session=session)
        active(current)
        if (current['status'] != 'pending' or current['client_id'] != audience
                or current['nonce'] != row['nonce'] or current['user_code_hash'] != row['user_code_hash']):
            mobile.fail(409, 'Запрос уже подтверждён или изменился. Вернитесь в приложение.')
        identity, customer = await google.resolve_identity(db, verified, session)
        changed = await db.mobile_google_auth_requests.update_one({'_id': body.request_id, 'status': 'pending'},
            {'$set': {'status': 'approved', 'approved_identity_id': identity['id'],
                'approved_user_id': customer['id'], 'approved_at': mobile.now().isoformat()}}, session=session)
        if not changed.modified_count:
            mobile.fail(409, 'Состояние входа изменилось')
        return {'confirmed': True}
    try:
        return await transaction(db, operation)
    except DuplicateKeyError:
        mobile.fail(409, 'Аккаунт изменился. Повторите вход.')


async def poll(db, data, address):
    body = Poll.model_validate(data)
    await mobile.router_devices.rate_limit(db, 'native-google-poll:' + address, 120)
    async def operation(session):
        row = await db.mobile_google_auth_requests.find_one({'_id': body.request_id}, session=session)
        if (not row or not hmac.compare_digest(row.get('code_hash', ''), mobile.digest(body.device_code))
                or not hmac.compare_digest(row.get('challenge', ''), mobile.challenge(body.code_verifier))):
            mobile.fail(401, 'Подтверждение входа не совпадает')
        active(row)
        if row['client_id'] != google.require_config():
            mobile.fail(410, 'Настройки входа изменились. Начните заново.')
        if row.get('next_poll_at', '') > mobile.now().isoformat():
            mobile.fail(429, 'Повторите проверку через три секунды')
        if row['status'] == 'pending':
            await db.mobile_google_auth_requests.update_one({'_id': body.request_id, 'status': 'pending'},
                {'$set': {'next_poll_at': (mobile.now() + timedelta(seconds=mobile.POLL_SECONDS)).isoformat()}}, session=session)
            return {'status': 'pending', 'interval': mobile.POLL_SECONDS}
        identity = await db.users.find_one({'id': row['approved_identity_id']}, session=session)
        customer = await canonical_customer(db, identity, session=session)
        if not customer or customer['id'] != row['approved_user_id'] or not identity.get('google_sub'):
            mobile.fail(403, 'Аккаунт недоступен')
        changed = await db.mobile_google_auth_requests.update_one({'_id': body.request_id, 'status': 'approved'},
            {'$set': {'status': 'consumed', 'consumed_at': mobile.now().isoformat()},
             '$unset': {'code_hash': '', 'challenge': '', 'nonce': '', 'user_code_hash': ''}}, session=session)
        if not changed.modified_count:
            mobile.fail(410, 'Запрос входа уже использован')
        return {'status': 'approved', **await mobile.new_session(db, identity, row['device'], session)}
    return await transaction(db, operation)
