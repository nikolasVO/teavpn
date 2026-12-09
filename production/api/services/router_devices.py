"""Router device authorization using existing paid VPN slots.

Device codes and bearer credentials are one-time disclosures; only SHA-256
digests are persisted. Pairing never provisions or extends VPN access.
"""
import copy
import hashlib
import os
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlparse

from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from services.billing import transaction
from services.subscriptions import build_config, eligible

PAIR_SECONDS = 600
POLL_SECONDS = 5
TOKEN_SECONDS = 180 * 86400
CONFIG_SECONDS = 900
TEST_GRANT_MAX_SECONDS = 86400

# These are identities in the production server catalog, not inferred geography
# from a hostname ("tw" is the deployed Netherlands main node).
SERVER_TAGS = {
    "tea-nl-main": ("proxy-xhttp-tw", "proxy-reality-main"),
    "tea-nl": ("proxy-xhttp", "proxy-reality-nl"),
    "tea-de": ("proxy-xhttp-de", "proxy-reality-de"),
    "tea-ee": ("proxy-reality-ee",),
    "tea-nl2": ("proxy-reality-nl2",),
}
# tea-ru1/tea-ru2 are ingress bridges which forward to other countries. Their
# physical ingress location must never be advertised as a router exit country.


def utcnow():
    return datetime.now(timezone.utc)


def fail(status, detail):
    raise HTTPException(status, detail, headers={"Cache-Control": "no-store"})


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def timestamp(value):
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return result if result.tzinfo else None
    except (AttributeError, TypeError, ValueError):
        return None


def site_url():
    value = os.environ.get("WEBAPP_URL", "https://teavpn.cc").rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        fail(503, "Router account website is unavailable")
    return value


async def ensure_indexes(db):
    await db.router_pairings.create_index("user_code_hash", unique=True)
    await db.router_pairings.create_index("purge_at", expireAfterSeconds=0)
    await db.router_devices.create_index("id", unique=True)
    await db.router_devices.create_index("active_client_key", unique=True, sparse=True)
    await db.router_devices.create_index("token_hash", unique=True, sparse=True)
    await db.router_devices.create_index("user_id")
    await db.router_rate_limits.create_index("purge_at", expireAfterSeconds=0)
    await db.router_test_grants.create_index("id", unique=True)
    await db.router_test_grants.create_index("xray_client_id", unique=True)
    await db.router_test_grants.create_index("active_user_key", unique=True, sparse=True)
    await db.router_test_grants.create_index("user_id")
    await db.router_test_grants.create_index("purge_at", expireAfterSeconds=0)


async def rate_limit(db, actor, maximum, seconds=60):
    now = utcnow()
    window = int(now.timestamp()) // seconds
    counter = await db.router_rate_limits.find_one_and_update(
        {"_id": digest(actor) + ":" + str(window)},
        {"$inc": {"count": 1}, "$setOnInsert": {
            "purge_at": now + timedelta(seconds=seconds * 2)}},
        upsert=True, return_document=ReturnDocument.AFTER,
    )
    if counter["count"] > maximum:
        raise HTTPException(429, "Too many router requests", headers={
            "Retry-After": str(seconds), "Cache-Control": "no-store"})


async def start_pairing(db, metadata, ip):
    await rate_limit(db, "pair-start:" + ip, 10, 3600)
    now = utcnow()
    verification_uri = site_url() + "/router/activate"
    for _ in range(3):
        device_code = "tvpd_" + secrets.token_urlsafe(32)
        raw_user_code = secrets.token_hex(4).upper()
        user_code = raw_user_code[:4] + "-" + raw_user_code[4:]
        document = {
            "_id": digest(device_code), "user_code_hash": digest(raw_user_code),
            "status": "pending", "created_at": now.isoformat(),
            "expires_at": (now + timedelta(seconds=PAIR_SECONDS)).isoformat(),
            "purge_at": now + timedelta(seconds=PAIR_SECONDS + 3600),
            "name": metadata.get("name") or "TeaVPN Router",
            "model": metadata["model"], "firmware_version": metadata.get("firmware_version", ""),
        }
        try:
            await db.router_pairings.insert_one(document)
        except DuplicateKeyError:
            continue
        return {"device_code": device_code, "user_code": user_code,
                "verification_uri": verification_uri,
                "verification_uri_complete": verification_uri + "?" + urlencode({"code": user_code}),
                "expires_in": PAIR_SECONDS, "interval": POLL_SECONDS}
    fail(503, "Unable to create router authorization")


