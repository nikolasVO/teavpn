"""
TEA CLUB routes: invitations, profile, registration
"""

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import Optional
from datetime import datetime, timezone, timedelta
import uuid
import logging

router = APIRouter(tags=["Club"])


class RegistrationData(BaseModel):
    invitation_code: str
    full_name: str
    phone: str
    email: Optional[str] = None


def get_club_router(db, get_current_user, TRUST_LEVELS, BOT_AVAILABLE):
    """Create club router with dependencies"""

    @router.get("/club/profile")
    async def get_club_profile(current_user: dict = Depends(get_current_user)):
        """Get user's club profile"""
        user_id = current_user["sub"]

        user = await db.users.find_one({"id": user_id}, {"_id": 0})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        trust_level = user.get("trust_level", "newcomer")
        level_info = TRUST_LEVELS.get(trust_level, TRUST_LEVELS["newcomer"])

        # Check invite cooldown
        can_invite = True
        cooldown_ends = None

        if user.get("can_invite_after"):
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
            "phone": user.get("phone"),
            "email": user.get("email"),
            "trust_level": trust_level,
            "trust_level_name": level_info["name"],
            "max_invites_per_month": level_info["max_invites"],
            "invites_this_month": user.get("invites_this_month", 0),
            "invites_remaining": max(0, level_info["max_invites"] - user.get("invites_this_month", 0)),
            "can_invite": can_invite and level_info["max_invites"] > user.get("invites_this_month", 0),
            "cooldown_ends": cooldown_ends,
            "reputation_score": user.get("reputation_score", 100),
            "invitees_count": invitees_count,
            "status": user.get("status", "active"),
            "guarantee_chain": user.get("guarantee_chain", []),
            "member_since": user.get("created_at")
        }

    @router.post("/invitations/create")
    async def create_invitation(current_user: dict = Depends(get_current_user)):
        """Create a new invitation link"""
        user_id = current_user["sub"]

        user = await db.users.find_one({"id": user_id}, {"_id": 0})
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        trust_level = user.get("trust_level", "newcomer")
        level_info = TRUST_LEVELS.get(trust_level, TRUST_LEVELS["newcomer"])
        max_invites = level_info["max_invites"]

        if max_invites == 0:
            raise HTTPException(
                status_code=403,
                detail="Your trust level doesn't allow invitations"
            )

        # Check cooldown
        if user.get("can_invite_after"):
            cooldown_date = datetime.fromisoformat(user["can_invite_after"].replace('Z', '+00:00'))
            if datetime.now(timezone.utc) < cooldown_date:
                raise HTTPException(
                    status_code=403,
                    detail=f"Please wait until {cooldown_date.strftime('%Y-%m-%d')} to invite"
                )

        # Check monthly limit
        current_month = datetime.now(timezone.utc).strftime("%Y-%m")
        invites_this_month = user.get("invites_this_month", 0)

        if user.get("invites_month_reset") != current_month:
            invites_this_month = 0
            await db.users.update_one(
                {"id": user_id},
                {"$set": {"invites_this_month": 0, "invites_month_reset": current_month}}
            )

        if invites_this_month >= max_invites:
            raise HTTPException(
                status_code=403,
                detail=f"Monthly invitation limit ({max_invites}) reached"
            )

        # Create invitation
        now = datetime.now(timezone.utc)
        invitation = {
            "id": str(uuid.uuid4()),
            "code": str(uuid.uuid4())[:12].upper(),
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
        invitation = await db.invitations.find_one(
            {"code": code.upper()},
            {"_id": 0}
        )

        if not invitation:
            raise HTTPException(status_code=404, detail="Invitation not found")

        if invitation["status"] != "pending":
            raise HTTPException(status_code=400, detail="Invitation already used")

        expires_at = datetime.fromisoformat(invitation["expires_at"].replace('Z', '+00:00'))
        if datetime.now(timezone.utc) > expires_at:
            raise HTTPException(status_code=400, detail="Invitation expired")

        inviter = await db.users.find_one(
            {"id": invitation["inviter_id"]},
            {"_id": 0, "first_name": 1, "full_name": 1, "trust_level": 1}
        )

        return {
            "valid": True,
            "code": invitation["code"],
            "inviter_name": inviter.get("full_name") or inviter.get("first_name") if inviter else "Unknown",
            "inviter_level": inviter.get("trust_level") if inviter else "member",
            "expires_at": invitation["expires_at"]
        }

    @router.post("/club/register")
    async def register_via_invitation(data: RegistrationData):
        """Register a new user via invitation"""
        invitation = await db.invitations.find_one(
            {"code": data.invitation_code.upper()},
            {"_id": 0}
        )

        if not invitation:
            raise HTTPException(status_code=404, detail="Invalid invitation code")

        if invitation["status"] != "pending":
            raise HTTPException(status_code=400, detail="Invitation already used")

        expires_at = datetime.fromisoformat(invitation["expires_at"].replace('Z', '+00:00'))
        if datetime.now(timezone.utc) > expires_at:
            raise HTTPException(status_code=400, detail="Invitation expired")

        inviter_id = invitation["inviter_id"]
        inviter = await db.users.find_one({"id": inviter_id}, {"_id": 0})

        if not inviter:
            raise HTTPException(status_code=400, detail="Inviter not found")

        # Build guarantee chain
        guarantee_chain = [inviter_id] + inviter.get("guarantee_chain", [])

        # Create pending user
        now = datetime.now(timezone.utc)
        new_user = {
            "id": str(uuid.uuid4()),
            "telegram_id": f"pending_{str(uuid.uuid4())[:8]}",
            "full_name": data.full_name,
            "phone": data.phone,
            "email": data.email,
            "trust_level": "newcomer",
            "status": "pending",
            "invited_by_id": inviter_id,
            "guarantee_chain": guarantee_chain,
            "reputation_score": 100,
            "invites_this_month": 0,
            "can_invite_after": (now + timedelta(days=3)).isoformat(),  # 3 day cooling
            "referral_code": str(uuid.uuid4())[:8].upper(),
            "balance": 0.0,
            "created_at": now.isoformat()
        }

        await db.users.insert_one(new_user)

        # Update invitation
        await db.invitations.update_one(
            {"id": invitation["id"]},
            {"$set": {
                "status": "accepted",
                "invitee_id": new_user["id"],
                "accepted_at": now.isoformat()
            }}
        )

        # Update inviter's monthly count
        await db.users.update_one(
            {"id": inviter_id},
            {"$inc": {"invites_this_month": 1}}
        )

        # Send notification to inviter
        if BOT_AVAILABLE and inviter.get("telegram_id") and not inviter["telegram_id"].startswith("pending_"):
            try:
                from telegram_bot import send_invitation_accepted
                await send_invitation_accepted(
                    telegram_id=inviter["telegram_id"],
                    invitee_name=data.full_name
                )
            except Exception as e:
                logging.warning(f"Failed to send invitation notification: {e}")

        return {
            "success": True,
            "user_id": new_user["id"],
            "message": "Please complete registration via Telegram"
        }

    @router.get("/club/my-invitees")
    async def get_my_invitees(current_user: dict = Depends(get_current_user)):
        """Get list of users invited by current user"""
        user_id = current_user["sub"]

        invitees = await db.users.find(
            {"invited_by_id": user_id},
            {"_id": 0, "id": 1, "full_name": 1, "first_name": 1, "status": 1,
             "trust_level": 1, "created_at": 1, "reputation_score": 1}
        ).to_list(100)

        return invitees

    @router.get("/club/guarantee-chain/{user_id}")
    async def get_guarantee_chain(
        user_id: str,
        current_user: dict = Depends(get_current_user)
    ):
        """Get guarantee chain for a user"""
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

    return router
