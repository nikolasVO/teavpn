"""Account finalization after firmware installation. Secrets stay in memory.

Cloud URLs and local CGI actions are fixed allowlists. The local panel uses its
own CSRF session; an account credential is never sent to the router.
"""
from dataclasses import dataclass, field
import http.cookiejar
import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import unicodedata

from . import StationError
from .client import NoRedirect
from .network import private_ip
from .telegram_login import TelegramLogin, TelegramAdminLogin, canonical_telegram_id, canonical_uuid

SUBSCRIPTIONS = {
    "max_unpaid": {"label": "MAX не оплачен", "duration_days": 0, "is_lifetime": False},
    "max_12m": {"label": "MAX 12 мес. (365 дней)", "duration_days": 365, "is_lifetime": False},
    "max_forever": {"label": "MAX навсегда", "duration_days": None, "is_lifetime": True},
}
PANEL_SUBSCRIPTION_STATUSES = frozenset({"annual", "lifetime", "active", "unpaid"})
NEW_SUBSCRIPTION_STATUS = {"max_unpaid": "unpaid", "max_12m": "annual", "max_forever": "lifetime"}
ACTIVE_SUBSCRIPTION_STATUSES = frozenset({"annual", "lifetime", "active"})


def complete_account(panel, result):
    """Enable VPN only after the physical router confirms usable entitlement."""
    status = result.get("subscription", {}).get("status")
    enabled = result.get("paired") is True and status in ACTIVE_SUBSCRIPTION_STATUSES
    if enabled:
        state = panel.request("POST", "vpn", {"enabled": True})
        if state.get("enabled") is not True:
            raise StationError("VPN_ON_NOT_CONFIRMED")
    return {**result, "vpn_enabled": enabled}


def profile_name(value):
    if (not isinstance(value, str) or not 1 <= len(value) <= 96 or value != value.strip()
            or any(unicodedata.category(c).startswith("C") or c in "\u2028\u2029" for c in value)):
        raise StationError("MANUAL_PROFILE_NAME_INVALID")
    return value


@dataclass(frozen=True)
class AccountPlan:
    mode: str = "unbound"
    email: str = ""
    password: str = field(default="", repr=False)
    name: str = ""
    subscription: str = "max_unpaid"
    admin_username: str = ""
    admin_password: str = field(default="", repr=False)
    admin_auth: str = "password"
    operation_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    reason: str = "Подготовка нового роутера"
    client_id: str = ""
    profile_name: str = ""
    telegram_id: str = ""
    expected_user_id: str = ""
    expected_device_id: str = ""

    def validate(self):
        if self.mode not in ("unbound", "existing", "new", "manual", "telegram", "operator"):
            raise StationError("ACCOUNT_MODE_INVALID")
        if self.mode == "unbound":
            return self
        if self.mode == "operator":
            canonical_telegram_id(self.telegram_id)
            for identity in (self.expected_user_id, self.expected_device_id):
                if identity:
                    canonical_uuid(identity)
            if self.client_id and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}", self.client_id):
                raise StationError("OPERATOR_ACCOUNT_FIELDS_REQUIRED")
            canonical_uuid(self.operation_id)
            if self.profile_name:
                profile_name(self.profile_name)
            if (self.email or self.password or self.admin_auth not in ("password", "telegram")
                    or not 3 <= len(self.reason) <= 256 or any(ord(c) < 32 or ord(c) == 127 for c in self.reason)
                    or (self.admin_auth == "password" and (not self.admin_username or not self.admin_password))
                    or (self.admin_auth == "telegram" and (self.admin_username or self.admin_password))):
                raise StationError("OPERATOR_ACCOUNT_FIELDS_REQUIRED")
            return self
        if self.mode == "telegram":
            canonical_telegram_id(self.telegram_id)
            canonical_uuid(self.expected_user_id)
            if self.client_id:
                canonical_uuid(self.client_id)
            if self.expected_device_id:
                canonical_uuid(self.expected_device_id)
            if self.email or self.password or self.admin_username or self.admin_password:
                raise StationError("TELEGRAM_CUSTOMER_PURPOSE_REQUIRED")
            return self
        if self.mode == "manual":
            profile_name(self.profile_name)
            if (self.email or self.password or not self.admin_username or not self.admin_password
                    or not 3 <= len(self.reason) <= 256
                    or any(ord(c) < 32 or ord(c) == 127 for c in self.reason)):
                raise StationError("MANUAL_PROFILE_FIELDS_REQUIRED")
            if self.client_id and not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", self.client_id):
                raise StationError("MANUAL_PROFILE_ID_INVALID")
            try:
                if str(uuid.UUID(self.operation_id)) != self.operation_id:
                    raise ValueError()
            except (ValueError, TypeError, AttributeError):
                raise StationError("ACCOUNT_OPERATION_ID_INVALID") from None
            return self
        if (not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", self.email)
                or len(self.email.encode()) > 254 or not 1 <= len(self.password.encode()) <= 72):
            raise StationError("ACCOUNT_CREDENTIALS_INVALID")
        if self.mode == "new":
            if (self.subscription not in SUBSCRIPTIONS or not 12 <= len(self.password) <= 72
                    or not 2 <= len(self.name.strip()) <= 100 or not self.admin_username
                    or not self.admin_password or not 3 <= len(self.reason) <= 256):
                raise StationError("NEW_ACCOUNT_FIELDS_REQUIRED")
            try:
                if str(uuid.UUID(self.operation_id)) != self.operation_id:
                    raise ValueError()
            except (ValueError, TypeError, AttributeError):
                raise StationError("ACCOUNT_OPERATION_ID_INVALID") from None
        return self

    def preview(self):
        self.validate()
        value = {"mode": self.mode, "email": self.email.strip().lower() if self.mode != "unbound" else None,
                 "vpn_enabled": False, "creates_account": self.mode == "new"}
        if self.mode == "manual":
            value.pop("email")
            value.update(profile_name=self.profile_name, profile_id=self.client_id or None,
                         source="manual_profile", creates_payment=False)
        elif self.mode in ("telegram", "operator"):
            value.pop("email")
            value.update(telegram_id=self.telegram_id, user_id=self.expected_user_id,
                         client_id=self.client_id or None,
                         source="operator_existing_account" if self.mode == "operator" else "telegram_account", creates_payment=False)
        if self.mode == "new":
            value.update(subscription={"id": self.subscription, **SUBSCRIPTIONS[self.subscription]},
                         source="operator_grant", creates_payment=False, reason=self.reason)
        return value


