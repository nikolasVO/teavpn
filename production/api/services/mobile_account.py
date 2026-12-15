"""Native customer sessions, owner data and PKCE-bound Telegram handoff.

No registration, purchases or VPN grants are created here. Telegram identifies
an existing user by signed numeric ID. Public browser URLs contain only a
request identifier; polling needs both a private device code and PKCE verifier.
An explicit administrator handoff is a separate purpose. Its authority comes
only from an active admins record, never from a customer account or client role.
"""
import asyncio
import base64
import copy
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional
from urllib.parse import parse_qsl, urlsplit

import bcrypt
import jwt
from pydantic import BaseModel, ConfigDict, Field, field_validator

from core import dependencies
from core.security import verify_webapp
from services.billing import transaction
from services.customer_identity import canonical_customer, customer_identity_ids, find_telegram_customer, telegram_customer_identity
from services import router_devices
from services.subscriptions import eligible, build_config

AUTH_SECONDS = 600
SESSION_SECONDS = 86400
POLL_SECONDS = 3
_bot_cache = None


def now():
    return datetime.now(timezone.utc)


def fail(status, message):
    from fastapi import HTTPException
    raise HTTPException(status, message, headers={"Cache-Control": "no-store", "Pragma": "no-cache"})


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def challenge(verifier):
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class DeviceInfo(StrictBody):
    device_name: str = Field(default="TeaVPN Android", min_length=1, max_length=96)
    platform: Literal["android", "ios"] = "android"
    installation_id: str = Field(min_length=36, max_length=36)

    @field_validator("installation_id")
    @classmethod
    def installation(cls, value):
        return str(uuid.UUID(value))

    @field_validator("device_name")
    @classmethod
    def name(cls, value):
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError("Invalid device name")
        return value.strip() or "TeaVPN"


class EmailLogin(DeviceInfo):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class TelegramStart(DeviceInfo):
    platform: Literal["android", "ios", "web"] = "android"
    purpose: Literal["user", "admin"] = "user"
    code_challenge: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    allow_registration: bool = False


class TelegramPoll(StrictBody):
    request_id: str = Field(pattern=r"^mra_[A-Za-z0-9_-]{24}$")
    device_code: str = Field(pattern=r"^mdd_[A-Za-z0-9_-]{43}$")
    code_verifier: str = Field(pattern=r"^[A-Za-z0-9._~-]{43,128}$")


class TelegramConfirm(StrictBody):
    request_id: str = Field(pattern=r"^mra_[A-Za-z0-9_-]{24}$")
    init_data: str = Field(min_length=1, max_length=16384)
    user_code: str = Field(pattern=r"^[A-F0-9]{4}-[A-F0-9]{4}$")
    consent: Literal[True]


class VPNConfig(StrictBody):
    profile_id: Optional[str] = Field(default=None, max_length=96, pattern=r"^[A-Za-z0-9_-]+$")
    country: str = Field(pattern=r"^[A-Z]{2}$")
    client_version: Optional[int] = Field(default=None, ge=1)
    capabilities: list[str] = Field(default_factory=list, max_length=16)


class DeviceHeartbeat(StrictBody):
    vpn_connected: Optional[bool] = None
    policy_application: Optional[dict] = None


async def ensure_indexes(db):
    await db.mobile_sessions.create_index("id", unique=True)
    await db.mobile_sessions.create_index("sid_hash", unique=True, sparse=True)
    await db.mobile_sessions.create_index("installation_key", unique=True, sparse=True)
    await db.mobile_sessions.create_index([("user_id", 1), ("status", 1)])
    await db.mobile_sessions.create_index("purge_at", expireAfterSeconds=0)
    await db.mobile_auth_requests.create_index("purge_at", expireAfterSeconds=0)
    await db.mobile_sessions.create_index("installation_hash")


def user_public(user):
    name = user.get("full_name") or user.get("name") or " ".join(str(user.get(k) or "") for k in ("first_name", "last_name")).strip()
    return {"id": user["id"], "email": user.get("email") or None, "username": user.get("username") or user.get("telegram_username") or None,
            "name": str(name or user.get("username") or "TeaVPN")[:160]}


async def validate_session(db, payload):
    sid = payload.get("mobile_sid")
    if payload.get("role") != "user" or not isinstance(sid, str) or not re.fullmatch(r"mbs_[A-Za-z0-9_-]{43}", sid):
        fail(401, "Войдите в аккаунт снова")
    record = await db.mobile_sessions.find_one({"sid_hash": digest(sid), "user_id": payload["sub"], "status": "active",
        "expires_at": {"$gt": now().isoformat()}})
    if (not record or record.get("customer_identity_id", payload["sub"])
            != payload.get("customer_identity_id", payload["sub"])):
        fail(401, "Сессия устройства отозвана или истекла")
    return record


async def require_session(db, payload):
    if not payload.get("mobile_sid"):
        fail(401, "Для VPN телефона войдите в аккаунт повторно")
    return await validate_session(db, payload)


