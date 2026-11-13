"""Exact-byte RSA/SHA256 envelopes, independent of VPN/JWT secrets."""
import base64
import hashlib
import json
import re
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from .policy import MAX_BYTES, PolicyError, canonical_bytes, validate_policy


def strict_json(raw):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise PolicyError('duplicate_json_key')
            value[key] = item
        return value
    if len(raw) > MAX_BYTES:
        raise PolicyError('policy_too_large')
    try:
        return json.loads(raw, object_pairs_hook=unique, parse_constant=lambda _: (_ for _ in ()).throw(PolicyError('invalid_json_number')))
    except (ValueError, UnicodeError, TypeError):
        raise PolicyError('invalid_policy_json') from None


def decode(value):
    try:
        if not isinstance(value, str) or len(value) > MAX_BYTES * 2:
            raise ValueError()
        return base64.b64decode(value, validate=True)
    except ValueError:
        raise PolicyError('invalid_policy_encoding') from None


def transport_binding(outbound, country, routing_scope='all_public_ru_safe'):
    if routing_scope not in ('all_public_ru_safe', 'pinned_ru_split'):
        raise PolicyError('invalid_routing_scope')
    try:
        peer = outbound['settings']['vnext'][0]
        return {'endpoint_host': peer['address'], 'endpoint_port': peer['port'], 'selected_country': country,
                'routing_scope': routing_scope,
                'credential_sha256': hashlib.sha256(peer['users'][0]['id'].encode()).hexdigest()}
    except (KeyError, IndexError, TypeError, AttributeError):
        raise PolicyError('invalid_policy_transport') from None


def sign(policy, binding, private_pem, key_id):
    validate_policy(policy)
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', key_id):
        raise PolicyError('invalid_key_id')
    key = serialization.load_pem_private_key(private_pem, password=None)
    if not isinstance(key, rsa.RSAPrivateKey) or key.key_size < 2048:
        raise PolicyError('rsa_2048_required')
    raw = canonical_bytes({'policy_b64': base64.b64encode(canonical_bytes(policy)).decode(), 'binding': binding})
    return {'key_id': key_id, 'payload_b64': base64.b64encode(raw).decode(),
            'signature_b64': base64.b64encode(key.sign(raw, padding.PKCS1v15(), hashes.SHA256())).decode()}


def verify(envelope, public_keys, *, floor_version=0, floor_digest=None, expected_binding=None):
    try:
        if set(envelope) != {'key_id', 'payload_b64', 'signature_b64'}:
            raise PolicyError('invalid_policy_envelope')
        pem = public_keys[envelope['key_id']]
        key = serialization.load_pem_public_key(pem)
        if not isinstance(key, rsa.RSAPublicKey) or key.key_size < 2048:
            raise PolicyError('rsa_2048_required')
        raw = decode(envelope['payload_b64'])
        key.verify(decode(envelope['signature_b64']), raw, padding.PKCS1v15(), hashes.SHA256())
        content = strict_json(raw)
        if set(content) != {'policy_b64', 'binding'}:
            raise PolicyError('invalid_signed_payload')
        policy_raw = decode(content['policy_b64'])
        policy = validate_policy(strict_json(policy_raw))
        digest = hashlib.sha256(policy_raw).hexdigest()
        version = policy['policy_version']
        if version < floor_version or (version == floor_version and floor_digest != digest):
            raise PolicyError('policy_rollback_or_equivocation')
        if expected_binding is not None and content['binding'] != expected_binding:
            raise PolicyError('policy_transport_mismatch')
        return policy, digest
    except (KeyError, InvalidSignature, TypeError, ValueError) as error:
        if isinstance(error, PolicyError):
            raise
        raise PolicyError('untrusted_policy') from None
