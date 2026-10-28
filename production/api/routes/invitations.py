"""
Invitation and Club routes
"""
import os
import uuid
import random
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from core.dependencies import get_db, get_current_user, TRUST_LEVELS

router = APIRouter(tags=["Invitations"])
logger = logging.getLogger(__name__)

TELEGRAM_BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '')

try:
    from telegram_bot import send_invitation_accepted
    BOT_AVAILABLE = bool(TELEGRAM_BOT_TOKEN)
except ImportError:
    BOT_AVAILABLE = False


class RegistrationData(BaseModel):
    invitation_code: str
    full_name: str
    phone: str
    email: Optional[str] = None


@router.post("/invitations/create")
async def create_invitation(current_user: dict = Depends(get_current_user)):
    """Create a new invitation link"""
    db = get_db()
    user_id = current_user["sub"]

    user = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    trust_level = user.get("trust_level", "newcomer")
    level_info = TRUST_LEVELS.get(trust_level, TRUST_LEVELS["newcomer"])
    max_invites = level_info["max_invites"]

    # Check for unlimited invites flag
    has_unlimited = user.get("unlimited_invites", False)

    if max_invites == 0 and not has_unlimited:
        raise HTTPException(status_code=403, detail="Ваш уровень доверия не позволяет отправлять приглашения")

    # Check cooldown (skip for unlimited users)
    if not has_unlimited and user.get("can_invite_after"):
        cooldown_date = datetime.fromisoformat(user["can_invite_after"].replace('Z', '+00:00'))
        if datetime.now(timezone.utc) < cooldown_date:
            raise HTTPException(status_code=403, detail=f"Please wait until {cooldown_date.strftime('%Y-%m-%d')} to invite")

    # Check monthly limit (skip for unlimited users)
    if not has_unlimited:
        current_month = datetime.now(timezone.utc).strftime("%Y-%m")
        invites_this_month = user.get("invites_this_month", 0)

        if user.get("invites_month_reset") != current_month:
            invites_this_month = 0
            await db.users.update_one(
                {"id": user_id},
                {"$set": {"invites_this_month": 0, "invites_month_reset": current_month}}
            )

        if invites_this_month >= max_invites:
            raise HTTPException(status_code=403, detail=f"Monthly invitation limit ({max_invites}) reached")

    # Create invitation with 4-digit numeric code
    now = datetime.now(timezone.utc)
    numeric_code = str(random.randint(1000, 9999))

    invitation = {
        "id": str(uuid.uuid4()),
        "code": numeric_code,
        "inviter_id": user_id,
        "invitee_id": None,
        "status": "pending",
        "created_at": now.isoformat(),
        "expires_at": (now + timedelta(hours=24)).isoformat(),
        "accepted_at": None
    }

    await db.invitations.insert_one(invitation)

    return {
        "code": invitation["code"],
        "expires_at": invitation["expires_at"],
        "link": f"/join/{invitation['code']}"
    }


@router.get("/invitations/validate/{code}")
async def validate_invitation(code: str):
    """Validate an invitation code"""
    db = get_db()
    # Clean and normalize code - remove spaces and convert to uppercase
    clean_code = code.strip().upper().replace(" ", "")

    invitation = await db.invitations.find_one({"code": clean_code}, {"_id": 0})

    if not invitation:
        raise HTTPException(status_code=404, detail="Invitation not found")

    # Check if multi-use or single-use
    max_uses = invitation.get("max_uses", 1)
    current_uses = invitation.get("current_uses", 0)

    if max_uses > 1:
        # Multi-use invitation (like 5575)
        if not invitation.get("is_active", True):
            raise HTTPException(status_code=400, detail="Invitation is not active")
        if current_uses >= max_uses:
            raise HTTPException(status_code=400, detail="Invitation usage limit reached")
    else:
        # Single-use invitation
        if invitation["status"] != "pending":
            raise HTTPException(status_code=400, detail="Invitation already used")

        expires_at = datetime.fromisoformat(invitation["expires_at"].replace('Z', '+00:00'))
        if datetime.now(timezone.utc) > expires_at:
            raise HTTPException(status_code=400, detail="Invitation expired")

    # Get inviter info
    inviter_id = invitation.get("inviter_id") or invitation.get("creator_id")
    inviter = None
    if inviter_id:
        inviter = await db.users.find_one(
            {"id": inviter_id},
            {"_id": 0, "first_name": 1, "full_name": 1, "trust_level": 1}
        )

    return {
        "valid": True,
        "code": invitation["code"],
        "inviter_name": inviter.get("full_name") or inviter.get("first_name") if inviter else "TEA CLUB",
        "inviter_level": inviter.get("trust_level") if inviter else "vip",
        "expires_at": invitation.get("expires_at"),
        "is_promo": clean_code == "5575"
    }