SITE_ORIGIN = "https://teavpn.cc"


class CloudAccountClient:
    def __init__(self, origin=SITE_ORIGIN, *, context=None, opener=None):
        parsed = urllib.parse.urlsplit(origin)
        if (any(ord(c) <= 32 or ord(c) == 127 for c in origin)
                or parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or parsed.query or parsed.fragment or parsed.path not in ("", "/")):
            raise StationError("HTTPS_ACCOUNT_ORIGIN_REQUIRED")
        self.origin = origin.rstrip("/")
        context = context or ssl.create_default_context()
        if context.verify_mode != ssl.CERT_REQUIRED or not context.check_hostname:
            raise StationError("TLS_VERIFICATION_REQUIRED")
        self.opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(),
                                                           urllib.request.HTTPSHandler(context=context))
        self.token = None
        self.admin_token = None

    def request(self, method, path, body=None, *, token=None, timeout=30):
        allowed = {("POST", "/auth/login-email"), ("POST", "/auth/admin/login"),
                   ("POST", "/admin/routers/installation"), ("POST", "/admin/routers/jobs"),
                   ("POST", "/mobile/v1/auth/telegram/start"), ("POST", "/mobile/v1/auth/telegram/poll"),
                   ("GET", "/mobile/v1/account"),
                   ("GET", "/admin/routers/provisioning/catalog"), ("POST", "/admin/routers/provisioning/accounts"),
                   ("GET", "/admin/routers/provisioning/manual-profiles"), ("POST", "/admin/routers/provisioning/manual-approve"),
                   ("POST", "/admin/routers/provisioning/existing-account/lookup"),
                   ("POST", "/admin/routers/provisioning/existing-account/approve"),
                   ("GET", "/router/v1/account/clients"), ("GET", "/router/v1/account/devices"),
                   ("POST", "/router/v1/pair/approve")}
        status_path = method == "GET" and re.fullmatch(r"/admin/routers/provisioning/accounts/[0-9a-f-]{36}", path)
        manual_devices_path = method == "GET" and re.fullmatch(r"/admin/routers/provisioning/manual-profiles/[A-Za-z0-9_-]{1,100}/devices", path)
        mobile_revoke = method == "DELETE" and re.fullmatch(r"/mobile/v1/devices/[0-9a-f-]{36}", path)
        fleet_detail = method == "GET" and re.fullmatch(r"/admin/routers/[0-9a-f-]{36}", path)
        if (method, path) not in allowed and not status_path and not manual_devices_path and not mobile_revoke and not fleet_detail:
            raise StationError("ACCOUNT_ENDPOINT_FORBIDDEN")
        headers = {"Accept": "application/json", "User-Agent": "TeaVPN-Installer/0.1"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = "Bearer " + token
        request = urllib.request.Request(self.origin + "/api" + path,
                    data=json.dumps(body).encode() if body is not None else None, headers=headers, method=method)
        return _json_request(self.opener, request, "ACCOUNT", timeout)

    def login(self, email, password):
        self.token = self.admin_token = None
        value = self.request("POST", "/auth/login-email", {"email": email.strip().lower(), "password": password})
        token = value.get("token")
        if not isinstance(token, str) or not 16 <= len(token) <= 8192:
            raise StationError("ACCOUNT_LOGIN_RESPONSE_INVALID")
        self.token = token
        return value.get("user", {})

    def admin_login(self, username, password):
        self.token = self.admin_token = None
        value = self.request("POST", "/auth/admin/login", {"username": username, "password": password})
        token = value.get("token")
        if (value.get("admin", {}).get("role") != "superadmin" or not isinstance(token, str)
                or not 16 <= len(token) <= 8192):
            raise StationError("OWNER_ADMIN_REQUIRED")
        self.admin_token = token
        return value.get("admin", {})

    def create(self, plan, *, sleep=time.sleep, attempts=45):
        plan.validate()
        if plan.mode != "new":
            raise StationError("NEW_ACCOUNT_PLAN_REQUIRED")
        self.admin_login(plan.admin_username, plan.admin_password)
        token = self.admin_token
        catalog = self.request("GET", "/admin/routers/provisioning/catalog", token=token)
        choice = next((item for item in catalog.get("subscriptions", []) if item.get("id") == plan.subscription), None)
        expected = SUBSCRIPTIONS[plan.subscription]
        if (not choice or choice.get("duration_days") != expected["duration_days"]
                or choice.get("is_lifetime") is not expected["is_lifetime"] or catalog.get("creates_payment") is not False):
            raise StationError("ACCOUNT_CATALOG_CHANGED")
        value = self.request("POST", "/admin/routers/provisioning/accounts", {
            "idempotency_key": plan.operation_id, "email": plan.email.strip().lower(), "name": plan.name.strip(),
            "password": plan.password, "subscription": plan.subscription, "reason": plan.reason}, token=token)
        operation = value.get("operation_id")
        if not isinstance(operation, str) or not re.fullmatch(r"[0-9a-f-]{36}", operation):
            raise StationError("ACCOUNT_PROVISIONING_RESPONSE_INVALID")
        for _ in range(attempts):
            if value.get("status") != "provisioning":
                break
            sleep(10)
            value = self.request("GET", "/admin/routers/provisioning/accounts/" + operation, token=token)
            if value.get("error_code") == "NODE_READINESS_PENDING":
                raise StationError("ACCOUNT_NODES_PENDING")
        if (value.get("email") != plan.email.strip().lower() or value.get("subscription", {}).get("id") != plan.subscription
                or value.get("source") != "operator_grant" or value.get("vpn_enabled") is not False):
            raise StationError("ACCOUNT_PROVISIONING_RESPONSE_INVALID")
        if value.get("status") == "provisioning":
            raise StationError("ACCOUNT_NODES_PENDING")
        if value.get("status") not in ("active", "unpaid") or not isinstance(value.get("xray_client_id"), str):
            raise StationError("ACCOUNT_PROVISIONING_RESPONSE_INVALID")
        return value

    def clients(self):
        if not self.token:
            raise StationError("ACCOUNT_LOGIN_REQUIRED")
        value = self.request("GET", "/router/v1/account/clients", token=self.token)
        if not isinstance(value.get("clients"), list) or len(value["clients"]) > 100:
            raise StationError("ACCOUNT_CLIENTS_RESPONSE_INVALID")
        return value["clients"]

    def devices(self):
        if not self.token:
            raise StationError("ACCOUNT_LOGIN_REQUIRED")
        value = self.request("GET", "/router/v1/account/devices", token=self.token)
        if not isinstance(value.get("devices"), list) or len(value["devices"]) > 100:
            raise StationError("ACCOUNT_DEVICES_RESPONSE_INVALID")
        return value["devices"]

    def manual_profiles(self):
        if not self.admin_token:
            raise StationError("OWNER_ADMIN_REQUIRED")
        value = self.request("GET", "/admin/routers/provisioning/manual-profiles", token=self.admin_token)
        if (value.get("source") != "existing_manual_profile" or value.get("creates_account") is not False
                or value.get("creates_payment") is not False or value.get("vpn_enabled") is not False
                or not isinstance(value.get("profiles"), list) or len(value["profiles"]) > 1000):
            raise StationError("MANUAL_PROFILES_RESPONSE_INVALID")
        profiles, seen = [], set()
        for entry in value["profiles"]:
            if (not isinstance(entry, dict) or not isinstance(entry.get("id"), str)
                    or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", entry["id"]) or entry["id"] in seen
                    or not isinstance(entry.get("status"), str) or len(entry["status"]) > 32
                    or type(entry.get("available")) is not bool):
                raise StationError("MANUAL_PROFILES_RESPONSE_INVALID")
            profile_name(entry.get("name"))
            seen.add(entry["id"])
            # Public metadata only: never retain a UUID, configuration or token
            # even if a future server accidentally appends an extra field.
            profiles.append({key: entry.get(key) for key in ("id", "name", "status", "available", "expires_at")})
        return profiles

    def manual_devices(self, client_id, expected_name):
        if not self.admin_token or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", client_id or ""):
            raise StationError("OWNER_ADMIN_REQUIRED")
        value = self.request("GET", "/admin/routers/provisioning/manual-profiles/" + client_id + "/devices", token=self.admin_token)
        profile = value.get("profile", {})
        if (not isinstance(profile, dict) or profile.get("id") != client_id or profile.get("name") != expected_name
                or value.get("source", "existing_manual_profile") != "existing_manual_profile"
                or not isinstance(value.get("devices"), list) or len(value["devices"]) > 1000):
            raise StationError("MANUAL_DEVICES_RESPONSE_INVALID")
        return [{key: entry.get(key) for key in ("id", "status", "xray_client_id")}
                for entry in value["devices"] if isinstance(entry, dict)]

    def manual_approve(self, code, client_id, plan):
        plan.validate()
        if (plan.mode != "manual" or not self.admin_token
                or not re.fullmatch(r"[0-9A-F]{4}-[0-9A-F]{4}", code or "")
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", client_id or "")):
            raise StationError("MANUAL_PAIR_REQUEST_INVALID")
        value = self.request("POST", "/admin/routers/provisioning/manual-approve", {
            "user_code": code, "xray_client_id": client_id, "profile_name": plan.profile_name,
            "reason": plan.reason, "idempotency_key": plan.operation_id}, token=self.admin_token)
        if (value.get("status") != "approved" or value.get("xray_client_id") != client_id
                or value.get("profile_name") != plan.profile_name or value.get("source") != "existing_manual_profile"
                or value.get("vpn_enabled") is not False
                or not re.fullmatch(r"[0-9a-f-]{36}", str(value.get("device_id", "")))):
            raise StationError("MANUAL_PAIR_RESPONSE_INVALID")
        return {key: value[key] for key in ("device_id", "xray_client_id", "profile_name")}

    def approve(self, code, client_id):
        if not self.token or not re.fullmatch(r"[0-9A-F]{4}-[0-9A-F]{4}", code or ""):
            raise StationError("ACCOUNT_PAIR_CODE_INVALID")
        value = self.request("POST", "/router/v1/pair/approve", {"user_code": code, "xray_client_id": client_id}, token=self.token)
        if value.get("status") != "approved" or not re.fullmatch(r"[0-9a-f-]{36}", str(value.get("device_id", ""))):
            raise StationError("ACCOUNT_PAIR_RESPONSE_INVALID")
        return value

    def operator_account(self, telegram_id):
        canonical_telegram_id(telegram_id)
        if not self.admin_token:
            raise StationError("OWNER_ADMIN_REQUIRED")
        value = self.request("POST", "/admin/routers/provisioning/existing-account/lookup",
                             {"telegram_id": telegram_id}, token=self.admin_token)
        customer = value.get("customer")
        if (value.get("source") != "operator_existing_account" or value.get("creates_account") is not False
                or value.get("creates_payment") is not False or value.get("vpn_enabled") is not False
                or not isinstance(customer, dict) or customer.get("telegram_id") != telegram_id
                or customer.get("status") != "active" or not isinstance(value.get("profiles"), list)
                or len(value["profiles"]) > 1000 or not isinstance(value.get("devices"), list)
                or len(value["devices"]) > 1000):
            raise StationError("OPERATOR_ACCOUNT_RESPONSE_INVALID")
        canonical_uuid(customer.get("id"))
        profiles, seen = [], set()
        for entry in value["profiles"]:
            if not isinstance(entry, dict) or type(entry.get("available")) is not bool:
                raise StationError("OPERATOR_ACCOUNT_RESPONSE_INVALID")
            identity = entry.get("id")
            if not isinstance(identity, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}", identity):
                raise StationError("OPERATOR_ACCOUNT_RESPONSE_INVALID")
            if identity in seen:
                raise StationError("OPERATOR_ACCOUNT_RESPONSE_INVALID")
            seen.add(identity)
            profile_name(entry.get("name"))
            profiles.append({key: entry.get(key) for key in ("id", "name", "available", "expires_at", "access_type", "access_label")})
        devices = []
        for entry in value["devices"]:
            if not isinstance(entry, dict):
                raise StationError("OPERATOR_ACCOUNT_RESPONSE_INVALID")
            canonical_uuid(entry.get("id"))
            if not isinstance(entry.get("xray_client_id"), str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}", entry["xray_client_id"]):
                raise StationError("OPERATOR_ACCOUNT_RESPONSE_INVALID")
            devices.append({key: entry.get(key) for key in ("id", "status", "xray_client_id")})
        return {"customer": {key: customer.get(key) for key in ("id", "telegram_id", "name", "username", "status")},
                "profiles": profiles, "devices": devices}

    def operator_approve(self, code, customer, selected, plan):
        plan.validate()
        if plan.mode != "operator" or not self.admin_token or not re.fullmatch(r"[0-9A-F]{4}-[0-9A-F]{4}", code or ""):
            raise StationError("OPERATOR_PAIR_REQUEST_INVALID")
        value = self.request("POST", "/admin/routers/provisioning/existing-account/approve", {
            "user_code": code, "telegram_id": plan.telegram_id, "user_id": customer["id"],
            "xray_client_id": selected["id"], "profile_name": selected["name"],
            "reason": plan.reason, "idempotency_key": plan.operation_id}, token=self.admin_token)
        if (value.get("status") != "approved" or value.get("user_id") != customer["id"]
                or value.get("telegram_id") != plan.telegram_id or value.get("xray_client_id") != selected["id"]
                or value.get("profile_name") != selected["name"] or value.get("source") != "operator_existing_account"
                or value.get("vpn_enabled") is not False):
            raise StationError("OPERATOR_PAIR_RESPONSE_INVALID")
        device_id = canonical_uuid(value.get("device_id"))
        return {"device_id": device_id}


def _json_request(opener, request, prefix, timeout):
    try:
        with opener.open(request, timeout=timeout) as response:
            if response.status != 200 or response.geturl() != request.full_url:
                raise StationError(prefix + "_RESPONSE_REJECTED")
            raw = response.read(262145)
            if len(raw) > 262144:
                raise StationError(prefix + "_RESPONSE_TOO_LARGE")
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise ValueError()
            return value
    except urllib.error.HTTPError as exc:
        status = exc.code
        exc.close()
        if status in (301, 302, 303, 307, 308):
            raise StationError(prefix + "_REDIRECT_REJECTED", http_status=status) from None
        raise StationError(prefix + ("_AUTH_REJECTED" if status in (401, 403) else "_HTTP_FAILED"), http_status=status) from None
    except (urllib.error.URLError, OSError, ValueError):
        raise StationError(prefix + "_CONNECTION_FAILED") from None


class RouterPanelClient:
    def __init__(self, ip="192.168.32.1", *, opener=None):
        self.ip = str(private_ip(ip))
        self.origin = "http://" + self.ip
        self.cookies = http.cookiejar.CookieJar()
        self.opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(),
                                                           urllib.request.HTTPCookieProcessor(self.cookies))
        self.csrf = None

    def request(self, method, path, body=None):
        allowed = {("GET", "bootstrap"), ("POST", "login"), ("POST", "logout"), ("GET", "vpn"),
                   ("GET", "fleet"), ("POST", "fleet/enroll"),
                   ("POST", "vpn"), ("POST", "pair")}
        if (method, path) not in allowed:
            raise StationError("PANEL_ENDPOINT_FORBIDDEN")
        headers = {"Accept": "application/json", "Origin": self.origin}
        payload = dict(body or {})
        if method == "POST":
            if not isinstance(self.csrf, str) or len(self.csrf) < 16:
                raise StationError("PANEL_CSRF_REQUIRED")
            payload["_csrf"] = self.csrf
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(self.origin + "/cgi-bin/teavpn/" + path,
                     data=json.dumps(payload).encode() if method == "POST" else None, headers=headers, method=method)
        return _json_request(self.opener, request, "PANEL", 30)

    def login(self, password):
        boot = self.request("GET", "bootstrap")
        self.csrf = boot.get("csrfToken")
        value = self.request("POST", "login", {"password": password})
        if value.get("authenticated") is not True or not isinstance(value.get("csrfToken"), str):
            raise StationError("PANEL_LOGIN_RESPONSE_INVALID")
        self.csrf = value["csrfToken"]
        return value

    def state(self):
        return self.request("GET", "vpn")

    def logout(self):
        try:
            if self.csrf:
                self.request("POST", "logout")
        finally:
            self.csrf = None
            self.cookies.clear()


def finalize_manual(plan, cloud, panel, state, *, choose_client=None, remember_profile=None,
                    sleep=time.sleep, attempts=30):
    """Authorize one existing manual profile; no customer account is created."""
    cloud.admin_login(plan.admin_username, plan.admin_password)
    candidates = [entry for entry in cloud.manual_profiles() if entry.get("name") == plan.profile_name]
    if plan.client_id:
        candidates = [entry for entry in candidates if entry.get("id") == plan.client_id]
    if not candidates:
        raise StationError("MANUAL_PROFILE_NOT_FOUND")
    if len(candidates) == 1:
        selected = candidates[0]
    elif choose_client:
        choice = choose_client(candidates)
        matches = [entry for entry in candidates if entry.get("id") == choice]
        if len(matches) != 1:
            raise StationError("MANUAL_PROFILE_SELECTION_INVALID")
        selected = matches[0]
    else:
        raise StationError("MANUAL_PROFILE_SELECTION_REQUIRED")
    if selected.get("status") != "active":
        raise StationError("MANUAL_PROFILE_INACTIVE")
    already_paired = state.get("pairing", {}).get("paired") is True
    pending_code = state.get("pairing", {}).get("userCode")
    pending = isinstance(pending_code, str) and re.fullmatch(r"[0-9A-F]{4}-[0-9A-F]{4}", pending_code)
    if not already_paired and selected.get("available") is not True and not (pending and plan.client_id == selected["id"]):
        raise StationError("MANUAL_PROFILE_IN_USE")
    if remember_profile:
        remember_profile({"profile_id": selected["id"], "profile_name": selected["name"]})
    if already_paired:
        expected_device = state.get("pairing", {}).get("deviceId")
        matching = [entry for entry in cloud.manual_devices(selected["id"], selected["name"])
                    if entry.get("id") == expected_device and entry.get("status") == "active"
                    and entry.get("xray_client_id") == selected["id"]]
        if not expected_device or len(matching) != 1:
            raise StationError("ROUTER_BINDING_OWNER_MISMATCH")
    else:
        # Preserve a still-pending code: a lost HTTP acknowledgement must replay
        # the same operator approval, never replace the router's credential flow.
        pairing = state["pairing"] if pending else panel.request("POST", "pair")
        approval = cloud.manual_approve(pairing.get("userCode"), selected["id"], plan)
        expected_device = approval["device_id"]
    for index in range(attempts):
        state = panel.state()
        if state.get("enabled") is not False:
            raise StationError("VPN_OFF_NOT_CONFIRMED")
        if state.get("pairing", {}).get("paired") is True:
            if state.get("pairing", {}).get("deviceId") != expected_device:
                raise StationError("ROUTER_BINDING_OWNER_MISMATCH")
            subscription = state.get("subscription")
            if not isinstance(subscription, dict) or not isinstance(subscription.get("status"), str):
                raise StationError("ACCOUNT_SUBSCRIPTION_STATUS_INVALID")
            if subscription["status"] != "unknown":
                if (subscription["status"] != "active"
                        or subscription.get("label") != "Профиль " + selected["name"]):
                    raise StationError("MANUAL_PROFILE_SUBSCRIPTION_MISMATCH")
                return complete_account(panel, {"mode": "manual", "profile_id": selected["id"], "profile_name": selected["name"],
                        "paired": True, "vpn_enabled": False, "source": "existing_manual_profile",
                        "subscription": {key: subscription.get(key) for key in ("status", "label", "expiresAt")}})
        if index + 1 < attempts:
            sleep(5)
    raise StationError("ACCOUNT_PAIRING_PENDING")


def finalize_operator(plan, cloud, panel, state, *, choose_client=None, remember_selection=None,
                      sleep=time.sleep, attempts=30):
    """Bind the locally authenticated router as its customer's ordinary device."""
    account = cloud.operator_account(plan.telegram_id)
    customer, profiles = account["customer"], account["profiles"]
    if plan.expected_user_id and customer["id"] != plan.expected_user_id:
        raise StationError("TELEGRAM_ACCOUNT_SELECTION_CHANGED")
    candidates = {entry["id"]: entry for entry in profiles}
    selected_id = plan.client_id
    if not selected_id:
        if len(candidates) == 1:
            selected_id = next(iter(candidates))
        elif choose_client and candidates:
            selected_id = choose_client(list(candidates.values()))
        else:
            raise StationError("ACCOUNT_SLOT_SELECTION_REQUIRED" if candidates else "ACCOUNT_NO_ROUTER_SLOT")
    if selected_id not in candidates:
        raise StationError("ACCOUNT_SLOT_UNAVAILABLE")
    selected = candidates[selected_id]
    if plan.profile_name and selected["name"] != plan.profile_name:
        raise StationError("TELEGRAM_ACCOUNT_SELECTION_CHANGED")
    selection = {"telegram_id": plan.telegram_id, "user_id": customer["id"], "client_id": selected_id,
                 "user_name": customer.get("name") or "", "username": customer.get("username") or ""}
    if remember_selection:
        remember_selection(selection)
    pairing = state.get("pairing", {})
    expected_device = plan.expected_device_id or None
    if pairing.get("paired") is True:
        device_id = canonical_uuid(pairing.get("deviceId"))
        if expected_device and expected_device != device_id:
            raise StationError("ROUTER_BINDING_OWNER_MISMATCH")
        owned = [entry for entry in account["devices"] if entry.get("id") == device_id
                 and entry.get("status") == "active" and entry.get("xray_client_id") == selected_id]
        if len(owned) != 1:
            raise StationError("ROUTER_BINDING_OWNER_MISMATCH")
        expected_device = device_id
    else:
        pending_code = pairing.get("userCode")
        pending = isinstance(pending_code, str) and re.fullmatch(r"[0-9A-F]{4}-[0-9A-F]{4}", pending_code)
        if expected_device and not pending:
            raise StationError("ROUTER_BINDING_OWNER_MISMATCH")
        if selected.get("available") is not True and not pending:
            raise StationError("ACCOUNT_SLOT_UNAVAILABLE")
        pairing = pairing if pending else panel.request("POST", "pair")
        approval = cloud.operator_approve(pairing.get("userCode"), customer, selected, plan)
        device_id = canonical_uuid(approval.get("device_id"))
        if expected_device and expected_device != device_id:
            raise StationError("ROUTER_BINDING_OWNER_MISMATCH")
        expected_device = device_id
    if remember_selection:
        remember_selection({**selection, "device_id": expected_device})
    for index in range(attempts):
        state = panel.state()
        if state.get("enabled") is not False:
            raise StationError("VPN_OFF_NOT_CONFIRMED")
        if state.get("pairing", {}).get("paired") is True:
            if state["pairing"].get("deviceId") != expected_device:
                raise StationError("ROUTER_BINDING_OWNER_MISMATCH")
            subscription = state.get("subscription")
            if not isinstance(subscription, dict):
                raise StationError("ACCOUNT_SUBSCRIPTION_STATUS_INVALID")
            status = subscription.get("status")
            if status in PANEL_SUBSCRIPTION_STATUSES:
                return complete_account(panel, {"mode": "operator", **selection, "device_id": expected_device, "paired": True,
                        "vpn_enabled": False, "source": "operator_existing_account",
                        "subscription": {"status": status, "label": subscription.get("label"),
                                         "expires_at": subscription.get("expiresAt")}})
            if status != "unknown":
                raise StationError("ACCOUNT_SUBSCRIPTION_STATUS_INVALID")
        if index + 1 < attempts:
            sleep(5)
    raise StationError("ACCOUNT_PAIRING_PENDING")


def finalize_account(plan, panel_password, *, router_ip="192.168.32.1", cloud=None, panel=None,
                     choose_client=None, remember_profile=None, telegram_notify=None, remember_selection=None,
                     operator_notify=None, management=None,
                     sleep=time.sleep, attempts=30):
    """Return public paired state; enable VPN for a confirmed active subscription.

choose_client(list[public slot]) -> selected ID is required for existing accounts
with multiple slots. New-account grants are created after firmware is ready.
"""
    plan.validate()
    cloud = cloud or CloudAccountClient()
    panel = panel or RouterPanelClient(router_ip)
    created = None
    telegram_session = None
    operator_session = None
    identity = None
    def finish(result):
        if management is not None:
            result["management"] = management(cloud, panel)
        return result
    try:
        panel.login(panel_password)
        state = panel.request("POST", "vpn", {"enabled": False, "allowDirect": False})
        if state.get("enabled") is not False:
            raise StationError("VPN_OFF_NOT_CONFIRMED")
        already_paired = state.get("pairing", {}).get("paired") is True
        if plan.mode == "unbound":
            if already_paired:
                raise StationError("ROUTER_ALREADY_BOUND")
            return finish({"mode": "unbound", "paired": False, "vpn_enabled": False})
        if plan.mode == "manual":
            return finish(finalize_manual(plan, cloud, panel, state, choose_client=choose_client,
                                   remember_profile=remember_profile, sleep=sleep, attempts=attempts))
        if plan.mode == "operator":
            if plan.admin_auth == "telegram":
                operator_session = TelegramAdminLogin(cloud, sleep=sleep)
                operator_session.login(notify=operator_notify)
            else:
                cloud.admin_login(plan.admin_username, plan.admin_password)
            return finish(finalize_operator(plan, cloud, panel, state, choose_client=choose_client,
                                     remember_selection=remember_selection, sleep=sleep, attempts=attempts))
        if plan.mode == "new":
            created = cloud.create(plan)
        if plan.mode == "telegram":
            telegram_session = TelegramLogin(cloud, plan.telegram_id, plan.expected_user_id, sleep=sleep)
            identity = telegram_session.login(notify=telegram_notify)
        else:
            cloud.login(plan.email, plan.password)
        clients = cloud.clients()
        candidates = {item["id"]: item for item in clients if isinstance(item, dict) and isinstance(item.get("id"), str)}
        selected = created["xray_client_id"] if created else plan.client_id
        if not selected:
            if len(candidates) == 1:
                selected = next(iter(candidates))
            elif choose_client and candidates:
                selected = choose_client(list(candidates.values()))
            else:
                raise StationError("ACCOUNT_SLOT_SELECTION_REQUIRED" if candidates else "ACCOUNT_NO_ROUTER_SLOT")
        if selected not in candidates:
            raise StationError("ACCOUNT_SLOT_UNAVAILABLE")
        selection = None
        if identity is not None:
            if (identity.get("telegram_id") != plan.telegram_id or identity.get("user_id") != plan.expected_user_id):
                raise StationError("TELEGRAM_ACCOUNT_MISMATCH")
            selection = {**identity, "client_id": selected}
            if remember_selection:
                remember_selection(selection)
        expected_device = None
        if already_paired:
            expected_device = state.get("pairing", {}).get("deviceId")
            if plan.mode == "telegram":
                canonical_uuid(expected_device)
                if plan.expected_device_id and expected_device != plan.expected_device_id:
                    raise StationError("ROUTER_BINDING_OWNER_MISMATCH")
            matching = [item for item in cloud.devices() if isinstance(item, dict) and item.get("id") == expected_device
                        and item.get("status") == "active" and item.get("xray_client_id") == selected]
            if not expected_device or len(matching) != 1:
                raise StationError("ROUTER_BINDING_OWNER_MISMATCH")
        else:
            pending_code = state.get("pairing", {}).get("userCode")
            pending = plan.mode == "telegram" and isinstance(pending_code, str) and re.fullmatch(r"[0-9A-F]{4}-[0-9A-F]{4}", pending_code)
            if plan.mode == "telegram" and plan.expected_device_id:
                if not pending:
                    raise StationError("ROUTER_BINDING_OWNER_MISMATCH")
                matching = [item for item in cloud.devices() if isinstance(item, dict) and item.get("id") == plan.expected_device_id
                            and item.get("status") in ("active", "pending") and item.get("xray_client_id") == selected]
                if len(matching) != 1:
                    raise StationError("ROUTER_BINDING_OWNER_MISMATCH")
                expected_device = plan.expected_device_id
            else:
                pairing = state["pairing"] if pending else panel.request("POST", "pair")
                try:
                    approval = cloud.approve(pairing.get("userCode"), selected)
                except StationError as error:
                    if not (pending and error.http_status == 409):
                        raise
                    # The ordinary user approval endpoint is single-use. A lost
                    # reply can only be resolved by the physical router claiming
                    # its own device_code and a subsequent owned-device check.
                    approval = None
                if isinstance(approval, dict) and isinstance(approval.get("device_id"), str):
                    expected_device = approval["device_id"]
            if plan.mode == "telegram" and expected_device is not None:
                canonical_uuid(expected_device)
                if plan.expected_device_id and expected_device != plan.expected_device_id:
                    raise StationError("ROUTER_BINDING_OWNER_MISMATCH")
        if selection is not None and remember_selection and expected_device is not None:
            remember_selection({**selection, "device_id": expected_device})
        for index in range(attempts):
            state = panel.state()
            if state.get("enabled") is not False:
                raise StationError("VPN_OFF_NOT_CONFIRMED")
            if state.get("pairing", {}).get("paired"):
                if selection is not None and expected_device is None:
                    claimed = canonical_uuid(state.get("pairing", {}).get("deviceId"))
                    owned = [item for item in cloud.devices() if isinstance(item, dict) and item.get("id") == claimed
                             and item.get("status") == "active" and item.get("xray_client_id") == selected]
                    if len(owned) != 1:
                        raise StationError("ROUTER_BINDING_OWNER_MISMATCH")
                    expected_device = claimed
                    if remember_selection:
                        remember_selection({**selection, "device_id": expected_device})
                if expected_device and state.get("pairing", {}).get("deviceId") != expected_device:
                    raise StationError("ROUTER_BINDING_OWNER_MISMATCH")
                subscription = state.get("subscription", {})
                if not isinstance(subscription, dict):
                    raise StationError("ACCOUNT_SUBSCRIPTION_STATUS_INVALID")
                status = subscription.get("status")
                # The cloud lease may refresh just after the credential exchange.
                if not isinstance(status, str) or (status != "unknown" and status not in PANEL_SUBSCRIPTION_STATUSES):
                    raise StationError("ACCOUNT_SUBSCRIPTION_STATUS_INVALID")
                if status in PANEL_SUBSCRIPTION_STATUSES:
                    if plan.mode == "new" and status != NEW_SUBSCRIPTION_STATUS[plan.subscription]:
                        raise StationError("ACCOUNT_SUBSCRIPTION_PLAN_MISMATCH")
                    if selection is not None:
                        return finish(complete_account(panel, {"mode": "telegram", **selection, "device_id": expected_device, "paired": True,
                                "vpn_enabled": False, "source": "telegram_account",
                                "subscription": {"status": status, "label": subscription.get("label"),
                                                 "expires_at": subscription.get("expiresAt")}}))
                    return finish(complete_account(panel, {"mode": plan.mode, "email": plan.email.strip().lower(), "paired": True,
                            "vpn_enabled": False, "subscription": {key: subscription.get(key) for key in ("status", "label", "expiresAt")},
                            "account_created": bool(created), "operation_id": plan.operation_id if created else None}))
            if index + 1 < attempts:
                sleep(5)
        raise StationError("ACCOUNT_PAIRING_PENDING")
    finally:
        try:
            try:
                panel.logout()
            except StationError:
                pass
        finally:
            try:
                if telegram_session is not None:
                    telegram_session.close()
                if operator_session is not None:
                    operator_session.close()
            finally:
                cloud.token = None
                cloud.admin_token = None
