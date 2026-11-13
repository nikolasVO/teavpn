"""
Configuration settings
"""

import os

# Telegram Bot
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
WEBAPP_URL = os.environ.get("WEBAPP_URL", "https://teavpn.cc").rstrip("/")

# JWT Settings
from .security import jwt_secret
JWT_SECRET = jwt_secret()
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = 24

# Admin credentials
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")

# Trust levels for TEA CLUB
TRUST_LEVELS = {
    "newcomer": {"name": "Новичок", "max_invites": 0, "min_days": 0},
    "member": {"name": "Участник", "max_invites": 5, "min_days": 3},
    "trusted": {"name": "Доверенный", "max_invites": 15, "min_days": 30},
    "vip": {"name": "VIP", "max_invites": 30, "min_days": 0}
}

# Check if Telegram bot is available
def is_bot_available():
    return bool(TELEGRAM_BOT_TOKEN)
