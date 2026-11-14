"""
Telegram Bot Handler for VPN TEA
Webhook-based bot that opens WebApp and sends notifications

Bot token is loaded from the private server environment.
Bot Username: @VPNTeaBot
"""

import os
import logging
import httpx
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)

TELEGRAM_BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '')
TELEGRAM_API_URL = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"

# WebApp URL - will be set from server.py
WEBAPP_URL = os.environ.get('WEBAPP_URL', 'https://teavpn.cc').rstrip('/')


async def set_webhook(webhook_url: str) -> Dict[str, Any]:
    """
    Set webhook URL for Telegram bot

    Args:
        webhook_url: Full URL to webhook endpoint (e.g., https://domain.com/api/telegram/webhook)

    Returns:
        Response from Telegram API
    """
    if not TELEGRAM_BOT_TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN not configured")
        return {"ok": False, "error": "Token not configured"}

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{TELEGRAM_API_URL}/setWebhook",
                json={
                    "url": webhook_url,
                    "allowed_updates": ["message", "callback_query", "pre_checkout_query"],
                    "secret_token": os.environ["TELEGRAM_WEBHOOK_SECRET"],
                    "drop_pending_updates": False
                },
                timeout=30
            )
            result = response.json()
            logger.info(f"Set webhook result: {result}")
            return result
    except Exception as e:
        logger.error(f"Set webhook error: {e}")
        return {"ok": False, "error": str(e)}


async def delete_webhook() -> Dict[str, Any]:
    """Delete webhook and switch to polling mode"""
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{TELEGRAM_API_URL}/deleteWebhook",
                json={"drop_pending_updates": False},
                timeout=30
            )
            result = response.json()
            logger.info(f"Delete webhook result: {result}")
            return result
    except Exception as e:
        logger.error(f"Delete webhook error: {e}")
        return {"ok": False, "error": str(e)}


async def get_webhook_info() -> Dict[str, Any]:
    """Get current webhook configuration"""
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{TELEGRAM_API_URL}/getWebhookInfo",
                timeout=30
            )
            return response.json()
    except Exception as e:
        logger.error(f"Get webhook info error: {e}")
        return {"ok": False, "error": str(e)}


async def send_message(
    chat_id: int,
    text: str,
    reply_markup: Optional[Dict] = None,
    parse_mode: str = "HTML"
) -> Dict[str, Any]:
    """
    Send message to user

    Args:
        chat_id: Telegram chat ID
        text: Message text (HTML supported)
        reply_markup: Optional keyboard markup
        parse_mode: Message parse mode (HTML/Markdown)
    """
    if not TELEGRAM_BOT_TOKEN:
        logger.error("Cannot send message: TELEGRAM_BOT_TOKEN not configured")
        return {"ok": False, "error": "Token not configured"}

    try:
        payload = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": parse_mode
        }

        if reply_markup:
            payload["reply_markup"] = reply_markup

        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{TELEGRAM_API_URL}/sendMessage",
                json=payload,
                timeout=30
            )
            result = response.json()

            if not result.get('ok'):
                logger.warning(f"Send message failed: {result}")

            return result
    except Exception as e:
        logger.error(f"Send message error: {e}")
        return {"ok": False, "error": str(e)}


async def send_document(
    chat_id: int,
    document: bytes,
    filename: str,
    caption: str = ""
) -> Dict[str, Any]:
    """Send document (e.g., .ovpn file) to user"""
    if not TELEGRAM_BOT_TOKEN:
        return {"ok": False, "error": "Token not configured"}

    try:
        async with httpx.AsyncClient() as client:
            files = {
                "document": (filename, document, "application/octet-stream")
            }
            data = {
                "chat_id": chat_id,
                "caption": caption,
                "parse_mode": "HTML"
            }
            response = await client.post(
                f"{TELEGRAM_API_URL}/sendDocument",
                data=data,
                files=files,
                timeout=60
            )
            return response.json()
    except Exception as e:
        logger.error(f"Send document error: {e}")
        return {"ok": False, "error": str(e)}


