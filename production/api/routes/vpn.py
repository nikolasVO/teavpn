"""
VPN session management routes
"""
import os
import uuid
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from core.dependencies import require_node_hook, get_db, get_current_user, get_admin_user, MAX_DEVICES_PER_CERT, require_node_hook

router = APIRouter(prefix="/vpn", tags=["VPN"])
logger = logging.getLogger(__name__)


class VPNConnectRequest(BaseModel):
    common_name: str
    client_ip: str
    server_id: Optional[str] = None
    device_id: Optional[str] = None


class VPNDisconnectRequest(BaseModel):
    common_name: str
    client_ip: str
    bytes_sent: int = 0
    bytes_received: int = 0
    duration_seconds: int = 0


@router.post("/connect")
async def vpn_client_connect(data: VPNConnectRequest, node=Depends(require_node_hook)):
    """
    Called by OpenVPN server via client-connect script.
    Validates certificate and enforces device limit.
    """
    db = get_db()
    now = datetime.now(timezone.utc)

    # Find certificate by common_name
    cert = await db.certificates.find_one({"common_name": data.common_name}, {"_id": 0})

    if not cert:
        logger.warning(f"VPN connect attempt with unknown cert: {data.common_name}")
        return {"allowed": False, "reason": "Certificate not found"}

    if cert.get("status") != "active":
        logger.warning(f"VPN connect with non-active cert: {data.common_name} status={cert.get('status')}")
        return {"allowed": False, "reason": f"Certificate status: {cert.get('status')}"}

    # Check expiry
    if cert.get("expires_at"):
        expires = datetime.fromisoformat(cert["expires_at"].replace('Z', '+00:00'))
        if now > expires:
            logger.warning(f"VPN connect with expired cert: {data.common_name}")
            return {"allowed": False, "reason": "Certificate expired"}

    # Get user and check subscription
    user = await db.users.find_one({"id": cert["user_id"]}, {"_id": 0})
    if not user:
        return {"allowed": False, "reason": "User not found"}

    if user.get("status") != "active":
        return {"allowed": False, "reason": f"User status: {user.get('status')}"}

    # Get device limit from subscription or default
    devices_limit = MAX_DEVICES_PER_CERT
    if user.get("subscription") and user["subscription"].get("devices_limit"):
        devices_limit = user["subscription"]["devices_limit"]

    # Count active sessions for this certificate
    active_sessions = await db.vpn_sessions.count_documents({
        "cert_id": cert["id"],
        "status": "active"
    })

    # Check device limit
    if active_sessions >= devices_limit:
        logger.warning(f"Device limit exceeded for cert {data.common_name}: {active_sessions}/{devices_limit}")

        # Log blocked attempt
        await db.vpn_blocked_attempts.insert_one({
            "id": str(uuid.uuid4()),
            "cert_id": cert["id"],
            "user_id": cert["user_id"],
            "common_name": data.common_name,
            "client_ip": data.client_ip,
            "reason": "device_limit_exceeded",
            "active_devices": active_sessions,
            "limit": devices_limit,
            "timestamp": now.isoformat()
        })

        return {
            "allowed": False,
            "reason": f"Device limit exceeded ({active_sessions}/{devices_limit})",
            "active_devices": active_sessions,
            "max_devices": devices_limit
        }

    # Create session record
    session = {
        "id": str(uuid.uuid4()),
        "cert_id": cert["id"],
        "user_id": cert["user_id"],
        "common_name": data.common_name,
        "client_ip": data.client_ip,
        "server_id": data.server_id or cert.get("server_id"),
        "device_id": data.device_id,
        "status": "active",
        "connected_at": now.isoformat(),
        "last_seen": now.isoformat(),
        "retention_at": now,
        "bytes_sent": 0,
        "bytes_received": 0
    }

    await db.vpn_sessions.insert_one(session)

    # Update server stats
    if data.server_id:
        await db.servers.update_one(
            {"id": data.server_id},
            {"$inc": {"current_clients": 1}}
        )

    return {
        "allowed": True,
        "reason": "Connected",
        "session_id": session["id"],
        "active_devices": active_sessions + 1,
        "max_devices": devices_limit
    }


@router.post("/disconnect")
async def vpn_client_disconnect(data: VPNDisconnectRequest, node=Depends(require_node_hook)):
    """
    Called by OpenVPN server via client-disconnect script.
    Closes the session and updates stats.
    """
    db = get_db()
    now = datetime.now(timezone.utc)

    # Find active session
    session = await db.vpn_sessions.find_one({
        "common_name": data.common_name,
        "client_ip": data.client_ip,
        "status": "active"
    }, {"_id": 0})

    if not session:
        return {"success": False, "reason": "Session not found"}

    # Calculate duration if not provided
    connected_at = datetime.fromisoformat(session["connected_at"].replace('Z', '+00:00'))
    duration = data.duration_seconds if data.duration_seconds > 0 else int((now - connected_at).total_seconds())

    # Update session
    await db.vpn_sessions.update_one(
        {"id": session["id"]},
        {"$set": {
            "status": "disconnected",
            "disconnected_at": now.isoformat(),
            "retention_at": now,
            "bytes_sent": data.bytes_sent,
            "bytes_received": data.bytes_received,
            "duration_seconds": duration
        }}
    )

    # Update server stats
    if session.get("server_id"):
        await db.servers.update_one(
            {"id": session["server_id"]},
            {"$inc": {"current_clients": -1}}
        )
        await db.servers.update_one(
            {"id": session["server_id"], "current_clients": {"$lt": 0}},
            {"$set": {"current_clients": 0}}
        )

    # Log to connection_logs for statistics
    log_entry = {
        "id": str(uuid.uuid4()),
        "session_id": session["id"],
        "user_id": session.get("user_id"),
        "cert_id": session.get("cert_id"),
        "server_id": session.get("server_id"),
        "client_ip": data.client_ip,
        "action": "session_complete",
        "duration_minutes": round(duration / 60, 2),
        "data_transferred_mb": round((data.bytes_sent + data.bytes_received) / (1024 * 1024), 2),
        "timestamp": now.isoformat()
    }
    await db.connection_logs.insert_one(log_entry)

    return {
        "success": True,
        "session_id": session["id"],
        "duration_seconds": duration,
        "bytes_total": data.bytes_sent + data.bytes_received
    }


