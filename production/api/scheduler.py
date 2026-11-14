"""
Certificate Scheduler for VPN TEA
Handles:
- Auto-expire certificates when subscription ends
- Send reminder notifications at 7, 3, 1 days before expiry
"""

import logging
import asyncio
from datetime import datetime, timezone, timedelta
from typing import Optional
from motor.motor_asyncio import AsyncIOMotorClient
import os

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

logger = logging.getLogger(__name__)

# MongoDB connection
MONGO_URL = os.environ.get('MONGO_URL', 'mongodb://localhost:27017')
DB_NAME = os.environ.get('DB_NAME', 'test_database')

# Initialize scheduler
scheduler = AsyncIOScheduler()

# Database client (will be set from server.py)
db = None


def set_database(database):
    """Set database reference from server.py"""
    global db
    db = database
    logger.info("Scheduler database connection set")


async def check_expiring_certificates():
    """
    Check for certificates expiring soon and send notifications
    Runs every hour
    """
    global db
    if db is None:
        logger.warning("Database not initialized for scheduler")
        return

    try:
        now = datetime.now(timezone.utc)

        # Check for certificates expiring in 7, 3, 1 days
        reminder_days = [7, 3, 1]

        for days in reminder_days:
            # Calculate date range for this reminder
            target_date = now + timedelta(days=days)
            start_of_day = target_date.replace(hour=0, minute=0, second=0, microsecond=0)
            end_of_day = target_date.replace(hour=23, minute=59, second=59, microsecond=999999)

            # Find certificates expiring on this day that haven't been notified for this reminder
            notification_field = f"notified_{days}d"

            certificates = await db.certificates.find({
                "status": "active",
                "expires_at": {
                    "$gte": start_of_day.isoformat(),
                    "$lte": end_of_day.isoformat()
                },
                notification_field: {"$ne": True}
            }, {"_id": 0}).to_list(100)

            for cert in certificates:
                await send_expiry_notification(cert, days)

                # Mark as notified
                await db.certificates.update_one(
                    {"id": cert["id"]},
                    {"$set": {notification_field: True}}
                )

        logger.info(f"Expiring certificates check completed at {now.isoformat()}")

    except Exception as e:
        logger.error(f"Error checking expiring certificates: {e}", exc_info=True)


async def expire_certificates():
    """
    Auto-expire certificates that have passed their expiration date
    Runs every hour
    """
    global db
    if db is None:
        logger.warning("Database not initialized for scheduler")
        return

    try:
        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()

        # Find active certificates that have expired
        expired_certs = await db.certificates.find({
            "status": "active",
            "expires_at": {"$lt": now_iso}
        }, {"_id": 0}).to_list(100)

        expired_count = 0

        for cert in expired_certs:
            # Update certificate status
            await db.certificates.update_one(
                {"id": cert["id"]},
                {"$set": {
                    "status": "expired",
                    "expired_at": now_iso
                }}
            )

            # Send notification to user
            await send_expired_notification(cert)

            expired_count += 1
            logger.info(f"Certificate {cert['id']} expired for user {cert['user_id']}")

        if expired_count > 0:
            logger.info(f"Expired {expired_count} certificates at {now_iso}")

    except Exception as e:
        logger.error(f"Error expiring certificates: {e}", exc_info=True)


async def send_expiry_notification(cert: dict, days_left: int):
    """Send Telegram notification about expiring certificate"""
    try:
        # Import here to avoid circular imports
        from telegram_bot import send_expiry_reminder, is_configured

        if not is_configured():
            logger.warning("Telegram bot not configured, skipping notification")
            return

        # Get user info
        user = await db.users.find_one({"id": cert["user_id"]}, {"_id": 0})
        if not user or not user.get("telegram_id"):
            logger.warning(f"User {cert['user_id']} has no telegram_id")
            return

        # Get server name
        server = await db.servers.find_one({"id": cert.get("server_id")}, {"_id": 0})
        server_name = server["name"] if server else "VPN Server"

        await send_expiry_reminder(
            telegram_id=user["telegram_id"],
            days_left=days_left,
            server_name=server_name
        )

        logger.info(f"Sent {days_left}-day expiry reminder to user {user['telegram_id']}")

    except Exception as e:
        logger.error(f"Error sending expiry notification: {e}", exc_info=True)


async def send_expired_notification(cert: dict):
    """Send Telegram notification when certificate expired"""
    try:
        from telegram_bot import send_subscription_expired, is_configured

        if not is_configured():
            return

        user = await db.users.find_one({"id": cert["user_id"]}, {"_id": 0})
        if not user or not user.get("telegram_id"):
            return

        server = await db.servers.find_one({"id": cert.get("server_id")}, {"_id": 0})
        server_name = server["name"] if server else "VPN Server"

        await send_subscription_expired(
            telegram_id=user["telegram_id"],
            server_name=server_name
        )

        logger.info(f"Sent expiry notification to user {user['telegram_id']}")

    except Exception as e:
        logger.error(f"Error sending expired notification: {e}", exc_info=True)