async def paid_client(db, client, user_id, now=None, session=None):
    """Use frozen, settled order data, never a UI subscription flag."""
    now = now or utcnow()
    try:
        allowed = eligible(client, now)
    except (ValueError, TypeError, OverflowError):
        allowed = False
    if (not allowed or client.get("user_id") != user_id
            or client.get("ownership") != "purchase" or client.get("is_service")
            or not client.get("order_id") or not client.get("uuid")):
        return None
    order = await db.orders.find_one({"id": client["order_id"]}, session=session)
    if (not order or order.get("user_id") != user_id or not order.get("settled_at")
            or order.get("status") not in ("paid", "delivered")
            or order.get("type") == "balance_topup"):
        return None
    expiry = timestamp(client.get("expires_at"))
    lifetime = order.get("is_lifetime") is True or order.get("duration_type") == "lifetime"
    if not expiry and not lifetime:
        return None
    return order


async def router_test_grant(db, client, user_id, now=None, session=None):
    """Resolve an explicitly issued operator grant, independently of purchases."""
    now = now or utcnow()
    try:
        allowed = eligible(client, now)
    except (ValueError, TypeError, OverflowError):
        allowed = False
    if (not allowed or client.get("user_id") != user_id or client.get("ownership") != "router_test"
            or client.get("is_service") or client.get("order_id")
            or not client.get("router_test_grant_id") or not client.get("uuid")):
        return None
    try:
        uuid.UUID(client["uuid"])
    except (ValueError, TypeError, AttributeError):
        return None
    grant = await db.router_test_grants.find_one({
        "id": client["router_test_grant_id"], "xray_client_id": client["id"],
        "user_id": user_id, "status": "active", "purpose": "router_firmware_test",
    }, session=session)
    if not grant:
        return None
    created, expiry = timestamp(grant.get("created_at")), timestamp(grant.get("expires_at"))
    if (not created or not expiry or created > now or expiry <= now
            or not 0 < (expiry - created).total_seconds() <= TEST_GRANT_MAX_SECONDS
            or timestamp(client.get("expires_at")) != expiry):
        return None
    if not await db.users.find_one({"id": user_id, "status": "active"}, {"_id": 0, "id": 1}, session=session):
        return None
    return grant


async def router_access(db, client, user_id, now=None, session=None):
    order = await paid_client(db, client, user_id, now, session)
    if order:
        return {"kind": "purchase", "order": order}
    grant = await router_test_grant(db, client, user_id, now, session)
    if grant:
        return {"kind": "operator_test", "grant": grant}
    admin_access = await admin_account_access(db, client, user_id, now, session)
    if admin_access:
        return admin_access
    return await operator_router_access(db, client, user_id, now, session)


async def admin_account_access(db, client, user_id, now=None, session=None):
    """An explicit console grant can belong to a customer without faking a sale."""
    current = now or utcnow()
    if (not client or client.get('ownership') != 'manual_admin_grant' or client.get('user_id') != user_id
            or not client.get('admin_subscription_id') or client.get('is_service') or not eligible(client, current)):
        return None
    grant = await db.admin_grants.find_one({'_id': client['admin_subscription_id'], 'user_id': user_id}, session=session)
    if (not grant or client.get('id') not in grant.get('client_ids', []) or not grant.get('created_by')
            or not grant.get('reason') or not await db.users.find_one({'id': user_id, 'status': {'$ne': 'disabled'}}, session=session)):
        return None
    if grant.get('basis') == 'external_payment':
        payment = await db.admin_money.find_one({'_id': grant.get('payment_id'), 'kind': 'sale', 'grant_id': grant['_id'], 'user_id': user_id}, session=session)
        if not payment or payment.get('refunded_minor', 0) >= payment['amount_minor']:
            return None
    return {'kind': 'admin_grant', 'grant': {'plan_name': grant.get('name'), 'basis': grant.get('basis')}}


