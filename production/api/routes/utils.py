"""
Utility routes (seed, health, etc.)
"""
import uuid
import logging
from datetime import datetime, timezone

from fastapi import HTTPException, APIRouter

from core.dependencies import get_db

router = APIRouter(tags=["Utilities"])
logger = logging.getLogger(__name__)


@router.post("/seed")
async def seed_data():
    raise HTTPException(410,'Production seed endpoint is disabled')


@router.get("/health")
async def health_check():
    try:await get_db().command('ping')
    except Exception:raise HTTPException(503,'Database unavailable')
    return {'status':'ok','database':'connected','version':'3.1.0','timestamp':datetime.now(timezone.utc).isoformat()}
