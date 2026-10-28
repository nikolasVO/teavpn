"""
Pydantic Models for VPN TEA Application
"""

from pydantic import BaseModel, ConfigDict, Field
from typing import Optional, List
from datetime import datetime, timezone, timedelta
import uuid


# Trust levels for TEA CLUB
TRUST_LEVELS = {
    "newcomer": {"name": "Новичок", "max_invites": 0, "min_days": 0},
    "member": {"name": "Участник", "max_invites": 5, "min_days": 3},
    "trusted": {"name": "Доверенный", "max_invites": 15, "min_days": 30},
    "vip": {"name": "VIP", "max_invites": 30, "min_days": 0}
}


class UserBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    telegram_id: str
    username: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    # TEA CLUB fields
    full_name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    trust_level: str = "newcomer"  # newcomer, member, trusted, vip
    status: str = "pending"  # pending, active, suspended, banned
    invited_by_id: Optional[str] = None  # ID of user who invited
    guarantee_chain: List[str] = []  # Chain of guarantors (user IDs)
    reputation_score: int = 100  # Starting reputation
    invites_this_month: int = 0
    invites_month_reset: Optional[str] = None  # Month for reset (YYYY-MM)
    can_invite_after: Optional[str] = None  # ISO date when can start inviting
    verified_at: Optional[str] = None
    # Legacy fields
    referral_code: str = Field(default_factory=lambda: str(uuid.uuid4())[:8].upper())
    referred_by: Optional[str] = None
    balance: float = 0.0
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class InvitationBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    code: str = Field(default_factory=lambda: str(uuid.uuid4())[:12].upper())
    inviter_id: str
    invitee_id: Optional[str] = None
    status: str = "pending"  # pending, accepted, expired, cancelled
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc) + timedelta(hours=24))
    accepted_at: Optional[str] = None


class ViolationBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    violation_type: str  # spam, fraud, abuse, other
    description: str
    affected_guarantor_id: Optional[str] = None  # Guarantor who gets punished
    action_taken: str = "warning"  # warning, suspension, ban
    created_by: str  # Admin who created
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ServerBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    country: str
    country_code: str
    host: str
    ssh_port: int = 22
    ssh_user: str = "root"
    ssh_key_encrypted: Optional[str] = None
    openvpn_port: int = 1194
    protocol: str = "UDP"
    max_clients: int = 100
    current_clients: int = 0
    status: str = "active"  # active, maintenance, disabled
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ServerCreate(BaseModel):
    name: str
    country: str
    country_code: str
    host: str
    ssh_port: int = 22
    ssh_user: str = "root"
    ssh_key: Optional[str] = None
    openvpn_port: int = 1194
    protocol: str = "UDP"
    max_clients: int = 100


class PlanBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    duration_days: int
    price: float
    currency: str = "USD"
    devices_included: int = 1
    extra_device_price: float = 0.0
    features: List[str] = []
    popular: bool = False
    active: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class PlanCreate(BaseModel):
    name: str
    duration_days: int
    price: float
    currency: str = "USD"
    devices_included: int = 1
    extra_device_price: float = 0.0
    features: List[str] = []
    popular: bool = False


class OrderBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    plan_id: str
    server_id: str
    devices: int = 1
    amount: float
    currency: str = "USD"
    promo_code: Optional[str] = None
    discount: float = 0.0
    payment_id: Optional[str] = None
    status: str = "pending"  # pending, paid, provisioning, delivered, failed, refunded
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    paid_at: Optional[datetime] = None


class OrderCreate(BaseModel):
    plan_id: str
    server_id: str
    devices: int = 1
    promo_code: Optional[str] = None


class CertificateBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    server_id: str
    order_id: str
    common_name: str
    config_content: Optional[str] = None
    status: str = "active"  # active, expired, revoked
    auto_renew: bool = False
    issued_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: datetime
    revoked_at: Optional[datetime] = None


class PromoCodeBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    code: str
    discount_percent: float = 0.0
    discount_amount: float = 0.0
    max_uses: int = 0
    uses: int = 0
    min_amount: float = 0.0
    valid_from: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    valid_until: Optional[datetime] = None
    active: bool = True


class PromoCodeCreate(BaseModel):
    code: str
    discount_percent: float = 0.0
    discount_amount: float = 0.0
    max_uses: int = 0
    min_amount: float = 0.0
    valid_until: Optional[datetime] = None


class ReferralBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    referrer_id: str
    referred_id: str
    order_id: Optional[str] = None
    bonus_amount: float = 0.0
    status: str = "pending"  # pending, completed
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AdminUser(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    username: str
    password_hash: str
    role: str = "support"  # superadmin, support
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AdminLogin(BaseModel):
    username: str
    password: str


class TelegramAuthData(BaseModel):
    init_data: str


class RegistrationData(BaseModel):
    invitation_code: str
    full_name: str
    phone: str
    email: Optional[str] = None
