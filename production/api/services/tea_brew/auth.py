"""Anonymous credentials, email OTP and nonce-bound native Sign in with Apple.

Provider email never silently links accounts. Apple code exchange supplies the
refresh token needed for revocation on account deletion. Secrets are encrypted.
"""
import asyncio
import hashlib
import hmac
import json
import os
import re
import secrets
import uuid
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlencode
import urllib.request

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
import jwt
from pydantic import Field, EmailStr

from core import dependencies
from services import mobile_account as mobile, router_devices
from services.billing import transaction
from services.customer_identity import canonical_customer
from . import service
from .models import Guest
from .email_delivery import configuration as email_configuration, send_code

JWKS = jwt.PyJWKClient("https://appleid.apple.com/auth/keys", timeout=8, lifespan=300)
APPLE_CLIENT_ID = "app.teavpn.ios"


def apple_private_key():
    # Read a bounded PKCS#8 PEM from the server filesystem, never app resources.
    with Path(os.environ["TEAVPN_APPLE_PRIVATE_KEY_FILE"]).open("rb") as source:
        raw = source.read(16385)
    if len(raw) > 16384 or not raw.startswith(b"-----BEGIN PRIVATE KEY-----"):
        raise ValueError("Invalid Apple key format")
    key = serialization.load_pem_private_key(raw, password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
        raise ValueError("Apple requires a P-256 private key")
    return key


class EmailStart(mobile.DeviceInfo):
    email: EmailStr
    code_challenge: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


class EmailComplete(mobile.StrictBody):
    request_id: str = Field(pattern=r"^bea_[A-Za-z0-9_-]{24}$")
    code_verifier: str = Field(pattern=r"^[A-Za-z0-9._~-]{43,128}$")
    code: str = Field(pattern=r"^[0-9]{6}$")


class AppleStart(mobile.DeviceInfo):
    code_challenge: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


class AppleComplete(mobile.StrictBody):
    request_id: str = Field(pattern=r"^baa_[A-Za-z0-9_-]{24}$")
    code_verifier: str = Field(pattern=r"^[A-Za-z0-9._~-]{43,128}$")
    identity_token: str = Field(min_length=64, max_length=16384)
    authorization_code: str = Field(min_length=8, max_length=2048)


class DeleteAccount(mobile.StrictBody):
    confirmation: str = Field(pattern=r"^DELETE$")


def cipher():
    try:
        return Fernet(os.environ["TEAVPN_IDENTITY_ENCRYPTION_KEY"].encode())
    except (KeyError, ValueError):
        mobile.fail(503, "Защищённое хранилище авторизации не настроено")


def apple_configured():
    keys=("TEAVPN_APPLE_TEAM_ID", "TEAVPN_APPLE_KEY_ID", "TEAVPN_APPLE_PRIVATE_KEY_FILE", "TEAVPN_IDENTITY_ENCRYPTION_KEY")
    if not all(os.environ.get(k) for k in keys):return False
    try:
        Fernet(os.environ["TEAVPN_IDENTITY_ENCRYPTION_KEY"].encode())
        if not (re.fullmatch(r"[A-Z0-9]{10}", os.environ["TEAVPN_APPLE_TEAM_ID"])
                and re.fullmatch(r"[A-Z0-9]{10}", os.environ["TEAVPN_APPLE_KEY_ID"])):
            return False
        apple_private_key()
        return True
    except (ValueError, OSError, TypeError):return False


def providers():
    return {"apple": {"enabled": apple_configured()}, "email_otp": {"enabled": email_configuration() is not None},
            "telegram": {"enabled": bool(mobile._bot_token())}}


async def guest(db, data, address):
    body = Guest.model_validate(data)
    await router_devices.rate_limit(db, "brew-guest-ip:" + address, 12)
    # Knowledge of an installation UUID grants no access. The secret never leaves Keychain except over TLS.
    owner = "guest_" + mobile.digest(body.installation_id + ":" + body.secret)
    existing = await db.brew_profiles.find_one({"_id": owner})
    if existing and existing.get("deleted_at"):
        mobile.fail(401, "Гостевой профиль удалён; создайте новую гостевую сессию")
    # A lost merge response must be retryable with the same credential. This
    # token cannot read a merged guest; only the signed target may retry merge.
    if not existing or not existing.get("merged_into"):
        await service.snapshot(db, owner)
        network=hmac.new(dependencies.JWT_SECRET.encode(),(mobile.now().strftime("%Y-%m-%d")+":"+address).encode(),hashlib.sha256).hexdigest()
        await service.assess_signup_network(db,owner,network)
    expires = mobile.now() + timedelta(days=30)
    token = jwt.encode({"sub": owner, "role": "brew_guest", "device": mobile.digest(body.installation_id),
        "iss": "teavpn", "aud": "teavpn-brew", "iat": mobile.now(), "exp": expires}, dependencies.JWT_SECRET, algorithm="HS256")
    return {"token": token, "owner": owner, "expires_at": expires.isoformat()}


def guest_payload(token):
    try:
        value = jwt.decode(token, dependencies.JWT_SECRET, algorithms=["HS256"], audience="teavpn-brew", issuer="teavpn",
            options={"require": ["sub", "role", "device", "iat", "exp"]})
        if value["role"] != "brew_guest" or not re.fullmatch(r"guest_[a-f0-9]{64}", value["sub"]):
            raise ValueError()
        return value
    except (jwt.InvalidTokenError, ValueError, TypeError):
        mobile.fail(401, "Гостевая сессия истекла")


async def player(credentials: HTTPAuthorizationCredentials = Depends(dependencies.security)):
    if not credentials:
        mobile.fail(401, "Начните гостевую сессию")
    # Try the isolated audience first. It can never enter existing customer/admin APIs.
    try:
        payload = jwt.decode(credentials.credentials, dependencies.JWT_SECRET, algorithms=["HS256"],
            audience="teavpn-brew", issuer="teavpn", options={"require": ["sub", "role", "device", "iat", "exp"]})
    except jwt.InvalidTokenError:
        payload = await dependencies.get_current_user(credentials)
        payload["device"] = (await mobile.require_session(dependencies.get_db(), payload))["id"]
    else:
        payload = guest_payload(credentials.credentials)
        row = await dependencies.get_db().brew_profiles.find_one({"_id": payload["sub"]})
        if not row or row.get("merged_into") or row.get("deleted_at"):
            mobile.fail(401, "Гостевой доступ перенесён или недоступен")
    return payload


async def deletion_player(credentials: HTTPAuthorizationCredentials = Depends(dependencies.security)):
    """Allow an authenticated retry only for an already deleted identity.

    A lost DELETE response must not strand the device after sessions were revoked.
    These credentials still cannot enter gameplay, account, VPN or admin routes.
    """
    try:
        return await player(credentials)
    except HTTPException:
        if not credentials:
            mobile.fail(401, "Требуется подтверждённая сессия удаления")
        try:
            payload = guest_payload(credentials.credentials)
        except HTTPException:
            payload = dependencies.verify_jwt_token(credentials.credentials)
            if payload.get("role") != "user":
                mobile.fail(401, "Недействительный тип сессии удаления")
        db = dependencies.get_db()
        row = await db.brew_profiles.find_one({"_id": payload["sub"]})
        requested = await db.brew_deletions.find_one({"_id": payload["sub"]})
        if not row or not row.get("deleted_at") or not requested:
            mobile.fail(401, "Запрос удаления не подтверждён")
        return payload


def vpn_token(payload):
    expires=min(payload["exp"],int((mobile.now()+timedelta(hours=24)).timestamp()))
    claims={"sub":payload["sub"],"device":payload["device"],"role":"brew_vpn","scope":"vpn",
        "iss":"teavpn","aud":"teavpn-brew-vpn","iat":mobile.now(),"exp":expires}
    for key in ("mobile_sid","customer_identity_id"):
        if key in payload:claims[key]=payload[key]
    return {"token":jwt.encode(claims,dependencies.JWT_SECRET,algorithm="HS256"),"expires_at":expires}


async def vpn_player(credentials: HTTPAuthorizationCredentials = Depends(dependencies.security)):
    if not credentials:mobile.fail(401,"Требуется разрешение на VPN")
    try:
        payload=jwt.decode(credentials.credentials,dependencies.JWT_SECRET,algorithms=["HS256"],issuer="teavpn",audience="teavpn-brew-vpn",
            options={"require":["sub","device","role","scope","iat","exp"]})
        if payload["role"]!="brew_vpn" or payload["scope"]!="vpn":raise ValueError()
    except (jwt.InvalidTokenError,ValueError):
        mobile.fail(401,"Разрешение VPN истекло")
    db=dependencies.get_db()
    if payload["sub"].startswith("guest_"):
        row=await db.brew_profiles.find_one({"_id":payload["sub"]})
        if not row or row.get("merged_into") or row.get("deleted_at"):mobile.fail(401,"Гостевой доступ перенесён или недоступен")
        payload["role"]="brew_guest"
    else:
        payload["role"]="user"
        user=await canonical_customer(db,await db.users.find_one({"id":payload["sub"]}))
        if not user or user["id"]!=payload["sub"]:mobile.fail(401,"Аккаунт недоступен")
        if payload.get("customer_identity_id"):
            identity=await db.users.find_one({"id":payload["customer_identity_id"]})
            resolved=await canonical_customer(db,identity)
            if not resolved or resolved["id"]!=payload["sub"] or identity.get("canonical_user_id")!=payload["sub"]:
                mobile.fail(401,"Привязка аккаунта недоступна")
        await mobile.require_session(db,payload)
    return payload


async def create_customer(db, identity, session, **values):
    user = {"id": str(uuid.uuid4()), "identity_key": identity, "status": "active", "name": "TeaVPN",
        "trust_level": "newcomer", "balance": 0, "balance_minor": 0, "balance_currency": "USD",
        "subscription": {"status": "inactive", "devices_limit": 0}, "referral_code": uuid.uuid4().hex[:12].upper(),
        "created_at": mobile.now().isoformat(), "registration_source": "tea_brew", **values}
    await db.users.insert_one(user, session=session)
    return user


async def telegram_customer(db, telegram_id, session):
    # Only called after signed Telegram consent. A disabled identity is never replaced.
    original = await mobile.telegram_customer_identity(db, telegram_id, session=session)
    if original:
        return await canonical_customer(db, original, session=session)
    return await create_customer(db, "telegram:" + str(telegram_id), session, telegram_id=str(telegram_id))


async def email_start(db, body, address):
    await router_devices.rate_limit(db, "brew-otp-ip:" + address, 5)
    email = str(body.email).lower()
    await router_devices.rate_limit(db, "brew-otp-email:" + mobile.digest(email), 2)
    code = str(secrets.randbelow(1000000)).zfill(6)
    identity = "bea_" + secrets.token_urlsafe(18)
    expires = mobile.now() + timedelta(minutes=10)
    # Keyed digest: a database leak must not expose six-digit OTPs to offline enumeration.
    proof = hmac.new(dependencies.JWT_SECRET.encode(), (identity + ":" + code).encode(), hashlib.sha256).hexdigest()
    await db.brew_auth_requests.insert_one({"_id": identity, "email": email, "proof": proof, "attempts": 0,
        "status": "pending", "challenge": body.code_challenge, "device": body.model_dump(exclude={"email", "code_challenge"}),
        "expires_at": expires.isoformat(), "purge_at": expires})
    try:
        await send_code(email, code)
    except Exception:
        await db.brew_auth_requests.update_one({"_id": identity, "status": "pending"},
            {"$set": {"status": "delivery_failed"}, "$unset": {"proof": ""}})
        raise
    return {"request_id": identity, "expires_at": expires.isoformat()}


async def email_complete(db, body, address):
    await router_devices.rate_limit(db, "brew-otp-complete:" + address, 20)
    async def operation(session):
        row = await db.brew_auth_requests.find_one({"_id": body.request_id}, session=session)
        if (not row or row["status"] != "pending" or row["expires_at"] <= mobile.now().isoformat()
                or row["attempts"] >= 5 or not hmac.compare_digest(row["challenge"], mobile.challenge(body.code_verifier))):
            mobile.fail(401, "Код истёк или недействителен")
        await db.brew_auth_requests.update_one({"_id": row["_id"]}, {"$inc": {"attempts": 1}}, session=session)
        proof = hmac.new(dependencies.JWT_SECRET.encode(), (row["_id"] + ":" + body.code).encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(proof, row["proof"]):
            # Commit the failed attempt; raising inside the transaction would roll it back.
            return None
        identities = await db.users.find({"email": row["email"]}, session=session).limit(2).to_list(2)
        if len(identities) > 1:
            mobile.fail(409, "Email связан с несколькими аккаунтами. Обратитесь в поддержку.")
        user = await canonical_customer(db, identities[0], session=session) if identities else await create_customer(
            db, "email:" + row["email"], session, email=row["email"], email_verified=True)
        await db.brew_auth_requests.update_one({"_id": row["_id"]}, {"$set": {"status": "consumed"}, "$unset": {"proof": ""}}, session=session)
        return await mobile.new_session(db, user, row["device"], session)
    result = await transaction(db, operation)
    if result is None:
        mobile.fail(401, "Неверный код")
    return result


async def apple_start(db, body, address, owner=None):
    if not apple_configured():
        mobile.fail(503, "Вход через Apple пока не настроен")
    await router_devices.rate_limit(db, "brew-apple-ip:" + address, 10)
    identity = "baa_" + secrets.token_urlsafe(18)
    nonce = secrets.token_urlsafe(32)
    expires = mobile.now() + timedelta(minutes=10)
    await db.brew_auth_requests.insert_one({"_id": identity, "nonce": nonce, "challenge": body.code_challenge,
        "owner": owner, "status": "pending", "device": body.model_dump(exclude={"code_challenge"}),
        "expires_at": expires.isoformat(), "purge_at": expires})
    return {"request_id": identity, "nonce": nonce, "expires_at": expires.isoformat()}


def verify_apple(token, nonce):
    try:
        key = JWKS.get_signing_key_from_jwt(token)
        value = jwt.decode(token, key.key, algorithms=["RS256"], issuer="https://appleid.apple.com",
            audience=APPLE_CLIENT_ID, options={"require": ["iss", "aud", "sub", "iat", "exp", "nonce"]})
        if (value["nonce"] != nonce or value["aud"] != APPLE_CLIENT_ID or not isinstance(value["sub"], str)
                or not re.fullmatch(r"[A-Za-z0-9._-]{1,255}", value["sub"])):
            raise ValueError()
        return value
    except (jwt.PyJWTError, ValueError, KeyError, TypeError):
        pass
    mobile.fail(401, "Не удалось подтвердить Apple ID")


class AppleNoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def apple_client_secret():
    stamp = mobile.now()
    return jwt.encode({"iss": os.environ["TEAVPN_APPLE_TEAM_ID"], "iat": stamp,
        "exp": stamp + timedelta(minutes=5), "aud": "https://appleid.apple.com", "sub": APPLE_CLIENT_ID},
        apple_private_key(), algorithm="ES256", headers={"kid": os.environ["TEAVPN_APPLE_KEY_ID"]})


def apple_request(path, fields):
    try:
        if path not in {"token", "revoke"} or {"client_id", "client_secret"} & fields.keys():
            raise ValueError("Invalid Apple request")
        request = urllib.request.Request("https://appleid.apple.com/auth/" + path,
            data=urlencode({**fields, "client_id": APPLE_CLIENT_ID, "client_secret": apple_client_secret()}).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), AppleNoRedirect())
        with opener.open(request, timeout=10) as response:
            data = response.read(32769)
            if response.status != 200 or len(data) > 32768:
                raise ValueError("Invalid Apple response")
        result = json.loads(data) if data else {}
        if not isinstance(result, dict) or "error" in result:
            raise ValueError("Apple request rejected")
        return result
    except Exception:
        pass
    # Do not propagate provider errors, which may contain tokens or form data.
    raise RuntimeError("Apple request failed")


async def apple_complete(db, body, address, owner=None):
    await router_devices.rate_limit(db, "brew-apple-complete:" + address, 20)
    row = await db.brew_auth_requests.find_one({"_id": body.request_id})
    if (not row or row["status"] != "pending" or row["expires_at"] <= mobile.now().isoformat() or row.get("owner") != owner
            or not hmac.compare_digest(row["challenge"], mobile.challenge(body.code_verifier))):
        mobile.fail(401, "Запрос Apple истёк или использован")
    claims = await asyncio.to_thread(verify_apple, body.identity_token, row["nonce"])
    exchange = None
    try:
        exchange = await asyncio.to_thread(apple_request, "token", {"code": body.authorization_code, "grant_type": "authorization_code"})
    except Exception:
        pass
    if not isinstance(exchange, dict):
        mobile.fail(401, "Не удалось обменять код Apple. Начните вход заново.")
    exchanged = await asyncio.to_thread(verify_apple, exchange.get("id_token", ""), row["nonce"])
    if (exchanged["sub"] != claims["sub"] or not isinstance(exchange.get("refresh_token"), str)
            or not 1 <= len(exchange["refresh_token"]) <= 16384):
        mobile.fail(401, "Подтверждения Apple не совпадают")
    encrypted = cipher().encrypt(exchange["refresh_token"].encode()).decode()
    async def operation(session):
        current = await db.brew_auth_requests.find_one({"_id": row["_id"], "status": "pending"}, session=session)
        if not current or current["expires_at"] <= mobile.now().isoformat():
            mobile.fail(410, "Запрос уже использован")
        identities = await db.users.find({"apple_sub": claims["sub"]}, session=session).limit(2).to_list(2)
        if len(identities) > 1:
            mobile.fail(409, "Apple ID требует проверки поддержки")
        user = identities[0] if identities else None
        if owner:
            target = await db.users.find_one({"id": owner, "status": "active"}, session=session)
            if not target or (target.get("apple_sub") and target["apple_sub"] != claims["sub"]):
                mobile.fail(409, "К аккаунту уже привязан другой Apple ID")
            if user and (await canonical_customer(db, user, session=session))["id"] != owner:
                mobile.fail(409, "Apple ID уже связан с другим аккаунтом")
            if not user:
                await db.users.update_one({"id": owner, "status": "active"}, {"$set": {"apple_sub": claims["sub"], "apple_refresh_encrypted": encrypted}}, session=session)
                user = await db.users.find_one({"id": owner}, session=session)
        elif not user:
            email = claims.get("email") if claims.get("email_verified") in (True, "true") else None
            if email and await db.users.find_one({"email": email}, session=session):
                mobile.fail(409, "Войдите по email и привяжите Apple ID в аккаунте")
            user = await create_customer(db, "apple:" + claims["sub"], session, apple_sub=claims["sub"],
                apple_refresh_encrypted=encrypted, **({"email": email, "email_verified": True} if email else {}))
        if not user:
            mobile.fail(403, "Аккаунт недоступен")
        await db.users.update_one({"id": user["id"]}, {"$set": {"apple_refresh_encrypted": encrypted}}, session=session)
        await db.brew_auth_requests.update_one({"_id": row["_id"], "status": "pending"}, {"$set": {"status": "consumed"}}, session=session)
        return await mobile.new_session(db, user, row["device"], session)
    return await transaction(db, operation)


async def delete_account(db, payload, *, record_registry=True):
    """Immediate session/access revocation, queued Apple revocation and node reconciliation.

    Order/payment audit records are retained; personal login data is erased.
    A fresh login is required for this destructive user-initiated operation.
    """
    existing = await db.brew_profiles.find_one({"_id": payload["sub"]})
    already_deleted = bool(existing and existing.get("deleted_at") and await db.brew_deletions.find_one({"_id": payload["sub"]}))
    if not already_deleted and payload.get("role") != "brew_guest" and mobile.now().timestamp() - payload.get("iat", 0) > 600:
        mobile.fail(403, "Для удаления аккаунта войдите повторно и подтвердите удаление")
    async def operation(session):
        from services.customer_identity import customer_identity_ids
        owner = payload["sub"]
        ids = await customer_identity_ids(db, owner, session=session)
        # A merged guest is recorded in brew_profiles, not users. Its old
        # batches/tap sessions and device metadata still belong to this account.
        guests = await db.brew_profiles.find({"merged_into": {"$in": ids}}, session=session).to_list(None)
        ids = list(dict.fromkeys([*ids, *(row["_id"] for row in guests)]))
        from services.erasure_registry import configured_registry
        registry = configured_registry() if record_registry else None
        # An independently retained intent must precede destructive changes.
        # Registry failure aborts this DB transaction, without claiming success.
        registry_row, registry_digest = registry.record(ids) if registry else (None, None)
        profile = await db.brew_profiles.find_one({"_id": owner}, session=session)
        if profile and profile.get("deleted_at"):
            # Idempotent replay from the independent restore ledger.
            await db.brew_profiles.update_one({"_id": owner}, {"$inc": {"revision": 1}}, session=session)
        else:
            profile = await service.lock_player(db, owner, session)
        profile["deleted_at"] = mobile.now().isoformat()
        for identity in ids:
            user = await db.users.find_one({"id": identity}, session=session)
            if not user:
                continue
            if user.get("apple_refresh_encrypted"):
                await db.brew_identity_revocations.update_one({"_id": "apple:"+identity}, {"$setOnInsert": {
                    "refresh_encrypted": user["apple_refresh_encrypted"], "status": "pending", "created_at": mobile.now().isoformat()}}, upsert=True, session=session)
            await db.users.update_one({"id": identity}, {"$set": {"status": "deleted", "name": "Deleted account",
                "identity_key": "deleted:"+mobile.digest(user.get("identity_key", identity)), "deleted_at": mobile.now().isoformat()},
                "$unset": {k: "" for k in ("email", "phone", "password_hash", "first_name", "last_name", "full_name", "username",
                    "telegram_username", "telegram_id", "apple_sub", "apple_refresh_encrypted", "google_sub", "google_email", "referral_code")}}, session=session)
        await db.mobile_sessions.update_many({"user_id": {"$in": ids}}, {"$set": {"status": "revoked"},
            "$unset": {"sid_hash": "", "installation_key": ""}}, session=session)
        clients = await db.xray_clients.find({"user_id": {"$in": ids}}, session=session).to_list(None)
        job_id = "brew-account-delete:"+owner
        if clients:
            await db.xray_clients.update_many({"user_id": {"$in": ids}}, {"$set": {"status": "disabled", "admin_pending_job_id": job_id}}, session=session)
            await db.certificates.update_many({"user_id": {"$in": ids}}, {"$set": {"status": "disabled"}}, session=session)
            await db.admin_jobs.update_one({"_id": job_id}, {"$setOnInsert": {"kind": "vpn_sync", "subscription_id": owner,
                "client_ids": [c["id"] for c in clients], "status": "pending", "created_at": mobile.now().isoformat(),
                "next_at": mobile.now().isoformat(), "attempts": 0, "actor_id": owner}}, upsert=True, session=session)
        await db.xhub_subscriptions.update_many({"user_id": {"$in": ids}}, {"$set": {"cancel_requested": True,
            "live": False, "cancel_requested_at": mobile.now().isoformat(), "next_check_at": mobile.now().isoformat()}}, session=session)
        await db.brew_leases.update_many({"owner": {"$in": ids}, "status": {"$in": ["pending", "ready", "active"]}}, {"$set": {"status": "closing"}}, session=session)
        profile["nickname"] = "Tea_deleted_"+mobile.digest(owner)[:8]
        profile["moderation"] = "disqualified"
        profile["marketing_notifications"] = False
        if profile["balance"]:
            await service.ledger(db, owner, "deleted:"+owner, "account_deleted", -profile["balance"], session)
        profile.update(balance=0,streak=0,best_streak=0,cups=["TEA BASIC"],badges=[],selected_cup="TEA BASIC")
        aliases = await db.brew_profiles.find({"_id": {"$in": [identity for identity in ids if identity != owner]}}, session=session).to_list(None)
        participants = [row.get("public_id", mobile.digest(row["_id"])[:12]) for row in [profile, *aliases]]
        seasons=await db.brew_seasons.find({"winners.participant": {"$in": participants}},session=session).to_list(None)
        for season in seasons:
            winners=[{**entry,"nickname":"Удалённый участник"} if entry.get("participant") in participants else entry for entry in season["winners"]]
            await db.brew_seasons.update_one({"_id":season["_id"]},{"$set":{"winners":winners},"$inc":{"revision":1}},session=session)
        await db.brew_lots.update_many({"owner": {"$in": ids}}, {"$set": {"remaining": 0}}, session=session)
        # Erase granular play/activity and encrypted delivery contact rather than
        # leaving them linked to the account tombstone indefinitely. Balance
        # ledger and required settlement/audit records are separate inventories.
        for collection in ("brew_events", "brew_batches", "brew_tap_sessions", "brew_days",
                           "brew_risks", "brew_notifications", "brew_awards"):
            await db[collection].delete_many({"owner": {"$in": ids}}, session=session)
        await db.brew_prize_claims.update_many({"owner": {"$in": ids}},
            {"$unset": {"contact_encrypted": "", "tracking_encrypted": ""}}, session=session)
        profile.update(devices=[], recent_taps=[], tap_intervals=[], risk=0)
        profile.pop("signup_network", None)
        await db.brew_profiles.update_one({"_id": owner}, {"$unset": {"signup_network": ""}}, session=session)
        await service.persist(db, profile, session)
        for alias in aliases:
            if alias.get("balance"):
                await service.ledger(db, alias["_id"], "deleted:"+alias["_id"], "account_deleted", -alias["balance"], session)
            await db.brew_profiles.update_one({"_id": alias["_id"]}, {"$set": {
                "nickname": "Tea_deleted_"+mobile.digest(alias["_id"])[:8], "moderation": "disqualified",
                "marketing_notifications": False, "balance": 0, "streak": 0, "best_streak": 0,
                "cups": ["TEA BASIC"], "badges": [], "selected_cup": "TEA BASIC",
                "devices": [], "recent_taps": [], "tap_intervals": [], "risk": 0},
                "$unset": {"signup_network": ""}, "$inc": {"revision": 1}}, session=session)
        await db.brew_scores.update_many({"owner": {"$in": ids}}, {"$set": {"status": "disqualified"}}, session=session)
        await db.brew_deletions.update_one({"_id": owner}, {"$setOnInsert": {"status": "requested", "created_at": mobile.now().isoformat()}}, upsert=True, session=session)
        if registry_digest:
            await db.privacy_restore_gate.update_one({"_id": "current"}, {"$set": {
                "ledger_sha256": registry_digest, "checked_at": mobile.now().isoformat()}}, upsert=True, session=session)
        return {"deleted": True, "request_id": registry_row["signature"][:24] if registry_row else None,
                "status": "access_revoked_partial_erasure", "completion_deadline": None,
                "residual_categories": ["historical_network_records", "accounting_access_records", "backups"],
                "restore_registry_recorded": bool(registry_row)}
    return await transaction(db, operation)


async def revoke_pending(db):
    rows = await db.brew_identity_revocations.find({"status": "pending"}).limit(20).to_list(20)
    for row in rows:
        try:
            refresh = cipher().decrypt(row["refresh_encrypted"].encode()).decode()
            await asyncio.to_thread(apple_request, "revoke", {"token": refresh, "token_type_hint": "refresh_token"})
        except Exception:
            continue
        await db.brew_identity_revocations.update_one({"_id": row["_id"]}, {"$set": {"status": "revoked", "revoked_at": mobile.now().isoformat()},
            "$unset": {"refresh_encrypted": ""}})
