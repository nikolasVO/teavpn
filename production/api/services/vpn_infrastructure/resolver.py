"""Country-scoped, administrator-owned routing; no customer supplied node IDs.

Called only after the existing entitlement/session checks. A missing assignment
returns None (legacy behavior); a broken assignment raises a controlled error.
"""
import copy
import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import HTTPException

from .flags import routing_enabled


def unavailable(code="route_unavailable", status=503):
    raise HTTPException(status, {"code": code, "message": "Нет доступного разрешённого маршрута"},
                        headers={"Cache-Control": "no-store"})


@dataclass(frozen=True)
class Context:
    user_id: str
    profile_id: str
    device_id: str
    client_type: str
    plan_id: str | None
    group_ids: frozenset[str]
    config_format: str = "xray"


@dataclass
class Resolution:
    assignment: dict
    route: dict
    entry: dict
    exit: dict
    fallback_routes: list[dict]
    outbound: dict


async def context_for(db, client, device_id, client_type, config_format="xray"):
    """All identity/plan/group inputs originate in authenticated server state."""
    from services.subscriptions import eligible
    if (not eligible(client) or not client.get("user_id") or client.get("is_service")
            or client_type not in {"android", "ios", "openwrt", "third_party"}):
        unavailable("route_access_denied", 403)
    user = await db.users.find_one({"id": client["user_id"], "status": "active"})
    if not user:
        unavailable("route_access_denied", 403)
    groups = await db.vpn_infra_groups.find({"user_ids": client["user_id"]}, {"_id": 0}).to_list(501)
    if len(groups) > 500:
        unavailable("routing_group_limit")
    plan_id = None
    if client.get("order_id"):
        order = await db.orders.find_one({"id": client["order_id"], "user_id": client["user_id"]})
        if order and order.get("settled_at") and order.get("status") in {"paid", "delivered"}:
            plan_id = order.get("plan_id")
    return Context(client["user_id"], client["id"], device_id, client_type, plan_id,
                   frozenset(group["id"] for group in groups), config_format)


def assignment_rank(row, context):
    if not row.get("enabled") or row.get("client_type") not in {None, context.client_type}:
        return None
    scope, target = row.get("scope"), row.get("target_id")
    matches = {"device": target == context.device_id, "user": target == context.user_id,
               "group": target in context.group_ids, "plan": bool(context.plan_id) and target == context.plan_id,
               "global": target == "*"}
    if not matches.get(scope):
        return None
    return ({"device": 0, "user": 1, "group": 2, "plan": 3, "global": 4}[scope],
            0 if row.get("client_type") == context.client_type else 1)


async def assignments_for(db, context, country=None):
    targets = [{"scope": "device", "target_id": context.device_id},
               {"scope": "user", "target_id": context.user_id}, {"scope": "global", "target_id": "*"}]
    if context.plan_id:
        targets.append({"scope": "plan", "target_id": context.plan_id})
    if context.group_ids:
        targets.append({"scope": "group", "target_id": {"$in": sorted(context.group_ids)}})
    query = {"enabled": True, "$or": targets}
    if country:
        query["exit_country"] = country
    rows = await db.vpn_infra_assignments.find(query, {"_id": 0}).to_list(10001)
    if len(rows) > 10000:
        unavailable("routing_assignment_limit")
    return [row for row in rows if assignment_rank(row, context) is not None]


def effective_assignment(rows, context):
    if not rows:
        return None
    best_rank = min(assignment_rank(row, context) for row in rows)
    best = [row for row in rows if assignment_rank(row, context) == best_rank]
    if len({row["route_id"] for row in best}) != 1:
        unavailable("conflicting_route_assignments", 409)
    return sorted(best, key=lambda row: row["id"])[0]


async def route_nodes(db, route):
    entry = await db.vpn_infra_servers.find_one({"id": route["entry_node_id"]}, {"_id": 0})
    exit_node = entry if route["exit_node_id"] == route["entry_node_id"] else await db.vpn_infra_servers.find_one(
        {"id": route["exit_node_id"]}, {"_id": 0})
    if not entry or not exit_node:
        unavailable()
    return entry, exit_node


