"""
Shared dependencies and utilities
"""
import os
import logging
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from fastapi import Depends, HTTPException, Header, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt
from datetime import datetime, timezone, timedelta

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Security
security = HTTPBearer(auto_error=False)

# JWT Settings
from core.security import jwt_secret
JWT_SECRET = jwt_secret()

# Database - will be set by app startup
_db: AsyncIOMotorDatabase = None


def set_database(database: AsyncIOMotorDatabase):
    """Set the database instance"""
    global _db
    _db = database


def get_db() -> AsyncIOMotorDatabase:
    """Get database instance"""
    if _db is None:
        raise RuntimeError("Database not initialized")
    return _db


def create_jwt_token(user_id: str, role: str = "user", *, customer_identity_id: str = None, admin_version: int = None) -> str:
    """Create JWT token"""
    payload = {
        "sub": user_id,
        "role": role,
        "iss": "teavpn", "aud": "teavpn-clients",
        "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc) + timedelta(hours=24)
    }
    if customer_identity_id is not None:
        if role != "user" or not isinstance(customer_identity_id, str) or not customer_identity_id:
            raise ValueError("Customer identity requires a customer token")
        if customer_identity_id != user_id:
            payload["customer_identity_id"] = customer_identity_id
    if admin_version is not None:
        if role == 'user' or type(admin_version) is not int or admin_version < 0:
            raise ValueError('Invalid administrator session version')
        payload['admin_version'] = admin_version
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def verify_jwt_token(token: str) -> dict:
    """Verify JWT token"""
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"], issuer="teavpn", audience="teavpn-clients", options={"require": ["sub", "exp", "iat", "iss", "aud", "role"]})
        return payload
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")


async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    """Get current authenticated user"""
    if not credentials:
        raise HTTPException(status_code=401, detail="Not authenticated")

    payload = verify_jwt_token(credentials.credentials)

    if payload.get("role") != "user":
        raise HTTPException(status_code=403, detail="Customer access required")

    # Verify user still exists in database
    db = get_db()
    user_id = payload.get("sub")
    from services.customer_identity import canonical_customer
    try:
        user = await canonical_customer(db, await db.users.find_one({"id": user_id}))
        if "customer_identity_id" in payload:
            identity_id = payload["customer_identity_id"]
            if (not isinstance(identity_id, str) or not identity_id or identity_id == user_id
                    or not user or user["id"] != user_id):
                raise HTTPException(401, "Invalid customer identity")
            identity = await db.users.find_one({"id": identity_id})
            resolved = await canonical_customer(db, identity)
            if (not resolved or resolved["id"] != user_id
                    or identity.get("canonical_user_id") != user_id):
                raise HTTPException(401, "Customer identity is unavailable")
    except HTTPException:
        user = None
    if not user:
        raise HTTPException(status_code=401, detail="User not found - please re-login")
    payload = {**payload, "sub": user["id"]}

    # Native device sessions are revocable across every customer API, including
    # existing router controls. Legacy signed customer JWTs retain their policy.
    if "mobile_sid" in payload:
        from services.mobile_account import validate_session
        await validate_session(db, payload)

    return payload


async def _verified_administrator(credentials, roles):
    if not credentials:
        raise HTTPException(status_code=401, detail="Not authenticated")

    payload = verify_jwt_token(credentials.credentials)
    if payload.get("role") not in roles:
        raise HTTPException(status_code=403, detail="Admin access required")

    admin = await get_db().admins.find_one({"id": payload["sub"]}, {"_id": 0, "role": 1, "status": 1, "session_version": 1})
    if not admin or admin.get("status", "active") != "active" or admin.get("role") != payload.get("role"):
        raise HTTPException(status_code=401, detail="Administrator is unavailable")
    if payload.get('admin_version', 0) != admin.get('session_version', 0):
        raise HTTPException(status_code=401, detail="Administrator session has been revoked")
    return payload


async def get_admin_user(credentials: HTTPAuthorizationCredentials = Depends(security), request: Request = None):
    """General administration remains unavailable to profile issuers."""
    payload = await _verified_administrator(credentials, ("superadmin", "support"))
    from services.admin_console.security import check_legacy
    check_legacy(payload, request)
    return payload


async def get_profile_operator(credentials: HTTPAuthorizationCredentials = Depends(security), request: Request = None):
    """Only explicitly opted-in profile routes accept the sales role."""
    payload = await _verified_administrator(credentials, ("superadmin", "support", "sales"))
    from services.admin_console.security import check_legacy
    check_legacy(payload, request)
    return payload


# Trust levels configuration
TRUST_LEVELS = {
    "newcomer": {"name": "Новичок", "max_invites": 0, "min_days": 0},
    "member": {"name": "Участник", "max_invites": 5, "min_days": 3},
    "trusted": {"name": "Доверенный", "max_invites": 15, "min_days": 30},
    "vip": {"name": "VIP", "max_invites": 30, "min_days": 0},
    "elder": {"name": "Старейшина", "max_invites": 100, "min_days": 0}
}

# VPN Config
MAX_DEVICES_PER_CERT = 4


async def require_node_hook(x_teavpn_node_secret: str = Header(None)):
    import hmac
    expected = os.environ.get("VPN_NODE_HOOK_SECRET", "")
    if not expected or not x_teavpn_node_secret or not hmac.compare_digest(expected, x_teavpn_node_secret):
        raise HTTPException(status_code=401, detail="Node authentication required")
