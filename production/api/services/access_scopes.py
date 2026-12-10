"""Server-owned product scope, independent of client-reported platform.

This is an additional restriction, not an authorization grant. Callers must
still verify the account, settlement/grant, expiry, quota and session. Legacy
mobile purchases without the new marker retain their existing rights.
"""


def mobile_scope(record):
    scope = record.get("access_scope")
    return scope is None or scope == "mobile"


async def permits_mobile_export(db, client):
    # A router credential cannot become a phone entitlement by changing its
    # platform, country, name, or an additive client-side scope marker.
    if client.get("ownership") in {"router_operator", "router_test"} or not mobile_scope(client):
        return False
    if not client.get("order_id"):
        return True
    order = await db.orders.find_one({"id": client["order_id"]})
    if not order or not mobile_scope(order):
        return False
    if order.get("type") in {"router", "router_renewal", "combined"}:
        return False
    if order.get("commerce_order_id"):
        purchase = await db.commerce_orders.find_one({"id": order["commerce_order_id"]})
        # Combined orders require separate, explicitly issued mobile rights;
        # the physical-goods settlement itself cannot authorize a phone.
        if not purchase or purchase.get("kind") != "vpn" or purchase.get("quote", {}).get("physical"):
            return False
    return True
