"""Validated public administration inputs. Amounts are integer minor units."""
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, str_strip_whitespace=True)


class Change(Input):
    reason: str = Field(min_length=3, max_length=1000)


class Customer(Input):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=12, max_length=72, repr=False)
    reason: str = Field(min_length=3, max_length=1000)

    @field_validator('email')
    @classmethod
    def email_valid(cls, value):
        from pydantic import EmailStr, TypeAdapter
        return str(TypeAdapter(EmailStr).validate_python(value)).lower()

    @field_validator('password')
    @classmethod
    def password_bytes(cls, value):
        if len(value.encode()) > 72:
            raise ValueError('Пароль должен занимать не больше 72 байт UTF-8')
        return value


class Note(Change):
    text: str = Field(min_length=1, max_length=4000)


class Grant(Change):
    user_id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=100)
    plan_id: str | None = Field(default=None, max_length=100)
    days: int = Field(default=30, ge=1, le=730)
    devices: int = Field(default=1, ge=1, le=10)
    traffic_limit_gb: int | None = Field(default=None, ge=1, le=100000)
    basis: Literal['test', 'gift', 'compensation', 'external_payment'] = 'test'
    payment_id: str | None = Field(default=None, max_length=100)

    @field_validator('payment_id')
    @classmethod
    def manual_id(cls, value):
        return value.removeprefix('manual:') if value else value

    @model_validator(mode='after')
    def paid_basis(self):
        if (self.basis == 'external_payment') != bool(self.payment_id):
            raise ValueError('Для оплаченного доступа выберите зарегистрированную внешнюю оплату')
        return self


class SubscriptionChange(Change):
    action: Literal['extend', 'disable', 'enable', 'limits', 'rotate', 'retry', 'link', 'cancel_renewal']
    days: int | None = Field(default=None, ge=1, le=730)
    traffic_limit_gb: int | None = Field(default=None, ge=1, le=100000)
    devices: int | None = Field(default=None, ge=1, le=10)
    user_id: str | None = Field(default=None, max_length=100)

    @model_validator(mode='after')
    def required_fields(self):
        if self.action == 'extend' and self.days is None:
            raise ValueError('Укажите количество дней')
        if self.action == 'limits' and self.traffic_limit_gb is None and self.devices is None:
            raise ValueError('Укажите лимит трафика или устройств')
        if self.action == 'link' and not self.user_id:
            raise ValueError('Выберите проверенного владельца')
        return self


class Money(Change):
    kind: Literal['sale', 'expense', 'refund']
    amount_minor: int = Field(ge=1, le=100000000000)
    currency: Literal['RUB', 'USD', 'KZT', 'XTR'] = 'RUB'
    category: Literal['subscription', 'router', 'server', 'procurement', 'shipping', 'commission', 'partner', 'other']
    occurred_at: str
    reference: str = Field(min_length=1, max_length=160)
    user_id: str | None = Field(default=None, max_length=100)
    order_id: str | None = Field(default=None, max_length=100)
    original_id: str | None = Field(default=None, max_length=200)
    partner_id: str | None = Field(default=None, max_length=100)
    renewal: bool = False

    @field_validator('original_id')
    @classmethod
    def manual_id(cls, value):
        return value.removeprefix('manual:') if value else value

    @field_validator('occurred_at')
    @classmethod
    def timestamp(cls, value):
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            raise ValueError('Укажите дату с часовым поясом')
        return parsed.isoformat()

    @model_validator(mode='after')
    def refund_reference(self):
        if self.kind == 'sale' and not self.user_id:
            raise ValueError('Для продажи выберите клиента')
        if self.kind == 'refund' and not self.original_id:
            raise ValueError('Для возврата выберите исходную ручную продажу')
        if self.kind != 'refund' and self.original_id:
            raise ValueError('Исходная операция указывается только для возврата')
        return self