async def cleanup_old_orders():
    """
    Clean up old pending orders that were never paid
    Runs daily at 3 AM
    """
    global db
    if db is None:
        return

    try:
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(days=7)  # Orders older than 7 days

        result = await db.orders.delete_many({
            "status": "pending",
            "payment_token": {"$exists": False},
            "payment_state": {"$exists": False},
            "created_at": {"$lt": cutoff.isoformat()}
        })

        if result.deleted_count > 0:
            logger.info(f"Cleaned up {result.deleted_count} old pending orders")

    except Exception as e:
        logger.error(f"Error cleaning up orders: {e}", exc_info=True)


async def process_auto_renewals():
    if db is None:return
    from services.renewals import renew_order
    orders=await db.certificates.distinct('order_id',{'protocol':'vless','status':'active','auto_renew':True})
    for order_id in orders:
        try:await renew_order(db,order_id)
        except Exception as e:logger.warning('Wallet renewal deferred (%s)',type(e).__name__)


async def process_single_auto_renewal(cert: dict):
    from services.renewals import renew_order
    return await renew_order(db,cert['order_id'])


async def import_rkn_blocklist_job():
    """Import the full RKN domain registry daily"""
    if db is None:
        return
    from services.domain_monitor import import_rkn
    await import_rkn(db)


async def collect_domains_job():
    """Collect visited domains from all Xray nodes"""
    if db is None:
        return
    try:
        from services.domain_monitor import collect_domains
        await collect_domains(db)
    except Exception as e:
        logger.error(f"Domain collection error: {e}", exc_info=True)



async def expire_xray_clients():
    if db is None:return
    from services.node_control import control
    import asyncio
    now=datetime.now(timezone.utc).isoformat()
    await db.xray_clients.update_many({'status':'active','expires_at':{'$ne':None,'$lte':now}},{'$set':{'status':'expired','expired_at':now}})
    await db.certificates.update_many({'protocol':'vless','status':'active','expires_at':{'$lte':now}},{'$set':{'status':'expired'}})
    clients=await db.xray_clients.find({'status':'active','traffic_limit_gb':{'$gt':0}},{'_id':0}).to_list(10000)
    for c in clients:
        if c.get('traffic_used_bytes',0)>=float(c['traffic_limit_gb'])*1073741824:
            await db.xray_clients.update_one({'id':c['id']},{'$set':{'status':'quota_exceeded','quota_exceeded_at':now}})
            await db.certificates.update_many({'xray_client_id':c['id']},{'$set':{'status':'quota_exceeded'}})
    await asyncio.to_thread(control,'sync')


async def node_health_job():
    """Probe all VPN channels every 5 minutes; Telegram alert on down/recovery"""
    global db
    if db is None:
        return
    try:
        from node_health import run_health_check
        await run_health_check(db)
    except Exception as e:
        logger.error(f"Node health job error: {e}", exc_info=True)


async def retire_nodes_job():
    """Retry revocation on retired hosts independently of order readiness."""
    from services.node_control import control
    try:
        return await asyncio.to_thread(control, 'drain')
    except Exception as error:
        logger.warning('Retired node cleanup pending (%s)', type(error).__name__)



async def traffic_collect_job():
    """Pull per-user traffic counters from all nodes every 10 minutes"""
    global db
    if db is None:
        return
    try:
        from traffic_collector import collect_traffic
        await collect_traffic(db)
    except Exception as e:
        logger.error(f"Traffic collect job error: {e}", exc_info=True)


async def service_monitor_job():
    """Only schedule jobs/publish trusted IP overlays; never launch browsers here."""
    if db is None:
        return
    try:
        from services.pinned_ru.service_monitor import tick
        await tick(db)
    except Exception as error:
        logger.warning('Service monitoring pending (%s)', type(error).__name__)


async def drop_legacy_sni_job():
    # Server names are operator-managed and preserved by the validated configuration writer.
    return {'success':True,'policy':'operator-managed'}


