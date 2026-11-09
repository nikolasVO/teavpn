"""Country-only managed exports. Tokens retain the existing entitlement checks."""
from typing import Literal, Optional
from fastapi import APIRouter, Query, Depends
from pydantic import Field

from core.dependencies import get_db, get_current_user
from routes.router_devices import NoStoreRoute
from services.subscriptions import subscription_response
from services.vpn_infrastructure.models import StrictModel

router = APIRouter(tags=["Managed VPN configuration"], route_class=NoStoreRoute)


@router.get("/sub/{token}/country/{country}")
async def xray_country(token: str, country: str, format: str = Query(default="json", pattern="^(json|links)$")):
    import re
    from services.vpn_infrastructure.resolver import unavailable
    if not re.fullmatch(r"[A-Z]{2}", country):
        unavailable("invalid_country", 422)
    return await subscription_response(get_db(), token, format, country=country)


@router.get("/sub/{token}/awg")
async def awg_country(token: str, country: str = Query(pattern="^[A-Z]{2}$")):
    return await subscription_response(get_db(), token, "awg", country=country)


class ClientStage(StrictModel):
    status: Literal["ok", "error", "not_tested"]
    rtt_ms: Optional[float] = Field(default=None, ge=0, le=60000)


class ClientNetworkReport(StrictModel):
    country: str = Field(pattern="^[A-Z]{2}$")
    profile_id: Optional[str] = Field(default=None, max_length=96, pattern=r"^[A-Za-z0-9_-]+$")
    consent: Literal[True]
    operator_asn: Optional[int] = Field(default=None, ge=1, le=4294967295)
    network_type: Literal["wifi", "cellular", "ethernet", "unknown"]
    stages: dict[Literal["dns", "tcp", "tls", "vpn_handshake", "transit"], ClientStage] = Field(min_length=1, max_length=5)


@router.post("/vpn/v1/diagnostics")
async def report_network(body: ClientNetworkReport, payload: dict = Depends(get_current_user)):
    """Opt-in reports cannot change trusted health or choose a physical node."""
    from services import mobile_account, router_devices
    from services.vpn_infrastructure.resolver import context_for, assignments_for, effective_assignment, unavailable
    from services.vpn_infrastructure.diagnostics import anonymous_network_report
    from services.vpn_infrastructure.flags import routing_enabled
    database = get_db()
    session = await mobile_account.require_session(database, payload)
    if not routing_enabled():
        unavailable("managed_routing_disabled", 409)
    await router_devices.rate_limit(database, "network-report:" + payload["sub"], 20, 3600)
    query = {"user_id": payload["sub"]}
    if body.profile_id:
        query["id"] = body.profile_id
    clients = await database.xray_clients.find(query).limit(100).to_list(100)
    client = next((row for row in clients if row.get("id") == session.get("profile_id")), None)
    if client is None and len(clients) == 1:
        client = clients[0]
    if client is None or not await mobile_account.allowed_profile(database, client, payload["sub"]):
        unavailable("route_access_denied", 403)
    context = await context_for(database, client, session["id"], session["platform"])
    assignment = effective_assignment(await assignments_for(database, context, body.country), context)
    if not assignment:
        unavailable("country_not_assigned", 403)
    values = body.model_dump(exclude={"country", "profile_id", "consent"})
    result = anonymous_network_report({**values, "route_id": assignment["route_id"]}, consent=body.consent,
                                     allowed_route_ids={assignment["route_id"]})
    await database.vpn_infra_diagnostics.insert_one(result)
    return {"accepted": True}
