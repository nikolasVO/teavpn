"""Authentication rules shared by HTTP, WebSocket and Telegram entry points."""
import hashlib
import hmac
import json
import os
import time
from urllib.parse import parse_qsl


def jwt_secret():
    value = os.environ.get("JWT_SECRET", "")
    if len(value.encode()) < 32:
        raise RuntimeError("JWT_SECRET must contain at least 32 bytes")
    return value


def valid_auth_date(value, now=None, max_age=600):
    try:
        age = int(now if now is not None else time.time()) - int(value)
        return -30 <= age <= max_age
    except (ValueError, TypeError):
        return False


def verify_webapp(init_data, bot_token=None, now=None):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "") if bot_token is None else bot_token
    if not token or not isinstance(init_data, str) or len(init_data) > 16384:
        return None
    try:
        pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
        if len({k for k, _ in pairs}) != len(pairs):
            return None
        values = dict(pairs)
        signature = values.pop("hash", "")
        if not valid_auth_date(values.get("auth_date"), now):
            return None
        check = "\n".join(f"{k}={v}" for k, v in sorted(values.items()))
        key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
        expected = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            return None
        user = json.loads(values["user"])
        if not isinstance(user, dict) or not isinstance(user.get("id"), int) or user["id"] <= 0:
            return None
        return user
    except (ValueError, KeyError, TypeError, UnicodeError):
        return None


def verify_widget(data, bot_token=None, now=None):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "") if bot_token is None else bot_token
    if not token or not isinstance(data, dict) or not valid_auth_date(data.get("auth_date"), now):
        return False
    values = {k: v for k, v in data.items() if k != "hash"}
    if any(not isinstance(v, (str, int)) for v in values.values()):
        return False
    try:
        if int(data.get("id", 0)) <= 0:
            return False
        check = "\n".join(f"{k}={v}" for k, v in sorted(values.items()))
        key = hashlib.sha256(token.encode()).digest()
        return hmac.compare_digest(hmac.new(key, check.encode(), hashlib.sha256).hexdigest(), str(data.get("hash", "")))
    except (ValueError, TypeError):
        return False


def check_webhook_secret(value):
    expected = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
    return bool(expected and value and hmac.compare_digest(expected, value))