async def new_session(db, user, info, session):
    identity_id = user["id"]
    current = await canonical_customer(db, await db.users.find_one({"id": identity_id, "status": "active"}, session=session), session=session)
    if not current:
        fail(403, "Аккаунт недоступен")
    if identity_id != current["id"]:
        changed = await db.users.update_one({"id": identity_id, "status": "active", "canonical_user_id": current["id"]},
            {"$inc": {"mobile_auth_generation": 1}}, session=session)
        if not changed.matched_count:
            fail(403, "Аккаунт недоступен")
    user = current
    changed = await db.users.update_one({"id": user["id"], "status": "active"}, {"$inc": {"mobile_auth_generation": 1}}, session=session)
    if not changed.matched_count:
        fail(403, "Аккаунт недоступен")
    installation_key = digest(user["id"] + ":" + info["installation_id"])
    installation_keys = [digest(identity + ":" + info["installation_id"])
                         for identity in await customer_identity_ids(db, user["id"], session=session)]
    await db.mobile_sessions.update_many({"user_id": user["id"], "installation_key": {"$in": installation_keys}},
        {"$set": {"status": "revoked", "revoked_at": now().isoformat()}, "$unset": {"installation_key": "", "sid_hash": ""}}, session=session)
    sid = "mbs_" + secrets.token_urlsafe(32)
    expires = now() + timedelta(seconds=SESSION_SECONDS)
    device_id = str(uuid.uuid4())
    await db.mobile_sessions.insert_one({"id": device_id, "sid_hash": digest(sid), "user_id": user["id"], "installation_key": installation_key,
        "installation_hash": digest(info["installation_id"]),
        "customer_identity_id": identity_id,
        "name": info["device_name"], "platform": info["platform"], "status": "active", "created_at": now().isoformat(),
        "last_seen_at": now().isoformat(), "expires_at": expires.isoformat(), "purge_at": expires + timedelta(days=7)}, session=session)
    identity_claim = {"customer_identity_id": identity_id} if identity_id != user["id"] else {}
    token = jwt.encode({"sub": user["id"], "role": "user", "mobile_sid": sid, **identity_claim, "iss": "teavpn", "aud": "teavpn-clients",
        "iat": now(), "exp": expires}, dependencies.JWT_SECRET, algorithm="HS256")
    return {"token": token, "user": user_public(current), "device_id": device_id, "expires_at": expires.isoformat()}


async def email_login(db, data, address):
    body = EmailLogin.model_validate(data)
    await router_devices.rate_limit(db, "native-email-ip:" + address, 20)
    email = body.email.strip().lower()
    await router_devices.rate_limit(db, "native-email:" + digest(email), 20)
    user = await db.users.find_one({"email": email})
    valid = False
    if user and user.get("status", "active") == "active" and len(body.password.encode()) <= 72:
        try:
            valid = await asyncio.to_thread(bcrypt.checkpw, body.password.encode(), str(user.get("password_hash", "")).encode())
        except (ValueError, TypeError):
            pass
    if not valid:
        fail(401, "Неверный email или пароль")
    return await transaction(db, lambda session: new_session(db, user, body.model_dump(), session))


def _bot_token():
    return os.environ.get("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN", "")


async def bot_call(method, payload):
    """Fixed Telegram methods, no URL/token/body logging even on HTTP errors."""
    if method not in {"getMe", "sendMessage", "editMessageText", "answerCallbackQuery"} or not _bot_token():
        fail(503, "Вход Telegram временно недоступен")
    token = _bot_token()
    def fetch():
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        request = urllib.request.Request("https://api.telegram.org/bot" + token + "/" + method,
            data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}, method="POST")
        with opener.open(request, timeout=8) as response:
            value = json.loads(response.read(65536))
        if not isinstance(value, dict) or value.get("ok") is not True:
            raise ValueError()
        return value.get("result")
    try:
        return await asyncio.to_thread(fetch)
    except Exception:
        pass
    # Leave the exception context before raising: urllib errors can contain a
    # credential-bearing URL, which must not escape even in an outer traceback.
    fail(503, "Telegram временно недоступен; попробуйте ещё раз")


async def bot_metadata():
    global _bot_cache
    token = _bot_token()
    if not token:
        fail(503, "Вход Telegram временно недоступен")
    key = digest(token)
    if _bot_cache and _bot_cache[0] == key and _bot_cache[1] > time.time():
        return dict(_bot_cache[2])
    result = await bot_call("getMe", {})
    if (not isinstance(result, dict) or type(result.get("id")) is not int or result["id"] <= 0
            or result.get("is_bot") is not True or not re.fullmatch(r"[A-Za-z0-9_]{5,32}", result.get("username", ""))):
        fail(503, "Не удалось подтвердить бота Telegram")
    configured = (os.environ.get("TEAVPN_MOBILE_TELEGRAM_BOT_USERNAME") or os.environ.get("TELEGRAM_BOT_USERNAME", "")).lstrip("@")
    if configured and configured.casefold() != result["username"].casefold():
        fail(503, "Настройка бота Telegram не совпадает")
    metadata = {"id": result["id"], "username": result["username"], "has_main_web_app": result.get("has_main_web_app") is True}
    _bot_cache = (key, time.time() + 3600, metadata)
    return dict(metadata)


async def bot_username():
    return (await bot_metadata())["username"]