async def answer_callback_query(callback_query_id: str, text: str = None) -> Dict[str, Any]:
    """Answer callback query to remove loading indicator"""
    try:
        async with httpx.AsyncClient() as client:
            payload = {"callback_query_id": callback_query_id}
            if text:
                payload["text"] = text

            response = await client.post(
                f"{TELEGRAM_API_URL}/answerCallbackQuery",
                json=payload,
                timeout=30
            )
            return response.json()
    except Exception as e:
        logger.error(f"Answer callback error: {e}")
        return {"ok": False, "error": str(e)}


def get_webapp_button(text: str, url: str = None) -> Dict:
    """Create WebApp button for inline keyboard"""
    webapp_url = url or WEBAPP_URL
    return {
        "inline_keyboard": [[{
            "text": text,
            "web_app": {"url": webapp_url}
        }]]
    }


def get_main_menu_keyboard() -> Dict:
    """Main menu with WebApp buttons"""
    return {
        "inline_keyboard": [
            [{
                "text": "🍵 Магазин VPN",
                "web_app": {"url": f"{WEBAPP_URL}/tg/shop"}
            }],
            [{
                "text": "📱 Мои VPN",
                "web_app": {"url": f"{WEBAPP_URL}/my-vpns"}
            }],
            [{
                "text": "🎁 Пригласить друга",
                "web_app": {"url": f"{WEBAPP_URL}/referral"}
            }],
            [{
                "text": "📖 Инструкция",
                "web_app": {"url": f"{WEBAPP_URL}/instructions"}
            }]
        ]
    }


async def handle_start(chat_id: int, user_first_name: str = "", start_param: str = None):
    """
    Handle /start command

    Args:
        chat_id: User's chat ID
        user_first_name: User's first name
        start_param: Optional start parameter (e.g., referral code from deep link)
    """

    greeting = user_first_name or "друг"

    # Check if there's a referral code in start param
    referral_note = ""
    if start_param and start_param.startswith("ref_"):
        referral_code = start_param[4:]
        referral_note = f"\n\n🎁 Вы пришли по приглашению! Код: <code>{referral_code}</code>"

    text = f"""🍵 <b>Добро пожаловать в VPN TEA!</b>

Привет, {greeting}!

VPN TEA — это ваша чашка спокойствия в интернете.

✨ <b>Что мы предлагаем:</b>
• Быстрое и надёжное VPN соединение
• Серверы в Казахстане
• Простая настройка за 1 минуту
• Поддержка 24/7{referral_note}

Нажмите кнопку ниже, чтобы начать 👇"""

    await send_message(
        chat_id=chat_id,
        text=text,
        reply_markup=get_main_menu_keyboard()
    )


async def handle_help(chat_id: int):
    """Handle /help command"""

    text = """🍵 <b>VPN TEA - Помощь</b>

<b>Как это работает:</b>
1. Выберите тариф в магазине
2. Оплатите подписку
3. Скачайте .ovpn файл
4. Подключитесь через OpenVPN

<b>Команды:</b>
/start - Главное меню
/help - Эта справка
/status - Статус ваших VPN
/channels - Состояние каналов VPN (задержка, доступность)

<b>Проблемы с подключением?</b>
Нажмите "Инструкция" для пошагового гайда.

<b>Нужна помощь?</b>
Напишите нам: @vpntea_support"""

    await send_message(
        chat_id=chat_id,
        text=text,
        reply_markup=get_main_menu_keyboard()
    )


