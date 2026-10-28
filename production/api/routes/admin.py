"""
Admin routes for dashboard and management
"""
import os
import uuid
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks

from core.dependencies import get_db, get_admin_user, TRUST_LEVELS
from services.provisioning import provision_certificates

router = APIRouter(prefix="/admin", tags=["Admin"])
logger = logging.getLogger(__name__)


@router.get("/stats")
async def get_admin_stats(admin: dict = Depends(get_admin_user)):
    """Get dashboard statistics"""
    db = get_db()
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=7)
    month_start = today_start - timedelta(days=30)

    total_users = await db.users.count_documents({})
    active_certs = await db.certificates.count_documents({"status": "active"})

    today_orders = await db.orders.find({
        "status": "delivered",
        "paid_at": {"$gte": today_start.isoformat()}
    }, {"_id": 0, "amount": 1}).to_list(1000)

    week_orders = await db.orders.find({
        "status": "delivered",
        "paid_at": {"$gte": week_start.isoformat()}
    }, {"_id": 0, "amount": 1}).to_list(1000)

    month_orders = await db.orders.find({
        "status": "delivered",
        "paid_at": {"$gte": month_start.isoformat()}
    }, {"_id": 0, "amount": 1}).to_list(1000)

    servers = await db.servers.find({}, {"_id": 0, "name": 1, "country": 1, "max_clients": 1, "current_clients": 1}).to_list(100)

    # Xray stats
    xray_total = await db.xray_clients.count_documents({})
    xray_active = await db.xray_clients.count_documents({"status": "active"})

    # Get live xray traffic
    xray_traffic = {}
    try:
        import subprocess as _sp
        import json as _json
        result = _sp.run(["xray", "api", "statsquery", "-s", "127.0.0.1:10085"],
                        capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            data = _json.loads(result.stdout)
            for s in data.get("stat", []):
                name = s.get("name", "")
                val = s.get("value", 0)
                if "inbound>>>vless" in name:
                    if "uplink" in name:
                        xray_traffic["total_upload"] = val
                    elif "downlink" in name:
                        xray_traffic["total_download"] = val
    except:
        pass

    return {
        "total_users": total_users,
        "active_certificates": active_certs,
        "revenue": {
            "today": sum(o["amount"] for o in today_orders),
            "week": sum(o["amount"] for o in week_orders),
            "month": sum(o["amount"] for o in month_orders)
        },
        "servers": servers,
        "xray": {
            "total_clients": xray_total,
            "active_clients": xray_active,
            "traffic": xray_traffic
        }
    }


@router.get("/servers")
async def admin_get_servers(admin: dict = Depends(get_admin_user)):
    """Get all servers (admin)"""
    db = get_db()
    servers = await db.servers.find({}, {"_id": 0, "ssh_key_encrypted": 0, "ssh_password": 0}).to_list(100)
    return servers


@router.post("/servers")
async def admin_create_server(data: dict, admin: dict = Depends(get_admin_user)):
    """Create server (admin)"""
    db = get_db()
    server = {
        "id": str(uuid.uuid4()),
        "name": data.get("name"),
        "country": data.get("country"),
        "country_code": data.get("country_code"),
        "host": data.get("host"),
        "ssh_port": data.get("ssh_port", 22),
        "ssh_user": data.get("ssh_user", "root"),
        "ssh_password": data.get("ssh_password"),
        "openvpn_port": data.get("openvpn_port", 1194),
        "protocol": data.get("protocol", "UDP"),
        "max_clients": data.get("max_clients", 100),
        "current_clients": 0,
        "status": "active",
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.servers.insert_one(server)
    return {"id": server["id"], "name": server["name"]}


@router.put("/servers/{server_id}")
async def admin_update_server(server_id: str, data: dict, admin: dict = Depends(get_admin_user)):
    """Update server (admin)"""
    db = get_db()
    allowed_fields = ["name", "country", "country_code", "host", "ssh_port", "ssh_user",
                      "openvpn_port", "protocol", "max_clients", "status"]
    update_data = {k: v for k, v in data.items() if k in allowed_fields}

    result = await db.servers.update_one({"id": server_id}, {"$set": update_data})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Server not found")

    return {"success": True}


@router.delete("/servers/{server_id}")
async def admin_delete_server(server_id: str, admin: dict = Depends(get_admin_user)):
    """Delete server (admin)"""
    db = get_db()
    if admin.get("role") != "superadmin":
        raise HTTPException(status_code=403, detail="Superadmin required")

    result = await db.servers.delete_one({"id": server_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Server not found")

    return {"success": True}


@router.get("/plans")
async def admin_get_plans(admin: dict = Depends(get_admin_user)):
    """Get all plans (admin)"""
    db = get_db()
    plans = await db.plans.find({}, {"_id": 0}).to_list(100)
    return plans


@router.post("/plans")
async def admin_create_plan(data: dict, admin: dict = Depends(get_admin_user)):
    """Create plan (admin)"""
    db = get_db()
    if admin.get("role") != "superadmin":
        raise HTTPException(status_code=403, detail="Superadmin required")

    plan = {
        "id": str(uuid.uuid4()),
        "name": data.get("name"),
        "duration_days": data.get("duration_days"),
        "price": data.get("price"),
        "currency": data.get("currency", "KZT"),
        "devices_included": data.get("devices_included", 1),
        "extra_device_price": data.get("extra_device_price", 0),
        "features": data.get("features", []),
        "popular": data.get("popular", False),
        "active": True,
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.plans.insert_one(plan)
    return {"id": plan["id"], "name": plan["name"]}


@router.put("/plans/{plan_id}")
async def admin_update_plan(plan_id: str, data: dict, admin: dict = Depends(get_admin_user)):
    """Update plan (admin)"""
    db = get_db()
    if admin.get("role") != "superadmin":
        raise HTTPException(status_code=403, detail="Superadmin required")

    allowed_fields = ["name", "duration_days", "price", "currency", "devices_included",
                      "extra_device_price", "features", "popular", "active"]
    update_data = {k: v for k, v in data.items() if k in allowed_fields}

    result = await db.plans.update_one({"id": plan_id}, {"$set": update_data})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Plan not found")

    return {"success": True}


@router.delete("/plans/{plan_id}")
async def admin_delete_plan(plan_id: str, admin: dict = Depends(get_admin_user)):
    """Delete plan (admin)"""
    db = get_db()
    if admin.get("role") != "superadmin":
        raise HTTPException(status_code=403, detail="Superadmin required")

    result = await db.plans.delete_one({"id": plan_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Plan not found")

    return {"success": True}


@router.get("/orders")
async def admin_get_orders(admin: dict = Depends(get_admin_user), status: Optional[str] = None, limit: int = 50):
    """Get orders (admin)"""
    db = get_db()
    query = {}
    if status:
        query["status"] = status

    pipeline = [
        {"$match": query},
        {"$lookup": {
            "from": "users",
            "localField": "user_id",
            "foreignField": "id",
            "as": "user"
        }},
        {"$lookup": {
            "from": "plans",
            "localField": "plan_id",
            "foreignField": "id",
            "as": "plan"
        }},
        {"$lookup": {
            "from": "servers",
            "localField": "server_id",
            "foreignField": "id",
            "as": "server"
        }},
        {"$unwind": {"path": "$user", "preserveNullAndEmptyArrays": True}},
        {"$unwind": {"path": "$plan", "preserveNullAndEmptyArrays": True}},
        {"$unwind": {"path": "$server", "preserveNullAndEmptyArrays": True}},
        {"$project": {
            "_id": 0,
            "id": 1,
            "amount": 1,
            "currency": 1,
            "status": 1,
            "devices": 1,
            "created_at": 1,
            "paid_at": 1,
            "user_telegram_id": "$user.telegram_id",
            "user_username": "$user.username",
            "plan_name": "$plan.name",
            "server_name": "$server.name"
        }},
        {"$sort": {"created_at": -1}},
        {"$limit": limit}
    ]

    orders = await db.orders.aggregate(pipeline).to_list(limit)
    return orders


@router.post("/orders/{order_id}/reissue")
async def admin_reissue_order(order_id: str, admin: dict = Depends(get_admin_user), background_tasks: BackgroundTasks = None):
    await provision_certificates(order_id)
    return {'success':True,'status':'queued'}


@router.post("/certificates/{cert_id}/regenerate")
async def admin_regenerate_certificate(cert_id: str, admin: dict = Depends(get_admin_user)):
    """Regenerate a single certificate with real VPN config"""
    db = get_db()

    cert = await db.certificates.find_one({"id": cert_id}, {"_id": 0})
    if not cert:
        raise HTTPException(status_code=404, detail="Certificate not found")

    server = await db.servers.find_one({"id": cert.get("server_id")}, {"_id": 0})
    if not server:
        raise HTTPException(status_code=404, detail="Server not found")

    # Import provisioning function
    from services.provisioning import generate_ovpn_config

    common_name = cert.get("common_name") or f"vpn_{cert['user_id'][:8]}_{cert_id[:8]}"

    # Generate new config
    config_content, is_real = generate_ovpn_config(server, common_name, retry_count=5)

    # Update certificate
    await db.certificates.update_one(
        {"id": cert_id},
        {"$set": {
            "config_content": config_content,
            "is_real_certificate": is_real,
            "regenerated_at": datetime.now(timezone.utc).isoformat(),
            "regenerated_by": admin.get("sub")
        }}
    )

    return {
        "success": True,
        "is_real_certificate": is_real,
        "common_name": common_name,
        "server": server.get("name")
    }


@router.post("/users/{user_id}/regenerate-all-certs")
async def admin_regenerate_user_certs(user_id: str, admin: dict = Depends(get_admin_user)):
    """Regenerate all certificates for a user with real VPN configs"""
    db = get_db()

    user = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    certs = await db.certificates.find(
        {"user_id": user_id, "status": "active"},
        {"_id": 0}
    ).to_list(50)

    if not certs:
        raise HTTPException(status_code=404, detail="No active certificates found")

    from services.provisioning import generate_ovpn_config

    results = []
    for cert in certs:
        server = await db.servers.find_one({"id": cert.get("server_id")}, {"_id": 0})
        if not server:
            results.append({"cert_id": cert["id"], "success": False, "error": "Server not found"})
            continue

        common_name = cert.get("common_name") or f"vpn_{user_id[:8]}_{cert['id'][:8]}"

        try:
            config_content, is_real = generate_ovpn_config(server, common_name, retry_count=3)

            await db.certificates.update_one(
                {"id": cert["id"]},
                {"$set": {
                    "config_content": config_content,
                    "is_real_certificate": is_real,
                    "regenerated_at": datetime.now(timezone.utc).isoformat()
                }}
            )

            results.append({
                "cert_id": cert["id"],
                "server": server.get("name"),
                "success": True,
                "is_real": is_real
            })
        except Exception as e:
            results.append({"cert_id": cert["id"], "success": False, "error": str(e)})

    real_count = sum(1 for r in results if r.get("is_real"))

    return {
        "success": True,
        "user_id": user_id,
        "total_certs": len(certs),
        "real_certs": real_count,
        "demo_certs": len(results) - real_count,
        "results": results
    }


@router.post("/certificates/regenerate-all-demo")
async def admin_regenerate_all_demo_certs(admin: dict = Depends(get_admin_user), background_tasks: BackgroundTasks = None):
    """
    Find and regenerate all DEMO certificates with real VPN configs.
    This is a long-running operation.
    """
    db = get_db()

    if admin.get("role") != "superadmin":
        raise HTTPException(status_code=403, detail="Superadmin required")

    # Find all certificates with DEMO content
    demo_certs = []
    async for cert in db.certificates.find({"status": "active"}, {"_id": 0}):
        config = cert.get("config_content", "")
        if "DEMO" in config:
            demo_certs.append(cert)

    if not demo_certs:
        return {"success": True, "message": "No DEMO certificates found", "count": 0}

    # Start regeneration in background
    async def regenerate_demo_certs():
        from services.provisioning import generate_ovpn_config
        results = {"success": 0, "failed": 0, "errors": []}

        for cert in demo_certs:
            try:
                server = await db.servers.find_one({"id": cert.get("server_id")}, {"_id": 0})
                if not server:
                    results["errors"].append(f"{cert['id'][:8]}: Server not found")
                    results["failed"] += 1
                    continue

                common_name = cert.get("common_name") or f"vpn_{cert['user_id'][:8]}_{cert['id'][:8]}"
                config_content, is_real = generate_ovpn_config(server, common_name, retry_count=3)

                await db.certificates.update_one(
                    {"id": cert["id"]},
                    {"$set": {
                        "config_content": config_content,
                        "is_real_certificate": is_real,
                        "regenerated_at": datetime.now(timezone.utc).isoformat()
                    }}
                )

                if is_real:
                    results["success"] += 1
                else:
                    results["failed"] += 1
                    results["errors"].append(f"{cert['id'][:8]}: Still DEMO")

            except Exception as e:
                results["failed"] += 1
                results["errors"].append(f"{cert['id'][:8]}: {str(e)}")

        # Log results
        logger.info(f"DEMO cert regeneration complete: {results['success']} success, {results['failed']} failed")

    if background_tasks:
        background_tasks.add_task(regenerate_demo_certs)
        return {
            "success": True,
            "message": f"Regeneration started for {len(demo_certs)} DEMO certificates",
            "demo_count": len(demo_certs),
            "background": True
        }
    else:
        await regenerate_demo_certs()
        return {
            "success": True,
            "message": "Regeneration complete",
            "demo_count": len(demo_certs)
        }


@router.get("/users")
async def admin_get_users(admin: dict = Depends(get_admin_user), limit: int = 50):
    """Get users (admin)"""
    db = get_db()
    pipeline = [
        {"$lookup": {
            "from": "certificates",
            "localField": "id",
            "foreignField": "user_id",
            "as": "certificates"
        }},
        {"$project": {
            "_id": 0,
            "id": 1,
            "telegram_id": 1,
            "username": 1,
            "first_name": 1,
            "full_name": 1,
            "balance": 1,
            "trust_level": 1,
            "status": 1,
            "created_at": 1,
            "certificates_count": {"$size": "$certificates"},
            "active_certificates": {
                "$size": {
                    "$filter": {
                        "input": "$certificates",
                        "cond": {"$eq": ["$$this.status", "active"]}
                    }
                }
            }
        }},
        {"$sort": {"created_at": -1}},
        {"$limit": limit}
    ]

    users = await db.users.aggregate(pipeline).to_list(limit)
    return users


@router.get("/certificates")
async def admin_get_certificates(admin: dict = Depends(get_admin_user), status: Optional[str] = None, limit: int = 50):
    """Get certificates (admin)"""
    db = get_db()
    query = {}
    if status:
        query["status"] = status

    pipeline = [
        {"$match": query},
        {"$lookup": {
            "from": "users",
            "localField": "user_id",
            "foreignField": "id",
            "as": "user"
        }},
        {"$lookup": {
            "from": "servers",
            "localField": "server_id",
            "foreignField": "id",
            "as": "server"
        }},
        {"$unwind": {"path": "$user", "preserveNullAndEmptyArrays": True}},
        {"$unwind": {"path": "$server", "preserveNullAndEmptyArrays": True}},
        {"$project": {
            "_id": 0,
            "id": 1,
            "common_name": 1,
            "name": 1,
            "status": 1,
            "auto_renew": 1,
            "issued_at": 1,
            "expires_at": 1,
            "user_telegram_id": "$user.telegram_id",
            "user_username": "$user.username",
            "user_first_name": "$user.first_name",
            "server_name": "$server.name",
            "server_country": "$server.country"
        }},
        {"$sort": {"issued_at": -1}},
        {"$limit": limit}
    ]

    certificates = await db.certificates.aggregate(pipeline).to_list(limit)
    return certificates


@router.post("/certificates/{cert_id}/revoke")
async def admin_revoke_certificate(cert_id: str, admin: dict = Depends(get_admin_user)):
    """Revoke certificate (admin)"""
    db = get_db()
    cert = await db.certificates.find_one({"id": cert_id}, {"_id": 0})
    if not cert:
        raise HTTPException(status_code=404, detail="Certificate not found")

    now = datetime.now(timezone.utc)
    await db.certificates.update_one(
        {"id": cert_id},
        {"$set": {"status": "revoked", "revoked_at": now.isoformat()}}
    )

    await db.servers.update_one(
        {"id": cert["server_id"]},
        {"$inc": {"current_clients": -1}}
    )

    return {"success": True}


@router.post("/certificates/{cert_id}/extend")
async def admin_extend_certificate(cert_id: str, days: int, admin: dict = Depends(get_admin_user)):
    """Extend certificate expiry (admin)"""
    db = get_db()
    cert = await db.certificates.find_one({"id": cert_id}, {"_id": 0})
    if not cert:
        raise HTTPException(status_code=404, detail="Certificate not found")

    current_expires = datetime.fromisoformat(cert["expires_at"].replace('Z', '+00:00')) if isinstance(cert["expires_at"], str) else cert["expires_at"]
    new_expires = current_expires + timedelta(days=days)

    await db.certificates.update_one(
        {"id": cert_id},
        {"$set": {"expires_at": new_expires.isoformat(), "status": "active"}}
    )

    return {"success": True, "new_expires_at": new_expires.isoformat()}


@router.get("/promo-codes")
async def admin_get_promo_codes(admin: dict = Depends(get_admin_user)):
    """Get promo codes (admin)"""
    db = get_db()
    codes = await db.promo_codes.find({}, {"_id": 0}).to_list(100)
    return codes


@router.post("/promo-codes")
async def admin_create_promo_code(data: dict, admin: dict = Depends(get_admin_user)):
    """Create promo code (admin)"""
    db = get_db()
    if admin.get("role") != "superadmin":
        raise HTTPException(status_code=403, detail="Superadmin required")

    promo = {
        "id": str(uuid.uuid4()),
        "code": data.get("code", "").upper(),
        "discount_percent": data.get("discount_percent", 0),
        "discount_amount": data.get("discount_amount", 0),
        "max_uses": data.get("max_uses", 0),
        "uses": 0,
        "min_amount": data.get("min_amount", 0),
        "valid_from": datetime.now(timezone.utc).isoformat(),
        "valid_until": data.get("valid_until"),
        "active": True
    }

    await db.promo_codes.insert_one(promo)
    promo.pop("_id", None)
    return promo


@router.delete("/promo-codes/{code}")
async def admin_delete_promo_code(code: str, admin: dict = Depends(get_admin_user)):
    """Delete promo code (admin)"""
    db = get_db()
    result = await db.promo_codes.delete_one({"code": code.upper()})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Promo code not found")

    return {"success": True}


# ==================== CLUB ADMIN ====================

@router.get("/club/members")
async def admin_get_club_members(admin: dict = Depends(get_admin_user)):
    """Get club members (admin)"""
    db = get_db()
    members = await db.users.find(
        {},
        {"_id": 0, "id": 1, "telegram_id": 1, "full_name": 1, "first_name": 1, "username": 1,
         "trust_level": 1, "status": 1, "reputation_score": 1, "invited_by_id": 1, "created_at": 1}
    ).sort("created_at", -1).to_list(500)

    for member in members:
        if member.get("invited_by_id"):
            inviter = await db.users.find_one(
                {"id": member["invited_by_id"]},
                {"_id": 0, "full_name": 1, "first_name": 1}
            )
            member["inviter_name"] = (inviter.get("full_name") or inviter.get("first_name")) if inviter else None
        member["invitees_count"] = await db.users.count_documents({"invited_by_id": member["id"]})

    return members


@router.get("/club/stats")
async def admin_get_club_stats(admin: dict = Depends(get_admin_user)):
    """Get TEA CLUB statistics"""
    db = get_db()
    total_members = await db.users.count_documents({})
    active_members = await db.users.count_documents({"status": "active"})
    suspended_members = await db.users.count_documents({"status": "suspended"})

    newcomers = await db.users.count_documents({"trust_level": "newcomer"})
    members = await db.users.count_documents({"trust_level": "member"})
    trusted = await db.users.count_documents({"trust_level": "trusted"})
    vips = await db.users.count_documents({"trust_level": "vip"})

    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    invitations_this_month = await db.invitations.count_documents({
        "created_at": {"$gte": month_start.isoformat()}
    })

    total_violations = await db.violations.count_documents({})

    return {
        "total_members": total_members,
        "active_members": active_members,
        "suspended_members": suspended_members,
        "by_trust_level": {
            "newcomer": newcomers,
            "member": members,
            "trusted": trusted,
            "vip": vips
        },
        "invitations_this_month": invitations_this_month,
        "total_violations": total_violations
    }


@router.post("/club/update-trust-level")
async def admin_update_trust_level(user_id: str, new_level: str, admin: dict = Depends(get_admin_user)):
    """Update user's trust level (admin)"""
    db = get_db()
    if new_level not in TRUST_LEVELS:
        raise HTTPException(status_code=400, detail="Invalid trust level")

    result = await db.users.update_one(
        {"id": user_id},
        {"$set": {"trust_level": new_level}}
    )

    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="User not found")

    return {"success": True, "new_level": new_level}


@router.post("/generate-certs-for-server/{server_id}")
async def admin_generate_certs_for_new_server(server_id: str, admin: dict = Depends(get_admin_user)):
    """
    Generate certificates for a new server for all users with active subscriptions.
    Use this when adding a new server location.
    """
    db = get_db()

    # Get the server
    server = await db.servers.find_one({"id": server_id}, {"_id": 0})
    if not server:
        raise HTTPException(status_code=404, detail="Server not found")

    from services.provisioning import generate_ovpn_config
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)

    # Find all users with active certificates (means they have active subscription)
    active_certs = await db.certificates.find(
        {"status": "active"},
        {"_id": 0, "user_id": 1, "expires_at": 1, "order_id": 1}
    ).to_list(1000)

    # Group by user_id and get the latest expiry
    user_subscriptions = {}
    for cert in active_certs:
        user_id = cert["user_id"]
        if user_id not in user_subscriptions:
            user_subscriptions[user_id] = cert
        else:
            # Keep the one with latest expiry
            existing_expiry = user_subscriptions[user_id].get("expires_at", "")
            new_expiry = cert.get("expires_at", "")
            if new_expiry > existing_expiry:
                user_subscriptions[user_id] = cert

    created_count = 0
    skipped_count = 0

    for user_id, cert_info in user_subscriptions.items():
        # Check if user already has cert for this server
        existing = await db.certificates.find_one({
            "user_id": user_id,
            "server_id": server_id,
            "status": "active"
        })

        if existing:
            skipped_count += 1
            continue

        # Generate new certificate
        common_name = f"vpn_{user_id[:8]}_{server.get('country_code', 'XX')}_{str(uuid.uuid4())[:8]}"
        config_content = generate_ovpn_config(server, common_name)

        new_cert = {
            "id": str(uuid.uuid4()),
            "user_id": user_id,
            "server_id": server_id,
            "order_id": cert_info.get("order_id"),
            "common_name": common_name,
            "name": f"{server.get('country', 'VPN')} - {server.get('name', 'Server')}",
            "config_content": config_content,
            "status": "active",
            "issued_at": now.isoformat(),
            "expires_at": cert_info.get("expires_at")  # Same expiry as existing subscription
        }

        await db.certificates.insert_one(new_cert)
        created_count += 1

        # Update server client count
        await db.servers.update_one(
            {"id": server_id},
            {"$inc": {"current_clients": 1}}
        )

    return {
        "success": True,
        "server": server.get("name"),
        "country": server.get("country"),
        "certificates_created": created_count,
        "users_skipped": skipped_count,
        "total_active_users": len(user_subscriptions)
    }



@router.post("/upgrade-certs-with-fallback")
async def admin_upgrade_certs_with_fallback(admin: dict = Depends(get_admin_user)):
    """
    Upgrade all existing certificates to include UDP/TCP fallback.
    This updates config_content in database so users get new config on next download.
    """
    db = get_db()
    from datetime import datetime, timezone

    # Get all active certificates
    certs = await db.certificates.find({"status": "active"}, {"_id": 0}).to_list(10000)

    updated_count = 0
    errors = []

    # Server configs for fallback
    server_configs = {
        "93.188.206.85": {"udp_port": 50080, "tcp_port": 1443, "country": "Kazakhstan"},
        "91.217.149.223": {"udp_port": 50080, "tcp_port": 1443, "country": "Germany"},
    }

    for cert in certs:
        try:
            # Get server info
            server = await db.servers.find_one({"id": cert.get("server_id")}, {"_id": 0})
            if not server:
                continue

            host = server.get("host", "93.188.206.85")
            config = server_configs.get(host, {"udp_port": 50080, "tcp_port": 1443, "country": "VPN"})
            common_name = cert.get("common_name", f"vpn_user_{cert.get('id', 'unknown')[:8]}")

            # Generate new config with fallback
            new_config = f"""client
dev tun
tun-mtu 1420

# Auto fallback: UDP (fast) -> TCP (stable for WiFi)
remote {host} {config['udp_port']} udp
remote {host} {config['tcp_port']} tcp

# Connection settings
remote-random-hostname
resolv-retry infinite
connect-retry 2
connect-retry-max 3
nobind
persist-key
persist-tun
remote-cert-tls server
cipher AES-128-GCM
auth SHA256
verb 3

# Client: {common_name}
# Upgraded: {datetime.now(timezone.utc).isoformat()}
# Server: {config['country']}
# Fallback enabled: UDP:{config['udp_port']} -> TCP:{config['tcp_port']}

"""
            # If there's existing config with certificates, preserve them
            old_config = cert.get("config_content", "")
            if "<ca>" in old_config:
                # Extract and preserve CA, cert, and key sections
                ca_start = old_config.find("<ca>")
                if ca_start != -1:
                    new_config += old_config[ca_start:]
            else:
                # Add placeholder
                new_config += """<ca>
-----BEGIN CERTIFICATE-----
CERTIFICATE_DATA
-----END CERTIFICATE-----
</ca>

<cert>
-----BEGIN CERTIFICATE-----
CERTIFICATE_DATA
-----END CERTIFICATE-----
</cert>

<key>
-----BEGIN PRIVATE KEY-----
KEY_DATA
-----END PRIVATE KEY-----
</key>
"""

            # Update in database
            await db.certificates.update_one(
                {"id": cert["id"]},
                {"$set": {
                    "config_content": new_config,
                    "fallback_enabled": True,
                    "upgraded_at": datetime.now(timezone.utc).isoformat()
                }}
            )
            updated_count += 1

        except Exception as e:
            errors.append({"cert_id": cert.get("id"), "error": str(e)})

    return {
        "success": True,
        "certificates_updated": updated_count,
        "total_active": len(certs),
        "errors": errors[:10] if errors else []
    }


@router.post("/telegram/broadcast")
async def admin_telegram_broadcast(data: dict, admin: dict = Depends(get_admin_user)):
    """
    Send broadcast message to all users via Telegram.

    Request body:
    {
        "message": "Your message text here (HTML supported)",
        "test_mode": false,  // If true, sends only to admin
        "target_telegram_id": null  // Optional: send to specific user only
    }
    """
    db = get_db()

    if admin.get("role") != "superadmin":
        raise HTTPException(status_code=403, detail="Superadmin required for broadcasts")

    message = data.get("message", "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="Message is required")

    test_mode = data.get("test_mode", False)
    target_telegram_id = data.get("target_telegram_id")

    # Import telegram bot
    try:
        from telegram_bot import send_message, is_configured
        if not is_configured():
            raise HTTPException(status_code=500, detail="Telegram bot not configured")
    except ImportError:
        raise HTTPException(status_code=500, detail="Telegram bot module not available")

    results = {
        "success": 0,
        "failed": 0,
        "errors": [],
        "recipients": []
    }

    # Get target users
    if target_telegram_id:
        # Send to specific user
        users = [{"telegram_id": str(target_telegram_id)}]
    elif test_mode:
        # Get admin's telegram_id for test
        admin_user = await db.users.find_one({"id": admin.get("sub")}, {"_id": 0, "telegram_id": 1})
        if not admin_user or not admin_user.get("telegram_id"):
            raise HTTPException(status_code=400, detail="Admin telegram_id not found for test mode")
        users = [{"telegram_id": admin_user["telegram_id"]}]
    else:
        # Get all users with valid telegram_id (not pending, not dev)
        users = await db.users.find(
            {
                "telegram_id": {
                    "$exists": True,
                    "$ne": None,
                    "$not": {"$regex": "^(pending_|dev_)"}
                }
            },
            {"_id": 0, "telegram_id": 1, "first_name": 1, "username": 1}
        ).to_list(10000)

    logger.info(f"Broadcasting to {len(users)} users. Test mode: {test_mode}")

    # Send messages
    for user in users:
        telegram_id = user.get("telegram_id")
        if not telegram_id:
            continue

        try:
            # Convert to int (Telegram requires numeric chat_id)
            chat_id = int(telegram_id)
            result = await send_message(chat_id=chat_id, text=message, parse_mode="HTML")

            if result.get("ok"):
                results["success"] += 1
                results["recipients"].append({
                    "telegram_id": telegram_id,
                    "status": "sent"
                })
                logger.info(f"Sent to {telegram_id}: OK")
            else:
                results["failed"] += 1
                error_msg = result.get("description", str(result))
                results["errors"].append({
                    "telegram_id": telegram_id,
                    "error": error_msg
                })
                logger.warning(f"Failed to send to {telegram_id}: {error_msg}")
        except ValueError:
            results["failed"] += 1
            results["errors"].append({
                "telegram_id": telegram_id,
                "error": "Invalid telegram_id format (not numeric)"
            })
        except Exception as e:
            results["failed"] += 1
            results["errors"].append({
                "telegram_id": telegram_id,
                "error": str(e)
            })
            logger.error(f"Error sending to {telegram_id}: {e}")

    # Save broadcast to history
    broadcast_record = {
        "id": str(uuid.uuid4()),
        "admin_id": admin.get("sub"),
        "message": message[:500],  # Limit stored message length
        "target_type": "single" if target_telegram_id else ("test" if test_mode else "all"),
        "target_telegram_id": target_telegram_id,
        "total_recipients": len(users),
        "sent": results["success"],
        "failed": results["failed"],
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.broadcast_history.insert_one(broadcast_record)

    return {
        "success": True,
        "test_mode": test_mode,
        "total_recipients": len(users),
        "sent": results["success"],
        "failed": results["failed"],
        "errors": results["errors"][:20]  # Limit errors in response
    }


@router.get("/telegram/broadcast-history")
async def admin_get_broadcast_history(limit: int = 20, admin: dict = Depends(get_admin_user)):
    """Get broadcast history"""
    db = get_db()

    history = await db.broadcast_history.find(
        {},
        {"_id": 0}
    ).sort("created_at", -1).limit(limit).to_list(limit)

    # Enrich with admin info
    for item in history:
        if item.get("admin_id"):
            admin_user = await db.users.find_one(
                {"id": item["admin_id"]},
                {"_id": 0, "username": 1, "first_name": 1}
            )
            item["admin_name"] = admin_user.get("username") or admin_user.get("first_name") if admin_user else "Unknown"

    return history


@router.post("/consolidate-country-certs")
async def admin_consolidate_country_certs(admin: dict = Depends(get_admin_user)):
    """
    Consolidate UDP and TCP certificates per country into single certs with fallback.
    Removes duplicate TCP-only certificates.
    """
    db = get_db()

    # Find all users with both UDP and TCP certs for same country
    users = await db.users.find({}, {"_id": 0, "id": 1}).to_list(10000)

    consolidated = 0
    removed = 0

    for user in users:
        user_id = user["id"]

        # Get user's certificates grouped by country
        certs = await db.certificates.find(
            {"user_id": user_id, "status": "active"},
            {"_id": 0}
        ).to_list(100)

        # Group by server host (country)
        by_host = {}
        for cert in certs:
            server = await db.servers.find_one({"id": cert.get("server_id")}, {"_id": 0})
            if server:
                host = server.get("host", "unknown")
                if host not in by_host:
                    by_host[host] = []
                by_host[host].append({"cert": cert, "server": server})

        # For each host, keep only UDP cert (with fallback) and remove TCP-only
        for host, items in by_host.items():
            udp_certs = [i for i in items if i["server"].get("protocol") == "UDP"]
            tcp_certs = [i for i in items if i["server"].get("protocol") == "TCP"]

            # If user has both UDP and TCP for same host, remove TCP cert
            if udp_certs and tcp_certs:
                for tcp_item in tcp_certs:
                    await db.certificates.update_one(
                        {"id": tcp_item["cert"]["id"]},
                        {"$set": {"status": "consolidated", "consolidated_into": udp_certs[0]["cert"]["id"]}}
                    )
                    removed += 1
                consolidated += 1

    return {
        "success": True,
        "users_consolidated": consolidated,
        "tcp_certs_removed": removed
    }


@router.post("/regenerate-cert-configs")
async def admin_regenerate_cert_configs(admin: dict = Depends(get_admin_user)):
    """
    Regenerate all active certificate configs with UDP/TCP fallback.
    This updates the config_content field without revoking certificates.
    """
    db = get_db()

    # Import provisioner
    try:
        from vpn_provisioner import generate_client_certificate, check_server_connection, VPN_SERVERS
        import os

        # Set passwords
        VPN_SERVERS["KZ-1"]["ssh_password"] = os.environ.get("VPN_SERVER_KZ1_PASSWORD", "")
        VPN_SERVERS["DE-1"]["ssh_password"] = os.environ.get("VPN_SERVER_DE1_PASSWORD", "")

        provisioner_available = True
    except ImportError:
        provisioner_available = False

    if not provisioner_available:
        raise HTTPException(status_code=500, detail="VPN provisioner not available")

    # Server mapping
    server_mapping = {
        "93.188.206.85": "KZ-1",
        "91.217.149.223": "DE-1"
    }

    results = {
        "updated": 0,
        "failed": 0,
        "skipped": 0,
        "errors": []
    }

    # Get all active certificates
    certs = await db.certificates.find(
        {"status": "active"},
        {"_id": 0}
    ).to_list(10000)

    for cert in certs:
        server = await db.servers.find_one({"id": cert.get("server_id")}, {"_id": 0})
        if not server:
            results["skipped"] += 1
            continue

        host = server.get("host")
        server_id = server_mapping.get(host)

        if not server_id:
            results["skipped"] += 1
            continue

        # Check connection
        try:
            conn_ok, conn_msg = check_server_connection(server_id)
            if not conn_ok:
                results["failed"] += 1
                results["errors"].append(f"{cert['id'][:8]}: Connection failed - {conn_msg}")
                continue
        except Exception as e:
            results["failed"] += 1
            results["errors"].append(f"{cert['id'][:8]}: {str(e)}")
            continue

        # Generate new config using existing common_name
        common_name = cert.get("common_name")
        if not common_name:
            results["skipped"] += 1
            continue

        try:
            success, new_config = generate_client_certificate(server_id, common_name)

            if success and new_config:
                # Update certificate
                await db.certificates.update_one(
                    {"id": cert["id"]},
                    {"$set": {
                        "config_content": new_config,
                        "fallback_enabled": True,
                        "config_updated_at": datetime.now(timezone.utc).isoformat()
                    }}
                )
                results["updated"] += 1
            else:
                results["failed"] += 1
                results["errors"].append(f"{cert['id'][:8]}: Config generation failed")
        except Exception as e:
            results["failed"] += 1
            results["errors"].append(f"{cert['id'][:8]}: {str(e)}")

    return {
        "success": True,
        "total_certs": len(certs),
        "updated": results["updated"],
        "failed": results["failed"],
        "skipped": results["skipped"],
        "errors": results["errors"][:20]
    }



# ==================== MONITORING ENDPOINTS ====================

@router.get("/risk-zones")
async def admin_get_risk_zones(admin: dict = Depends(get_admin_user)):
    """Get users in risk zones (accessing blocked content frequently)"""
    db = get_db()
    # Return empty for now - can be implemented based on DNS logs
    return []


@router.get("/stats/top-sites")
async def admin_get_top_sites(admin: dict = Depends(get_admin_user)):
    """Get top visited sites"""
    db = get_db()
    # Return empty for now
    return []


@router.get("/alerts")
async def admin_get_alerts(status: str = None, admin: dict = Depends(get_admin_user)):
    """Get system alerts"""
    db = get_db()
    query = {}
    if status:
        query["status"] = status
    alerts = await db.alerts.find(query, {"_id": 0}).sort("created_at", -1).limit(50).to_list(50)
    return alerts


@router.post("/alerts/{alert_id}/resolve")
async def admin_resolve_alert(alert_id: str, admin: dict = Depends(get_admin_user)):
    """Resolve an alert"""
    db = get_db()
    result = await db.alerts.update_one(
        {"id": alert_id},
        {"$set": {"status": "resolved", "resolved_at": datetime.now(timezone.utc).isoformat()}}
    )
    return {"success": result.modified_count > 0}


# ==================== RKN ENDPOINTS ====================

@router.get("/rkn/stats")
async def admin_get_rkn_stats(admin: dict = Depends(get_admin_user)):
    """Get RKN blocklist statistics"""
    db = get_db()

    blocked_count = await db.rkn_blocked_domains.count_documents({})
    dns_state = await db.dns_monitor_state.find_one({}, {"_id": 0})

    # Get last import from rkn_import_log
    last_import_log = await db.rkn_import_log.find_one(
        {},
        {"_id": 0},
        sort=[("imported_at", -1)]
    )

    # Get cache size from dns_cache
    cache_count = await db.dns_cache.count_documents({})

    return {
        "blocked_domains": blocked_count,
        "cache_size": cache_count,
        "last_import": last_import_log.get("imported_at") if last_import_log else None
    }


@router.post("/rkn/check-domain")
async def admin_check_domain_rkn(domain: str = None, admin: dict = Depends(get_admin_user)):
    """Check if domain is in RKN blocklist"""
    db = get_db()

    if not domain:
        raise HTTPException(status_code=400, detail="Domain required")

    domain = domain.lower().strip()

    # Check exact match
    blocked = await db.rkn_blocked_domains.find_one({"domain": domain}, {"_id": 0})

    if blocked:
        return {"blocked": True, "domain": domain, "reason": blocked.get("reason", "RKN blocklist")}

    # Check parent domains
    parts = domain.split(".")
    for i in range(1, len(parts)):
        parent = ".".join(parts[i:])
        blocked = await db.rkn_blocked_domains.find_one({"domain": parent}, {"_id": 0})
        if blocked:
            return {"blocked": True, "domain": parent, "reason": "Parent domain blocked"}

    return {"blocked": False, "domain": domain}


@router.post("/rkn/add-blocked")
async def admin_add_blocked_domain(domain: str = None, reason: str = None, admin: dict = Depends(get_admin_user)):
    """Add domain to blocklist"""
    db = get_db()

    if not domain:
        raise HTTPException(status_code=400, detail="Domain required")

    domain = domain.lower().strip()

    await db.rkn_blocked_domains.update_one(
        {"domain": domain},
        {"$set": {
            "domain": domain,
            "reason": reason or "Manually added",
            "added_at": datetime.now(timezone.utc).isoformat(),
            "added_by": admin.get("sub")
        }},
        upsert=True
    )

    return {"success": True, "domain": domain}


@router.post("/rkn/import")
async def admin_import_rkn(admin: dict = Depends(get_admin_user)):
    """Import RKN blocklist with sample domains"""
    db = get_db()

    # Sample blocked domains
    sample_domains = [
        {"domain": "rutracker.org", "reason": "Пиратский контент"},
        {"domain": "linkedin.com", "reason": "Нарушение законодательства о персональных данных"},
        {"domain": "telegram.org", "reason": "Исторически заблокирован"},
        {"domain": "pornhub.com", "reason": "Взрослый контент"},
        {"domain": "4chan.org", "reason": "Экстремизм"},
        {"domain": "kinozal.tv", "reason": "Пиратский контент"},
        {"domain": "nnmclub.to", "reason": "Пиратский контент"},
        {"domain": "flibusta.is", "reason": "Пиратский контент"},
        {"domain": "sci-hub.se", "reason": "Нарушение авторских прав"},
        {"domain": "xhamster.com", "reason": "Взрослый контент"},
    ]

    imported = 0
    for domain_data in sample_domains:
        domain_data["added_at"] = datetime.now(timezone.utc).isoformat()
        try:
            result = await db.rkn_blocked_domains.update_one(
                {"domain": domain_data["domain"]},
                {"$set": domain_data},
                upsert=True
            )
            if result.upserted_id or result.modified_count:
                imported += 1
        except Exception as e:
            logger.error(f"Failed to import domain {domain_data['domain']}: {e}")

    # Log import
    await db.rkn_import_log.insert_one({
        "imported_at": datetime.now(timezone.utc).isoformat(),
        "count": imported,
        "admin_id": admin.get("id")
    })

    return {
        "success": True,
        "imported": imported,
        "message": f"Импортировано {imported} доменов"
    }


# ==================== TELEGRAM WEBHOOK ====================

@router.get("/telegram/webhook-info")
async def admin_get_webhook_info(admin: dict = Depends(get_admin_user)):
    """Get Telegram webhook status"""
    import os

    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "")

    if not bot_token:
        return {
            "configured": False,
            "webhook_url": None,
            "pending_updates": 0,
            "bot_username": None
        }

    try:
        import httpx
        async with httpx.AsyncClient() as client:
            # Get webhook info
            webhook_resp = await client.get(f"https://api.telegram.org/bot{bot_token}/getWebhookInfo")
            webhook_data = webhook_resp.json()

            # Get bot info
            me_resp = await client.get(f"https://api.telegram.org/bot{bot_token}/getMe")
            me_data = me_resp.json()

            return {
                "configured": True,
                "webhook_url": webhook_data.get("result", {}).get("url"),
                "pending_updates": webhook_data.get("result", {}).get("pending_update_count", 0),
                "bot_username": me_data.get("result", {}).get("username"),
                "last_error": webhook_data.get("result", {}).get("last_error_message")
            }
    except Exception as e:
        return {
            "configured": True,
            "error": str(e),
            "webhook_url": None,
            "pending_updates": 0
        }


@router.post("/telegram/set-webhook")
async def admin_set_webhook(webhook_url: str = None, admin: dict = Depends(get_admin_user)):
    """Set Telegram webhook"""
    import os

    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not bot_token:
        raise HTTPException(status_code=500, detail="Bot token not configured")

    if not webhook_url:
        # Use default
        webhook_url = os.environ.get("WEBAPP_URL", "https://vpntea.store") + "/api/web-hook"

    try:
        import httpx
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                f"https://api.telegram.org/bot{bot_token}/setWebhook",
                json={"url": webhook_url}
            )
            result = resp.json()

            if result.get("ok"):
                return {"success": True, "webhook_url": webhook_url}
            else:
                raise HTTPException(status_code=400, detail=result.get("description", "Failed to set webhook"))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ==================== USER DNS LOGS ====================

@router.get("/users/{user_id}/dns")
async def admin_get_user_dns_logs(user_id: str, days: int = 7, limit: int = 100, admin: dict = Depends(get_admin_user)):
    """Get user's DNS logs"""
    db = get_db()

    since = datetime.now(timezone.utc) - timedelta(days=days)

    # Get total count
    total = await db.dns_logs.count_documents({
        "user_id": user_id,
        "timestamp": {"$gte": since.isoformat()}
    })

    # Get logs
    logs = await db.dns_logs.find(
        {"user_id": user_id, "timestamp": {"$gte": since.isoformat()}},
        {"_id": 0}
    ).sort("timestamp", -1).limit(limit).to_list(limit)

    return {
        "dns_logs": logs,
        "total": total,
        "period_days": days
    }


# ==================== CLUB GRAPH ====================

@router.get("/club/graph")
async def admin_get_club_graph(admin: dict = Depends(get_admin_user)):
    """Get club members relationship graph data"""
    db = get_db()

    members = await db.users.find(
        {"is_club_member": True},
        {"_id": 0, "id": 1, "telegram_id": 1, "trust_level": 1, "invited_by_id": 1, "display_name": 1}
    ).to_list(1000)

    nodes = []
    edges = []

    for m in members:
        nodes.append({
            "id": m["id"],
            "label": m.get("display_name") or m.get("telegram_id", "Unknown"),
            "trust_level": m.get("trust_level", "newcomer")
        })

        if m.get("invited_by_id"):
            edges.append({
                "source": m["invited_by_id"],
                "target": m["id"]
            })

    return {
        "nodes": nodes,
        "edges": edges
    }


# ==================== VPN SESSIONS ====================

@router.get("/vpn/sessions")
async def admin_get_vpn_sessions(admin: dict = Depends(get_admin_user)):
    """Get active VPN sessions"""
    db = get_db()

    # Get sessions from vpn_sessions collection (if exists)
    sessions_cursor = db.vpn_sessions.find(
        {"status": {"$in": ["active", "connected"]}},
        {"_id": 0}
    ).sort("connected_at", -1).limit(100)

    sessions = await sessions_cursor.to_list(100)

    # Also check OpenVPN status logs if available
    # This is a fallback in case vpn_sessions is not populated

    return {
        "sessions": sessions,
        "active_count": len(sessions)
    }


@router.get("/vpn/blocked-attempts")
async def admin_get_blocked_attempts(admin: dict = Depends(get_admin_user)):
    """Get blocked connection attempts"""
    db = get_db()

    attempts = await db.blocked_attempts.find(
        {},
        {"_id": 0}
    ).sort("timestamp", -1).limit(50).to_list(50)

    return {
        "attempts": attempts
    }


@router.post("/vpn/sessions/sync")
async def admin_sync_vpn_sessions(admin: dict = Depends(get_admin_user)):
    """Sync VPN sessions from OpenVPN status"""
    db = get_db()

    # Try to read OpenVPN status file
    status_paths = [
        "/var/log/openvpn/status.log",
        "/etc/openvpn/server/status.log",
        "/var/run/openvpn/status"
    ]

    sessions = []
    for path in status_paths:
        try:
            import aiofiles
            async with aiofiles.open(path, 'r') as f:
                content = await f.read()
                # Parse OpenVPN status file
                for line in content.split('\n'):
                    if line.startswith('CLIENT_LIST,'):
                        parts = line.split(',')
                        if len(parts) >= 5:
                            sessions.append({
                                "common_name": parts[1],
                                "client_ip": parts[2],
                                "connected_at": parts[4] if len(parts) > 4 else None,
                                "status": "active"
                            })
                break
        except:
            continue

    # Update database
    for session in sessions:
        await db.vpn_sessions.update_one(
            {"common_name": session["common_name"]},
            {"$set": session},
            upsert=True
        )

    return {
        "synced": len(sessions),
        "sessions": sessions
    }


# ==================== USER ACTIVITY & STATS ====================

@router.get("/users/{user_id}/activity")
async def admin_get_user_activity(user_id: str, days: int = 7, admin: dict = Depends(get_admin_user)):
    """Get user's VPN activity and statistics"""
    db = get_db()

    since = datetime.now(timezone.utc) - timedelta(days=days)

    # Get active sessions
    active_sessions = await db.vpn_sessions.find(
        {"user_id": user_id, "status": {"$in": ["active", "connected"]}},
        {"_id": 0}
    ).to_list(100)

    # Get connection history
    connections = await db.vpn_sessions.find(
        {"user_id": user_id, "connected_at": {"$gte": since.isoformat()}},
        {"_id": 0}
    ).sort("connected_at", -1).limit(100).to_list(100)

    # Calculate stats
    total_connections = len(connections)
    unique_ips = len(set(c.get("client_ip") for c in connections if c.get("client_ip")))

    return {
        "active_sessions": active_sessions,
        "connections": connections,
        "total_connections": total_connections,
        "unique_ips": unique_ips,
        "period_days": days
    }


@router.get("/users/{user_id}/stats")
async def admin_get_user_stats(user_id: str, days: int = 7, admin: dict = Depends(get_admin_user)):
    """Get user's DNS and traffic statistics"""
    db = get_db()

    since = datetime.now(timezone.utc) - timedelta(days=days)

    # Get DNS logs count
    total_dns_queries = await db.dns_logs.count_documents({
        "user_id": user_id,
        "timestamp": {"$gte": since.isoformat()}
    })

    # Get top domains
    pipeline = [
        {"$match": {"user_id": user_id, "timestamp": {"$gte": since.isoformat()}}},
        {"$group": {"_id": "$domain", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}},
        {"$limit": 20}
    ]
    top_domains_cursor = db.dns_logs.aggregate(pipeline)
    top_domains = await top_domains_cursor.to_list(20)

    # Get category breakdown
    category_pipeline = [
        {"$match": {"user_id": user_id, "timestamp": {"$gte": since.isoformat()}}},
        {"$group": {"_id": "$category", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}}
    ]
    categories_cursor = db.dns_logs.aggregate(category_pipeline)
    categories = await categories_cursor.to_list(20)

    # Daily activity
    daily_pipeline = [
        {"$match": {"user_id": user_id, "timestamp": {"$gte": since.isoformat()}}},
        {"$addFields": {
            "date_str": {"$substr": ["$timestamp", 0, 10]}
        }},
        {"$group": {"_id": "$date_str", "queries": {"$sum": 1}}},
        {"$sort": {"_id": 1}}
    ]
    daily_cursor = db.dns_logs.aggregate(daily_pipeline)
    daily_raw = await daily_cursor.to_list(days + 1)
    daily_activity = [{"date": d["_id"], "queries": d["queries"]} for d in daily_raw]

    return {
        "total_dns_queries": total_dns_queries,
        "top_domains": [{"domain": d["_id"], "count": d["count"]} for d in top_domains],
        "categories": [{"category": c["_id"] or "other", "count": c["count"]} for c in categories],
        "daily_activity": daily_activity,
        "period_days": days
    }


@router.get("/users/{user_id}/details")
async def admin_get_user_details(user_id: str, admin: dict = Depends(get_admin_user)):
    """Get detailed user information"""
    db = get_db()

    user = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # Get certificates
    certificates = await db.certificates.find(
        {"user_id": user_id},
        {"_id": 0}
    ).to_list(50)

    # Get orders
    orders = await db.orders.find(
        {"user_id": user_id},
        {"_id": 0}
    ).sort("created_at", -1).limit(20).to_list(20)

    # Get subscription info
    subscription = user.get("subscription", {})

    return {
        **user,
        "certificates": certificates,
        "certificates_count": len(certificates),
        "active_certificates": len([c for c in certificates if c.get("status") == "active"]),
        "orders": orders,
        "subscription": subscription
    }


@router.get("/users/{user_id}/risk-analysis")
async def admin_get_user_risk_analysis(user_id: str, days: int = 7, admin: dict = Depends(get_admin_user)):
    """Get user's risk analysis based on DNS activity"""
    db = get_db()

    since = datetime.now(timezone.utc) - timedelta(days=days)

    # Count high-risk queries
    high_risk_count = await db.dns_logs.count_documents({
        "user_id": user_id,
        "risk_level": "high",
        "timestamp": {"$gte": since.isoformat()}
    })

    # Count blocked queries
    blocked_count = await db.dns_logs.count_documents({
        "user_id": user_id,
        "blocked": True,
        "timestamp": {"$gte": since.isoformat()}
    })

    # Get risky domains accessed
    risky_pipeline = [
        {"$match": {
            "user_id": user_id,
            "risk_level": {"$in": ["high", "medium"]},
            "timestamp": {"$gte": since.isoformat()}
        }},
        {"$group": {"_id": "$domain", "count": {"$sum": 1}, "risk": {"$first": "$risk_level"}}},
        {"$sort": {"count": -1}},
        {"$limit": 10}
    ]
    risky_cursor = db.dns_logs.aggregate(risky_pipeline)
    risky_domains = await risky_cursor.to_list(10)

    # Calculate risk score (0-100)
    total_queries = await db.dns_logs.count_documents({
        "user_id": user_id,
        "timestamp": {"$gte": since.isoformat()}
    })

    if total_queries > 0:
        risk_score = min(100, int((high_risk_count / total_queries) * 500 + blocked_count * 2))
    else:
        risk_score = 0

    return {
        "risk_score": risk_score,
        "high_risk_queries": high_risk_count,
        "blocked_queries": blocked_count,
        "total_queries": total_queries,
        "risky_domains": [{"domain": d["_id"], "count": d["count"], "risk": d["risk"]} for d in risky_domains],
        "period_days": days
    }


# ==================== SYSTEM METRICS & GRAPHS ====================

@router.get("/metrics/system-stability")
async def admin_get_system_stability(days: int = 7, admin: dict = Depends(get_admin_user)):
    """Get system stability metrics over time"""
    db = get_db()

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)

    # Generate hourly data points for the last N days
    metrics = []

    # Get hourly connection data from vpn_sessions
    pipeline = [
        {"$match": {
            "connected_at": {"$gte": since.isoformat()}
        }},
        {"$addFields": {
            "hour": {"$substr": ["$connected_at", 0, 13]}
        }},
        {"$group": {
            "_id": "$hour",
            "connections": {"$sum": 1},
            "unique_users": {"$addToSet": "$user_id"}
        }},
        {"$project": {
            "_id": 1,
            "connections": 1,
            "unique_users": {"$size": "$unique_users"}
        }},
        {"$sort": {"_id": 1}}
    ]

    hourly_data = await db.vpn_sessions.aggregate(pipeline).to_list(days * 24)

    # Get error events from system_events collection
    error_pipeline = [
        {"$match": {
            "type": {"$in": ["error", "disconnect", "timeout"]},
            "timestamp": {"$gte": since.isoformat()}
        }},
        {"$addFields": {
            "hour": {"$substr": ["$timestamp", 0, 13]}
        }},
        {"$group": {
            "_id": "$hour",
            "errors": {"$sum": 1}
        }},
        {"$sort": {"_id": 1}}
    ]

    error_data = await db.system_events.aggregate(error_pipeline).to_list(days * 24)
    error_map = {e["_id"]: e["errors"] for e in error_data}

    # Build response with hourly data
    for i in range(days * 24):
        hour_time = now - timedelta(hours=days * 24 - i)
        hour_key = hour_time.strftime("%Y-%m-%dT%H")

        # Find matching data
        hour_connections = next((h for h in hourly_data if h["_id"] == hour_key), None)

        connections = hour_connections["connections"] if hour_connections else 0
        unique_users = hour_connections["unique_users"] if hour_connections else 0
        errors = error_map.get(hour_key, 0)

        # Calculate uptime percentage (100% - error rate)
        if connections > 0:
            uptime = max(0, min(100, 100 - (errors / connections * 100)))
        else:
            uptime = 100 if errors == 0 else 95

        metrics.append({
            "timestamp": hour_time.isoformat(),
            "hour": hour_key,
            "connections": connections,
            "unique_users": unique_users,
            "errors": errors,
            "uptime": round(uptime, 1)
        })

    # Calculate summary stats
    total_connections = sum(m["connections"] for m in metrics)
    total_errors = sum(m["errors"] for m in metrics)
    avg_uptime = sum(m["uptime"] for m in metrics) / len(metrics) if metrics else 100

    return {
        "metrics": metrics,
        "summary": {
            "total_connections": total_connections,
            "total_errors": total_errors,
            "average_uptime": round(avg_uptime, 2),
            "period_days": days
        }
    }


@router.get("/metrics/connected-users")
async def admin_get_connected_users_history(days: int = 7, admin: dict = Depends(get_admin_user)):
    """Get connected users history over time"""
    db = get_db()

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)

    # Get hourly active user counts
    pipeline = [
        {"$match": {
            "connected_at": {"$gte": since.isoformat()}
        }},
        {"$addFields": {
            "hour": {"$substr": ["$connected_at", 0, 13]}
        }},
        {"$group": {
            "_id": "$hour",
            "connected_users": {"$addToSet": "$common_name"},
            "unique_ips": {"$addToSet": "$client_ip"}
        }},
        {"$project": {
            "_id": 1,
            "connected_users": {"$size": "$connected_users"},
            "unique_ips": {"$size": "$unique_ips"}
        }},
        {"$sort": {"_id": 1}}
    ]

    hourly_data = await db.vpn_sessions.aggregate(pipeline).to_list(days * 24)
    hourly_map = {h["_id"]: h for h in hourly_data}

    # Build time series
    data_points = []
    for i in range(days * 24):
        hour_time = now - timedelta(hours=days * 24 - i)
        hour_key = hour_time.strftime("%Y-%m-%dT%H")

        hour_data = hourly_map.get(hour_key, {})

        data_points.append({
            "timestamp": hour_time.isoformat(),
            "hour": hour_key,
            "connected_users": hour_data.get("connected_users", 0),
            "unique_ips": hour_data.get("unique_ips", 0)
        })

    # Get current live sessions count
    current_sessions = await db.vpn_sessions.count_documents({
        "status": {"$in": ["active", "connected"]}
    })

    # Peak users
    peak_users = max((d["connected_users"] for d in data_points), default=0)
    avg_users = sum(d["connected_users"] for d in data_points) / len(data_points) if data_points else 0

    return {
        "data_points": data_points,
        "summary": {
            "current_connected": current_sessions,
            "peak_users": peak_users,
            "average_users": round(avg_users, 1),
            "period_days": days
        }
    }


@router.get("/metrics/daily-stats")
async def admin_get_daily_stats(days: int = 30, admin: dict = Depends(get_admin_user)):
    """Get daily aggregated statistics"""
    db = get_db()

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)

    # Get daily new users
    new_users_pipeline = [
        {"$match": {
            "created_at": {"$gte": since.isoformat()}
        }},
        {"$addFields": {
            "date": {"$substr": ["$created_at", 0, 10]}
        }},
        {"$group": {
            "_id": "$date",
            "new_users": {"$sum": 1}
        }},
        {"$sort": {"_id": 1}}
    ]
    new_users_data = await db.users.aggregate(new_users_pipeline).to_list(days)
    new_users_map = {d["_id"]: d["new_users"] for d in new_users_data}

    # Get daily orders
    orders_pipeline = [
        {"$match": {
            "created_at": {"$gte": since.isoformat()}
        }},
        {"$addFields": {
            "date": {"$substr": ["$created_at", 0, 10]}
        }},
        {"$group": {
            "_id": "$date",
            "orders": {"$sum": 1},
            "revenue": {"$sum": {"$cond": [{"$eq": ["$status", "delivered"]}, "$amount", 0]}}
        }},
        {"$sort": {"_id": 1}}
    ]
    orders_data = await db.orders.aggregate(orders_pipeline).to_list(days)
    orders_map = {d["_id"]: d for d in orders_data}

    # Get daily VPN connections
    connections_pipeline = [
        {"$match": {
            "connected_at": {"$gte": since.isoformat()}
        }},
        {"$addFields": {
            "date": {"$substr": ["$connected_at", 0, 10]}
        }},
        {"$group": {
            "_id": "$date",
            "connections": {"$sum": 1},
            "unique_users": {"$addToSet": "$user_id"}
        }},
        {"$project": {
            "_id": 1,
            "connections": 1,
            "unique_users": {"$size": "$unique_users"}
        }},
        {"$sort": {"_id": 1}}
    ]
    connections_data = await db.vpn_sessions.aggregate(connections_pipeline).to_list(days)
    connections_map = {d["_id"]: d for d in connections_data}

    # Build daily stats
    daily_stats = []
    for i in range(days):
        day = now - timedelta(days=days - i - 1)
        date_key = day.strftime("%Y-%m-%d")

        order_data = orders_map.get(date_key, {})
        conn_data = connections_map.get(date_key, {})

        daily_stats.append({
            "date": date_key,
            "new_users": new_users_map.get(date_key, 0),
            "orders": order_data.get("orders", 0),
            "revenue": order_data.get("revenue", 0),
            "connections": conn_data.get("connections", 0),
            "active_users": conn_data.get("unique_users", 0)
        })

    return {
        "daily_stats": daily_stats,
        "totals": {
            "total_new_users": sum(d["new_users"] for d in daily_stats),
            "total_orders": sum(d["orders"] for d in daily_stats),
            "total_revenue": sum(d["revenue"] for d in daily_stats),
            "total_connections": sum(d["connections"] for d in daily_stats)
        }
    }


@router.post("/metrics/record-event")
async def admin_record_system_event(data: dict, admin: dict = Depends(get_admin_user)):
    """Record a system event for metrics tracking"""
    db = get_db()

    event = {
        "id": str(uuid.uuid4()),
        "type": data.get("type", "info"),
        "message": data.get("message", ""),
        "source": data.get("source", "admin"),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "metadata": data.get("metadata", {})
    }

    await db.system_events.insert_one(event)

    return {"success": True, "event_id": event["id"]}


# ==================== VPN MONITORING ENDPOINTS ====================

@router.get("/vpn/realtime-status")
async def admin_get_vpn_realtime_status(admin: dict = Depends(get_admin_user)):
    """Get real-time VPN status from OpenVPN status file"""
    try:
        from services.vpn_monitor import parse_openvpn_status
        return await parse_openvpn_status()
    except ImportError:
        return {"success": False, "error": "VPN monitor module not available"}


@router.get("/vpn/logs")
async def admin_get_vpn_logs(lines: int = 100, admin: dict = Depends(get_admin_user)):
    """Get recent VPN logs"""
    try:
        from services.vpn_monitor import get_vpn_logs
        logs = await get_vpn_logs(lines)
        return {"logs": logs, "count": len(logs)}
    except ImportError:
        return {"logs": [], "error": "VPN monitor module not available"}


@router.get("/vpn/health")
async def admin_get_vpn_health(admin: dict = Depends(get_admin_user)):
    """Get VPN server health status"""
    try:
        from services.vpn_monitor import get_server_health
        return await get_server_health()
    except ImportError:
        return {"healthy": False, "error": "VPN monitor module not available"}


# ==================== ENHANCED RKN ENDPOINTS ====================

@router.post("/rkn/import-list")
async def admin_import_rkn_list(data: dict = None, admin: dict = Depends(get_admin_user)):
    """Import RKN blocked domains list"""
    db = get_db()

    # Sample blocked domains for testing
    sample_domains = [
        {"domain": "rutracker.org", "reason": "Пиратский контент", "added_at": datetime.now(timezone.utc).isoformat()},
        {"domain": "linkedin.com", "reason": "Нарушение законодательства о персональных данных", "added_at": datetime.now(timezone.utc).isoformat()},
        {"domain": "telegram.org", "reason": "Исторически заблокирован", "added_at": datetime.now(timezone.utc).isoformat()},
        {"domain": "pornhub.com", "reason": "Взрослый контент", "added_at": datetime.now(timezone.utc).isoformat()},
        {"domain": "4chan.org", "reason": "Экстремизм", "added_at": datetime.now(timezone.utc).isoformat()},
    ]

    # If domains provided in data, use them
    domains_to_import = data.get("domains", sample_domains) if data else sample_domains

    imported = 0
    for domain_data in domains_to_import:
        try:
            await db.rkn_blocked_domains.update_one(
                {"domain": domain_data["domain"]},
                {"": domain_data},
                upsert=True
            )
            imported += 1
        except:
            pass

    # Update import timestamp
    await db.rkn_import_log.insert_one({
        "imported_at": datetime.now(timezone.utc).isoformat(),
        "count": imported,
        "admin_id": admin.get("id")
    })

    return {
        "success": True,
        "imported": imported,
        "message": f"Импортировано {imported} доменов"
    }


@router.get("/rkn/domains")
async def admin_get_rkn_domains(skip: int = 0, limit: int = 100, admin: dict = Depends(get_admin_user)):
    """Get list of blocked domains"""
    db = get_db()

    domains = await db.rkn_blocked_domains.find(
        {},
        {"_id": 0}
    ).skip(skip).limit(limit).to_list(limit)

    total = await db.rkn_blocked_domains.count_documents({})

    return {
        "domains": domains,
        "total": total,
        "skip": skip,
        "limit": limit
    }


@router.delete("/rkn/domains/{domain}")
async def admin_delete_rkn_domain(domain: str, admin: dict = Depends(get_admin_user)):
    """Remove domain from blocked list"""
    db = get_db()

    result = await db.rkn_blocked_domains.delete_one({"domain": domain})

    return {
        "success": result.deleted_count > 0,
        "deleted": result.deleted_count
    }


# ==================== ALERTS SYSTEM ====================

@router.post("/alerts/create")
async def admin_create_alert(data: dict, admin: dict = Depends(get_admin_user)):
    """Create a new system alert"""
    db = get_db()

    alert = {
        "id": str(uuid.uuid4()),
        "type": data.get("type", "info"),
        "title": data.get("title", "System Alert"),
        "message": data.get("message", ""),
        "severity": data.get("severity", "medium"),
        "status": "pending",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "created_by": admin.get("id"),
        "metadata": data.get("metadata", {})
    }

    await db.alerts.insert_one(alert)
    alert.pop("_id", None)

    # Notify admins via WebSocket
    try:
        from services.websocket_manager import notify_admins, NotificationType
        await notify_admins("new_alert", alert)
    except:
        pass

    return {"success": True, "alert": alert}


@router.get("/monitoring/summary")
async def admin_get_monitoring_summary(admin: dict = Depends(get_admin_user)):
    """Get monitoring summary for dashboard"""
    db = get_db()

    # Get VPN status
    vpn_status = {}
    try:
        from services.vpn_monitor import parse_openvpn_status, get_server_health
        vpn_status = await parse_openvpn_status()
        vpn_health = await get_server_health()
    except:
        vpn_health = {"healthy": False, "issues": ["Monitor unavailable"]}

    # Get RKN stats
    rkn_blocked = await db.rkn_blocked_domains.count_documents({})

    # Get pending alerts
    pending_alerts = await db.alerts.count_documents({"status": "pending"})

    # Get active users
    active_users = await db.users.count_documents({"subscription_end_date": {"": datetime.now(timezone.utc).isoformat()}})

    # Get recent DNS queries (if available)
    dns_queries_24h = await db.dns_queries.count_documents({
        "timestamp": {"": (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()}
    }) if await db.list_collection_names() else 0

    # Xray connected users
    xray_active_clients = await db.xray_clients.count_documents({"status": "active"})

    return {
        "vpn": {
            "active_sessions": vpn_status.get("active_count", 0),
            "healthy": vpn_health.get("healthy", False),
            "issues": vpn_health.get("issues", [])
        },
        "xray": {
            "active_clients": xray_active_clients,
            "running": True
        },
        "rkn": {
            "blocked_domains": rkn_blocked
        },
        "alerts": {
            "pending": pending_alerts
        },
        "users": {
            "active": active_users
        },
        "dns": {
            "queries_24h": dns_queries_24h
        },
        "timestamp": datetime.now(timezone.utc).isoformat()
    }


# ==================== REAL RKN IMPORT ENDPOINTS ====================

@router.post("/rkn/import-real")
async def admin_import_real_rkn(
    limit: int = 1000,
    source: str = "antifilter_domains",
    admin: dict = Depends(get_admin_user)
):
    """
    Import real RKN blocked domains from antifilter.download

    Args:
        limit: Maximum domains to import (default 1000)
        source: Source - 'antifilter_domains' or 'antifilter_allyouneed'
    """
    db = get_db()

    try:
        from services.rkn_service import fetch_blocked_domains, import_domains_to_db

        # Fetch domains
        result = await fetch_blocked_domains(source=source, limit=limit)

        if not result.get('success'):
            return {
                "success": False,
                "error": result.get('error', 'Failed to fetch domains')
            }

        domains = result.get('domains', [])

        if not domains:
            return {
                "success": False,
                "error": "No domains fetched"
            }

        # Import to database
        import_result = await import_domains_to_db(db, domains)

        # Log import
        await db.rkn_import_log.insert_one({
            "imported_at": datetime.now(timezone.utc).isoformat(),
            "source": source,
            "count": import_result['imported'],
            "updated": import_result['updated'],
            "errors": import_result['errors'],
            "admin_id": admin.get("id"),
            "source_url": result.get('source_url')
        })

        return {
            "success": True,
            "imported": import_result['imported'],
            "updated": import_result['updated'],
            "errors": import_result['errors'],
            "total_in_source": result.get('total_in_source', 0),
            "message": f"Импортировано {import_result['imported']} новых доменов, обновлено {import_result['updated']}"
        }

    except ImportError as e:
        return {"success": False, "error": "RKN service module not available"}
    except Exception as e:
        logger.error(f"RKN import error: {e}")
        return {"success": False, "error": str(e)}


@router.get("/rkn/sources")
async def admin_get_rkn_sources(admin: dict = Depends(get_admin_user)):
    """Get available RKN data sources"""
    return {
        "sources": [
            {
                "id": "antifilter_domains",
                "name": "Antifilter - Домены",
                "url": "https://antifilter.download/list/domains.lst",
                "description": "Полный список заблокированных доменов"
            },
            {
                "id": "antifilter_allyouneed",
                "name": "Antifilter - All You Need",
                "url": "https://antifilter.download/list/allyouneed.lst",
                "description": "Компактный список популярных заблокированных ресурсов"
            }
        ]
    }
