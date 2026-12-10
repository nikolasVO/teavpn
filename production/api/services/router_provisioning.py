"""Explicit operator-issued router accounts. Never creates a purchase/payment.

One idempotency key creates one new account, one router slot and one auditable
grant atomically. Existing accounts are never modified by this operation.
"""
import asyncio
import hashlib
import json
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

import bcrypt
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pymongo.errors import DuplicateKeyError

from services.billing import transaction
from services.node_control import control

CATALOG = {
    "max_unpaid": {"label": "MAX не оплачен", "duration_days": 0, "is_lifetime": False, "vpn_available": False},
    "max_12m": {"label": "MAX 12 мес.", "duration_days": 365, "is_lifetime": False, "vpn_available": True},
    "max_forever": {"label": "MAX навсегда", "duration_days": None, "is_lifetime": True, "vpn_available": True},
}


class AccountInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    idempotency_key: str = Field(min_length=36, max_length=36)
    email: str = Field(min_length=3, max_length=254)
    name: str = Field(min_length=2, max_length=100)
    password: str = Field(min_length=12, max_length=72, repr=False)
    subscription: Literal["max_unpaid", "max_12m", "max_forever"]
    reason: str = Field(min_length=3, max_length=256)

    @field_validator("idempotency_key")
    @classmethod
    def valid_key(cls, value):
        if str(uuid.UUID(value)) != value:
            raise ValueError("Canonical UUID required")
        return value

    @field_validator("email")
    @classmethod
    def valid_email(cls, value):
        from pydantic import EmailStr, TypeAdapter
        return str(TypeAdapter(EmailStr).validate_python(value.strip().lower()))

    @field_validator("password")
    @classmethod
    def valid_password(cls, value):
        if len(value.encode()) > 72 or any(ord(c) < 32 for c in value):
            raise ValueError("Invalid password")
        return value

    @field_validator("name", "reason")
    @classmethod
    def valid_text(cls, value):
        if value != value.strip() or any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError("Printable text required")
        return value


def fail(status, message):
    raise HTTPException(status, message, headers={"Cache-Control": "no-store"})


def require_owner(admin):
    if admin.get("role") != "superadmin":
        fail(403, "Only the owner administrator can issue router accounts")


async def ensure_indexes(db):
    await db.router_operator_grants.create_index("id", unique=True)
    await db.router_operator_grants.create_index("operation_key", unique=True)
    await db.router_operator_grants.create_index("xray_client_id", unique=True)
    # Reuse the migrated identity constraint; legacy Telegram users can have
    # repeated empty email fields, so a new blanket email index is unsuitable.
    await db.users.create_index("identity_key", unique=True, name="teavpn_unique_identity_key",
                                partialFilterExpression={"identity_key": {"$type": "string"}})


def catalog(admin):
    require_owner(admin)
    return {"subscriptions": [{"id": key, **value, "devices": 1, "source": "operator_grant"}
                              for key, value in CATALOG.items()],
            "creates_payment": False, "vpn_enabled_on_completion": False}


def public_result(grant):
    return {"status": grant["status"], "operation_id": grant["id"], "user_id": grant["user_id"],
            "email": grant["email"], "xray_client_id": grant["xray_client_id"],
            "subscription": {"id": grant["subscription"], **CATALOG[grant["subscription"]],
                             "starts_at": grant["created_at"], "expires_at": grant.get("expires_at")},
            "source": "operator_grant", "vpn_enabled": False,
            "retryable": grant["status"] == "provisioning",
            "error_code": "NODE_READINESS_PENDING" if grant.get("last_error") == "NODE_READINESS_PENDING" else None}


async def account_status(db, admin, operation_id):
    require_owner(admin)
    try:
        if str(uuid.UUID(operation_id)) != operation_id:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        fail(404, "Provisioning operation not found")
    grant = await db.router_operator_grants.find_one({"id": operation_id, "issued_by": admin["sub"]})
    if not grant:
        fail(404, "Provisioning operation not found")
    return public_result(grant)