async def route_supported(db, route, client_type, config_format="xray"):
    from .protocols import supports_client
    from .registry import route_digest
    if route.get("status") != "active":
        unavailable()
    entry, exit_node = await route_nodes(db, route)
    if any(node.get("status") != "active" or node.get("maintenance") for node in (entry, exit_node)):
        unavailable()
    if not supports_client(route["entry_protocol"], client_type, config_format=config_format):
        unavailable("unsupported_route_protocol", 409)
    if exit_node.get("country_code") != route["exit_country"]:
        unavailable()
    if route["entry_protocol"] not in entry["protocols"]:
        unavailable()
    if route["kind"] == "ru_relay" and (entry.get("country_code") != "RU" or
            route.get("transit_protocol") not in exit_node["protocols"]):
        unavailable()
    digest = await route_digest(db, route)
    endpoint = next((e for e in entry["endpoints"] if e["protocol"] == route["entry_protocol"]), None)
    if not endpoint:
        unavailable()
    if endpoint.get("template_tag"):
        from .registry import canonical_template_digest
        pinned = entry.get("canonical_template_digests", {}).get(route["entry_protocol"])
        if not pinned or pinned != canonical_template_digest(route["entry_protocol"], endpoint):
            unavailable("canonical_endpoint_changed")
    # Only an existing, canonical direct outbound can reuse legacy provisioning.
    if route["kind"] != "direct" or not endpoint.get("template_tag"):
        receipt = await db.vpn_infra_readiness.find_one({"route_id": route["id"], "config_digest": digest,
                                                       "status": "verified"}, {"_id": 0})
        now = datetime.now(timezone.utc).isoformat()
        if (not receipt or client_type not in receipt.get("supported_clients", []) or
                not receipt.get("verified_at") or not receipt.get("expires_at") or receipt["expires_at"] <= now):
            unavailable("route_not_provisioned")
    return entry, exit_node, digest, endpoint


async def _compile_route(db, client, context, route):
    from .protocols import compile_outbound, compile_awg_config
    from .secrets import load_route_credential, load_secret
    entry, exit_node, digest, endpoint = await route_supported(db, route, context.client_type, context.config_format)
    if route["entry_protocol"] == "amneziawg_3_1":
        credential = await load_route_credential(db, client["id"], route["id"], digest)
        parameters = await load_secret(db, endpoint["secret_ref"], purpose=f"awg:{entry['id']}:parameters")
        text = compile_awg_config(entry, credential, parameters, client_type=context.client_type, runtime_verified=True)
        return entry, exit_node, {"protocol": "amneziawg_3_1", "config": text}
    credential = client["uuid"]
    if route["kind"] != "direct" or not endpoint.get("template_tag"):
        value = await load_route_credential(db, client["id"], route["id"], digest)
        credential = value["uuid"]
    if endpoint.get("template_tag"):
        # Pin the reviewed canonical endpoint. The legacy dynamic node registry
        # can change old profiles but cannot select a new physical policy node.
        canonical = compile_outbound(entry, route["entry_protocol"], credential)
        stream = canonical["streamSettings"]
        actual = "vless_reality" if stream.get("security") == "reality" else "vless_xhttp_tls" if (
            stream.get("security") == "tls" and stream.get("network") == "xhttp") else None
        if actual != route["entry_protocol"]:
            unavailable("canonical_transport_mismatch")
        # Canonical tags carry known geography; administrators cannot relabel a
        # legacy RU balancer as a fixed foreign exit or a direct foreign server.
        legacy_countries = {"proxy-xhttp-ru1": "RU", "proxy-xhttp-ru2": "RU",
                            "proxy-reality-ru1": "RU", "proxy-reality-ru2": "RU",
                            "proxy-xhttp": "NL", "proxy-xhttp-tw": "NL", "proxy-reality-main": "NL",
                            "proxy-reality-nl": "NL", "proxy-xhttp-de": "DE", "proxy-reality-de": "DE"}
        if legacy_countries.get(endpoint["template_tag"]) != entry.get("country_code"):
            unavailable("canonical_country_mismatch")
        canonical["settings"]["vnext"][0]["users"][0]["id"] = credential
        outbound = canonical
    else:
        outbound = compile_outbound(entry, route["entry_protocol"], credential)
    outbound["tag"] = "proxy"
    return entry, exit_node, outbound


async def compile_route(db, client, context, route):
    from .protocols import ProtocolError
    from .secrets import SecretUnavailable
    try:
        return await _compile_route(db, client, context, route)
    except (ProtocolError, SecretUnavailable, KeyError, TypeError, ValueError):
        unavailable("route_configuration_unavailable")