async def handle_status(chat_id: int, telegram_id: str, db):
    """Handle /status command - show user's active VPNs"""

    # Get user's certificates from database
    from services.customer_identity import find_telegram_customer
    user = await find_telegram_customer(db, telegram_id)

    if not user:
        text = """📊 <b>Статус VPN</b>

У вас пока нет активных VPN подписок.

Нажмите кнопку ниже, чтобы оформить подписку 👇"""
    else:
        certificates = await db.certificates.find(
            {"user_id": user["id"], "status": "active"},
            {"_id": 0}
        ).to_list(10)

        if certificates:
            cert_list = ""
            for cert in certificates:
                server = await db.servers.find_one({"id": cert["server_id"]}, {"_id": 0})
                server_name = server["name"] if server else "Unknown"
                expires = cert.get("expires_at", "")[:10]
                cert_list += f"\n• <b>{server_name}</b> - до {expires}"

            text = f"""📊 <b>Статус VPN</b>

✅ Активные подписки:{cert_list}

Управляйте сертификатами в приложении 👇"""
        else:
            text = """📊 <b>Статус VPN</b>

У вас нет активных VPN подписок.

Нажмите кнопку ниже, чтобы оформить подписку 👇"""

    await send_message(
        chat_id=chat_id,
        text=text,
        reply_markup=get_main_menu_keyboard()
    )


async def handle_invitation_code(chat_id: int, telegram_id: str, first_name: str, code: str, db):
    # Called only after the HTTP webhook verifies Telegram's configured secret header.
    from routes.auth import _register_invite,InviteRegistrationData
    from fastapi import HTTPException
    existing=await db.users.find_one({'telegram_id':str(telegram_id)})
    if existing:
        await send_message(chat_id,'Вы уже зарегистрированы. Откройте личный кабинет.',reply_markup=get_main_menu_keyboard())
        return
    try:
        await _register_invite(InviteRegistrationData(invitation_code=code,name=first_name if len(first_name or '')>=2 else 'Участник Telegram'),{'id':int(telegram_id),'first_name':first_name})
    except HTTPException as e:
        await send_message(chat_id,'Не удалось активировать приглашение: '+str(e.detail))
        return
    await send_message(chat_id,'Приглашение принято. Профили появятся после настройки VPN-доступа.',reply_markup=get_main_menu_keyboard())




# ==================== XRAY VPN COMMANDS ====================

async def handle_xray_new(chat_id: int, telegram_id: str, first_name: str, db):
    from services.subscriptions import eligible
    from services.router_devices import site_url
    from services.customer_identity import find_telegram_customer
    user = await find_telegram_customer(db, telegram_id)
    clients=await db.xray_clients.find({'user_id':user['id'] if user else '__none__'},{'_id':0}).to_list(100)
    # Existing manually assigned Telegram clients remain usable, but no free untracked grants are created.
    if not clients:clients=await db.xray_clients.find({'telegram_id':str(telegram_id),'ownership':{'$in':['legacy_manual','manual_admin_grant']}},{'_id':0}).to_list(100)
    available=[c for c in clients if eligible(c)]
    if not available:
        await send_message(chat_id,'Активный VPN-доступ не найден. Оформите подписку или активируйте приглашение в личном кабинете.',reply_markup=get_main_menu_keyboard())
        return
    for c in available:
        await send_message(chat_id,'Подписка VPN TEA: '+site_url()+'/api/sub/'+c['sub_token'])


async def handle_xray_status(chat_id: int, telegram_id: str, db):
    """Show user Xray VPN status"""
    from services.customer_identity import find_telegram_customer
    user = await find_telegram_customer(db, telegram_id)
    client = await db.xray_clients.find_one(
        {"user_id": user["id"], "status": "active"}, {"_id": 0}
    ) if user else None
    if not client:
        client = await db.xray_clients.find_one(
            {"telegram_id": str(telegram_id), "status": "active",
             "ownership": {"$in": ["legacy_manual", "manual_admin_grant"]}}, {"_id": 0}
        )

    if not client:
        msg = "У вас нет активного VPN.\n\nОтправьте /newvpn чтобы создать."
        await send_message(chat_id, msg)
        return

    from datetime import datetime, timezone
    expires = client.get("expires_at", "")
    traffic = client.get("traffic_used_bytes", 0)
    traffic_gb = round(traffic / 1073741824, 2)
    limit = client.get("traffic_limit_gb")

    msg = f"VPN: {client.get('name', 'VPN')}\n"
    msg += f"Статус: {client['status']}\n"
    msg += f"Истекает: {expires[:10] if expires else 'Бессрочно'}\n"
    msg += f"Трафик: {traffic_gb} GB"
    if limit:
        msg += f" / {limit} GB"
    msg += "\n\nОтправьте /myvpn чтобы получить ссылку"

    await send_message(chat_id, msg)