async def telegram_start(db, data, address):
    body = TelegramStart.model_validate(data)
    await router_devices.rate_limit(db, "native-start:" + address, 10)
    bot = await bot_metadata()
    # Administrator consent always happens in the authenticated private bot
    # chat, with an explicit description of administrator access.
    flow = "webapp" if bot["has_main_web_app"] and body.purpose == "user" else "bot"
    request_id = "mra_" + secrets.token_urlsafe(18)
    device_code = "mdd_" + secrets.token_urlsafe(32)
    code = secrets.token_hex(4).upper()
    expires = now() + timedelta(seconds=AUTH_SECONDS)
    await db.mobile_auth_requests.insert_one({"_id": request_id, "code_hash": digest(device_code),
        "challenge": body.code_challenge, "bot_username": bot["username"], "bot_id": bot["id"], "auth_flow": flow,
        "purpose": body.purpose, "allow_registration": body.allow_registration and body.purpose == "user",
        "device": {k: v for k, v in body.model_dump().items() if k not in {"code_challenge", "purpose", "allow_registration"}},
        "user_code": code[:4] + "-" + code[4:], "status": "pending", "created_at": now().isoformat(),
        "expires_at": expires.isoformat(), "purge_at": expires + timedelta(hours=1)})
    return {"request_id": request_id, "device_code": device_code, "user_code": code[:4] + "-" + code[4:],
        "verification_url": router_devices.site_url() + "/api/mobile/v1/auth/telegram/open/" + request_id,
        "expires_at": expires.isoformat(), "interval": POLL_SECONDS, "auth_flow": flow, "purpose": body.purpose}


async def telegram_request(db, request_id):
    if not re.fullmatch(r"mra_[A-Za-z0-9_-]{24}", request_id):
        fail(404, "Запрос не найден")
    row = await db.mobile_auth_requests.find_one({"_id": request_id, "expires_at": {"$gt": now().isoformat()}})
    if not row or row["status"] in {"consumed", "denied"}:
        fail(410, "Запрос входа истёк или использован")
    return {"request_id": request_id, "user_code": row["user_code"], "device_name": row["device"]["device_name"],
        "platform": row["device"]["platform"], "expires_at": row["expires_at"], "status": row["status"],
        "purpose": row.get("purpose", "user")}


async def telegram_open(db, request_id):
    await telegram_request(db, request_id)
    row = await db.mobile_auth_requests.find_one({"_id": request_id})
    username = row.get("bot_username", "")
    if not re.fullmatch(r"[A-Za-z0-9_]{5,32}", username):
        fail(503, "Вход Telegram временно недоступен")
    parameter = "start" if row.get("auth_flow") == "bot" else "startapp"
    return "https://t.me/" + username + "?" + parameter + "=mobile_" + request_id


async def telegram_confirm(db, data, address):
    body = TelegramConfirm.model_validate(data)
    await router_devices.rate_limit(db, "native-confirm:" + address, 30)
    verified = verify_webapp(body.init_data, bot_token=_bot_token(), now=now().timestamp())
    if not verified:
        fail(401, "Требуется подписанный вход Telegram")
    values = dict(parse_qsl(body.init_data, strict_parsing=True))
    if values.get("start_param") != "mobile_" + body.request_id:
        fail(403, "Telegram открыл другой запрос входа")
    async def operation(session):
        row = await db.mobile_auth_requests.find_one({"_id": body.request_id, "expires_at": {"$gt": now().isoformat()}}, session=session)
        if not row or row["status"] in {"consumed", "denied"}:
            fail(410, "Запрос входа истёк или использован")
        if row.get("auth_flow", "webapp") != "webapp" or row.get("purpose", "user") != "user":
            fail(403, "Подтвердите этот вход кнопкой в чате бота")
        if body.user_code != row["user_code"] or int(values["auth_date"]) < int(datetime.fromisoformat(row["created_at"]).timestamp()) - 30:
            fail(403, "Код подтверждения не совпадает")
        user = await find_telegram_customer(db, verified["id"], session=session)
        if not user and row.get("allow_registration"):
            from services.tea_brew.auth import telegram_customer
            user = await telegram_customer(db, verified["id"], session)
        if not user:
            fail(403, "Аккаунт Telegram не найден. Сначала войдите в существующий аккаунт сервиса или зарегистрируйтесь по приглашению.")
        if row["status"] == "approved":
            if (row.get("approved_user_id") != user["id"]
                    or (row.get("approved_tg_id") is not None and row["approved_tg_id"] != verified["id"])):
                fail(409, "Вход уже подтверждён другим аккаунтом")
            return {"confirmed": True}
        changed = await db.mobile_auth_requests.update_one({"_id": body.request_id, "status": "pending"},
            {"$set": {"status": "approved", "approved_user_id": user["id"], "approved_tg_id": verified["id"], "approved_at": now().isoformat()}}, session=session)
        if not changed.modified_count:
            fail(409, "Состояние входа изменилось")
        return {"confirmed": True}
    return await transaction(db, operation)


def valid_webhook_secret(value):
    expected = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
    return bool(expected and isinstance(value, str) and len(value) <= 256
                and hmac.compare_digest(expected.encode(), value.encode()))


def private_sender(message, sender=None):
    """Telegram bot updates are authoritative only after webhook authentication."""
    if not isinstance(message, dict):
        return None
    sender = sender if sender is not None else message.get("from")
    chat = message.get("chat")
    if (not isinstance(sender, dict) or not isinstance(chat, dict) or chat.get("type") != "private"
            or type(sender.get("id")) is not int or not 0 < sender["id"] < 2**52
            or type(chat.get("id")) is not int or chat["id"] != sender["id"]
            or sender.get("is_bot") is not False):
        return None
    return sender["id"]