async def create_account(db, admin, data, synchronize=None, *, defer=False):
    """Retry a pending grant with identical input; no historical user is deleted."""
    require_owner(admin)
    body = AccountInput.model_validate(data).model_dump()
    await ensure_indexes(db)
    now = datetime.now(timezone.utc)
    operation_key = admin["sub"] + ":" + body["idempotency_key"]
    public = {key: body[key] for key in ("email", "name", "subscription", "reason")}
    fingerprint = hashlib.sha256(json.dumps(public, sort_keys=True).encode()).hexdigest()
    password_hash = await asyncio.to_thread(bcrypt.hashpw, body["password"].encode(), bcrypt.gensalt())
    grant_id, user_id, client_id = (str(uuid.uuid4()) for _ in range(3))
    plan = CATALOG[body["subscription"]]
    expiry = (now + timedelta(days=365)).isoformat() if body["subscription"] == "max_12m" else None

    async def prepare(session):
        prior = await db.router_operator_grants.find_one({"operation_key": operation_key}, session=session)
        if prior:
            user = await db.users.find_one({"id": prior["user_id"]}, session=session)
            try:
                password_matches = bool(user) and bcrypt.checkpw(body["password"].encode(), user.get("password_hash", "").encode())
            except (ValueError, TypeError, AttributeError):
                password_matches = False
            if (prior.get("request_hash") != fingerprint or not user or user.get("status") != "active" or not password_matches):
                fail(409, "Provisioning request differs from the existing operation")
            return prior
        if await db.users.find_one({"$or": [{"identity_key": "email:" + body["email"]},
                         {"email": {"$regex": "^" + re.escape(body["email"]) + "$", "$options": "i"}}]}, session=session):
            fail(409, "Account already exists; choose existing account")
        grant = {"id": grant_id, "operation_key": operation_key, "request_hash": fingerprint,
                 "user_id": user_id, "xray_client_id": client_id, "email": body["email"],
                 "subscription": body["subscription"], "purpose": "router_customer_provisioning", "access_scope": "router",
                 "issued_by": admin["sub"], "reason": body["reason"], "created_at": now.isoformat(),
                 "expires_at": expiry, "status": "provisioning" if plan["vpn_available"] else "unpaid"}
        user = {"id": user_id, "identity_key": "email:" + body["email"], "email": body["email"],
                "first_name": body["name"], "full_name": body["name"], "password_hash": password_hash.decode(),
                "status": "active", "trust_level": "newcomer", "balance": 0,
                "balance_minor": 0, "balance_currency": "USD", "referral_code": secrets.token_hex(6).upper(),
                "created_at": now.isoformat(), "created_by": "router_operator", "created_by_admin": admin["sub"],
                "subscription": {"status": "inactive", "devices_limit": 0}}
        client = {"id": client_id, "uuid": str(uuid.uuid4()), "sub_token": secrets.token_urlsafe(32),
                  "user_id": user_id, "ownership": "router_operator", "operator_grant_id": grant_id, "access_scope": "router",
                  "status": "provisioning" if plan["vpn_available"] else "inactive",
                  "name": plan["label"] + " · роутер", "created_at": now.isoformat(),
                  "expires_at": expiry, "traffic_used_bytes": 0}
        await db.users.insert_one(user, session=session)
        await db.xray_clients.insert_one(client, session=session)
        await db.router_operator_grants.insert_one(grant, session=session)
        from services.router_fleet import audit
        await audit(db, admin, "account.operator_grant_created", details={"operation_id": grant_id,
                    "user_id": user_id, "subscription": body["subscription"]}, session=session)
        return grant

    try:
        grant = await transaction(db, prepare)
    except DuplicateKeyError:
        fail(409, "Account or provisioning operation already exists; retry the same operation")
    if grant["status"] != "provisioning":
        return public_result(grant)
    if defer:
        # The route schedules the bounded node operation after its HTTP response.
        # The transaction above is durable if the process stops before that task.
        return public_result(grant)
    # A bounded lease avoids duplicate node operations on simultaneous retries.
    lease = str(uuid.uuid4())
    updated = await db.router_operator_grants.update_one({"id": grant["id"], "status": "provisioning",
              "$or": [{"lease_until": {"$exists": False}}, {"lease_until": {"$lte": now.isoformat()}}]},
              {"$set": {"lease_token": lease, "lease_until": (now + timedelta(minutes=10)).isoformat()},
               "$unset": {"last_error": ""}})
    if updated.modified_count != 1:
        return public_result(grant)
    try:
        readiness = await (synchronize() if synchronize else asyncio.to_thread(control, "sync"))
        if (not isinstance(readiness, dict) or not readiness
                or any(not isinstance(v, dict) or v.get("ready") is not True for v in readiness.values())):
            raise RuntimeError("Nodes not ready")
    except Exception:
        await db.router_operator_grants.update_one({"id": grant["id"], "lease_token": lease},
              {"$set": {"last_error": "NODE_READINESS_PENDING"}, "$unset": {"lease_token": "", "lease_until": ""}})
        return public_result(grant)

    async def activate(session):
        current = await db.router_operator_grants.find_one({"id": grant["id"], "status": "provisioning",
                                                           "lease_token": lease}, session=session)
        if not current or not await db.users.find_one({"id": grant["user_id"], "status": "active"}, session=session):
            fail(409, "Provisioning authorization changed")
        fresh = datetime.now(timezone.utc)
        if current.get("expires_at") and datetime.fromisoformat(current["expires_at"]) <= fresh:
            fail(409, "Operator grant expired before activation")
        changed = await db.xray_clients.update_one({"id": current["xray_client_id"], "operator_grant_id": current["id"],
                                          "user_id": current["user_id"],
                                          "status": "provisioning"},
                  {"$set": {"status": "active", "ready_at": fresh.isoformat()}}, session=session)
        if changed.modified_count != 1:
            fail(409, "Provisioning identity changed before activation")
        await db.router_operator_grants.update_one({"id": current["id"], "lease_token": lease},
                  {"$set": {"status": "active", "ready_at": fresh.isoformat()},
                   "$unset": {"lease_token": "", "lease_until": "", "last_error": ""}}, session=session)
        await db.users.update_one({"id": current["user_id"]}, {"$set": {"subscription": {
                    "status": "active", "plan_name": CATALOG[current["subscription"]]["label"],
                    "source": "operator_grant", "devices_limit": 1,
                    "started_at": current["created_at"], "expires_at": current.get("expires_at")}}}, session=session)
        from services.router_fleet import audit
        await audit(db, admin, "account.operator_grant_activated", details={"operation_id": current["id"],
                    "user_id": current["user_id"], "subscription": current["subscription"]}, session=session)
        current["status"] = "active"
        return current
    return public_result(await transaction(db, activate))


