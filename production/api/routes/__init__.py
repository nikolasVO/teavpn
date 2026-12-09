"""
Routes module - exports all API routers
"""
from fastapi import APIRouter
from .vpn_configuration import router as vpn_configuration_router
from .commerce import router as commerce_router
from .admin_console import router as admin_console_router

# Import all routers
from .auth import router as auth_router
from .google_auth import router as google_auth_router
from .google_auth import native_router as native_google_auth_router
from .public import router as public_router
from .orders import router as orders_router
from .payments import router as payments_router
from .certificates import router as certificates_router
from .gifts import router as gifts_router
from .user import router as user_router
from .invitations import router as invitations_router
from .admin import router as admin_router
from .vpn import router as vpn_router
from .stats import router as stats_router
from .dns import router as dns_router
from .utils import router as utils_router
from .xray import router as xray_router
from .xray_domains import router as xray_domains_router
from .pinned_ru_monitor import router as pinned_ru_monitor_router
from .infrastructure import router as infrastructure_router
from .router_devices import router as router_devices_router
from .router_fleet import router as router_fleet_router
from .router_provisioning import router as router_provisioning_router
from .router_control import router as router_control_router
from .mobile_account import router as mobile_account_router
from .vpn_infrastructure import router as vpn_infrastructure_router
from .tea_brew import router as tea_brew_router
from .tea_brew_console import console as tea_brew_console

# Create main API router with /api prefix
api_router = APIRouter(prefix="/api")
api_router.include_router(commerce_router)
api_router.include_router(admin_console_router)

# Include all sub-routers
api_router.include_router(auth_router)
api_router.include_router(google_auth_router)
api_router.include_router(native_google_auth_router)
api_router.include_router(public_router)
api_router.include_router(orders_router)
api_router.include_router(payments_router)
api_router.include_router(certificates_router)
api_router.include_router(gifts_router)
api_router.include_router(user_router)
api_router.include_router(invitations_router)
api_router.include_router(admin_router)
api_router.include_router(vpn_router)
api_router.include_router(stats_router)
api_router.include_router(dns_router)
api_router.include_router(utils_router)
api_router.include_router(xray_router)
api_router.include_router(xray_domains_router)
api_router.include_router(pinned_ru_monitor_router)
api_router.include_router(infrastructure_router)
api_router.include_router(router_devices_router)
api_router.include_router(router_fleet_router)
api_router.include_router(router_provisioning_router)
api_router.include_router(router_control_router)
api_router.include_router(mobile_account_router)
api_router.include_router(vpn_infrastructure_router)
api_router.include_router(vpn_configuration_router)
api_router.include_router(tea_brew_router)
api_router.include_router(tea_brew_console)


@api_router.get("/")
async def root():
    return {"message": "VPN TEA API", "version": "3.1.0"}


__all__ = ['api_router']