async def resolve_assigned(db, client, context, assignment):
    from .connection_manager import choose_route
    route = await db.vpn_infra_routes.find_one({"id": assignment["route_id"]}, {"_id": 0})
    if not route or route.get("exit_country") != assignment["exit_country"]:
        unavailable()
    # Every fallback is a full administrator-defined route. Server registry
    # priorities and server fallback lists never substitute physical nodes.
    fallbacks = []
    if route.get("auto_failover"):
        for identity in route.get("fallback_route_ids", []):
            fallback = await db.vpn_infra_routes.find_one({"id": identity}, {"_id": 0})
            if fallback and fallback.get("exit_country") == route["exit_country"]:
                try:
                    await compile_route(db, client, context, fallback)
                except HTTPException:
                    continue
                fallbacks.append(fallback)
    primary_usable = True
    try:
        await compile_route(db, client, context, route)
    except HTTPException:
        primary_usable = False
    # Preserve the primary identity during maintenance/failures so hysteresis,
    # metrics and the original fallback authorization remain meaningful.
    selected = await choose_route(db, route, fallbacks, context_key=context_key(context, assignment),
                                 unavailable_route_ids=[] if primary_usable else [route["id"]])
    if not selected:
        unavailable()
    if selected["id"] not in {route["id"], *(r["id"] for r in fallbacks)}:
        unavailable("unapproved_fallback")
    entry, exit_node, outbound = await compile_route(db, client, context, selected)
    from .registry import route_digest, route_config_digest
    expected_digest = route_config_digest(selected, list({node["id"]: node for node in [entry, exit_node]}.values()))
    latest_route = await db.vpn_infra_routes.find_one({"id": selected["id"]}, {"_id": 0})
    latest_assignment = await db.vpn_infra_assignments.find_one({"id": assignment["id"]}, {"_id": 0})
    if (not latest_route or latest_route.get("revision") != selected.get("revision") or
            await route_digest(db, latest_route) != expected_digest or
            not latest_assignment or not latest_assignment.get("enabled") or
            latest_assignment.get("revision") != assignment.get("revision")):
        unavailable("routing_changed_retry")
    from .usage import record_issuance
    await record_issuance(db, context, assignment, selected)
    return Resolution(assignment, selected, entry, exit_node, fallbacks, outbound)


def context_key(context, assignment):
    values = [context.user_id, context.profile_id, context.device_id, context.client_type,
              assignment["exit_country"], assignment["id"], str(assignment.get("revision", 0)), context.config_format]
    return hashlib.sha256("\0".join(values).encode()).hexdigest()


async def resolve(db, client, country, *, device_id, client_type, config_format="xray"):
    if not routing_enabled():
        return None
    if not re.fullmatch(r"[A-Z]{2}", country):
        unavailable("invalid_country", 422)
    context = await context_for(db, client, device_id, client_type, config_format)
    assignment = effective_assignment(await assignments_for(db, context, country), context)
    if assignment is None:
        return None
    return await resolve_assigned(db, client, context, assignment)


async def country_catalog(db, client, legacy, *, device_id, client_type):
    if not routing_enabled():
        return legacy
    context = await context_for(db, client, device_id, client_type)
    rows = await assignments_for(db, context)
    result = copy.deepcopy(legacy)
    for country in sorted({row["exit_country"] for row in rows}):
        try:
            assignment = effective_assignment([row for row in rows if row["exit_country"] == country], context)
            route = await db.vpn_infra_routes.find_one({"id": assignment["route_id"]}, {"_id": 0})
            if not route or route["exit_country"] != country:
                unavailable()
            # Catalog reads don't advance failover counters or fabricate health.
            choices = [route]
            if route.get("auto_failover"):
                for identity in route.get("fallback_route_ids", []):
                    candidate = await db.vpn_infra_routes.find_one({"id": identity}, {"_id": 0})
                    if candidate and candidate.get("exit_country") == country:
                        choices.append(candidate)
            outbound = None
            for candidate in choices:
                try:
                    _, _, outbound = await compile_route(db, client, context, candidate)
                    break
                except HTTPException:
                    continue
            if outbound is None:
                unavailable()
            result[country] = {"code": country, "name": result.get(country, {}).get("name", country),
                               "outbounds": [outbound]}
        except HTTPException:
            result.pop(country, None)
    return result