async def telegram_admin(db, telegram_id, *, admin_id=None, role=None, session=None):
    """Resolve a signed numeric Telegram identity in the administrator realm.

    Ambiguous bindings fail closed. Names and users.role have no authority here.
    The role is pinned between offer, approval and exchange so a changed grant
    requires a fresh administrator consent instead of silently changing it.
    """
    query = {"telegram_id": str(telegram_id), "status": "active", "role": {"$in": ["superadmin", "support"]}}
    rows = await db.admins.find(query, session=session).limit(2).to_list(2)
    if len(rows) != 1:
        return None
    admin = rows[0]
    if (admin_id is not None and admin["id"] != admin_id) or (role is not None and admin["role"] != role):
        return None
    return admin


async def new_admin_session(db, admin, telegram_id, session):
    """Issue the same bounded admin JWT used by password-based admin login.

    Updating the grant document makes concurrent revocation/role changes
    conflict with this transaction. Every later admin request rechecks it via
    get_admin_user; no customer mobile session is created or elevated.
    """
    query = {"id": admin["id"], "telegram_id": str(telegram_id), "status": "active", "role": admin["role"]}
    changed = await db.admins.update_one(query, {"$inc": {"telegram_auth_generation": 1},
        "$set": {"last_telegram_login_at": now().isoformat()}}, session=session)
    if not changed.matched_count:
        fail(403, "Права администратора изменились. Начните вход заново.")
    expires = now() + timedelta(seconds=SESSION_SECONDS)
    token = jwt.encode({"sub": admin["id"], "role": admin["role"], "iss": "teavpn", "aud": "teavpn-clients",
        "iat": now(), "exp": expires, "admin_version": admin.get('session_version', 0)}, dependencies.JWT_SECRET, algorithm="HS256")
    return {"token": token, "admin": {"id": admin["id"], "username": admin.get("username", ""), "role": admin["role"]},
        "expires_at": expires.isoformat()}


async def bot_offer(db, update):
    message = update.get("message", {})
    text = message.get("text", "")
    match = re.fullmatch(r"/start(?:@([A-Za-z0-9_]{5,32}))? mobile_(mra_[A-Za-z0-9_-]{24})", text)
    sender = private_sender(message)
    if not match or not sender or type(message.get("message_id")) is not int or type(message.get("date")) is not int:
        return
    await router_devices.rate_limit(db, "native-bot-start:" + str(sender), 10)
    request_id = match[2]
    async def operation(session):
        row = await db.mobile_auth_requests.find_one({"_id": request_id}, session=session)
        if (not row or row.get("auth_flow") != "bot" or row["status"] != "pending" or row["expires_at"] <= now().isoformat()
                or (match[1] and match[1].casefold() != row["bot_username"].casefold())
                or message["date"] < int(datetime.fromisoformat(row["created_at"]).timestamp()) - 30
                or message["date"] > int(now().timestamp()) + 30):
            return None
        purpose = row.get("purpose", "user")
        if purpose == "admin":
            principal = await telegram_admin(db, sender, session=session)
            if not principal:
                return {"chat_id": sender, "text": "Этот Telegram не связан с действующей учётной записью администратора TeaVPN. Обратитесь к владельцу сервиса."}
            identity = {"offered_admin_id": principal["id"], "offered_admin_role": principal["role"]}
        elif purpose == "user":
            from fastapi import HTTPException
            try:
                principal = await find_telegram_customer(db, sender, session=session)
            except HTTPException:
                principal = None
            if not principal and row.get("allow_registration"):
                # Account creation waits for the explicit consent callback.
                original = await telegram_customer_identity(db, sender, session=session)
                if original is None:
                    principal = {"id": None}
            if not principal:
                return {"chat_id": sender, "text": "Этот Telegram пока не связан с действующим аккаунтом TeaVPN. Войдите по email либо воспользуйтесь существующим приглашением сервиса."}
            identity = {"offered_user_id": principal["id"]}
        else:
            return None
        if row.get("offered_tg_id") and row["offered_tg_id"] != sender:
            return None
        if row.get("offer_state") == "sent":
            return None
        started = router_devices.timestamp(row.get("offer_started_at"))
        if row.get("offer_state") == "sending" and started and started > now() - timedelta(seconds=30):
            return None
        nonce = secrets.token_urlsafe(18)
        await db.mobile_auth_requests.update_one({"_id": request_id, "status": "pending"}, {"$set": {
            "offered_tg_id": sender, "offered_chat_id": sender, **identity,
            "offer_nonce_hash": digest(nonce), "offer_state": "sending", "offer_started_at": now().isoformat()},
            "$unset": {"offer_message_id": ""}}, session=session)
        name = row["device"]["device_name"]
        consent = ("Вход в панель администратора TeaVPN на «" + name + "».\n\nКод: " + row["user_code"]
            + "\n\nСравните код с кодом в открытой вами панели администратора. Подтверждайте только запрос, который вы начали сами. Нажатие «Подтвердить» предоставит этому браузеру административный доступ к сервису согласно вашим правам (" + principal["role"] + ")."
            if purpose == "admin" else "Вход в TeaVPN на «" + name + "».\n\nКод: " + row["user_code"] + "\n\nСравните код с кодом в приложении TeaVPN. Подтверждайте только запрос, который вы начали сами. Нажатие «Подтвердить» разрешит этому приложению вход в ваш аккаунт.")
        if purpose == "user" and principal["id"] is None:
            consent += "\nБудет создан аккаунт TeaVPN для сохранения вашего прогресса."
        return {"chat_id": sender, "request_id": request_id, "nonce": nonce, "text": consent,
            "reply_markup": {"inline_keyboard": [[
                {"text": "Подтвердить вход", "callback_data": "ma:" + request_id + ":" + nonce},
                {"text": "Отклонить", "callback_data": "mr:" + request_id + ":" + nonce}]]}}
    offer = await transaction(db, operation)
    if not offer:
        return
    payload = {key: value for key, value in offer.items() if key in {"chat_id", "text", "reply_markup"}}
    try:
        sent = await bot_call("sendMessage", payload)
        if not offer.get("request_id"):
            return
        if (not isinstance(sent, dict) or type(sent.get("message_id")) is not int
                or not isinstance(sent.get("chat"), dict) or sent["chat"].get("id") != sender):
            fail(503, "Не удалось подтвердить доставку сообщения Telegram")
        await db.mobile_auth_requests.update_one({"_id": request_id, "status": "pending", "offer_nonce_hash": digest(offer["nonce"])},
            {"$set": {"offer_message_id": sent["message_id"], "offer_state": "sent"}})
    except Exception:
        if offer.get("request_id"):
            await db.mobile_auth_requests.update_one({"_id": request_id, "status": "pending", "offer_nonce_hash": digest(offer["nonce"])},
                {"$set": {"offer_state": "failed"}})
        raise