class Ticket(Change):
    user_id: str = Field(min_length=1, max_length=100)
    subject: str = Field(min_length=3, max_length=200)
    message: str = Field(min_length=1, max_length=4000)
    priority: Literal['low', 'normal', 'high', 'urgent'] = 'normal'
    router_id: str | None = Field(default=None, max_length=100)
    subscription_id: str | None = Field(default=None, max_length=100)


class TicketUpdate(Change):
    status: Literal['open', 'in_progress', 'waiting', 'resolved'] | None = None
    priority: Literal['low', 'normal', 'high', 'urgent'] | None = None
    assignee_id: str | None = Field(default=None, max_length=100)
    message: str | None = Field(default=None, min_length=1, max_length=4000)


class Stock(Change):
    router_id: str = Field(min_length=1, max_length=100)
    state: Literal['purchased', 'prepared', 'sold', 'delivered', 'returned', 'repair', 'retired']
    user_id: str | None = Field(default=None, max_length=100)
    order_id: str | None = Field(default=None, max_length=100)
    purchase_cost_minor: int | None = Field(default=None, ge=0, le=100000000000)
    currency: Literal['RUB', 'USD', 'KZT'] = 'RUB'


class Staff(Change):
    username: str = Field(min_length=3, max_length=100, pattern=r'^[A-Za-z0-9@._+-]+$')
    role: Literal['superadmin', 'support', 'sales', 'finance', 'viewer']
    password: str = Field(min_length=12, max_length=72, repr=False)

    @field_validator('password')
    @classmethod
    def password_bytes(cls, value):
        return Customer.password_bytes(value)


class StaffUpdate(Change):
    role: Literal['superadmin', 'support', 'sales', 'finance', 'viewer'] | None = None
    status: Literal['active', 'disabled'] | None = None
    password: str | None = Field(default=None, min_length=12, max_length=72, repr=False)

    @field_validator('password')
    @classmethod
    def password_bytes(cls, value):
        return Customer.password_bytes(value) if value is not None else None


class Plan(Change):
    id: str = Field(min_length=1, max_length=80, pattern=r'^[a-zA-Z0-9_-]+$')
    name: str = Field(min_length=1, max_length=100)
    price_minor: int = Field(ge=0, le=100000000)
    currency: Literal['RUB', 'USD', 'KZT'] = 'RUB'
    duration_days: int = Field(ge=1, le=730)
    devices_included: int = Field(ge=1, le=10)
    traffic_limit_gb: int | None = Field(default=None, ge=1, le=100000)
    active: bool = True


class Offer(Change):
    code: str = Field(pattern=r'^(vpn_(1|3)m|router_(max|ultra)_(1|3|6|12)m|extra_device_month|extra_100gb)$')
    price_minor: int = Field(ge=1, le=100000000)
    active: bool = True


class Promo(Change):
    code: str = Field(min_length=3, max_length=40, pattern=r'^[A-Z0-9_-]+$')
    discount_percent: int = Field(ge=1, le=100)
    max_uses: int = Field(default=0, ge=0, le=1000000)
    active: bool = True


class Partner(Change):
    name: str = Field(min_length=1, max_length=120)
    code: str = Field(min_length=3, max_length=40, pattern=r'^[A-Z0-9_-]+$')
    commission_percent: int = Field(default=0, ge=0, le=100)
    active: bool = True


class PartnerLink(Change):
    partner_id: str | None = Field(default=None, max_length=100)


class Bulk(Change):
    subscription_ids: list[str] = Field(min_length=1, max_length=100)
    change: SubscriptionChange


class NotificationSettings(Change):
    enabled: bool = True
    expiry_days: int = Field(default=3, ge=1, le=30)
    offline_minutes: int = Field(default=30, ge=5, le=10080)
    telegram_admin_id: str | None = Field(default=None, pattern=r'^-?[1-9][0-9]{0,15}$')
    customer_notifications: bool = False
