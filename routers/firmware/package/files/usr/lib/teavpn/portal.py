"""Subscription portal policy and a bounded, expiring HTTPS destination garden.

The firewall never resolves names. Only the serialized transient worker refreshes
fixed TeaVPN/payment hostnames; clients cannot add destinations to this list.
"""
import ipaddress
import math
import socket
import time

import core

PORT = 2080
HOSTS = ("teavpn.cc", "business.oxypay.kz")
DNS_TTL = 900
DNS_REFRESH = 300
MAX_ADDRESSES = 16


def intent(config=None, lease=None):
    config = core.settings() if config is None else config
    lease = core.read_json(core.RUN / "lease.json", {}) if lease is None else lease
    if not config.get("enabled") and config.get("allow_vpn_direct"):
        return {"enabled": False}
    device = core.read_json(core.CONFIG / "device.json", {})
    if not device.get("access_token"):
        return {"enabled": True}
    cached = core.read_json(core.RUN / "cloud.json", {})
    if cached.get("access_rejected") in ("revoked", "denied"):
        return {"enabled": True}
    subscription = cached.get("subscription", {})
    expiry = core.timestamp(subscription.get("expires_at"))
    if subscription.get("expires_at") and expiry and expiry <= time.time():
        return {"enabled": True}
    if subscription.get("status") == "unpaid":
        return {"enabled": True}
    if subscription.get("status") == "active" and (not subscription.get("expires_at") or expiry > time.time()):
        return {"enabled": False}
    valid = (config.get("enabled") and lease.get("country") == config.get("country")
             and time.time() < core.timestamp(lease.get("valid_until")) <= time.time() + 960)
    return {"enabled": not bool(valid)}


def public_ipv4(value):
    try:
        address = ipaddress.IPv4Address(value)
        return str(address) if address.is_global and not address.is_multicast else None
    except (ValueError, TypeError):
        return None


def dns_cache():
    try:
        value = core.read_json(core.RUN / "portal-dns.json", {})
        return value if isinstance(value, dict) and value.get("version") == 1 else {"version": 1, "hosts": {}}
    except core.Error:
        return {"version": 1, "hosts": {}}


def garden_ipv4():
    values = dns_cache().get("hosts", {})
    addresses = set()
    for host in HOSTS:
        item = values.get(host, {}) if isinstance(values, dict) else {}
        if (not isinstance(item, dict) or not isinstance(item.get("expiresAt"), (int, float))
                or isinstance(item["expiresAt"], bool) or not math.isfinite(item["expiresAt"])
                or not time.time() < item["expiresAt"] <= time.time() + DNS_TTL
                or not isinstance(item.get("addresses"), list)):
            continue
        for raw in item.get("addresses", [])[:MAX_ADDRESSES]:
            address = public_ipv4(raw)
            if address:
                addresses.add(address)
    return sorted(addresses)


def garden_timeout():
    """Never extend cached DNS answers by reloading the firewall."""
    values = dns_cache().get("hosts", {})
    remaining = []
    for host in HOSTS:
        item = values.get(host, {}) if isinstance(values, dict) else {}
        expiry = item.get("expiresAt") if isinstance(item, dict) else None
        if (isinstance(expiry, (int, float)) and not isinstance(expiry, bool) and math.isfinite(expiry)
                and time.time() < expiry <= time.time() + DNS_TTL
                and isinstance(item.get("addresses"), list)
                and any(public_ipv4(raw) for raw in item["addresses"][:MAX_ADDRESSES])):
            remaining.append(expiry - time.time())
    return max(0, min(remaining)) if remaining else 0


def refresh_garden():
    """Worker-only: its process-wide deadline bounds DNS, never fw4 or CGI."""
    with core.lock("portal-dns"):
        cache = dns_cache()
        entries = cache.get("hosts", {})
        entries = entries if isinstance(entries, dict) else {}
        now = time.time()
        fresh = {}
        changed = False
        for host in HOSTS:
            previous = entries.get(host, {})
            previous = previous if isinstance(previous, dict) else {}
            sampled = previous.get("sampledAt", 0)
            if isinstance(sampled, (int, float)) and 0 <= now - sampled < DNS_REFRESH:
                fresh[host] = previous
                continue
            try:
                records = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)
                addresses = sorted({address for record in records if (address := public_ipv4(record[4][0]))})[:MAX_ADDRESSES]
                if not addresses:
                    raise OSError()
                fresh[host] = {"addresses": addresses, "sampledAt": now, "expiresAt": now + DNS_TTL}
                changed = True
            except OSError:
                fresh[host] = previous
        if changed:
            core.write_json(core.RUN / "portal-dns.json", {"version": 1, "hosts": fresh})
        return changed
