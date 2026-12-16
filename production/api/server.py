"""
VPN TEA API - Main Server v3 (Refactored)
All routes are organized in /routes/ modules
"""

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query, Request, HTTPException, Depends
from fastapi.responses import RedirectResponse
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
from dotenv import load_dotenv
from pathlib import Path
import os
import logging
import asyncio

# Load environment
ROOT_DIR = Path(__file__).parent
if os.access(ROOT_DIR / '.env', os.R_OK):
    load_dotenv(ROOT_DIR / '.env')

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Environment variables
from core.security import jwt_secret
JWT_SECRET = jwt_secret()
WEBAPP_URL = os.environ.get('WEBAPP_URL', 'https://teavpn.cc').rstrip('/')
TELEGRAM_BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '')

# Initialize dependencies with database
from core.dependencies import set_database, get_admin_user
set_database(db)

# Import routes
from routes import api_router

# Import optional modules
try:
    from telegram_bot import process_webhook, set_webhook, send_message
    import telegram_bot
    telegram_bot.WEBAPP_URL = WEBAPP_URL
    BOT_AVAILABLE = bool(TELEGRAM_BOT_TOKEN)
except ImportError:
    BOT_AVAILABLE = False
    logger.warning("Telegram bot module not available")

try:
    from scheduler import start_scheduler, stop_scheduler, set_database as scheduler_set_db, get_scheduler_status, run_job_now
    SCHEDULER_AVAILABLE = True
    scheduler_set_db(db)
except ImportError:
    SCHEDULER_AVAILABLE = False
    logger.warning("Scheduler module not available")

try:
    from services.websocket_manager import ws_manager, notify_user, notify_admins
    WEBSOCKET_AVAILABLE = True
except ImportError:
    WEBSOCKET_AVAILABLE = False
    ws_manager = None
    logger.warning("WebSocket manager not available")

# Create FastAPI app
app = FastAPI(
    title="VPN TEA API",
    version="3.1.0",
    description="Private VPN Club API"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=[x.strip() for x in os.environ.get("CORS_ORIGINS", WEBAPP_URL).split(",") if x.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include main API router
app.include_router(api_router)


@app.middleware("http")
async def private_commerce_responses(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/commerce/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get('/api/ready')
async def readiness():
    from services.ha_runtime import BackgroundLeader
    runtime = getattr(app.state, 'ha_runtime', None) or BackgroundLeader()
    try:
        return await runtime.readiness(db)
    except Exception:
        raise HTTPException(503, 'Database quorum unavailable') from None

@app.get("/api/sub/{token}/full-config")
async def full_config_subscription(token: str):
    from services.subscriptions import subscription_response
    return await subscription_response(db, token, 'json')


# Public subscription URL
@app.get("/api/sub/{token}")
async def public_subscription(token: str):
    from routes.xray import _get_subscription
    return await _get_subscription(token)



# ==================== WEBSOCKET ENDPOINTS ====================

@app.websocket("/api/ws/user")
async def websocket_user_endpoint(websocket: WebSocket, token: str = Query(None)):
    """WebSocket endpoint for user notifications"""
    if not WEBSOCKET_AVAILABLE or not ws_manager:
        await websocket.close(code=1000)
        return

    try:
        if not token:
            await websocket.close(code=4001)
            return

        from core.dependencies import verify_jwt_token
        payload = verify_jwt_token(token)
        from core.dependencies import get_current_user
        from fastapi.security import HTTPAuthorizationCredentials
        payload = await get_current_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))
        user_id = payload.get("sub")

        if not user_id:
            await websocket.close(code=4001)
            return

        await ws_manager.connect_user(websocket, user_id)

        try:
            while True:
                data = await websocket.receive_text()
                if data == "ping":
                    await websocket.send_text("pong")
        except WebSocketDisconnect:
            pass
        finally:
            await ws_manager.disconnect_user(websocket, user_id)
    except Exception as e:
        logger.error(f"WebSocket user error: {e}")
        try:
            await websocket.close(code=4000)
        except Exception:
            pass


@app.websocket("/api/ws/admin")
async def websocket_admin_endpoint(websocket: WebSocket, token: str = Query(None)):
    """WebSocket endpoint for admin notifications"""
    if not WEBSOCKET_AVAILABLE or not ws_manager:
        await websocket.close(code=1000)
        return

    try:
        if not token:
            await websocket.close(code=4001)
            return

        from core.dependencies import verify_jwt_token
        from fastapi.security import HTTPAuthorizationCredentials
        payload = await get_admin_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))

        if payload.get("role") not in ["superadmin", "support"]:
            await websocket.close(code=4003)
            return

        await ws_manager.connect_admin(websocket)

        try:
            while True:
                data = await websocket.receive_text()
                if data == "ping":
                    await websocket.send_text("pong")
        except WebSocketDisconnect:
            pass
        finally:
            await ws_manager.disconnect_admin(websocket)
    except Exception as e:
        logger.error(f"WebSocket admin error: {e}")
        try:
            await websocket.close(code=4000)
        except Exception:
            pass


