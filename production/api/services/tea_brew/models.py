from typing import Literal
from pydantic import Field, field_validator, model_validator
from services.mobile_account import StrictBody, DeviceInfo


class Guest(DeviceInfo):
    # A random, Keychain-held installation secret; an installation UUID is not a credential.
    secret: str = Field(pattern=r"^[A-Za-z0-9_-]{43,128}$")


class TapEvent(StrictBody):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{16,64}$")
    offset_ms: int = Field(ge=0, le=300000)


class Taps(StrictBody):
    session_id: str = Field(pattern=r"^bts_[A-Za-z0-9_-]{24}$")
    batch_id: str = Field(pattern=r"^[A-Za-z0-9_-]{16,64}$")
    events: list[TapEvent] = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def ordered(self):
        if len({e.id for e in self.events}) != len(self.events):
            raise ValueError("Duplicate events")
        if [e.offset_ms for e in self.events] != sorted(e.offset_ms for e in self.events):
            raise ValueError("Events must be ordered")
        return self


class Cup(StrictBody):
    cup: Literal["TEA BASIC", "MATCHA", "SENCHA", "DARK TEA", "TEA ULTRA", "TEA LEGEND"]


class Profile(StrictBody):
    nickname: str = Field(min_length=3, max_length=24, pattern=r"^[A-Za-zА-Яа-яЁё0-9_ -]+$")
    marketing_notifications: bool = False
    haptics: bool = True


class Task(StrictBody):
    id: str = Field(pattern=r"^[a-z0-9_-]{3,48}$")
    title: str = Field(min_length=1, max_length=80)
    metric: Literal["taps", "vpn_seconds"]
    target: int = Field(ge=1, le=100000)
    points: int = Field(ge=0, le=500)


class StreakReward(StrictBody):
    days: int = Field(ge=1, le=365)
    seconds: int = Field(ge=0, le=86400)
    points: int = Field(default=0, ge=0, le=10000)
    cup: str | None = Field(default=None, max_length=24)
    badge: str | None = Field(default=None, max_length=24)


class Prize(StrictBody):
    place: int = Field(ge=1, le=100)
    title: str = Field(min_length=1, max_length=100)
    product: Literal["TEAVPN_ULTRA", "TEAVPN_MAX", "SUBSCRIPTION"]
    months: int = Field(ge=1, le=12)


class Settings(StrictBody):
    enabled: bool = True
    new_connections: bool = False
    daily_tap_limit: int = Field(default=2700, ge=270, le=10000)
    seconds_per_tap: int = Field(default=1, ge=1, le=9)
    balance_limit_seconds: int = Field(default=86400, ge=2700, le=86400)
    retention_days: int = Field(default=30, ge=1, le=90)
    reset_hour_msk: int = Field(default=0, ge=0, le=23)
    taps_per_second: int = Field(default=8, ge=1, le=8)
    active_day_taps: int = Field(default=270, ge=1, le=10000)
    speed_mbps: int = Field(default=20, ge=1, le=20)
    daily_traffic_bytes: int = Field(default=5 * 1024**3, ge=1024**2, le=5 * 1024**3)
    simultaneous_devices: Literal[1] = 1
    node_pool: list[str] = Field(default_factory=list, max_length=50)
    tasks: list[Task] = Field(default_factory=lambda: [
        Task(id="first-sip", title="Первый глоток", metric="taps", target=270, points=50),
        Task(id="strong-tea", title="Крепкий чай", metric="taps", target=1350, points=100),
        Task(id="full-brew", title="Полная заварка", metric="taps", target=2700, points=150),
        Task(id="connected", title="На связи", metric="vpn_seconds", target=900, points=50),
    ])
    streak_rewards: list[StreakReward] = Field(default_factory=lambda: [
        StreakReward(days=3, seconds=600), StreakReward(days=7, seconds=1800, points=300, cup="MATCHA"),
        StreakReward(days=14, seconds=3600, points=600, cup="SENCHA"), StreakReward(days=21, seconds=7200),
        StreakReward(days=30, seconds=18000, points=1500, cup="DARK TEA"),
        StreakReward(days=60, seconds=43200), StreakReward(days=90, seconds=86400, badge="TEA LEGEND"),
    ])
    league_enabled: bool = False
    rules_approved: bool = False
    official_rules: str = Field(default="", max_length=20000)
    prize_claim_days: int = Field(default=14, ge=1, le=90)
    prizes: list[Prize] = Field(default_factory=lambda: [
        Prize(place=i, title="TeaVPN ULTRA · 3 месяца" if i == 1 else "TeaVPN MAX · 1 месяц" if i <= 3 else "Подписка TeaVPN · 1 месяц",
              product="TEAVPN_ULTRA" if i == 1 else "TEAVPN_MAX" if i <= 3 else "SUBSCRIPTION", months=3 if i == 1 else 1)
        for i in range(1, 9)
    ])

    @model_validator(mode="after")
    def constraints(self):
        if self.active_day_taps > self.daily_tap_limit:
            raise ValueError("Active-day threshold exceeds the daily limit")
        for values, attr in [(self.tasks, "id"), (self.streak_rewards, "days"), (self.prizes, "place")]:
            if len(values) > 40 or len({getattr(v, attr) for v in values}) != len(values):
                raise ValueError("Duplicate or excessive rules")
        cups = {"MATCHA", "SENCHA", "DARK TEA", "TEA ULTRA", "TEA LEGEND"}
        if any(r.cup and r.cup not in cups for r in self.streak_rewards):
            raise ValueError("Unknown collectible")
        if self.league_enabled and (not self.rules_approved or len(self.official_rules.strip()) < 100):
            raise ValueError("Approve full official rules before enabling the league")
        return self


class SettingsChange(StrictBody):
    settings: Settings
    reason: str = Field(min_length=3, max_length=1000)
    revision: int = Field(ge=0)


class Moderation(StrictBody):
    action: Literal["freeze", "restore", "disqualify", "credit", "reverse"]
    reason: str = Field(min_length=3, max_length=1000)
    seconds: int = Field(default=0, ge=0, le=86400)
    grant_id: str | None = Field(default=None, max_length=128)


class SeasonAction(StrictBody):
    action: Literal["review", "approve", "reassign"]
    reason: str = Field(min_length=3, max_length=1000)
    place: int | None = Field(default=None, ge=1, le=100)


class Claim(StrictBody):
    consent: Literal[True]
    contact: str = Field(min_length=3, max_length=1000)


class Fulfillment(StrictBody):
    status: Literal["verified", "shipping", "delivered", "returned", "subscription_activated", "rejected"]
    reason: str = Field(min_length=3, max_length=1000)
    entitlement_id: str | None = Field(default=None, max_length=100)
    tracking: str | None = Field(default=None, max_length=200)


class VPNRequest(StrictBody):
    country: Literal["KG"] = "KG"
    client_version: int = Field(default=1, ge=1)
    capabilities: list[str] = Field(default_factory=list, max_length=16)


class Receipt(StrictBody):
    lease_id: str = Field(pattern=r"^bvl_[A-Za-z0-9_-]{24}$")
    sequence: int = Field(ge=0)
    active_ms: int = Field(ge=0)
    bytes: int = Field(ge=0)
    state: Literal["ready", "active", "closed", "failed"]


class NodeSync(StrictBody):
    receipts: list[Receipt] = Field(default_factory=list, max_length=500)