@router.post("/club/register")
async def register_via_invitation(data: RegistrationData):
    raise HTTPException(410,'Use authenticated registration at /api/auth/register-invite')


@router.get("/club/my-invitations")
async def get_my_invitations(current_user: dict = Depends(get_current_user)):
    """Get user's invitations"""
    db = get_db()
    user_id = current_user["sub"]

    invitations = await db.invitations.find(
        {"inviter_id": user_id},
        {"_id": 0}
    ).sort("created_at", -1).to_list(50)

    return invitations


@router.get("/club/my-invitees")
async def get_my_invitees(current_user: dict = Depends(get_current_user)):
    """Get list of users invited by current user"""
    db = get_db()
    user_id = current_user["sub"]

    invitees = await db.users.find(
        {"invited_by_id": user_id},
        {"_id": 0, "id": 1, "full_name": 1, "first_name": 1, "status": 1,
         "trust_level": 1, "created_at": 1, "reputation_score": 1}
    ).to_list(100)

    return invitees


@router.get("/club/guarantee-chain/{user_id}")
async def get_guarantee_chain(user_id: str, current_user: dict = Depends(get_current_user)):
    """Get guarantee chain for a user"""
    db = get_db()
    target_user = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found")

    chain = []
    chain_ids = target_user.get("guarantee_chain", [])

    for gid in chain_ids:
        guarantor = await db.users.find_one(
            {"id": gid},
            {"_id": 0, "id": 1, "full_name": 1, "first_name": 1, "trust_level": 1}
        )
        if guarantor:
            chain.append({
                "id": guarantor["id"],
                "name": guarantor.get("full_name") or guarantor.get("first_name"),
                "trust_level": guarantor.get("trust_level", "member")
            })

    return {
        "user_id": user_id,
        "user_name": target_user.get("full_name") or target_user.get("first_name"),
        "chain": chain
    }


@router.get("/club/profile")
async def get_club_profile(current_user: dict = Depends(get_current_user)):
    """Get user's club profile"""
    db = get_db()
    user_id = current_user["sub"]

    user = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    trust_level = user.get("trust_level", "newcomer")
    level_info = TRUST_LEVELS.get(trust_level, TRUST_LEVELS["newcomer"])

    # Check for unlimited invites
    has_unlimited = user.get("unlimited_invites", False)

    # Check invite cooldown (skip for unlimited users)
    can_invite = True
    cooldown_ends = None

    if not has_unlimited and user.get("can_invite_after"):
        cooldown_date = datetime.fromisoformat(user["can_invite_after"].replace('Z', '+00:00'))
        if datetime.now(timezone.utc) < cooldown_date:
            can_invite = False
            cooldown_ends = user["can_invite_after"]

    # Reset monthly invite counter if needed
    current_month = datetime.now(timezone.utc).strftime("%Y-%m")
    if user.get("invites_month_reset") != current_month:
        await db.users.update_one(
            {"id": user_id},
            {"$set": {"invites_this_month": 0, "invites_month_reset": current_month}}
        )
        user["invites_this_month"] = 0

    # Count invitees
    invitees_count = await db.users.count_documents({"invited_by_id": user_id})

    return {
        "id": user["id"],
        "full_name": user.get("full_name"),
        "first_name": user.get("first_name"),
        "trust_level": trust_level,
        "trust_level_name": level_info["name"],
        "balance": user.get("balance", 0),
        "reputation_score": user.get("reputation_score", 100),
        "invites": {
            "used_this_month": user.get("invites_this_month", 0),
            "max_this_month": -1 if has_unlimited else level_info["max_invites"],  # -1 = unlimited
            "unlimited": has_unlimited,
            "can_invite": can_invite and (has_unlimited or level_info["max_invites"] > 0),
            "cooldown_ends": cooldown_ends
        },
        "invitees_count": invitees_count
    }