async def operator_router_access(db, client, user_id, now=None, session=None):
    """Explicit owner-issued customer grant; unpaid binding cannot obtain VPN."""
    now = now or utcnow()
    if (not client or client.get("user_id") != user_id or client.get("ownership") != "router_operator"
            or client.get("order_id") or client.get("is_service") or not client.get("operator_grant_id")):
        return None
    try:
        uuid.UUID(client["uuid"])
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    grant = await db.router_operator_grants.find_one({"id": client["operator_grant_id"],
                    "user_id": user_id, "xray_client_id": client["id"],
                    "purpose": "router_customer_provisioning"}, session=session)
    if not grant or not await db.users.find_one({"id": user_id, "status": "active"}, session=session):
        return None
    created = timestamp(grant.get("created_at"))
    if not created or created > now or not grant.get("issued_by") or not grant.get("reason"):
        return None
    if (grant.get("subscription") == "max_unpaid" and grant.get("status") == "unpaid"
            and client.get("status") == "inactive" and not grant.get("expires_at") and not client.get("expires_at")):
        return {"kind": "operator_unpaid", "grant": grant}
    if grant.get("status") != "active" or not eligible(client, now):
        return None
    if grant.get("subscription") == "max_forever":
        if grant.get("expires_at") or client.get("expires_at"):
            return None
    elif grant.get("subscription") == "max_12m":
        expiry = timestamp(grant.get("expires_at"))
        if (not expiry or expiry <= now or timestamp(client.get("expires_at")) != expiry
                or (expiry - created) != timedelta(days=365)):
            return None
    else:
        return None
    return {"kind": "operator_customer", "grant": grant}


def manual_profile_eligible(client, now=None):
    """A legacy profile is selectable by an owner operator, never by a user.

    This alone does not authorize router access: that also requires an explicit
    per-device approval snapshot and a currently active owner administrator.
    """
    if (not client or client.get("ownership") != "legacy_manual" or client.get("is_service")
            or client.get("user_id") or client.get("order_id")
            or not isinstance(client.get("id"), str) or not client["id"]
            or not isinstance(client.get("name"), str) or not 1 <= len(client["name"]) <= 96
            or any(ord(c) < 32 or ord(c) == 127 for c in client["name"])):
        return False
    token = client.get("sub_token")
    if token is not None and (not isinstance(token, str) or len(token) > 4096):
        return False
    try:
        uuid.UUID(client["uuid"])
        return eligible(client, now or utcnow())
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return False


async def device_principal_active(db, device, session=None):
    if not device:
        return False
    if device.get("owner_type") == "operator":
        admin_id = device.get("operator_admin_id")
        if (not isinstance(admin_id, str) or not admin_id or device.get("user_id") != "operator:" + admin_id
                or not isinstance(device.get("operator_profile"), dict)):
            return False
        # The namespace deliberately does not represent a customer account.
        # Reject an ambiguous legacy record rather than granting mobile owner
        # controls through a coincidentally matching user ID.
        if await db.users.find_one({"id": device["user_id"]}, {"_id": 0, "id": 1}, session=session):
            return False
        admin = await db.admins.find_one({"id": admin_id}, {"_id": 0, "role": 1, "status": 1}, session=session)
        return bool(admin and admin.get("status", "active") == "active" and admin.get("role") == "superadmin")
    if device.get("owner_type") not in (None, "user") or not device.get("user_id"):
        return False
    return bool(await db.users.find_one({"id": device["user_id"], "status": "active"}, {"_id": 0, "id": 1}, session=session))


async def operator_manual_access(db, client, device, now=None, session=None):
    if (device.get("owner_type") != "operator" or not await device_principal_active(db, device, session)
            or not manual_profile_eligible(client, now)):
        return None
    snapshot = device["operator_profile"]
    if (snapshot.get("id") != client["id"] or device.get("xray_client_id") != client["id"]
            or snapshot.get("name") != client["name"] or snapshot.get("uuid_hash") != digest(client["uuid"])
            or snapshot.get("sub_token_hash") != digest(client.get("sub_token") or "")
            or not device.get("operator_approval_reason") or not device.get("operator_approved_at")
            or not device.get("operator_operation_key")):
        return None
    return {"kind": "operator_manual_profile", "profile_name": snapshot["name"]}


async def device_access(db, client, device, now=None, session=None):
    if device.get("owner_type") == "operator":
        return await operator_manual_access(db, client, device, now, session)
    return await router_access(db, client, device["user_id"], now, session)


