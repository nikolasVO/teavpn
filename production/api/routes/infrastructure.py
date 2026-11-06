"""Trusted measurement ingress. Ordinary client complaints cannot buy servers."""
import hashlib
import hmac
import json
import os
import time

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from core.dependencies import get_admin_user, get_db

router = APIRouter(prefix='/infrastructure', tags=['Infrastructure'])


class ProbeReport(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    node_id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,48}$')
    generation: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,80}$')
    outbound_tag: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,80}$')
    sequence: int = Field(ge=1, le=9223372036854775807)
    internet_ok: bool
    tunnel_ok: bool


def probe_identity(probe_id, token):
    try:
        configured = json.loads(os.environ.get('TEAVPN_PROBES_JSON', '{}'))
        identity = configured.get(probe_id or '', {})
        expected = identity.get('token', '')
        if len(expected) < 32 or not token or not hmac.compare_digest(expected, token):
            raise ValueError('Invalid credentials')
        if not identity.get('network') or not identity.get('region'):
            raise ValueError('Missing independent network identity')
        return identity
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(401, 'Trusted probe authentication required') from None


@router.post('/probe-reports')
async def report_probe(report: ProbeReport,
                       x_teavpn_probe_id: str = Header(None),
                       x_teavpn_probe_token: str = Header(None)):
    identity = probe_identity(x_teavpn_probe_id, x_teavpn_probe_token)
    db = get_db()
    # Unique key provides replay protection even with multiple API workers.
    key = hashlib.sha256(json.dumps([x_teavpn_probe_id, report.node_id,
                                    report.generation, report.outbound_tag, report.sequence]).encode()).hexdigest()
    document = report.model_dump()
    document.update(_id=key, probe_id=x_teavpn_probe_id,
                    network=identity['network'], region=identity['region'],
                    received_at=time.time())
    from datetime import datetime, timezone, timedelta
    document['purge_at'] = datetime.now(timezone.utc) + timedelta(days=2)
    result = await db.failover_samples.update_one({'_id': key}, {'$setOnInsert': document}, upsert=True)
    return {'accepted': result.upserted_id is not None}


@router.get('/status')
async def infrastructure_status(admin: dict = Depends(get_admin_user)):
    # Project-specific details stay behind administrator authentication.
    document = await get_db().settings.find_one({'key': 'failover_status'}, {'_id': 0})
    return (document or {}).get('value', {'mode': 'disabled', 'reason': 'Controller not installed'})