@app.get("/api/ws/status")
async def websocket_status(admin: dict = Depends(get_admin_user)):
    """Get WebSocket connection status"""
    if not WEBSOCKET_AVAILABLE or not ws_manager:
        return {"available": False}

    return {
        "available": True,
        "connected_users": len(ws_manager.get_connected_users()),
        "admin_connections": len(ws_manager.admin_connections),
        "user_ids": ws_manager.get_connected_users()
    }


# ==================== TELEGRAM ENDPOINTS ====================

@app.post("/api/telegram/webhook")
async def telegram_webhook_handler(request: Request):
    from core.security import check_webhook_secret
    if not check_webhook_secret(request.headers.get("X-Telegram-Bot-Api-Secret-Token")):
        raise HTTPException(status_code=401, detail="Invalid webhook authentication")
    """Handle Telegram webhook"""
    if not BOT_AVAILABLE:
        return {"ok": True, "message": "Bot not configured"}

    try:
        data = await request.json()
        # Pass database to process_webhook for invitation code handling
        from core.dependencies import get_db
        db = get_db()
        await process_webhook(data, db)
        return {"ok": True}
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Telegram webhook processing failed (%s)", type(e).__name__)
        raise HTTPException(503, "Telegram update requires retry") from None


@app.post("/api/telegram/set-webhook")
async def telegram_set_webhook_handler(admin: dict = Depends(get_admin_user)):
    """Set Telegram webhook"""
    if not BOT_AVAILABLE:
        return {"success": False, "error": "Bot not configured"}

    webhook_url = f"{WEBAPP_URL}/api/telegram/webhook"
    result = await set_webhook(webhook_url)
    return result


# ==================== SCHEDULER ENDPOINTS ====================

@app.get("/api/scheduler/status")
async def scheduler_status_handler(admin: dict = Depends(get_admin_user)):
    """Get scheduler status"""
    if not SCHEDULER_AVAILABLE:
        return {"available": False}

    return get_scheduler_status()


@app.post("/api/scheduler/run/{job_id}")
async def scheduler_run_job_handler(job_id: str, admin: dict = Depends(get_admin_user)):
    """Run scheduler job manually"""
    if not SCHEDULER_AVAILABLE:
        return {"success": False, "error": "Scheduler not available"}

    result = await run_job_now(job_id)
    if result.get("success"):
        return {"success": True, "job_id": job_id}
    else:
        return {"success": False, "error": "Job not found"}


# ==================== LIFECYCLE EVENTS ====================