async def bot_callback(db, callback):
    data = callback.get("data", "")
    match = re.fullmatch(r"(ma|mr):(mra_[A-Za-z0-9_-]{24}):([A-Za-z0-9_-]{24})", data)
    message = callback.get("message")
    sender = private_sender(message, callback.get("from"))
    callback_id = callback.get("id")
    if not match or not sender or not isinstance(callback_id, str) or not 1 <= len(callback_id) <= 128:
        return
    await router_devices.rate_limit(db, "native-bot-callback:" + str(sender), 60)
    async def operation(session):
        row = await db.mobile_auth_requests.find_one({"_id": match[2]}, session=session)
        bot = message.get("from", {})
        if (not row or row.get("auth_flow") != "bot" or row.get("offered_tg_id") != sender
                or row.get("offered_chat_id") != sender or type(message.get("message_id")) is not int
                or row.get("offer_message_id") != message["message_id"] or not isinstance(bot, dict)
                or bot.get("is_bot") is not True or bot.get("id") != row.get("bot_id")
                or not hmac.compare_digest(row.get("offer_nonce_hash", ""), digest(match[3]))):
            return {"text": "Этот запрос входа недоступен"}
        if row["expires_at"] <= now().isoformat() or row["status"] == "consumed":
            return {"text": "Запрос истёк или уже использован"}
        if row["status"] in {"approved", "denied"}:
            return {"text": "Вход уже подтверждён" if row["status"] == "approved" else "Вход отклонён"}
        purpose = row.get("purpose", "user")
        if purpose == "admin":
            principal = await telegram_admin(db, sender, admin_id=row.get("offered_admin_id"),
                role=row.get("offered_admin_role"), session=session)
            if not principal or not row.get("offered_admin_id") or not row.get("offered_admin_role"):
                return {"text": "Права администратора изменились. Начните вход заново."}
            identity = {"approved_admin_id": principal["id"], "approved_admin_role": principal["role"]}
        elif purpose == "user":
            from fastapi import HTTPException
            try:
                principal = await find_telegram_customer(db, sender, session=session)
            except HTTPException:
                principal = None
            if not principal and row.get("allow_registration") and row.get("offered_user_id") is None:
                if match[1] == "ma":
                    from services.tea_brew.auth import telegram_customer
                    principal = await telegram_customer(db, sender, session)
                else:
                    principal = {"id": None}
            if not principal or (row.get("offered_user_id") is not None and principal["id"] != row.get("offered_user_id")):
                return {"text": "Аккаунт недоступен"}
            identity = {"approved_user_id": principal["id"]}
        else:
            return {"text": "Этот запрос входа недоступен"}
        approve = match[1] == "ma"
        updates = {"$set": {"status": "approved" if approve else "denied",
            **identity, "approved_at" if approve else "denied_at": now().isoformat()}}
        if not approve:
            updates["$unset"] = {"code_hash": ""}
        changed = await db.mobile_auth_requests.update_one({"_id": row["_id"], "status": "pending"}, updates, session=session)
        if not changed.modified_count:
            return {"text": "Состояние запроса изменилось"}
        return {"text": ("Вход администратора подтверждён. Вернитесь в панель TeaVPN." if purpose == "admin"
                         else "Вход подтверждён. Вернитесь в приложение TeaVPN.") if approve else "Вход отклонён.",
                "edit": True, "chat_id": sender, "message_id": message["message_id"]}
    result = await transaction(db, operation)
    await bot_call("answerCallbackQuery", {"callback_query_id": callback_id, "text": result["text"]})
    if result.get("edit"):
        await bot_call("editMessageText", {"chat_id": result["chat_id"], "message_id": result["message_id"],
            "text": result["text"], "reply_markup": {"inline_keyboard": []}})