async def handle_channels(chat_id: int, db):
    """Show live status of all VPN channels"""
    from node_health import get_status
    st = await get_status(db, public=True)
    icons = {"up": "🟢", "degraded": "🟡", "down": "🔴"}
    lines = [f"<b>Каналы VPN TEA: {st['up']}/{st['total']} работают</b>", ""]
    for c in st["channels"]:
        lat = f" · {c['latency_ms']} мс" if c.get("latency_ms") is not None else ""
        lines.append(f"{icons.get(c['status'], '⚪')} {c['name']}{lat}")
    if st.get("checked_at"):
        lines += ["", f"Проверено: {st['checked_at'][11:16]} UTC"]
    await send_message(chat_id, "\n".join(lines))


async def handle_alerts(chat_id: int, text: str, db):
    """/alerts <admin password> — subscribe this chat to node-down alerts; /alerts off — unsubscribe"""
    parts = text.split(maxsplit=1)
    arg = parts[1].strip() if len(parts) > 1 else ""
    if arg.lower() == "off":
        await db.settings.update_one({"key": "alert_chat_ids"}, {"$pull": {"value": chat_id}})
        await send_message(chat_id, "🔕 Уведомления о состоянии узлов отключены для этого чата.")
        return
    import bcrypt
    admin = await db.admins.find_one({"username": "admin"}, {"_id": 0})
    hashed = (admin or {}).get("password_hash") or ""
    ok = False
    try:
        ok = bool(arg) and bcrypt.checkpw(arg.encode(), hashed.encode())
    except Exception:
        ok = False
    if not ok:
        await send_message(chat_id, "Использование: <code>/alerts ПАРОЛЬ_АДМИНА</code> — включить уведомления о падении каналов в этот чат, <code>/alerts off</code> — отключить.")
        return
    await db.settings.update_one({"key": "alert_chat_ids"}, {"$addToSet": {"value": chat_id}}, upsert=True)
    await send_message(chat_id, "🔔 Готово! Сюда будут приходить уведомления, когда какой-либо канал VPN упадёт или восстановится.\n\nТекущее состояние: /channels")


async def process_webhook(update: Dict[str, Any], db=None) -> Dict[str, Any]:
    """
    Process incoming webhook update from Telegram

    Args:
        update: Telegram update object
        db: MongoDB database instance for /status command

    Returns response dict
    """

    if db is not None:
        from services.commerce_telegram import handle_update
        if await handle_update(db, update):
            return {"ok": True}
    try:
        # Handle message updates
        if 'message' in update:
            message = update['message']
            chat_id = message['chat']['id']
            text = message.get('text', '')
            user = message.get('from', {})
            first_name = user.get('first_name', '')
            telegram_id = str(user.get('id', ''))

            logger.info(f"Received message from {telegram_id}: {text[:50]}")

            # Handle commands
            if text.startswith('/start'):
                # Check for deep link parameter
                parts = text.split(' ', 1)
                start_param = parts[1] if len(parts) > 1 else None
                await handle_start(chat_id, first_name, start_param)

            elif text.startswith('/paysupport'):
                await send_message(chat_id, 'По вопросам оплаты откройте поддержку TeaVPN.', reply_markup=get_webapp_button('Поддержка', f'{WEBAPP_URL}/tg/support'))

            elif text.startswith('/help'):
                await handle_help(chat_id)

            elif text.startswith('/status'):
                if db is not None:
                    await handle_status(chat_id, telegram_id, db)
                else:
                    await send_message(
                        chat_id=chat_id,
                        text="Откройте приложение для просмотра статуса 👇",
                        reply_markup=get_webapp_button("📱 Мои VPN", f"{WEBAPP_URL}/my-vpns")
                    )

            elif text.startswith('/channels') and db is not None:
                await handle_channels(chat_id, db)

            elif text.startswith('/alerts') and db is not None:
                await handle_alerts(chat_id, text, db)

            # Handle invitation code (4-8 digit numbers)
            elif text.strip().isdigit() and 4 <= len(text.strip()) <= 8 and db is not None:
                logger.info(f"Detected invitation code input: {text.strip()}")
                await handle_invitation_code(chat_id, telegram_id, first_name, text.strip(), db)

            else:
                # For any other message, show main menu
                await send_message(
                    chat_id=chat_id,
                    text="🍵 Выберите действие:",
                    reply_markup=get_main_menu_keyboard()
                )

        # Handle callback queries (inline button clicks)
        elif 'callback_query' in update:
            callback = update['callback_query']
            callback_id = callback['id']

            # Answer callback to remove loading state
            await answer_callback_query(callback_id)

        return {"ok": True}

    except Exception as e:
        logger.error(f"Webhook processing error: {e}", exc_info=True)
        return {"ok": False, "error": str(e)}


