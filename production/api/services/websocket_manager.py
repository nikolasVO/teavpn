"""
WebSocket Manager for Real-time Notifications
"""

import json
import logging
from typing import Dict, List, Set, Optional
from datetime import datetime, timezone
from fastapi import WebSocket, WebSocketDisconnect
import asyncio

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Manages WebSocket connections for real-time notifications"""

    def __init__(self):
        # user_id -> list of connections (multiple devices)
        self.active_connections: Dict[str, List[WebSocket]] = {}
        # admin connections
        self.admin_connections: Set[WebSocket] = set()
        # Lock for thread-safe operations
        self._lock = asyncio.Lock()

    async def connect_user(self, websocket: WebSocket, user_id: str):
        """Connect a user's WebSocket"""
        await websocket.accept()
        async with self._lock:
            if user_id not in self.active_connections:
                self.active_connections[user_id] = []
            self.active_connections[user_id].append(websocket)
        logger.info(f"User {user_id} connected via WebSocket. Total connections: {len(self.active_connections[user_id])}")

    async def connect_admin(self, websocket: WebSocket):
        """Connect an admin WebSocket"""
        await websocket.accept()
        async with self._lock:
            self.admin_connections.add(websocket)
        logger.info(f"Admin connected via WebSocket. Total admin connections: {len(self.admin_connections)}")

    async def disconnect_user(self, websocket: WebSocket, user_id: str):
        """Disconnect a user's WebSocket"""
        async with self._lock:
            if user_id in self.active_connections:
                try:
                    self.active_connections[user_id].remove(websocket)
                    if not self.active_connections[user_id]:
                        del self.active_connections[user_id]
                except ValueError:
                    pass
        logger.info(f"User {user_id} disconnected from WebSocket")

    async def disconnect_admin(self, websocket: WebSocket):
        """Disconnect an admin WebSocket"""
        async with self._lock:
            self.admin_connections.discard(websocket)
        logger.info("Admin disconnected from WebSocket")

    async def send_to_user(self, user_id: str, message: dict):
        """Send message to a specific user (all their devices)"""
        connections = self.active_connections.get(user_id, [])
        if not connections:
            logger.debug(f"User {user_id} not connected via WebSocket")
            return False

        message_json = json.dumps(message, default=str, ensure_ascii=False)
        disconnected = []

        for websocket in connections:
            try:
                await websocket.send_text(message_json)
            except Exception as e:
                logger.warning(f"Failed to send to user {user_id}: {e}")
                disconnected.append(websocket)

        # Cleanup disconnected
        for ws in disconnected:
            await self.disconnect_user(ws, user_id)

        return len(connections) - len(disconnected) > 0

    async def send_to_admins(self, message: dict):
        """Send message to all connected admins"""
        if not self.admin_connections:
            return False

        message_json = json.dumps(message, default=str, ensure_ascii=False)
        disconnected = []

        for websocket in self.admin_connections.copy():
            try:
                await websocket.send_text(message_json)
            except Exception as e:
                logger.warning(f"Failed to send to admin: {e}")
                disconnected.append(websocket)

        # Cleanup disconnected
        for ws in disconnected:
            await self.disconnect_admin(ws)

        return len(self.admin_connections) > 0

    async def broadcast(self, message: dict, exclude_user: Optional[str] = None):
        """Broadcast message to all connected users"""
        message_json = json.dumps(message, default=str, ensure_ascii=False)

        for user_id, connections in list(self.active_connections.items()):
            if user_id == exclude_user:
                continue

            for websocket in connections:
                try:
                    await websocket.send_text(message_json)
                except Exception:
                    pass

    async def broadcast_to_admins(self, message: dict):
        """Broadcast message to all connected admins (alias for send_to_admins)"""
        return await self.send_to_admins(message)

    def get_connected_users(self) -> List[str]:
        """Get list of connected user IDs"""
        return list(self.active_connections.keys())

    def is_user_connected(self, user_id: str) -> bool:
        """Check if user is connected"""
        return user_id in self.active_connections and len(self.active_connections[user_id]) > 0


# Global WebSocket manager instance
ws_manager = ConnectionManager()


# ==================== NOTIFICATION TYPES ====================

