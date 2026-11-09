"""Authenticated encryption for infrastructure secrets; API never lists plaintext.

VPN_INFRA_SECRET_KEY is a separate base64 encoded 32-byte key supplied by the
service manager. No fallback to JWT keys, files chosen by clients or env: refs.
"""
import base64
from datetime import datetime, timezone
import json
import os
import re
from uuid import uuid4


class SecretUnavailable(RuntimeError):
    pass


def _key():
    try:
        result = base64.b64decode(os.environ.get('VPN_INFRA_SECRET_KEY', ''), validate=True)
        if len(result) != 32:
            raise ValueError()
    except (ValueError, TypeError):
        raise SecretUnavailable('Infrastructure encryption key is unavailable') from None
    return result


def encrypt_secret(payload, *, purpose):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if not isinstance(payload, dict) or not isinstance(purpose, str) or not 1 <= len(purpose) <= 300:
        raise SecretUnavailable('Invalid infrastructure secret payload')
    nonce = os.urandom(12)
    plaintext = json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()
    if len(plaintext) > 32768:
        raise SecretUnavailable('Infrastructure secret is too large')
    ciphertext = AESGCM(_key()).encrypt(nonce, plaintext, purpose.encode())
    return {'version': 1, 'nonce': base64.b64encode(nonce).decode(),
            'ciphertext': base64.b64encode(ciphertext).decode(), 'purpose': purpose}


def decrypt_secret(envelope, *, purpose):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if not envelope or envelope.get('version') != 1 or envelope.get('purpose') != purpose:
        raise SecretUnavailable('Infrastructure secret context does not match')
    try:
        nonce = base64.b64decode(envelope['nonce'], validate=True)
        ciphertext = base64.b64decode(envelope['ciphertext'], validate=True)
        if len(nonce) != 12 or len(ciphertext) > 32800:
            raise ValueError()
        result = json.loads(AESGCM(_key()).decrypt(nonce, ciphertext, purpose.encode()))
        if not isinstance(result, dict):
            raise ValueError()
        return result
    except SecretUnavailable:
        raise
    except Exception:
        raise SecretUnavailable('Infrastructure secret could not be authenticated') from None


async def put_secret(db, payload, *, purpose):
    reference = 'vault:' + str(uuid4())
    envelope = encrypt_secret(payload, purpose=purpose)
    await db.vpn_infra_secrets.insert_one({'id': reference, 'envelope': envelope,
                                          'created_at': datetime.now(timezone.utc).isoformat(), 'revoked': False})
    return reference


async def load_secret(db, reference, *, purpose):
    if not isinstance(reference, str) or not re.fullmatch(r'vault:[0-9a-f-]{36}', reference):
        raise SecretUnavailable('Unsupported infrastructure secret reference')
    document = await db.vpn_infra_secrets.find_one({'id': reference, 'revoked': False}, {'_id': 0})
    if not document:
        raise SecretUnavailable('Infrastructure secret is unavailable')
    return decrypt_secret(document.get('envelope'), purpose=purpose)


def unexpired(value, *, now=None):
    """No expiration means no readiness. Receipts are time limited, not permanent."""
    try:
        expires = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        if expires.tzinfo is None:
            return False
        return expires > (now or datetime.now(timezone.utc))
    except (ValueError, TypeError):
        return False


async def load_route_credential(db, profile_id, route_id, config_digest, *, now=None):
    document = await db.vpn_infra_credentials.find_one({
        'profile_id': str(profile_id), 'route_id': str(route_id),
        'config_digest': config_digest, 'status': 'verified'}, {'_id': 0})
    if not document or not unexpired(document.get('expires_at'), now=now):
        raise SecretUnavailable('Route credentials have not been provisioned or have expired')
    purpose = f'route:{route_id}:profile:{profile_id}:digest:{config_digest}'
    return await load_secret(db, document.get('secret_ref'), purpose=purpose)