def start_scheduler():
    """Initialize and start the scheduler"""
    if scheduler.running:
        logger.info("Scheduler already running")
        return

    scheduler.add_job(node_health_job, trigger=IntervalTrigger(minutes=5), id="node_health",
                      name="Node health check", replace_existing=True)
    scheduler.add_job(retire_nodes_job, trigger=IntervalTrigger(minutes=5), id='retire_nodes',
                      name='Revoke access on retired VPN nodes', replace_existing=True)
    scheduler.add_job(node_health_job, trigger='date', run_date=datetime.now(timezone.utc) + timedelta(seconds=20),
                      id="initial_node_health", name="Initial node health check")
    scheduler.add_job(collect_domains_job, trigger=IntervalTrigger(minutes=10), id="collect_domains",
                      name="Collect client domains", replace_existing=True)
    scheduler.add_job(traffic_collect_job, trigger=IntervalTrigger(minutes=1), id="traffic_collect",
                      name="Traffic collection", replace_existing=True)
    scheduler.add_job(service_monitor_job, trigger=IntervalTrigger(seconds=15), id='pinned_ru_service_monitor',
                      name='Central service probe queue and exact-IP health publication', replace_existing=True,
                      max_instances=1, coalesce=True)
    scheduler.add_job(drop_legacy_sni_job, trigger=CronTrigger(hour=5, minute=0), id="drop_legacy_sni",
                      name="Drop legacy google SNI", replace_existing=True)

    # Check expiring certificates every hour
    scheduler.add_job(
        check_expiring_certificates,
        trigger=IntervalTrigger(hours=1),
        id='check_expiring_certs',
        name='Check expiring certificates',
        replace_existing=True
    )

    # Expire certificates every hour
    scheduler.add_job(
        expire_certificates,
        trigger=IntervalTrigger(hours=1),
        id='expire_certs',
        name='Expire old certificates',
        replace_existing=True
    )

    # Cleanup old orders daily at 3 AM UTC
    scheduler.add_job(
        cleanup_old_orders,
        trigger=CronTrigger(hour=3, minute=0),
        id='cleanup_orders',
        name='Cleanup old pending orders',
        replace_existing=True
    )

    # Process auto-renewals daily at 8 AM UTC
    scheduler.add_job(
        process_auto_renewals,
        trigger=CronTrigger(hour=8, minute=0),
        id='auto_renewals',
        name='Process auto-renewals',
        replace_existing=True
    )

    # Import RKN blocklist daily at 4 AM UTC
    scheduler.add_job(
        import_rkn_blocklist_job,
        trigger=CronTrigger(hour=4, minute=0),
        id='rkn_import',
        name='Import RKN blocklist',
        replace_existing=True
    )

    # Expire Xray VPN clients every hour
    scheduler.add_job(
        expire_xray_clients,
        trigger=IntervalTrigger(minutes=1),
        id="expire_xray_clients",
        name="Expire Xray VPN clients",
        replace_existing=True
    )

    # Run initial check on startup (after 30 seconds to let server initialize)
    scheduler.add_job(
        check_expiring_certificates,
        trigger='date',
        run_date=datetime.now(timezone.utc) + timedelta(seconds=30),
        id='initial_check_expiring',
        name='Initial expiring certificates check'
    )

    scheduler.add_job(
        expire_certificates,
        trigger='date',
        run_date=datetime.now(timezone.utc) + timedelta(seconds=35),
        id='initial_expire',
        name='Initial expire certificates'
    )

    scheduler.start()
    logger.info("Certificate scheduler started with jobs:")
    for job in scheduler.get_jobs():
        logger.info(f"  - {job.name}: {job.trigger}")


def stop_scheduler():
    """Stop the scheduler"""
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("Certificate scheduler stopped")


def get_scheduler_status() -> dict:
    """Get scheduler status for admin panel"""
    jobs = []
    for job in scheduler.get_jobs():
        jobs.append({
            "id": job.id,
            "name": job.name,
            "next_run": job.next_run_time.isoformat() if job.next_run_time else None,
            "trigger": str(job.trigger)
        })

    return {
        "running": scheduler.running,
        "jobs": jobs
    }


async def run_job_now(job_id: str) -> dict:
    """Manually trigger a scheduled job"""
    try:
        job = scheduler.get_job(job_id)
        if not job:
            return {"success": False, "error": "Job not found"}

        # Run the job's function
        if job_id == 'check_expiring_certs':
            await check_expiring_certificates()
        elif job_id == 'expire_certs':
            await expire_certificates()
        elif job_id == 'cleanup_orders':
            await cleanup_old_orders()
        elif job_id == 'auto_renewals':
            await process_auto_renewals()
        elif job_id == "expire_xray_clients":
            await expire_xray_clients()
        elif job_id == "node_health":
            await node_health_job()
        elif job_id == "drop_legacy_sni":
            await drop_legacy_sni_job()
        elif job_id == "traffic_collect":
            await traffic_collect_job()
        elif job_id == 'pinned_ru_service_monitor':
            await service_monitor_job()
        else:
            return {"success": False, "error": "Unknown job"}

        return {"success": True, "job_id": job_id}

    except Exception as e:
        logger.error(f"Error running job {job_id}: {e}")
        return {"success": False, "error": str(e)}
