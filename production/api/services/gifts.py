"""
Gift certificate utilities
"""
import secrets
from datetime import datetime, timezone, timedelta


GIFT_DISCOUNT = 0.10  # 10% discount for gifts
GIFT_EXPIRY_DAYS = 30


def generate_gift_code() -> str:
    """Generate unique gift code"""
    return f"GIFT-{secrets.token_hex(16).upper()}"


def generate_gift_message(sender_name: str, plan_name: str, custom_message: str = None) -> str:
    """Generate beautiful gift message with emojis"""
    message = f"""🎁✨ **ПОДАРОК ДЛЯ ВАС!** ✨🎁

🍵 **VPN TEA** — Приватный VPN клуб

От: **{sender_name}**
Подписка: **{plan_name}**
"""

    if custom_message:
        message += f"""
💌 Сообщение от отправителя:
_{custom_message}_
"""

    message += """
━━━━━━━━━━━━━━━━━━━━

🔐 Безлимитный VPN доступ
🌍 Серверы в разных странах
📱 Число профилей соответствует выбранному тарифу
🛡️ Зашифрованное VPN-соединение

━━━━━━━━━━━━━━━━━━━━

Чтобы активировать подарок:
1️⃣ Откройте @vpn_TEA_bot
2️⃣ Нажмите "Активировать подарок"
3️⃣ Введите код из ссылки

🎉 Приятного использования!
"""
    return message