async def finish_in_background(db, admin, data):
    """No credential/error logging; same POST can recover a dropped background task."""
    try:
        await create_account(db, admin, data)
    except Exception:
        # An interrupted operation remains provisioning, rather than claiming an
        # active account. The immutable request can be explicitly retried.
        return


class ManualApproveInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    idempotency_key: str = Field(min_length=36, max_length=36)
    user_code: str = Field(min_length=8, max_length=16)
    xray_client_id: str = Field(min_length=1, max_length=96, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    profile_name: str = Field(min_length=1, max_length=96)
    reason: str = Field(min_length=3, max_length=256)

    @field_validator("idempotency_key")
    @classmethod
    def canonical_uuid(cls, value):
        if str(uuid.UUID(value)) != value:
            raise ValueError("Canonical UUID required")
        return value

    @field_validator("profile_name", "reason")
    @classmethod
    def printable(cls, value):
        if value != value.strip() or any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError("Printable text required")
        return value


async def require_active_operator(db, admin, session=None):
    require_owner(admin)
    current = await db.admins.find_one({"id": admin["sub"]}, session=session)
    if not current or current.get("status", "active") != "active" or current.get("role") != "superadmin":
        fail(401, "Owner administrator is unavailable")
    principal = "operator:" + admin["sub"]
    if await db.users.find_one({"id": principal}, session=session):
        fail(409, "Operator principal requires review")
    return principal


def public_manual_profile(client, available):
    return {"id": client["id"], "name": client["name"], "status": client["status"],
            "available": bool(available), "expires_at": client.get("expires_at")}


def manual_binding_occupied(binding, now):
    from services import router_devices as devices
    if not binding:
        return False
    field = "token_expires_at" if binding.get("status") == "active" else "pair_expires_at"
    if binding.get("status") not in ("active", "pending"):
        return True  # A stale active_client_key needs review, not a takeover.
    deadline = devices.timestamp(binding.get(field))
    return deadline is None or deadline > now


async def list_manual_profiles(db, admin):
    from services import router_devices as devices
    await require_active_operator(db, admin)
    now = devices.utcnow()
    clients = await db.xray_clients.find({"ownership": "legacy_manual", "status": "active"}).to_list(200)
    profiles = []
    for client in clients:
        if not devices.manual_profile_eligible(client, now):
            continue
        binding = await db.router_devices.find_one({"active_client_key": client["id"]})
        occupied = manual_binding_occupied(binding, now)
        profiles.append(public_manual_profile(client, not occupied))
    return {"profiles": profiles, "source": "existing_manual_profile", "creates_account": False,
            "creates_payment": False, "vpn_enabled": False}


async def manual_devices(db, admin, client_id):
    from services import router_devices as devices
    principal = await require_active_operator(db, admin)
    client = await db.xray_clients.find_one({"id": client_id})
    if not devices.manual_profile_eligible(client):
        fail(404, "Manual profile is unavailable")
    rows = await db.router_devices.find({"user_id": principal, "operator_admin_id": admin["sub"],
                       "owner_type": "operator", "xray_client_id": client_id}).to_list(100)
    visible = []
    for row in rows:
        # Resume cannot bless a renamed/replaced profile or another operator's
        # binding, even though its public client ID happens to be unchanged.
        if await devices.operator_manual_access(db, client, row):
            visible.append({**devices.public_device(row), "profile_name": client["name"]})
    binding = await db.router_devices.find_one({"active_client_key": client_id})
    return {"devices": visible, "profile": public_manual_profile(client, not manual_binding_occupied(binding, devices.utcnow())),
            "source": "existing_manual_profile"}


async def approve_manual_profile(db, admin, data):
    """Bind an EXISTING manual identity; no profile/user/order/node mutation."""
    from services import router_devices as devices
    body = ManualApproveInput.model_validate(data).model_dump()
    principal = await require_active_operator(db, admin)
    await devices.rate_limit(db, "operator-manual-approve:" + admin["sub"], 20, 3600)
    normalized = body["user_code"].replace("-", "").strip().upper()
    if not re.fullmatch(r"[0-9A-F]{8}", normalized):
        fail(400, "Invalid router authorization code")
    now = devices.utcnow()
    operation_key = "manual-pair:" + devices.digest(admin["sub"] + ":" + body["idempotency_key"])
    request_hash = devices.digest(json.dumps({"code_hash": devices.digest(normalized),
                    **{key: body[key] for key in ("xray_client_id", "profile_name", "reason")}}, sort_keys=True))
    # These are the same expired reservations released by ordinary pairing.
    # Active or pending links with a future deadline are never taken over.
    await db.router_devices.update_many({"status": "active", "token_expires_at": {"$lte": now.isoformat()}},
                    {"$set": {"status": "expired"}, "$unset": {"active_client_key": "", "token_hash": ""}})
    await db.router_devices.update_many({"status": "pending", "pair_expires_at": {"$lte": now.isoformat()}},
                    {"$set": {"status": "expired"}, "$unset": {"active_client_key": ""}})

    def result(device):
        return {"status": "approved", "device_id": device["id"], "xray_client_id": device["xray_client_id"],
                "profile_name": device["operator_profile"]["name"], "source": "existing_manual_profile", "vpn_enabled": False}

    async def approve(session):
        await require_active_operator(db, admin, session)
        client = await db.xray_clients.find_one({"id": body["xray_client_id"]}, session=session)
        if not devices.manual_profile_eligible(client, now) or client["name"] != body["profile_name"]:
            fail(409, "Exact active manual profile is required")
        previous = await db.router_fleet_requests.find_one({"_id": operation_key}, session=session)
        if previous:
            device = await db.router_devices.find_one({"id": previous.get("device_id"), "user_id": principal}, session=session)
            if (previous.get("kind") != "manual_profile_pair" or previous.get("request_hash") != request_hash
                    or not device or device.get("status") not in ("pending", "active")
                    or not await devices.operator_manual_access(db, client, device, now, session)):
                fail(409, "Manual provisioning operation differs or is no longer active")
            return result(device)
        pairing = await db.router_pairings.find_one({"user_code_hash": devices.digest(normalized)}, session=session)
        if (not pairing or pairing.get("status") != "pending"
                or (devices.timestamp(pairing.get("expires_at")) or now) <= now):
            fail(409, "Router authorization is expired or already used")
        if await db.router_devices.find_one({"active_client_key": client["id"]}, session=session):
            fail(409, "VPN device slot is already linked to another router")
        device_id = str(uuid.uuid4())
        device = {"id": device_id, "user_id": principal, "owner_type": "operator", "operator_admin_id": admin["sub"],
                  "operator_profile": {"id": client["id"], "name": client["name"], "uuid_hash": devices.digest(client["uuid"]),
                                       "sub_token_hash": devices.digest(client.get("sub_token") or "")},
                  "operator_approval_reason": body["reason"], "operator_approved_at": now.isoformat(),
                  "operator_operation_key": operation_key, "xray_client_id": client["id"], "active_client_key": client["id"],
                  "status": "pending", "name": pairing["name"], "model": pairing["model"],
                  "firmware_version": pairing.get("firmware_version", ""), "created_at": now.isoformat(),
                  "pair_expires_at": pairing["expires_at"]}
        await db.router_devices.insert_one(device, session=session)
        await db.router_fleet_requests.insert_one({"_id": operation_key, "kind": "manual_profile_pair", "admin_id": admin["sub"],
                    "request_hash": request_hash, "device_id": device_id, "created_at": now.isoformat()}, session=session)
        changed = await db.router_pairings.update_one({"_id": pairing["_id"], "status": "pending"},
                    {"$set": {"status": "approved", "device_id": device_id, "user_id": principal}}, session=session)
        if changed.modified_count != 1:
            fail(409, "Router authorization is already used")
        from services.router_fleet import audit
        await audit(db, admin, "manual_profile.router_approved", details={"device_id": device_id,
                    "xray_client_id": client["id"], "profile_name": client["name"], "reason": body["reason"]}, session=session)
        return result(device)
    try:
        return await transaction(db, approve)
    except DuplicateKeyError:
        fail(409, "Manual profile or provisioning operation is already reserved; retry the same operation")


async def revoke_manual_device(db, admin, client_id, device_id):
    """Explicit recovery for this operator's own binding, even after rotation.

    The existing manual profile is never altered. The ordinary revoke operation
    retains device history and removes only the router credential/reservation.
    """
    from services import router_devices as devices
    principal = await require_active_operator(db, admin)
    device = await db.router_devices.find_one({"id": device_id, "user_id": principal, "owner_type": "operator",
                                               "operator_admin_id": admin["sub"], "xray_client_id": client_id})
    if not device:
        fail(404, "Operator router binding not found")
    result = await devices.revoke_device(db, principal, device_id)
    from services.router_fleet import audit
    try:
        await audit(db, admin, "manual_profile.router_revoked", details={"device_id": device_id,
                    "xray_client_id": client_id, "profile_name": device.get("operator_profile", {}).get("name", "")},
                    event_id="manual-revoke:" + devices.digest(admin["sub"] + ":" + device_id))
    except DuplicateKeyError:
        # A repeated explicit revoke has already recorded the same device event.
        pass
    return {**result, "xray_client_id": client_id, "source": "existing_manual_profile"}


class ExistingAccountLookup(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    telegram_id: str = Field(min_length=1, max_length=16, pattern=r"^[1-9][0-9]*$")

    @field_validator("telegram_id")
    @classmethod
    def numeric_identity(cls, value):
        if int(value) >= 2**52:
            raise ValueError("Canonical Telegram ID required")
        return value


class ExistingAccountApprove(ManualApproveInput):
    telegram_id: str = Field(min_length=1, max_length=16, pattern=r"^[1-9][0-9]*$")
    user_id: str = Field(min_length=36, max_length=36)

    @field_validator("telegram_id")
    @classmethod
    def numeric_identity(cls, value):
        return ExistingAccountLookup.numeric_identity(value)

    @field_validator("user_id")
    @classmethod
    def customer_uuid(cls, value):
        if str(uuid.UUID(value)) != value:
            raise ValueError("Canonical customer UUID required")
        return value


async def resolve_existing_customer(db, telegram_id, expected_user_id=None, session=None):
    """Telegram ID selects a record; only the authenticated owner authorizes it.

    A stored numeric/string alias is accepted only when it resolves to exactly
    one existing active customer. Ambiguous or inconsistent records fail closed.
    No user field, credential, subscription or administrative role is changed.
    """
    telegram_id = ExistingAccountLookup(telegram_id=telegram_id).telegram_id
    rows = await db.users.find({"$or": [{"telegram_id": telegram_id}, {"telegram_id": int(telegram_id)},
                          {"identity_key": "telegram:" + telegram_id}]}, session=session).limit(3).to_list(3)
    if not rows:
        fail(404, "Existing customer Telegram account not found")
    if len(rows) != 1:
        fail(409, "Telegram identity is ambiguous; operator review is required")
    user = rows[0]
    stored = user.get("telegram_id")
    try:
        valid_id = isinstance(user.get("id"), str) and str(uuid.UUID(user["id"])) == user["id"]
    except (ValueError, KeyError, AttributeError):
        valid_id = False
    identity = user.get("identity_key")
    if (type(stored) not in (str, int) or str(stored) != telegram_id or not valid_id
            or user.get("status") != "active"
            or (isinstance(identity, str) and identity.startswith("telegram:") and identity != "telegram:" + telegram_id)):
        fail(409, "Exact active customer identity changed or requires review")
    from services.customer_identity import canonical_customer
    user = await canonical_customer(db, user, session=session)
    try:
        valid_id = isinstance(user.get("id"), str) and str(uuid.UUID(user["id"])) == user["id"]
    except (ValueError, KeyError, AttributeError):
        valid_id = False
    if not valid_id or (expected_user_id is not None and user["id"] != expected_user_id):
        fail(409, "Exact active customer identity changed or requires review")
    return user


def public_existing_customer(user, telegram_id):
    name = user.get("full_name") or user.get("name") or " ".join(str(user.get(key) or "") for key in ("first_name", "last_name")).strip()
    name = str(name or user.get("username") or "TeaVPN")[:160]
    username = str(user.get("username") or user.get("telegram_username") or "")[:96]
    return {"id": user["id"], "telegram_id": telegram_id, "name": name, "username": username, "status": "active"}


async def lookup_existing_account(db, admin, data):
    from services import router_devices as devices
    body = ExistingAccountLookup.model_validate(data)
    await require_active_operator(db, admin)
    await devices.rate_limit(db, "operator-customer-lookup:" + admin["sub"], 60, 60)
    user = await resolve_existing_customer(db, body.telegram_id)
    clients = (await devices.account_clients(db, user["id"]))["clients"]
    now = devices.utcnow()
    profiles = []
    for client in clients:
        binding = await db.router_devices.find_one({"active_client_key": client["id"]})
        profiles.append({**client, "available": not manual_binding_occupied(binding, now)})
    linked = (await devices.list_devices(db, user["id"]))["devices"]
    return {"customer": public_existing_customer(user, body.telegram_id), "profiles": profiles, "devices": linked,
            "source": "operator_existing_account", "creates_account": False, "creates_payment": False, "vpn_enabled": False}


async def approve_existing_account(db, admin, data):
    """Owner-admin provisioning, retaining the customer's ordinary ownership.

    This does not sign in as the customer. The operator's authorization and the
    physical router's one-time code are audited separately; the issued router
    bearer remains scoped to the existing customer and existing eligible slot.
    """
    from services import router_devices as devices
    body = ExistingAccountApprove.model_validate(data).model_dump()
    await require_active_operator(db, admin)
    await devices.rate_limit(db, "operator-customer-approve:" + admin["sub"], 60, 3600)
    normalized = body["user_code"].replace("-", "").strip().upper()
    if not re.fullmatch(r"[0-9A-F]{8}", normalized):
        fail(400, "Invalid router authorization code")
    now = devices.utcnow()
    operation_key = "operator-customer-pair:" + devices.digest(admin["sub"] + ":" + body["idempotency_key"])
    request_hash = devices.digest(json.dumps({"code_hash": devices.digest(normalized),
                    **{key: body[key] for key in ("telegram_id", "user_id", "xray_client_id", "profile_name", "reason")}}, sort_keys=True))
    # Only expired reservations are released; an occupied live profile is never
    # replaced or reassigned on an operator's behalf.
    await db.router_devices.update_many({"status": "active", "token_expires_at": {"$lte": now.isoformat()}},
                    {"$set": {"status": "expired"}, "$unset": {"active_client_key": "", "token_hash": ""}})
    await db.router_devices.update_many({"status": "pending", "pair_expires_at": {"$lte": now.isoformat()}},
                    {"$set": {"status": "expired"}, "$unset": {"active_client_key": ""}})

    def result(device):
        return {"status": "approved", "device_id": device["id"], "user_id": body["user_id"],
                "telegram_id": body["telegram_id"], "xray_client_id": device["xray_client_id"],
                "profile_name": body["profile_name"], "source": "operator_existing_account", "vpn_enabled": False}

    async def approve(session):
        await require_active_operator(db, admin, session)
        user = await resolve_existing_customer(db, body["telegram_id"], body["user_id"], session)
        client = await db.xray_clients.find_one({"id": body["xray_client_id"], "user_id": user["id"]}, session=session)
        if (not client or client.get("name", "VPN") != body["profile_name"]
                or not await devices.router_access(db, client, user["id"], now, session)):
            fail(409, "Exact eligible customer VPN profile is required")
        prior = await db.router_fleet_requests.find_one({"_id": operation_key}, session=session)
        if prior:
            device = await db.router_devices.find_one({"id": prior.get("device_id"), "user_id": user["id"]}, session=session)
            if (prior.get("kind") != "operator_existing_account_pair" or prior.get("request_hash") != request_hash
                    or not device or device.get("owner_type") != "user" or device.get("xray_client_id") != client["id"]
                    or device.get("provisioned_by_admin_id") != admin["sub"] or device.get("status") not in ("pending", "active")):
                fail(409, "Customer provisioning operation differs or is no longer active")
            return result(device)
        pairing = await db.router_pairings.find_one({"user_code_hash": devices.digest(normalized)}, session=session)
        if (not pairing or pairing.get("status") != "pending"
                or (devices.timestamp(pairing.get("expires_at")) or now) <= now):
            fail(409, "Router authorization is expired or already used")
        if await db.router_devices.find_one({"active_client_key": client["id"]}, session=session):
            fail(409, "VPN device slot is already linked to another router")
        device_id = str(uuid.uuid4())
        device = {"id": device_id, "user_id": user["id"], "owner_type": "user", "xray_client_id": client["id"],
                  "active_client_key": client["id"], "status": "pending", "name": pairing["name"], "model": pairing["model"],
                  "firmware_version": pairing.get("firmware_version", ""), "created_at": now.isoformat(),
                  "pair_expires_at": pairing["expires_at"], "provisioned_by_admin_id": admin["sub"],
                  "provisioning_operation_key": operation_key, "provisioning_reason": body["reason"]}
        await db.router_devices.insert_one(device, session=session)
        # The collection's built-in unique _id serializes simultaneous retries,
        # including the same operation submitted for different customer slots.
        await db.router_fleet_requests.insert_one({"_id": operation_key, "kind": "operator_existing_account_pair",
                    "admin_id": admin["sub"], "user_id": user["id"], "request_hash": request_hash,
                    "device_id": device_id, "created_at": now.isoformat()}, session=session)
        changed = await db.router_pairings.update_one({"_id": pairing["_id"], "status": "pending"},
                    {"$set": {"status": "approved", "device_id": device_id, "user_id": user["id"]}}, session=session)
        if changed.modified_count != 1:
            fail(409, "Router authorization is already used")
        from services.router_fleet import audit
        await audit(db, admin, "existing_account.router_approved", details={"device_id": device_id,
                    "customer_user_id": user["id"], "customer_telegram_id": body["telegram_id"],
                    "xray_client_id": client["id"], "profile_name": body["profile_name"], "reason": body["reason"]}, session=session)
        return result(device)
    try:
        return await transaction(db, approve)
    except DuplicateKeyError:
        fail(409, "Customer VPN slot or provisioning operation is already reserved; retry the same operation")