async def bot_help(db, message):
    """Open the scoped bot's Mini App without enabling legacy bot jobs."""
    sender = private_sender(message)
    if (not sender or not isinstance(message.get("text"), str)
            or type(message.get("message_id")) is not int or message["message_id"] <= 0
            or type(message.get("date")) is not int):
        return
    text = message["text"]
    if not text.strip():
        return
    command = None
    if text.startswith("/"):
        match = re.fullmatch(r"/([a-z][a-z0-9_]*)(?:@([A-Za-z0-9_]{5,32}))?(?:[ \t]+([^\r\n]+))?", text)
        if not match:
            return
        bot = await bot_metadata()
        if match[2] and match[2].casefold() != bot["username"].casefold():
            return
        command = match[1]
        # Native consent links, including unknown or expired ones, must never
        # fall through to the storefront or create account/access records.
        if command == "start" and (match[3] or "").startswith("mobile_"):
            return
    if command == "help":
        reply = ("TeaVPN — VPN и роутеры в Mini App.\n\n"
                 "Для входа в приложение нажмите «Войти через Telegram». "
                 "Перейдите в бота по ссылке из приложения, сравните код и подтвердите свой запрос входа. "
                 "Затем вернитесь в приложение.\n\n"
                 "Если Telegram ещё не связан с аккаунтом, войдите в приложение по email.\n\n"
                 "Магазин, подписки и поддержка доступны по кнопкам ниже.")
    elif command == "paysupport":
        reply = ("Помощь с оплатой TeaVPN: откройте «Поддержка» по кнопке ниже. "
                 "Укажите номер заказа и опишите вопрос.")
    else:
        reply = ("Добро пожаловать в TeaVPN!\n\n"
                 "Выберите VPN или роутер в магазине, откройте свои подписки или обратитесь в поддержку. "
                 "Всё доступно в Mini App по кнопкам ниже.")
    await router_devices.rate_limit(db, "native-bot-help:" + str(sender), 10)
    site = router_devices.site_url()
    menu = {"inline_keyboard": [
        [{"text": "Магазин VPN и роутеров", "web_app": {"url": site + "/tg/shop"}}],
        [{"text": "Мои подписки", "web_app": {"url": site + "/tg/subscriptions"}}],
        [{"text": "Поддержка", "web_app": {"url": site + "/tg/support"}}],
    ]}
    if command in {"widget", "shop", "start"}:
        from services import telegram_widgets
        if await telegram_widgets.send_storefront(sender, menu):
            return
        if command == "widget":
            reply = ("HTML Widgets пока недоступны. "
                     "Откройте магазин TeaVPN в Mini App по кнопке ниже.")
    await bot_call("sendMessage", {
        "chat_id": sender,
        "text": reply,
        "reply_markup": menu,
    })


async def telegram_webhook(db, update):
    if not isinstance(update, dict) or type(update.get("update_id")) is not int or update["update_id"] < 0:
        fail(400, "Некорректное обновление Telegram")
    from services.commerce_telegram import handle_update
    if await handle_update(db, update):
        return {"ok": True}
    message = update.get("message")
    callback = update.get("callback_query")
    if isinstance(message, dict) and isinstance(message.get("text"), str) and re.match(r"^/start(?:@[A-Za-z0-9_]+)?\s+mobile_", message["text"]):
        await bot_offer(db, update)
    elif isinstance(callback, dict) and isinstance(callback.get("data"), str) and callback["data"].startswith(("ma:", "mr:")):
        await bot_callback(db, callback)
    else:
        # A separate mobile-only key must not enable legacy notifications or
        # legacy bot replies. Delegate only when that legacy bot is configured
        # with the same identity receiving this webhook.
        legacy_token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        if legacy_token and hmac.compare_digest(legacy_token, _bot_token()):
            try:
                from telegram_bot import process_webhook
            except ImportError:
                pass
            else:
                await process_webhook(update, db)
        elif os.environ.get("TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN"):
            await bot_help(db, message)
    return {"ok": True}


async def telegram_poll(db, data, address):
    body = TelegramPoll.model_validate(data)
    await router_devices.rate_limit(db, "native-poll:" + address, 120)
    async def operation(session):
        row = await db.mobile_auth_requests.find_one({"_id": body.request_id}, session=session)
        if row and row["status"] in {"consumed", "denied"}:
            fail(410, "Запрос входа уже использован")
        if not row or not hmac.compare_digest(row.get("code_hash", ""), digest(body.device_code)) or not hmac.compare_digest(row["challenge"], challenge(body.code_verifier)):
            fail(401, "Подтверждение входа не совпадает")
        if row["expires_at"] <= now().isoformat() or row["status"] == "consumed":
            fail(410, "Запрос входа истёк или уже использован")
        if row.get("next_poll_at", "") > now().isoformat():
            fail(429, "Повторите проверку через три секунды")
        if row["status"] == "pending":
            await db.mobile_auth_requests.update_one({"_id": body.request_id, "status": "pending"},
                {"$set": {"next_poll_at": (now() + timedelta(seconds=POLL_SECONDS)).isoformat()}}, session=session)
            return {"status": "pending", "interval": POLL_SECONDS}
        purpose = row.get("purpose", "user")
        if purpose == "admin":
            admin = await telegram_admin(db, row.get("offered_tg_id"), admin_id=row.get("approved_admin_id"),
                role=row.get("approved_admin_role"), session=session)
            if not admin or not row.get("approved_admin_id") or not row.get("approved_admin_role"):
                fail(403, "Права администратора изменились. Начните вход заново.")
        elif purpose == "user":
            telegram_id = row.get("offered_tg_id") if row.get("auth_flow") == "bot" else row.get("approved_tg_id")
            if telegram_id is not None:
                user_identity = await telegram_customer_identity(db, telegram_id, session=session)
            else:
                # Already approved legacy WebApp requests have no sender field.
                user_identity = await db.users.find_one({"id": row["approved_user_id"], "status": "active"}, session=session)
            user = await canonical_customer(db, user_identity, session=session)
            if not user or user["id"] != row["approved_user_id"]:
                fail(403, "Аккаунт недоступен")
        else:
            fail(403, "Назначение входа недоступно")
        changed = await db.mobile_auth_requests.update_one({"_id": body.request_id, "status": "approved"},
            {"$set": {"status": "consumed", "consumed_at": now().isoformat()}, "$unset": {"code_hash": ""}}, session=session)
        if not changed.modified_count:
            fail(410, "Запрос входа уже использован")
        result = (await new_admin_session(db, admin, row["offered_tg_id"], session) if purpose == "admin"
                  else await new_session(db, user_identity, row["device"], session))
        return {"status": "approved", **result}
    return await transaction(db, operation)


