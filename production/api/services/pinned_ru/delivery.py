"""Authenticated enrollment delivery. Owner installation/receipts remain explicit."""
from copy import deepcopy
import hashlib
import os
from pathlib import Path
import stat
from fastapi import HTTPException
from .compiler import credential
from .policy import CAPABILITIES, PolicyError, canonical_bytes, validate_policy
from .signing import sign, transport_binding
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal, Optional

class ApplicationReport(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    received_policy_version: Optional[int] = Field(default=None, ge=1)
    applied_policy_version: Optional[int] = Field(default=None, ge=1)
    policy_application_status: Literal['verified_not_applied', 'applied', 'rejected', 'protection_required']
    old_connections_reset_at: Optional[float] = Field(default=None, ge=0)


async def record_application(db, device_id, platform, report):
    from datetime import datetime, timezone
    body = ApplicationReport.model_validate(report)
    value = body.model_dump()
    if body.applied_policy_version is not None and (body.received_policy_version is None or body.applied_policy_version > body.received_policy_version):
        fail('invalid_policy_application_report', 422)
    await db.pinned_ru_application_reports.update_one({'device_id': device_id, 'platform': platform},
        {'$set': {**value, 'source': 'client_report', 'reported_at': datetime.now(timezone.utc).isoformat(),
                  'guarantee_verified': False}}, upsert=True)
    return {'accepted': True, 'source': 'client_report', 'guarantee_verified': False}


def fail(code, status=503):
    raise HTTPException(status, {'code': code, 'message': 'Строгий российский маршрут недоступен. Требуется совместимая конфигурация TeaVPN.'},
                        headers={'Cache-Control': 'no-store'})


def private_key():
    path = os.environ.get('TEAVPN_PINNED_RU_SIGNING_KEY_FILE')
    if not path:
        raise PolicyError('policy_signing_key_missing')
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size > 16384:
            raise PolicyError('policy_signing_key_permissions')
        return stream.read(16385)


async def deliver(db, client, platform, country, *, capabilities=None, client_version=None, router_version=None):
    if client.get('pinned_ru_enrolled') is not True:
        return None
    # This persisted enrollment is deliberately independent of every experiment
    # flag. Missing signer, receipt, compatible client or route means BLOCK.
    if platform not in ('android', 'openwrt') or not set(CAPABILITIES) <= set(capabilities or []):
        fail('pinned_ru_upgrade_required', 426)
    row = await db.pinned_ru_enrollments.find_one({'profile_id': client['id'], 'platform': platform, 'status': 'enabled'})
    if not row:
        fail('pinned_ru_enrollment_not_ready')
    try:
        policy = validate_policy(row['policy'])
        if platform == 'android' and (type(client_version) is not int or client_version < policy['min_safe_client_version']):
            fail('pinned_ru_upgrade_required', 426)
        if platform == 'openwrt':
            def version(s):
                import re
                if not isinstance(s, str) or not re.fullmatch(r'\d+\.\d+\.\d+', s):
                    fail('pinned_ru_upgrade_required', 426)
                return tuple(map(int, s.split('.')))
            if version(router_version) < version(policy['min_safe_router_version']):
                fail('pinned_ru_upgrade_required', 426)
        digest = hashlib.sha256(canonical_bytes(policy)).hexdigest()
        route = row['countries'][country]
        receipt = route.get('gateway_receipt', {})
        if (receipt.get('policy_sha256') != digest or receipt.get('applied_policy_version') != policy['policy_version']
                or not receipt.get('old_connections_reset_at') or receipt.get('source') != 'operator_verified'
                or receipt.get('domain_restoration_verified') is not True
                or receipt.get('routing_scope') not in ('all_public_ru_safe', 'pinned_ru_split')
                or (receipt.get('routing_scope') == 'pinned_ru_split'
                    and receipt.get('domain_context') != 'persistent-fakedns-v1')):
            fail('pinned_ru_gateway_not_verified')
        outbound = deepcopy(route['outbound'])
        peer = outbound['settings']['vnext'][0]
        peer['users'] = [{'id': credential(client['uuid'], country), 'encryption': 'none'}]
        stream = outbound.get('streamSettings', {})
        if stream.get('security') == 'reality':
            peer['users'][0]['flow'] = 'xtls-rprx-vision'
        if (outbound.get('protocol') != 'vless' or stream.get('security') not in ('tls', 'reality')
                or stream.get('tlsSettings', {}).get('allowInsecure')
                or stream.get('tlsSettings', {}).get('allowInsecureIfPinnedPeerCertificate')):
            raise PolicyError('unsafe_strict_transport')
        envelope = sign(policy, transport_binding(outbound, country, receipt['routing_scope']), private_key(),
                        os.environ.get('TEAVPN_PINNED_RU_KEY_ID', ''))
        return {'outbound': outbound, 'pinned_ru': envelope, 'mode': policy['mode'],
                'published_policy_version': policy['policy_version'], 'capabilities': CAPABILITIES,
                'min_safe_client_version': policy['min_safe_client_version'],
                'min_safe_router_version': policy['min_safe_router_version'],
                'min_safe_policy_schema': policy['min_safe_policy_schema'],
                'routing_scope': receipt['routing_scope'],
                'policy_application_status': 'published_not_applied'}
    except (KeyError, IndexError, TypeError, ValueError, OSError):
        fail('pinned_ru_configuration_unavailable')


async def ensure_indexes(db):
    await db.pinned_ru_enrollments.create_index([('profile_id', 1), ('platform', 1)], unique=True)
    await db.pinned_ru_assignments.create_index([('subscription_id', 1), ('service_group_id', 1)], unique=True)
    await db.pinned_ru_policy_versions.create_index('policy_version', unique=True)
    await db.pinned_ru_application_reports.create_index([('device_id', 1), ('platform', 1)], unique=True)
