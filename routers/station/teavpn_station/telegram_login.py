"""Separate customer and operator Telegram PKCE handoffs.

Only the public comparison code and validated browser URL leave this module.
The verifier, device code and bearer token are never written to disk or logs.
"""
import base64
from datetime import datetime, timezone
import hashlib
import re
import secrets
import time
import unicodedata
import urllib.parse
import uuid

from . import StationError


def matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def canonical_telegram_id(value):
    if not matches(r"[1-9][0-9]{0,19}", value) or int(value) >= 2**52:
        raise StationError("TELEGRAM_ID_INVALID")
    return value


def canonical_uuid(value):
    try:
        if not isinstance(value, str) or str(uuid.UUID(value)) != value:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise StationError("TELEGRAM_IDENTITY_PIN_INVALID") from None
    return value


def validate_verification_url(origin, value, request_id):
    if not matches(r"mra_[A-Za-z0-9_-]{24}", request_id):
        raise StationError("TELEGRAM_START_RESPONSE_INVALID")
    if not isinstance(origin, str):
        raise StationError("HTTPS_ACCOUNT_ORIGIN_REQUIRED")
    parsed = urllib.parse.urlsplit(origin)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment
            or any(ord(c) <= 32 or ord(c) == 127 for c in origin)):
        raise StationError("HTTPS_ACCOUNT_ORIGIN_REQUIRED")
    expected = origin.rstrip("/") + "/api/mobile/v1/auth/telegram/open/" + request_id
    if not isinstance(value, str) or value != expected:
        raise StationError("TELEGRAM_BROWSER_URL_REJECTED")
    return value


def public_text(value, maximum):
    if not isinstance(value, str):
        return ""
    return "".join(c for c in value if not unicodedata.category(c).startswith("C") and c not in "\u2028\u2029")[:maximum]


def poll_interval(value):
    if type(value) is not int or not 3 <= value <= 30:
        raise StationError("TELEGRAM_POLL_INTERVAL_INVALID")
    return value