# ==================== NOTIFICATION FUNCTIONS ====================

async def send_certificate_notification(
    telegram_id: str,
    server_name: str,
    expires_at: str,
    config_content: str = None
):
    """Send notification when certificate is ready"""

    text = f"""🍵 <b>Ваш VPN TEA готов!</b>

✅ Сертификат успешно создан

<b>Сервер:</b> {server_name}
<b>Действует до:</b> {expires_at}

Откройте приложение, чтобы скачать конфиг 👇"""

    await send_message(
        chat_id=int(telegram_id),
        text=text,
        reply_markup=get_webapp_button("📥 Скачать конфиг", f"{WEBAPP_URL}/my-vpns")
    )


async def send_payment_success(
    telegram_id: str,
    amount: float,
    currency: str,
    plan_name: str
):
    """Send notification when payment is successful"""

    text = f"""✅ <b>Оплата прошла успешно!</b>

<b>Тариф:</b> {plan_name}
<b>Сумма:</b> {amount} {currency}

Ваш VPN сертификат создаётся...
Мы пришлём уведомление, когда он будет готов! 🍵"""

    await send_message(
        chat_id=int(telegram_id),
        text=text
    )


async def send_payment_failed(telegram_id: str, reason: str = None):
    """Send notification when payment fails"""

    reason_text = f"\n\n<i>Причина: {reason}</i>" if reason else ""

    text = f"""❌ <b>Ошибка оплаты</b>

К сожалению, платёж не прошёл.{reason_text}

Попробуйте ещё раз или обратитесь в поддержку 👇"""

    await send_message(
        chat_id=int(telegram_id),
        text=text,
        reply_markup=get_main_menu_keyboard()
    )


async def send_expiry_reminder(
    telegram_id: str,
    days_left: int,
    server_name: str
):
    """Send reminder before subscription expires"""

    if days_left <= 1:
        urgency = "⚠️ <b>Срочно!</b>"
    elif days_left <= 3:
        urgency = "⏰ <b>Внимание!</b>"
    else:
        urgency = "📅"

    days_word = "день" if days_left == 1 else "дня" if 2 <= days_left <= 4 else "дней"

    text = f"""{urgency}

Ваша подписка VPN TEA истекает через <b>{days_left} {days_word}</b>

<b>Сервер:</b> {server_name}

Продлите подписку, чтобы не потерять доступ 👇"""

    await send_message(
        chat_id=int(telegram_id),
        text=text,
        reply_markup=get_webapp_button("🔄 Продлить", WEBAPP_URL)
    )


