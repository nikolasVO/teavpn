"""
Pydantic models for API requests and responses
"""
from pydantic import BaseModel, Field
from typing import List, Optional
from datetime import datetime, timezone
import uuid


# ==================== AUTH MODELS ====================

class TelegramAuthData(BaseModel):
    init_data: str
    dev_client_id: Optional[str] = None


class AdminLogin(BaseModel):
    username: str
    password: str


class InviteRegistrationData(BaseModel):
    invitation_code: str
    name: str
    telegram_id: Optional[str] = None
    telegram_username: Optional[str] = None


# ==================== ORDER MODELS ====================

class OrderCreate(BaseModel):
    plan_id: str
    server_id: str
    devices: int = 1
    promo_code: Optional[str] = None


class PaymentCreate(BaseModel):
    order_id: str
    return_url: Optional[str] = None
    payment_method: str = "card"  # "card" or "sbp"
    customer_email: Optional[str] = None


# ==================== GIFT MODELS ====================

class GiftCreate(BaseModel):
    plan_id: str
    recipient_username: Optional[str] = None
    message: Optional[str] = None
    sender_name: Optional[str] = None


class GiftClaim(BaseModel):
    code: str


# ==================== USER MODELS ====================

class TopUpBalanceRequest(BaseModel):
    amount: float  # Amount in USD to top up


class AutoTopUpSettings(BaseModel):
    enabled: bool
    card_id: Optional[str] = None
    min_balance: float = 1000
    top_up_amount: float = 5000


# ==================== INVITATION MODELS ====================

class InvitationCreate(BaseModel):
    max_uses: int = 1


# ==================== VPN MODELS ====================

class VPNConnectRequest(BaseModel):
    common_name: str
    client_ip: str
    server_id: Optional[str] = None
    device_id: Optional[str] = None


class VPNDisconnectRequest(BaseModel):
    common_name: str
    client_ip: str
    bytes_sent: int = 0
    bytes_received: int = 0
    duration_seconds: int = 0


# ==================== DNS MODELS ====================

class DNSLogEntry(BaseModel):
    client_ip: str
    domain: str
    query_type: str = "A"
    timestamp: Optional[str] = None
    server_id: Optional[str] = None


class DNSLogBatch(BaseModel):
    entries: List[DNSLogEntry]


# ==================== ADMIN MODELS ====================

class ServerCreate(BaseModel):
    name: str
    host: str
    country: str
    country_code: str
    protocol: str = "UDP"
    max_clients: int = 100


class ServerUpdate(BaseModel):
    name: Optional[str] = None
    host: Optional[str] = None
    status: Optional[str] = None
    max_clients: Optional[int] = None


class PlanCreate(BaseModel):
    name: str
    price: float
    currency: str = "USD"
    duration_days: int
    devices_included: int = 1
    extra_device_price: float = 0


class PlanUpdate(BaseModel):
    name: Optional[str] = None
    price: Optional[float] = None
    active: Optional[bool] = None


class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    trust_level: Optional[str] = None
    status: Optional[str] = None
    telegram_id: Optional[str] = None
    balance: Optional[float] = None