async def account_clients(db, user_id):
    clients = await db.xray_clients.find({"user_id": user_id, "ownership": {"$in": ["purchase", "router_test", "router_operator", "manual_admin_grant"]}}, {"_id": 0}).to_list(100)
    result = []
    for client in clients:
        access = await router_access(db, client, user_id)
        if access:
            result.append({"id": client["id"], "name": client.get("name", "VPN"),
                           "expires_at": client.get("expires_at"), "access_type": access["kind"],
                           "access_label": ("Тестовый MAX" if access["kind"] == "operator_test" else
                                            "MAX не оплачен" if access["kind"] == "operator_unpaid" else
                                            "MAX · выдан оператором" if access["kind"] == "operator_customer" else
                                            "Доступ выдан администратором" if access["kind"] == "admin_grant" else "Оплаченная подписка")})
    return {"clients": result}


async def approve_pairing(db, user_id, user_code, client_id=None):
    await rate_limit(db, "pair-approve:" + user_id, 20, 3600)
    normalized = user_code.replace("-", "").strip().upper()
    if not re.fullmatch(r"[0-9A-F]{8}", normalized):
        fail(400, "Invalid router authorization code")
    now = utcnow()
    # Release expired token reservations without deleting the owner's history.
    await db.router_devices.update_many(
        {"status": "active", "token_expires_at": {"$lte": now.isoformat()}},
        {"$set": {"status": "expired"}, "$unset": {"active_client_key": "", "token_hash": ""}},
    )
    await db.router_devices.update_many(
        {"status": "pending", "pair_expires_at": {"$lte": now.isoformat()}},
        {"$set": {"status": "expired"}, "$unset": {"active_client_key": ""}},
    )

    async def approve(session):
        pairing = await db.router_pairings.find_one({"user_code_hash": digest(normalized)}, session=session)
        if (not pairing or pairing["status"] != "pending"
                or (timestamp(pairing.get("expires_at")) or now) <= now):
            fail(409, "Router authorization is expired or already used")
        query = {"user_id": user_id, "ownership": {"$in": ["purchase", "router_test", "router_operator"]}}
        if client_id:
            query["id"] = client_id
        clients = await db.xray_clients.find(query, session=session).to_list(100)
        client = None
        for candidate in clients:
            if not await router_access(db, candidate, user_id, now, session):
                continue
            if await db.router_devices.find_one({"active_client_key": candidate["id"]}, session=session):
                continue
            client = candidate
            break
        if not client:
            fail(409, "An eligible purchased VPN device slot is required")
        device_id = str(uuid.uuid4())
        await db.router_devices.insert_one({
            "id": device_id, "user_id": user_id, "xray_client_id": client["id"],
            "active_client_key": client["id"], "status": "pending",
            "name": pairing["name"], "model": pairing["model"],
            "firmware_version": pairing["firmware_version"], "created_at": now.isoformat(),
            "pair_expires_at": pairing["expires_at"],
        }, session=session)
        result = await db.router_pairings.update_one(
            {"_id": pairing["_id"], "status": "pending"},
            {"$set": {"status": "approved", "device_id": device_id, "user_id": user_id}}, session=session,
        )
        if result.modified_count != 1:
            fail(409, "Router authorization is already used")
        return {"status": "approved", "device_id": device_id}

    try:
        return await transaction(db, approve)
    except DuplicateKeyError:
        fail(409, "VPN device slot is already linked to another router")


async def poll_pairing(db, device_code, ip):
    await rate_limit(db, "pair-poll:" + ip, 120)
    if not re.fullmatch(r"tvpd_[A-Za-z0-9_-]{43}", device_code):
        fail(400, "Invalid device authorization")
    now = utcnow()
    code_hash = digest(device_code)
    pairing = await db.router_pairings.find_one({"_id": code_hash})
    if not pairing or (timestamp(pairing.get("expires_at")) or now) <= now:
        fail(410, "Device authorization expired")
    if pairing["status"] == "consumed":
        fail(409, "Device authorization already exchanged; pair again if credentials were lost")
    if pairing.get("next_poll_at", "") > now.isoformat():
        raise HTTPException(429, "Poll no more than once every five seconds", headers={
            "Retry-After": str(POLL_SECONDS), "Cache-Control": "no-store"})
    if pairing["status"] == "pending":
        await db.router_pairings.update_one({"_id": code_hash}, {"$set": {
            "next_poll_at": (now + timedelta(seconds=POLL_SECONDS)).isoformat()}})
        return {"status": "authorization_pending", "interval": POLL_SECONDS}

    access_token = "tvrd_" + secrets.token_urlsafe(32)

    async def exchange(session):
        current = await db.router_pairings.find_one({"_id": code_hash, "status": "approved"}, session=session)
        if not current:
            fail(409, "Device authorization is already exchanged")
        device = await db.router_devices.find_one({"id": current["device_id"], "status": "pending"}, session=session)
        client = await db.xray_clients.find_one({"id": (device or {}).get("xray_client_id")}, session=session)
        if (not device or device.get("user_id") != current.get("user_id")
                or not await device_principal_active(db, device, session)
                or not await device_access(db, client, device, now, session)):
            fail(403, "VPN device slot is unavailable")
        await db.router_devices.update_one({"id": device["id"], "status": "pending"}, {"$set": {
            "status": "active", "token_hash": digest(access_token),
            "token_expires_at": (now + timedelta(seconds=TOKEN_SECONDS)).isoformat(),
            "last_seen_at": now.isoformat(),
        }}, session=session)
        result = await db.router_pairings.update_one({"_id": code_hash, "status": "approved"},
                                                    {"$set": {"status": "consumed"}}, session=session)
        if result.modified_count != 1:
            fail(409, "Device authorization is already exchanged")
        return {"status": "approved", "device_id": device["id"], "access_token": access_token,
                "token_type": "Bearer", "expires_in": TOKEN_SECONDS}

    return await transaction(db, exchange)


