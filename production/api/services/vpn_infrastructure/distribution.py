"""Restricted subscriptions for managed profiles; legacy exports remain intact."""
import copy
from fastapi import HTTPException

from .flags import routing_enabled
from .resolver import assignments_for, context_for, effective_assignment, resolve_assigned, unavailable


async def managed_config(db, client, *, country=None, config_format="xray"):
    if not routing_enabled():
        if config_format == "awg" or country:
            unavailable("managed_routing_disabled", 409)
        return None
    context = await context_for(db, client, client["id"], "third_party", config_format)
    rows = await assignments_for(db, context, country)
    if not rows:
        if config_format == "awg" or country:
            unavailable("country_not_assigned", 403)
        return None
    resolved = []
    for code in sorted({row["exit_country"] for row in rows}):
        assignment = effective_assignment([row for row in rows if row["exit_country"] == code], context)
        try:
            result = await resolve_assigned(db, client, context, assignment)
        except HTTPException:
            if country:
                raise
            continue
        resolved.append((code, result))
    if not resolved:
        unavailable()
    if config_format == "awg":
        if len(resolved) != 1 or resolved[0][1].outbound.get("protocol") != "amneziawg_3_1":
            unavailable("select_awg_country", 409)
        return resolved[0][1].outbound["config"]
    # Existing third-party clients get country-labelled entries only. Never
    # append the unrestricted legacy RU/direct pool to a managed profile.
    outbounds = []
    for code, result in resolved:
        outbound = copy.deepcopy(result.outbound)
        outbound["tag"] = "country-" + code.lower()
        outbounds.append(outbound)
    from services.subscriptions import build_config
    legacy = build_config(client)
    return {"remarks": "TeaVPN", "log": {"loglevel": "warning"},
            "inbounds": copy.deepcopy(legacy["inbounds"]),
            "dns": {"queryStrategy": "UseIPv4", "servers": ["https://1.1.1.1/dns-query"]},
            "outbounds": outbounds + [{"tag": "block", "protocol": "blackhole"}],
            "routing": {"domainStrategy": "AsIs", "rules": [
                {"type": "field", "network": "tcp,udp", "outboundTag": outbounds[0]["tag"]}]}}
