"""Explicit customer identity links, separate from administrator grants.

An alias retains its own signed Telegram/email identity and may point directly
to one active customer. Links are provisioned by an operator, never inferred
from names or supplied by a login request. Chains and ambiguous records fail
closed so an identity change cannot silently redirect customer resources.
"""
import re

from fastapi import HTTPException


def unavailable():
    raise HTTPException(403, "Account is unavailable")


async def canonical_customer(db, user, session=None):
    """Return the customer owning resources; None means no identity was found."""
    if user is None:
        return None
    if (not isinstance(user.get("id"), str) or not user["id"]
            or user.get("status", "active") != "active"):
        unavailable()
    if "canonical_user_id" not in user:
        return user
    target_id = user["canonical_user_id"]
    if (user.get("status") != "active" or not isinstance(target_id, str)
            or not target_id or target_id == user["id"]):
        unavailable()
    target = await db.users.find_one({"id": target_id}, session=session)
    if (not target or target.get("status") != "active"
            or "canonical_user_id" in target):
        unavailable()
    return target


async def telegram_customer_identity(db, telegram_id, session=None):
    """Find the original customer identity, before its explicit alias link.

    Legacy integer IDs are supported, but a second matching row, malformed
    stored ID or inconsistent identity_key always requires operator review.
    This function does not verify Telegram signatures: callers must do so.
    """
    if (type(telegram_id) not in (int, str)
            or not re.fullmatch(r"[1-9][0-9]{0,15}", str(telegram_id))
            or not 0 < int(telegram_id) < 2**52):
        raise HTTPException(409, "Invalid Telegram identity")
    numeric_id = str(telegram_id)
    rows = await db.users.find({"$or": [
        {"telegram_id": numeric_id}, {"telegram_id": int(numeric_id)},
        {"identity_key": "telegram:" + numeric_id},
    ]}, session=session).limit(2).to_list(2)
    if not rows:
        return None
    if len(rows) != 1:
        raise HTTPException(409, "Telegram identity is ambiguous; operator review is required")
    user = rows[0]
    stored = user.get("telegram_id")
    identity = user.get("identity_key")
    if (type(stored) not in (str, int) or str(stored) != numeric_id
            or (isinstance(identity, str) and identity.startswith("telegram:")
                and identity != "telegram:" + numeric_id)):
        raise HTTPException(409, "Telegram identity requires operator review")
    return user


async def find_telegram_customer(db, telegram_id, session=None):
    """Resolve an already verified numeric Telegram identity to its customer."""
    return await canonical_customer(db, await telegram_customer_identity(db, telegram_id, session=session), session=session)


async def customer_identity_ids(db, canonical_id, session=None):
    """Installation keys retain their original identity after a resource merge.

    Include disabled aliases too: their old installation session must not
    survive a new login to the shared customer on that same installation.
    """
    aliases = await db.users.find({"canonical_user_id": canonical_id}, session=session).limit(101).to_list(101)
    if len(aliases) > 100:
        raise HTTPException(409, "Customer identities require operator review")
    return [canonical_id, *(row["id"] for row in aliases
                            if isinstance(row.get("id"), str) and row["id"])]
