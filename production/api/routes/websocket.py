"""
WebSocket routes for real-time notifications
"""

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query
import logging

from core.auth import verify_token
from services.websocket_manager import ws_manager

router = APIRouter(tags=["WebSocket"])
logger = logging.getLogger(__name__)


@router.websocket("/ws/user")
async def user_websocket(
    websocket: WebSocket,
    token: str = Query(...)
):
    """
    WebSocket endpoint for user real-time notifications.

    Connect: ws://host/api/ws/user?token=<jwt_token>

    Receives notifications:
    - payment_success
    - certificate_ready
    - balance_updated
    - trust_level_upgrade
    - invitation_accepted
    - referral_bonus
    """
    # Verify token
    payload = verify_token(token)
    if not payload:
        await websocket.close(code=4001, reason="Invalid token")
        return

    user_id = payload.get("sub")
    if not user_id:
        await websocket.close(code=4001, reason="Invalid token")
        return

    # Connect user
    await ws_manager.connect_user(websocket, user_id)

    try:
        # Send initial connection confirmation
        await websocket.send_json({
            "type": "connected",
            "message": "Connected to VPN TEA real-time notifications",
            "user_id": user_id
        })

        # Keep connection alive and handle incoming messages
        while True:
            try:
                # Wait for messages (ping/pong or commands)
                data = await websocket.receive_text()

                # Handle ping
                if data == "ping":
                    await websocket.send_text("pong")

                # Could handle other commands here

            except WebSocketDisconnect:
                break

    except Exception as e:
        logger.error(f"WebSocket error for user {user_id}: {e}")
    finally:
        await ws_manager.disconnect_user(websocket, user_id)


@router.websocket("/ws/admin")
async def admin_websocket(
    websocket: WebSocket,
    token: str = Query(...)
):
    """
    WebSocket endpoint for admin real-time notifications.

    Connect: ws://host/api/ws/admin?token=<admin_jwt_token>

    Receives notifications:
    - new_order
    - new_user
    - new_violation
    - server_status_change
    """
    # Verify admin token
    payload = verify_token(token)
    if not payload or not payload.get("is_admin"):
        await websocket.close(code=4001, reason="Admin access required")
        return

    # Connect admin
    await ws_manager.connect_admin(websocket)

    try:
        # Send initial connection confirmation
        await websocket.send_json({
            "type": "connected",
            "message": "Connected to VPN TEA admin notifications",
            "connected_users": len(ws_manager.get_connected_users())
        })

        # Keep connection alive
        while True:
            try:
                data = await websocket.receive_text()

                if data == "ping":
                    await websocket.send_text("pong")

                # Admin can request connected users count
                if data == "status":
                    await websocket.send_json({
                        "type": "status",
                        "connected_users": ws_manager.get_connected_users(),
                        "admin_connections": len(ws_manager.admin_connections)
                    })

            except WebSocketDisconnect:
                break

    except Exception as e:
        logger.error(f"Admin WebSocket error: {e}")
    finally:
        await ws_manager.disconnect_admin(websocket)


@router.get("/ws/status")
async def websocket_status():
    """Get WebSocket connection status"""
    return {
        "connected_users": len(ws_manager.get_connected_users()),
        "admin_connections": len(ws_manager.admin_connections),
        "user_ids": ws_manager.get_connected_users()
    }