@router.post("/heartbeat")
async def vpn_session_heartbeat(common_name: str, client_ip: str, node_hook=Depends(require_node_hook)):
    """
    Called periodically to update session last_seen timestamp.
    """
    db = get_db()
    now = datetime.now(timezone.utc)

    result = await db.vpn_sessions.update_one(
        {"common_name": common_name, "client_ip": client_ip, "status": "active"},
        {"$set": {"last_seen": now.isoformat(), "retention_at": now}}
    )

    return {"success": result.modified_count > 0}


@router.get("/sessions/{cert_id}")
async def get_certificate_sessions(cert_id: str, current_user: dict = Depends(get_current_user)):
    """Get active sessions for a certificate (user view)"""
    db = get_db()
    user_id = current_user["sub"]

    # Verify ownership
    cert = await db.certificates.find_one(
        {"id": cert_id, "user_id": user_id},
        {"_id": 0}
    )

    if not cert:
        raise HTTPException(status_code=404, detail="Certificate not found")

    sessions = await db.vpn_sessions.find(
        {"cert_id": cert_id, "status": "active"},
        {"_id": 0}
    ).to_list(10)

    return {
        "cert_id": cert_id,
        "max_devices": MAX_DEVICES_PER_CERT,
        "active_devices": len(sessions),
        "sessions": [
            {
                "id": s["id"],
                "client_ip": s["client_ip"],
                "connected_at": s["connected_at"],
                "last_seen": s.get("last_seen")
            }
            for s in sessions
        ]
    }


@router.post("/sessions/{session_id}/disconnect")
async def force_disconnect_session(session_id: str, current_user: dict = Depends(get_current_user)):
    """Force disconnect a session (user can disconnect their own sessions)"""
    db = get_db()
    user_id = current_user["sub"]

    session = await db.vpn_sessions.find_one(
        {"id": session_id, "user_id": user_id, "status": "active"},
        {"_id": 0}
    )

    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    now = datetime.now(timezone.utc)

    await db.vpn_sessions.update_one(
        {"id": session_id},
        {"$set": {
            "status": "force_disconnected",
            "disconnected_at": now.isoformat(),
            "retention_at": now,
            "disconnect_reason": "User requested"
        }}
    )

    # Update server stats
    if session.get("server_id"):
        await db.servers.update_one(
            {"id": session["server_id"]},
            {"$inc": {"current_clients": -1}}
        )

    return {"success": True, "message": "Session marked for disconnect"}


# ==================== ADMIN VPN ROUTES ====================

@router.get("/admin/sessions", tags=["Admin"])
async def admin_get_all_sessions(
    status: str = "active",
    limit: int = 100,
    admin: dict = Depends(get_admin_user)
):
    """Get all VPN sessions (admin view)"""
    db = get_db()
    query = {}
    if status:
        query["status"] = status

    sessions = await db.vpn_sessions.find(
        query,
        {"_id": 0}
    ).sort("connected_at", -1).to_list(limit)

    # Enrich with user info
    for session in sessions:
        if session.get("user_id"):
            user = await db.users.find_one(
                {"id": session["user_id"]},
                {"_id": 0, "full_name": 1, "first_name": 1, "username": 1}
            )
            session["user_name"] = user.get("full_name") or user.get("first_name") or user.get("username") if user else None

    # Get stats
    active_count = await db.vpn_sessions.count_documents({"status": "active"})

    return {
        "sessions": sessions,
        "active_count": active_count,
        "max_devices_per_cert": MAX_DEVICES_PER_CERT
    }


@router.get("/admin/blocked-attempts", tags=["Admin"])
async def admin_get_blocked_attempts(
    limit: int = 50,
    admin: dict = Depends(get_admin_user)
):
    """Get blocked connection attempts (device limit exceeded)"""
    db = get_db()
    attempts = await db.vpn_blocked_attempts.find(
        {},
        {"_id": 0}
    ).sort("timestamp", -1).to_list(limit)

    return {"attempts": attempts}


@router.post("/admin/cleanup-stale", tags=["Admin"])
async def admin_cleanup_stale_sessions(
    hours: int = 24,
    admin: dict = Depends(get_admin_user)
):
    """Cleanup stale sessions (no heartbeat for X hours)"""
    db = get_db()
    now = datetime.now(timezone.utc)
    cutoff = (now - timedelta(hours=hours)).isoformat()

    # Find stale sessions
    stale_sessions = await db.vpn_sessions.find(
        {"status": "active", "last_seen": {"$lt": cutoff}},
        {"_id": 0}
    ).to_list(1000)

    # Update them to disconnected
    result = await db.vpn_sessions.update_many(
        {"status": "active", "last_seen": {"$lt": cutoff}},
        {"$set": {
            "status": "stale_disconnected",
            "disconnected_at": now.isoformat(),
            "retention_at": now,
            "disconnect_reason": "Stale session cleanup"
        }}
    )

    # Update server counts
    for session in stale_sessions:
        if session.get("server_id"):
            await db.servers.update_one(
                {"id": session["server_id"]},
                {"$inc": {"current_clients": -1}}
            )

    return {
        "success": True,
        "cleaned": result.modified_count,
        "cutoff_hours": hours
    }