async def authenticate_device(db, token):
    if not re.fullmatch(r"tvrd_[A-Za-z0-9_-]{43}", token or ""):
        fail(401, "Router authentication required")
    now = utcnow()
    device = await db.router_devices.find_one({"token_hash": digest(token), "status": "active"}, {"_id": 0})
    if not device or (timestamp(device.get("token_expires_at")) or now) <= now:
        fail(401, "Router authorization expired or revoked")
    if not await device_principal_active(db, device):
        fail(401, "Router account is unavailable")
    if device.get("owner_type") == "operator":
        client = await db.xray_clients.find_one({"id": device.get("xray_client_id")})
        if not await operator_manual_access(db, client, device, now):
            fail(401, "Router operator profile is unavailable")
    await rate_limit(db, "device:" + device["id"], 30)
    await db.router_devices.update_one({"id": device["id"], "status": "active"},
                                       {"$set": {"last_seen_at": now.isoformat()}})
    return device


def public_device(device):
    return {key: device.get(key) for key in (
        "id", "name", "model", "firmware_version", "status", "created_at", "last_seen_at", "xray_client_id")}


async def list_devices(db, user_id):
    documents = await db.router_devices.find({"user_id": user_id}, {"_id": 0}).to_list(100)
    return {"devices": [public_device(device) for device in documents]}


async def revoke_device(db, user_id, device_id):
    async def operation(session):
        device = await db.router_devices.find_one({"id": device_id, "user_id": user_id}, session=session)
        if not device:
            fail(404, "Router not found")
        await db.router_devices.update_one({"id": device_id, "user_id": user_id}, {
            "$set": {"status": "revoked", "revoked_at": utcnow().isoformat()},
            "$unset": {"token_hash": "", "active_client_key": "", "fleet_agent_id": "", "fleet_router_id": ""},
            "$inc": {"control_generation": 1},
        }, session=session)
        if device.get("fleet_agent_id"):
            from services.router_control import unlink_device
            await unlink_device(db, device, session)
        return {"status": "revoked", "device_id": device_id}
    return await transaction(db, operation)


async def entitlement(db, device):
    client = await db.xray_clients.find_one({"id": device["xray_client_id"]}, {"_id": 0})
    access = await device_access(db, client, device)
    subscription = {"status": "unpaid", "label": "MAX не оплачен", "plan_code": "max_unpaid",
                    "expires_at": (client or {}).get("expires_at"), "purchase_url": site_url()}
    if access and access["kind"] == "operator_manual_profile":
        subscription.update(status="active", label="Профиль " + access["profile_name"], plan_code="manual_profile",
                            expires_at=client.get("expires_at"), source="existing_manual_profile")
    elif access and access["kind"] == "operator_unpaid":
        return None, subscription
    elif access and access["kind"] == "operator_customer":
        grant = access["grant"]
        lifetime = grant["subscription"] == "max_forever"
        subscription.update(status="active", label="MAX навсегда" if lifetime else "MAX 12 мес.",
                            plan_code=grant["subscription"], expires_at=grant.get("expires_at"),
                            source="operator_grant")
    elif access and access["kind"] == "operator_test":
        subscription.update(status="active", label="Тестовый MAX", plan_code="max_test",
                            expires_at=access["grant"]["expires_at"])
    elif access:
        order = access["order"]
        lifetime = order.get("is_lifetime") is True or order.get("duration_type") == "lifetime"
        annual = not lifetime and order.get("duration_days") in (365, 366)
        subscription.update(status="active", label="MAX навсегда" if lifetime else "MAX 12 мес." if annual else order.get("plan_name", "MAX"),
                            plan_code="max_forever" if lifetime else "max_12m" if annual else "max_term",
                            expires_at=client.get("expires_at"))
    return client if access else None, subscription