async def allowed_profile(db, client, user_id):
    if not client or client.get("user_id") != user_id or client.get("is_service") or not eligible(client, now()):
        return False
    from services.access_scopes import permits_mobile_export
    if not await permits_mobile_export(db, client):
        return False
    access = await router_devices.router_access(db, client, user_id, now())
    return bool(access and access.get("kind") != "operator_unpaid")


def traffic_limit(client):
    if client.get("retail_entitlement_id"):
        return client.get("retail_group_limit_bytes")
    value = client.get("traffic_limit_gb")
    try:
        return max(0, int(float(value) * 1073741824)) if value else None
    except (ValueError, TypeError, OverflowError):
        return None


async def account(db, payload):
    user_id = payload["sub"]
    user = await db.users.find_one({"id": user_id, "status": "active"})
    if not user:
        fail(401, "Аккаунт недоступен")
    current = await validate_session(db, payload) if payload.get("mobile_sid") else None
    clients = await db.xray_clients.find({"user_id": user_id, "is_service": {"$ne": True}}).limit(100).to_list(100)
    profiles = []; active = []; plan_names = []
    for client in clients:
        allowed = await allowed_profile(db, client, user_id)
        expiry = router_devices.timestamp(client.get("expires_at"))
        status = "active" if allowed else "expired" if expiry and expiry <= now() else "inactive"
        profiles.append({"id": client["id"], "name": str(client.get("name") or "VPN")[:96], "status": status,
            "expires_at": client.get("expires_at"), "traffic_used_bytes": max(0, int(client.get("retail_group_used_bytes", client.get("traffic_used_bytes")) or 0)), "traffic_limit_bytes": traffic_limit(client)})
        if allowed:
            active.append(client)
            access = await router_devices.router_access(db, client, user_id, now())
            order = (access or {}).get("order", {})
            plan_name = order.get("plan_name") or (access or {}).get("grant", {}).get("plan_name")
            if not plan_name and order.get("plan_id"):
                plan = await db.plans.find_one({"id": order["plan_id"]})
                plan_name = (plan or {}).get("name")
            if plan_name and str(plan_name) not in plan_names:
                plan_names.append(str(plan_name)[:96])
    countries = await router_devices.country_outbounds(db, build_config(active[0])) if active else {}
    if active:
        from services.vpn_infrastructure.resolver import country_catalog
        countries = await country_catalog(db, active[0], countries,
            device_id=current["id"] if current else active[0]["id"],
            client_type=(current or {}).get("platform", "android"))
    catalog = await db.servers.find({"status": "active"}).limit(100).to_list(100)
    servers = {}
    for server in catalog:
        country = server.get("country_code", "")
        if re.fullmatch(r"[A-Z]{2}", country):
            servers[country] = {"id": country, "name": server.get("country") or country, "country_code": country,
                "country_name": server.get("country") or country, "city": "", "available": country in countries}
    for country, item in countries.items():
        if country not in servers:
            servers[country] = {"id": country, "name": item["name"], "country_code": country,
                "country_name": item["name"], "city": "", "available": True}
    sessions = await db.mobile_sessions.find({"user_id": user_id, "status": "active", "expires_at": {"$gt": now().isoformat()}}).limit(100).to_list(100)
    devices = [{"id": row["id"], "name": row["name"], "platform": row["platform"], "last_seen_at": row.get("last_seen_at"),
                "current": bool(current and row["id"] == current["id"]), "can_revoke": True} for row in sessions]
    expiries = [row.get("expires_at") for row in active if row.get("expires_at")]
    lifetime = bool(active and any(not row.get("expires_at") for row in active))
    quota_groups = {row.get("retail_entitlement_id") or row["id"]: row for row in active}
    limits = [traffic_limit(row) for row in quota_groups.values()]
    subscription = {"status": "active" if active else "expired" if any(row["status"] == "expired" for row in profiles) else "none",
        "plan_name": ", ".join(plan_names)[:200] if plan_names else "VPN-доступ" if active else "Нет активной подписки", "expires_at": None if lifetime else max(expiries, default=None),
        "lifetime": lifetime, "device_limit": len(active), "traffic_used_bytes": sum(max(0, int(row.get("retail_group_used_bytes", row.get("traffic_used_bytes")) or 0)) for row in quota_groups.values()),
        "traffic_limit_bytes": sum(limits) if limits and all(value is not None for value in limits) else None}
    return {"user": user_public(user), "subscription": subscription, "profiles": profiles, "servers": sorted(servers.values(), key=lambda row: row["id"]),
            "devices": devices, "observed_at": now().isoformat(), "requires_session_upgrade": not bool(current)}