class NotificationType:
    """WebSocket notification types"""
    # User notifications
    PAYMENT_SUCCESS = "payment_success"
    PAYMENT_FAILED = "payment_failed"
    CERTIFICATE_READY = "certificate_ready"
    CERTIFICATE_EXPIRING = "certificate_expiring"
    CERTIFICATE_EXPIRED = "certificate_expired"
    BALANCE_UPDATED = "balance_updated"
    AUTO_TOPUP_SUCCESS = "auto_topup_success"
    AUTO_TOPUP_FAILED = "auto_topup_failed"
    TRUST_LEVEL_UPGRADE = "trust_level_upgrade"
    INVITATION_ACCEPTED = "invitation_accepted"
    REFERRAL_BONUS = "referral_bonus"

    # Admin notifications
    NEW_ORDER = "new_order"
    NEW_USER = "new_user"
    NEW_VIOLATION = "new_violation"
    SERVER_STATUS_CHANGE = "server_status_change"
    RED_ZONE_ALERT = "red_zone_alert"
    DEVICE_LIMIT_BLOCKED = "device_limit_blocked"


async def notify_user(user_id: str, notification_type: str, data: dict = None):
    """
    Send a notification to a user via WebSocket.
    Falls back gracefully if user is not connected.
    """
    message = {
        "type": notification_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": data or {}
    }

    sent = await ws_manager.send_to_user(user_id, message)
    if sent:
        logger.info(f"WebSocket notification sent to user {user_id}: {notification_type}")
    return sent


async def notify_admins(notification_type: str, data: dict = None):
    """
    Send a notification to all connected admins.
    """
    message = {
        "type": notification_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "data": data or {}
    }

    sent = await ws_manager.send_to_admins(message)
    if sent:
        logger.info(f"WebSocket notification sent to admins: {notification_type}")
    return sent


# ==================== HELPER FUNCTIONS ====================

async def notify_payment_success(user_id: str, order_id: str, amount: float):
    """Notify user of successful payment"""
    await notify_user(user_id, NotificationType.PAYMENT_SUCCESS, {
        "order_id": order_id,
        "amount": amount,
        "message": "Оплата успешно прошла!"
    })
    await notify_admins(NotificationType.NEW_ORDER, {
        "order_id": order_id,
        "user_id": user_id,
        "amount": amount
    })


async def notify_certificate_ready(user_id: str, cert_id: str, server_name: str):
    """Notify user that certificate is ready"""
    await notify_user(user_id, NotificationType.CERTIFICATE_READY, {
        "certificate_id": cert_id,
        "server_name": server_name,
        "message": f"Ваш VPN сертификат для {server_name} готов!"
    })


async def notify_balance_update(user_id: str, new_balance: float, change: float, reason: str):
    """Notify user of balance change"""
    await notify_user(user_id, NotificationType.BALANCE_UPDATED, {
        "balance": new_balance,
        "change": change,
        "reason": reason,
        "message": f"Баланс обновлён: {'+' if change > 0 else ''}{change:,.0f} ₸"
    })


async def notify_trust_level_upgrade(user_id: str, new_level: str, level_name: str, max_invites: int):
    """Notify user of trust level upgrade"""
    await notify_user(user_id, NotificationType.TRUST_LEVEL_UPGRADE, {
        "new_level": new_level,
        "level_name": level_name,
        "max_invites": max_invites,
        "message": f"Поздравляем! Вы теперь {level_name}!"
    })


async def notify_invitation_accepted(inviter_id: str, invitee_name: str):
    """Notify inviter that invitation was accepted"""
    await notify_user(inviter_id, NotificationType.INVITATION_ACCEPTED, {
        "invitee_name": invitee_name,
        "message": f"{invitee_name} принял ваше приглашение в TEA CLUB!"
    })


async def notify_referral_bonus(user_id: str, bonus_amount: float, invitee_name: str):
    """Notify user of referral bonus"""
    await notify_user(user_id, NotificationType.REFERRAL_BONUS, {
        "bonus_amount": bonus_amount,
        "invitee_name": invitee_name,
        "message": f"Вы получили бонус {bonus_amount:,.0f} ₸ за покупку {invitee_name}!"
    })


async def notify_red_zone_alert(user_id: str, user_name: str, risk_percent: float, alert_id: str):
    """Notify admins about user entering red zone"""
    await notify_admins(NotificationType.RED_ZONE_ALERT, {
        "alert_id": alert_id,
        "user_id": user_id,
        "user_name": user_name,
        "risk_percent": risk_percent,
        "message": f"⚠️ {user_name} в красной зоне ({risk_percent}% запрещённых сайтов)"
    })


async def notify_device_limit_blocked(certificate_cn: str, user_name: str, reason: str):
    """Notify admins about blocked device connection"""
    await notify_admins(NotificationType.DEVICE_LIMIT_BLOCKED, {
        "certificate_cn": certificate_cn,
        "user_name": user_name,
        "reason": reason,
        "message": f"🚫 Заблокирована попытка подключения: {certificate_cn}"
    })