async def country_outbounds(db, config):
    canonical = {entry["tag"]: entry for entry in config["outbounds"]
                 if entry.get("protocol") == "vless" and entry.get("streamSettings", {}).get("network") in ("xhttp", "tcp")}
    servers = await db.servers.find({"status": "active"}, {"_id": 0, "id": 1, "country_code": 1, "country": 1}).to_list(100)
    countries = {}
    from services.relay_routing import country_for_tag, rank_outbounds
    relay = [entry for entry in canonical.values() if country_for_tag(entry['tag'])]
    if relay:
        for server in servers:
            code = server.get('country_code', '')
            available = [entry for entry in relay if country_for_tag(entry['tag']) == code]
            if available and code not in countries:
                try:
                    ranked = await rank_outbounds(db, available)
                except HTTPException as error:
                    if error.status_code != 503:
                        raise
                    if config.get('teavpn', {}).get('resilience'):
                        ranked = available
                        countries[code] = {'code': code, 'name': server.get('country') or code,
                                           'outbounds': ranked}
                    # One unreachable country must not prevent clients from
                    # receiving healthy routes to the remaining countries.
                    continue
                countries[code] = {'code': code, 'name': server.get('country') or code,
                                   'outbounds': ranked}
        return countries
    for server in servers:
        code = server.get("country_code", "")
        if not re.fullmatch(r"[A-Z]{2}", code):
            continue
        available = [canonical[tag] for tag in SERVER_TAGS.get(server["id"], ()) if tag in canonical]
        if available:
            country = countries.setdefault(code, {"code": code, "name": server.get("country") or code, "outbounds": []})
            country["outbounds"].extend(available)
    return countries


async def device_state(db, device):
    client, subscription = await entitlement(db, device)
    countries = await country_outbounds(db, build_config(client)) if client else {}
    if client:
        from services.vpn_infrastructure.resolver import country_catalog
        countries = await country_catalog(db, client, countries, device_id=device["id"], client_type="openwrt")
    return {"device": public_device(device), "subscription": subscription,
            "countries": [{"code": c["code"], "name": c["name"]} for _, c in sorted(countries.items())],
            "refresh_after": 300}


async def device_config(db, device, country, *, capabilities=None, router_version=None):
    client, subscription = await entitlement(db, device)
    if not client:
        fail(403, "An active paid VPN subscription is required")
    config = build_config(client)
    countries = await country_outbounds(db, config)
    from services.vpn_infrastructure.resolver import resolve
    assigned = await resolve(db, client, country, device_id=device["id"], client_type="openwrt")
    if assigned is None and country not in countries:
        fail(422, "Selected country is unavailable")
    now = utcnow()
    from services.pinned_ru.delivery import deliver as strict_delivery
    strict = await strict_delivery(db, client, 'openwrt', country, capabilities=capabilities, router_version=router_version)
    valid_until = min(now + timedelta(seconds=CONFIG_SECONDS), timestamp(client.get("expires_at")) or datetime.max.replace(tzinfo=timezone.utc))
    result = {"version": 1, "country": country,
            "outbound": copy.deepcopy(assigned.outbound if assigned else countries[country]["outbounds"][0]),
            "dns": copy.deepcopy(config.get("dns", {})), "valid_until": valid_until.isoformat(),
            "refresh_after": 300, "subscription": subscription}
    if strict:
        result.update(strict)
    if not strict and assigned is None:
        from services.relay_routing import route_status
        result.update(await route_status(db, result['outbound']))
        spec = config.get('teavpn', {}).get('resilience')
        if spec and 'ru-foreign-fallback-v1' in (capabilities or []):
            spec = copy.deepcopy(spec)
            from services.managed_transports import managed_routes
            spec['ru_routes'] = await managed_routes(db, client, config, country, countries[country]['outbounds'])
            result['resilience'] = spec
    return result
