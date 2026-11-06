"""Reuse an authenticated native root session inside the complete LuCI UI.

LuCI 25.12's dispatcher accepts an rpcd session only after its session data
contains a CSRF token. See modules/luci-base/ucode/dispatcher.uc functions
session_retrieve() and session_setup(). The bridge's JSON never exposes session
credentials; the caller delivers an HttpOnly sysauth cookie. Native LuCI keeps
its standard RPC and form-token handling inside its own same-origin document.
"""
import hmac
import re
import secrets

from core import Error, lock, ubus

LANDING_URL = "/cgi-bin/luci/admin/status/overview"
COOKIE_PATH = "/cgi-bin/luci/"
SESSION = re.compile(r"[a-f0-9]{32}")


def validate_session_id(sid):
    if not isinstance(sid, str) or not SESSION.fullmatch(sid) or sid == "0" * 32:
        raise Error("Войдите в панель роутера", 401)
    return sid


def _session_data(sid):
    result = ubus("session", "get", {"ubus_rpc_session": sid, "keys": ["username", "token"]}, check=False)
    values = result.get("values", {})
    if not isinstance(values, dict) or values.get("username") != "root":
        raise Error("Сессия истекла. Войдите в панель роутера", 401)
    return values


def ensure_session(sid, secure=False):
    """Initialize LuCI's CSRF value without creating another privileged session.

    Root authentication and CSRF checking also happen in api.handle(). The
    checks here prevent accidentally blessing an expired/anonymous/guest SID
    when this helper is reused. Existing LuCI tokens are never rotated, so forms
    already open in other tabs continue working.
    """
    validate_session_id(sid)
    with lock("luci-session"):
        session = ubus("session", "list", {"ubus_rpc_session": sid}, check=False)
        if session.get("ubus_rpc_session") != sid or session.get("data", {}).get("username") != "root":
            raise Error("Сессия истекла. Войдите в панель роутера", 401)
        values = _session_data(sid)
        token = values.get("token")
        if token is None:
            token = secrets.token_hex(16)
            ubus("session", "set", {"ubus_rpc_session": sid, "values": {"token": token}})
            stored = _session_data(sid).get("token")
            if not isinstance(stored, str) or not SESSION.fullmatch(stored) or not hmac.compare_digest(stored, token):
                raise Error("Не удалось подготовить расширенные настройки. Повторите вход", 503)
        elif not isinstance(token, str) or not SESSION.fullmatch(token):
            # Stock LuCI generates precisely 16 random bytes encoded as hex.
            # Reject corrupted data rather than replacing a live form's token.
            raise Error("Некорректная сессия настроек. Повторите вход", 503)
    # Never put a native rpcd SID, CSRF token or cookie in public JSON or URLs.
    return {"url": LANDING_URL, "authenticated": True}


def cookie_headers(sid, secure=False):
    """Headers for the *existing* SID; caller must ensure_session() first."""
    validate_session_id(sid)
    name = "sysauth_https" if secure else "sysauth_http"
    suffix = "; Secure" if secure else ""
    return [("Set-Cookie", name + "=" + sid + "; Path=" + COOKIE_PATH +
             "; HttpOnly; SameSite=Strict; Max-Age=1800" + suffix)]


def clear_cookie_headers(secure=False):
    """Clear both LuCI cookie names on their native scoped path on logout."""
    suffix = "; Secure" if secure else ""
    return [("Set-Cookie", name + "=; Path=" + path +
             "; HttpOnly; SameSite=Strict; Max-Age=0" + suffix)
            for name in ("sysauth_http", "sysauth_https")
            for path in (COOKIE_PATH, COOKIE_PATH.rstrip("/"))]