class TelegramLogin:
    purpose = "user"
    device_name = "TeaVPN Router Setup"

    def __init__(self, cloud, telegram_id, expected_user_id, *, sleep=time.sleep,
                 clock=time.monotonic, wall_time=time.time):
        self.cloud = cloud
        self.telegram_id = canonical_telegram_id(telegram_id)
        self.expected_user_id = canonical_uuid(expected_user_id)
        self.sleep, self.clock, self.wall_time = sleep, clock, wall_time
        self.session_device_id = None
        self.closed = False

    def login(self, *, notify=None):
        self.cloud.token = self.cloud.admin_token = None
        verifier = secrets.token_urlsafe(32)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
        started = self.cloud.request("POST", "/mobile/v1/auth/telegram/start", {
            "device_name": self.device_name, "installation_id": str(uuid.uuid4()),
            "platform": "web", "purpose": self.purpose, "code_challenge": challenge})
        request_id, device_code = started.get("request_id"), started.get("device_code")
        if (started.get("purpose") != self.purpose or not matches(r"mdd_[A-Za-z0-9_-]{43}", device_code)
                or not matches(r"[A-F0-9]{4}-[A-F0-9]{4}", started.get("user_code"))):
            raise StationError("TELEGRAM_START_RESPONSE_INVALID")
        url = validate_verification_url(self.cloud.origin, started.get("verification_url"), request_id)
        interval = poll_interval(started.get("interval"))
        try:
            if not isinstance(started.get("expires_at"), str):
                raise ValueError()
            expires = datetime.fromisoformat(started["expires_at"].replace("Z", "+00:00"))
            if expires.tzinfo is None:
                raise ValueError()
            remaining = expires.timestamp() - self.wall_time()
        except (KeyError, TypeError, ValueError, OverflowError):
            raise StationError("TELEGRAM_START_RESPONSE_INVALID") from None
        if remaining <= 0:
            raise StationError("TELEGRAM_LOGIN_EXPIRED")
        deadline = self.clock() + min(remaining, 600)
        if notify:
            notify({"verification_url": url, "request_id": request_id, "user_code": started["user_code"],
                    "expires_at": expires.astimezone(timezone.utc).isoformat()})
        try:
            for _ in range(200):
                if self.clock() + interval > deadline:
                    raise StationError("TELEGRAM_LOGIN_EXPIRED")
                self.sleep(interval)
                if self.clock() >= deadline:
                    raise StationError("TELEGRAM_LOGIN_EXPIRED")
                try:
                    value = self.cloud.request("POST", "/mobile/v1/auth/telegram/poll", {
                        "request_id": request_id, "device_code": device_code, "code_verifier": verifier})
                except StationError as error:
                    if error.http_status == 429:
                        continue
                    if error.http_status == 410:
                        raise StationError("TELEGRAM_LOGIN_EXPIRED_OR_DENIED") from None
                    raise
                if value.get("status") == "pending":
                    interval = poll_interval(value.get("interval"))
                    continue
                if value.get("status") in ("denied", "expired"):
                    raise StationError("TELEGRAM_LOGIN_DENIED" if value["status"] == "denied" else "TELEGRAM_LOGIN_EXPIRED")
                if value.get("status") != "approved":
                    raise StationError("TELEGRAM_POLL_RESPONSE_INVALID")
                return self._accept_approval(value)
            raise StationError("TELEGRAM_LOGIN_EXPIRED")
        except BaseException:
            self.close()
            raise
        finally:
            verifier = device_code = None

    def _accept_approval(self, value):
        token, returned_user = value.get("token"), value.get("user")
        if (not isinstance(token, str) or not 16 <= len(token) <= 8192
                or not matches(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", token)
                or not isinstance(returned_user, dict)):
            raise StationError("TELEGRAM_POLL_RESPONSE_INVALID")
        returned_id = canonical_uuid(returned_user.get("id"))
        returned_device = canonical_uuid(value.get("device_id"))
        self.cloud.token = token
        account = self.cloud.request("GET", "/mobile/v1/account", token=token)
        user, devices = account.get("user"), account.get("devices")
        if not isinstance(user, dict) or not isinstance(devices, list) or len(devices) > 100:
            raise StationError("TELEGRAM_ACCOUNT_RESPONSE_INVALID")
        current = [row for row in devices if isinstance(row, dict) and row.get("current") is True]
        if len(current) != 1:
            raise StationError("TELEGRAM_CURRENT_SESSION_UNCONFIRMED")
        current_device = canonical_uuid(current[0].get("id"))
        if current_device != returned_device:
            raise StationError("TELEGRAM_CURRENT_SESSION_UNCONFIRMED")
        self.session_device_id = current_device
        if returned_id != self.expected_user_id or user.get("id") != self.expected_user_id:
            raise StationError("TELEGRAM_ACCOUNT_MISMATCH")
        return {"telegram_id": self.telegram_id, "user_id": self.expected_user_id,
                "user_name": public_text(user.get("name"), 160), "username": public_text(user.get("username"), 96)}

    def close(self):
        if self.closed:
            return
        self.closed = True
        token = self.cloud.token
        try:
            if token and self.session_device_id:
                try:
                    result = self.cloud.request("DELETE", "/mobile/v1/devices/" + self.session_device_id, token=token)
                    if result.get("revoked") is not True:
                        raise StationError("TELEGRAM_SESSION_CLEANUP_PENDING")
                except StationError as error:
                    if error.http_status not in (401, 404):
                        raise StationError("TELEGRAM_SESSION_CLEANUP_PENDING") from None
        finally:
            self.cloud.token = self.cloud.admin_token = None


class TelegramAdminLogin(TelegramLogin):
    """Authenticate the operator's own administrator, never the target customer."""
    purpose = "admin"
    device_name = "TeaVPN Router Operator"

    def __init__(self, cloud, *, sleep=time.sleep, clock=time.monotonic, wall_time=time.time):
        self.cloud = cloud
        self.sleep, self.clock, self.wall_time = sleep, clock, wall_time
        self.session_device_id = None
        self.closed = False

    def _accept_approval(self, value):
        token, admin = value.get("token"), value.get("admin")
        if (not isinstance(token, str) or not 16 <= len(token) <= 8192
                or not matches(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", token)
                or not isinstance(admin, dict) or admin.get("role") != "superadmin"):
            raise StationError("OWNER_ADMIN_REQUIRED")
        admin_id = canonical_uuid(admin.get("id"))
        # A signed-in administrator response alone does not authorize an
        # operation: exercise the owner-only endpoint with that bearer token.
        catalog = self.cloud.request("GET", "/admin/routers/provisioning/catalog", token=token)
        if (not isinstance(catalog.get("subscriptions"), list) or catalog.get("creates_payment") is not False
                or catalog.get("vpn_enabled_on_completion") is not False):
            raise StationError("OWNER_ADMIN_REQUIRED")
        self.cloud.admin_token = token
        self.cloud.token = None
        return {"admin_id": admin_id, "admin_username": public_text(admin.get("username"), 96)}