@app.on_event("startup")
async def startup_event():
    """Application startup"""
    logger.info("VPN TEA API v3.0.0 starting...")
    logger.info(f"Database: {os.environ.get('DB_NAME', 'unknown')}")
    logger.info(f"Bot available: {BOT_AVAILABLE}")
    logger.info(f"Scheduler available: {SCHEDULER_AVAILABLE}")
    logger.info(f"WebSocket available: {WEBSOCKET_AVAILABLE}")

    await db.command('ping')
    from services.admin_console.common import ensure_indexes as ensure_admin_console_indexes
    await ensure_admin_console_indexes(db)
    from services.commerce import ensure_indexes as ensure_commerce_indexes
    await ensure_commerce_indexes(db)
    from services.router_devices import ensure_indexes as ensure_router_indexes
    await ensure_router_indexes(db)
    from services.router_fleet import ensure_indexes as ensure_router_fleet_indexes
    await ensure_router_fleet_indexes(db)
    from services.router_provisioning import ensure_indexes as ensure_router_provisioning_indexes
    await ensure_router_provisioning_indexes(db)
    from services.router_control import ensure_indexes as ensure_router_control_indexes
    await ensure_router_control_indexes(db)
    from services.mobile_account import ensure_indexes as ensure_mobile_account_indexes
    await ensure_mobile_account_indexes(db)
    from services.tea_brew.service import ensure_indexes as ensure_brew_indexes
    await ensure_brew_indexes(db)
    from services.google_auth import ensure_indexes as ensure_google_auth_indexes
    await ensure_google_auth_indexes(db)
    from services.pinned_ru.delivery import ensure_indexes as ensure_pinned_ru_indexes
    await ensure_pinned_ru_indexes(db)
    from services.pinned_ru.service_monitor import ensure_indexes as ensure_service_monitor_indexes
    await ensure_service_monitor_indexes(db)
    from services.vpn_infrastructure.flags import routing_enabled
    if routing_enabled():
        from services.vpn_infrastructure.migration import ensure_indexes as ensure_vpn_infrastructure_indexes
        await ensure_vpn_infrastructure_indexes(db)
    await db.failover_samples.create_index('purge_at', expireAfterSeconds=0)
    from services.retention import ensure_indexes as ensure_retention_indexes
    await ensure_retention_indexes(db)
    import importlib
    for module_name in ('scheduler','traffic_collector','node_health'):
        loaded=importlib.import_module(module_name)
        if not Path(loaded.__file__).resolve().is_relative_to(ROOT_DIR.resolve()):raise RuntimeError('Module loaded outside the active release: '+module_name)
    from services.tea_brew.worker import product_workers as worker
    background_enabled = os.environ.get("TEAVPN_BACKGROUND_JOBS", "true").lower() == "true"
    if background_enabled and os.environ.get('TEAVPN_HA_ENABLED', '').lower() == 'true':
        from services.ha_runtime import start_runtime
        start_runtime(app, db, worker, start_scheduler if SCHEDULER_AVAILABLE else None,
                      stop_scheduler if SCHEDULER_AVAILABLE else None)
        return
    if background_enabled: app.state.provisioning_worker = asyncio.create_task(worker(db))
    if SCHEDULER_AVAILABLE and background_enabled:
        try:
            start_scheduler()
            logger.info("Scheduler started")
        except Exception as e:
            logger.error(f"Failed to start scheduler: {e}")


@app.on_event("shutdown")
async def shutdown_event():
    """Application shutdown"""
    logger.info("VPN TEA API shutting down...")
    from services.ha_runtime import stop_runtime
    await stop_runtime(app)

    if SCHEDULER_AVAILABLE:
        try:
            stop_scheduler()
        except Exception:
            pass

    worker_task = getattr(app.state, "provisioning_worker", None)
    if worker_task:
        worker_task.cancel()
        try: await worker_task
        except asyncio.CancelledError: pass
    client.close()
    logger.info("Database connection closed")






@app.get("/api/sub/{token}/happ")
async def happ_config(token: str):
    from services.subscriptions import subscription_response
    return await subscription_response(db, token, 'happ')


@app.get("/api/sub/{token}/mobile")
async def mobile_config_subscription(token: str, country: str = Query(None, pattern='^(NL|DE|PL|LV|GB|FI|SG|KG)$')):
    from services.subscriptions import subscription_response
    return await subscription_response(db, token, 'mobile', country=country)