async def send_subscription_expired(telegram_id: str, server_name: str):
    """Send notification when subscription expired"""

    text = f"""🚫 <b>Подписка закончилась</b>

Ваш VPN доступ к серверу <b>{server_name}</b> приостановлен.

Оформите новую подписку, чтобы восстановить доступ 👇"""

    await send_message(
        chat_id=int(telegram_id),
        text=text,
        reply_markup=get_webapp_button("🍵 Купить VPN", WEBAPP_URL)
    )


# ==================== TEA CLUB NOTIFICATIONS ====================

async def send_invitation_accepted(
    telegram_id: str,
    invitee_name: str
):
    """Send notification when someone accepts your invitation"""

    text = f"""🎉 <b>Новый участник в TEA CLUB!</b>

<b>{invitee_name}</b> принял ваше приглашение и присоединился к клубу.

Вы являетесь его гарантом. Ваша репутация связана с его поведением в клубе.

Открыть профиль клуба 👇"""

    await send_message(
        chat_id=int(telegram_id),
        text=text,
        reply_markup=get_webapp_button("🍵 TEA CLUB", f"{WEBAPP_URL}/club")
    )


async def send_trust_level_upgrade(
    telegram_id: str,
    new_level: str,
    level_name: str,
    max_invites: int
):
    """Send notification when user's trust level is upgraded"""

    text = f"""🎖 <b>Повышение уровня в TEA CLUB!</b>

Поздравляем! Ваш уровень доверия повышен до:

⭐ <b>{level_name}</b>

Теперь вы можете приглашать до <b>{max_invites}</b> участников в месяц.

Создать приглашение 👇"""

    await send_message(
        chat_id=int(telegram_id),
        text=text,
        reply_markup=get_webapp_button("✉️ Пригласить друга", f"{WEBAPP_URL}/club")
    )


async def send_referral_bonus(
    telegram_id: str,
    invitee_name: str,
    bonus_amount: float,
    currency: str = "₸"
):
    """Send notification when referral bonus is earned"""

    text = f"""💰 <b>Бонус за приглашённого!</b>

<b>{invitee_name}</b> оплатил подписку VPN.

Вам начислен бонус: <b>{bonus_amount:.0f} {currency}</b>

Бонус можно использовать для оплаты собственной подписки VPN.

Проверить баланс 👇"""

    await send_message(
        chat_id=int(telegram_id),
        text=text,
        reply_markup=get_webapp_button("💳 Мой баланс", f"{WEBAPP_URL}/club")
    )


async def send_auto_renewal_success(
    telegram_id: str,
    plan_name: str,
    amount: float,
    new_expiry: str,
    balance_remaining: float
):
    """Send notification when auto-renewal is successful"""

    text = f"""🔄 <b>Автопродление успешно!</b>

Ваша подписка VPN автоматически продлена.

<b>Тариф:</b> {plan_name}
<b>Списано:</b> {amount:.0f} ₸
<b>Действует до:</b> {new_expiry}
<b>Остаток на балансе:</b> {balance_remaining:.0f} ₸

Спасибо, что остаётесь с VPN TEA! 🍵"""

    await send_message(
        chat_id=int(telegram_id),
        text=text,
        reply_markup=get_webapp_button("📱 Мои VPN", f"{WEBAPP_URL}/my-vpns")
    )


async def send_auto_renewal_failed(
    telegram_id: str,
    reason: str,
    required_amount: float
):
    """Send notification when auto-renewal fails"""

    text = f"""⚠️ <b>Автопродление не удалось</b>

Не удалось автоматически продлить вашу подписку VPN.

<b>Причина:</b> {reason}
<b>Требуется:</b> {required_amount:.0f} ₸

Пополните баланс или продлите подписку вручную 👇"""

    await send_message(
        chat_id=int(telegram_id),
        text=text,
        reply_markup=get_webapp_button("🍵 Продлить VPN", WEBAPP_URL)
    )


def is_configured() -> bool:
    """Check if Telegram bot is configured"""
    return bool(TELEGRAM_BOT_TOKEN)