async def vpn_config(db, payload, data):
    body = VPNConfig.model_validate(data)
    session = await require_session(db, payload)
    await router_devices.rate_limit(db, "native-config:" + payload["sub"], 20)
    query = {"user_id": payload["sub"]}
    if body.profile_id:
        query["id"] = body.profile_id
    rows = await db.xray_clients.find(query).limit(100).to_list(100)
    client = None
    for row in rows:
        if await allowed_profile(db, row, payload["sub"]):
            client = row; break
    if not client:
        fail(403, "Нет активного VPN-профиля этого аккаунта")
    countries = await router_devices.country_outbounds(db, build_config(client))
    from services.vpn_infrastructure.resolver import resolve
    assigned = await resolve(db, client, body.country, device_id=session["id"], client_type=session.get("platform", "android"))
    if assigned is None and body.country not in countries:
        fail(422, "Страна сейчас недоступна")
    outbound = copy.deepcopy(assigned.outbound if assigned else countries[body.country]["outbounds"][0])
    from services.pinned_ru.delivery import deliver as strict_delivery
    strict = await strict_delivery(db, client, session.get('platform', 'android'), body.country,
                                  capabilities=body.capabilities, client_version=body.client_version)
    if strict:
        outbound = strict['outbound']
    native_max = session.get("platform") == "ios" and assigned is None and not strict
    if native_max:
        from services.managed_transports import native_single_route
        outbound = copy.deepcopy(await native_single_route(db, client, build_config(client), body.country, countries[body.country]["outbounds"]))
    from services.relay_routing import route_status
    observed_route = await route_status(db, outbound) if not strict and assigned is None else {}
    outbound["tag"] = "proxy"
    config = {"log": {"loglevel": "warning"}, "inbounds": [],
        "dns": {"queryStrategy": "UseIPv4", "servers": ["https://1.1.1.1/dns-query"]},
        "outbounds": [outbound, {"tag": "direct", "protocol": "freedom"}, {"tag": "block", "protocol": "blackhole"}],
        "routing": {"domainStrategy": "AsIs", "rules": [{"type": "field", "network": "tcp,udp", "outboundTag": "proxy"}]}}
    if assigned:
        config["teavpn"] = {"kill_switch": True}
    deadlines = [now() + timedelta(seconds=900), router_devices.timestamp(session["expires_at"])]
    if payload.get("exp"):
        deadlines.append(datetime.fromtimestamp(payload["exp"], tz=timezone.utc))
    if client.get("expires_at"):
        deadlines.append(router_devices.timestamp(client["expires_at"]))
    expires = min(value for value in deadlines if value is not None)
    if strict:
        config['teavpn'] = {key: value for key, value in strict.items() if key != 'outbound'}
        config['teavpn'].update(kill_switch=True, selected_country=body.country)
    elif assigned is None and 'ru-foreign-fallback-v1' in (body.capabilities or []):
        base = build_config(client)
        spec = base.get('teavpn', {}).get('resilience')
        if spec:
            spec = copy.deepcopy(spec)
            from services.managed_transports import managed_routes
            spec['ru_routes'] = await managed_routes(db, client, base, body.country, countries[body.country]['outbounds'])
            config.setdefault('teavpn', {}).update(kill_switch=True, resilience=spec)
    if native_max:
        # Build 9 accepts the attested encrypted MAX transport directly. Keep
        # the optional native GOST envelope off this route after failed probes.
        config.setdefault('teavpn', {})['native_transport'] = 'reality-max-v1'
    else:
        from services.gost_transport import attach as attach_gost
        config = attach_gost(config, body.capabilities)
    await validate_session(db, payload)
    await db.mobile_sessions.update_one({"id": session["id"], "status": "active"},
        {"$set": {"profile_id": client["id"], "country": body.country, "last_seen_at": now().isoformat()}})
    return {"profile_id": client["id"], "country": body.country, "config": config, "expires_at": expires.isoformat(), "refresh_after": 300,
            **observed_route}


async def revoke_device(db, payload, device_id):
    await router_devices.rate_limit(db, "native-revoke:" + payload["sub"], 30)
    changed = await db.mobile_sessions.update_one({"id": device_id, "user_id": payload["sub"], "status": "active"},
        {"$set": {"status": "revoked", "revoked_at": now().isoformat()}, "$unset": {"sid_hash": "", "installation_key": ""}})
    if not changed.matched_count:
        fail(404, "Устройство не найдено в вашем аккаунте")
    return {"revoked": True}


async def device_heartbeat(db, payload, data):
    body = DeviceHeartbeat.model_validate(data)
    session = await require_session(db, payload)
    values = {"last_seen_at": now().isoformat()}
    if body.vpn_connected is not None:
        values["vpn_connected_reported"] = body.vpn_connected
    changed = await db.mobile_sessions.update_one({"id": session["id"], "status": "active"}, {"$set": values})
    if not changed.matched_count:
        fail(401, "Сессия устройства отозвана")
    if body.policy_application is not None:
        from services.pinned_ru.delivery import record_application
        await record_application(db, session['id'], session.get('platform', 'android'), body.policy_application)
    return {"accepted": True}
