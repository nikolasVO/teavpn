#!/usr/bin/env python3
"""
Xray access log parser - extracts user activity and checks against RKN blocklist.
Runs as a background task, parses log periodically, stores in MongoDB.
"""
import re
import socket
import asyncio
import logging
from datetime import datetime, timezone, timedelta
from collections import defaultdict
from services.privacy import dns_history_enabled

logger = logging.getLogger(__name__)

LOG_FILE = "/var/log/xray/access.log"
DNS_CACHE = {}  # ip -> domain cache
DNS_MAPPINGS_FILE = "/var/log/xray/dns_mappings.json"

def _load_dns_mappings():
    import json, os
    if os.path.exists(DNS_MAPPINGS_FILE):
        try:
            with open(DNS_MAPPINGS_FILE) as f:
                m = json.load(f)
            DNS_CACHE.update(m)
        except:
            pass

# Mappings are loaded only by an explicitly enabled legacy collection run.


# Known IP ranges -> service names
KNOWN_RANGES = {
    "149.154.": "telegram",
    "91.108.": "telegram",
    "104.18.": "cloudflare-cdn",
    "104.16.": "cloudflare-cdn",
    "104.17.": "cloudflare-cdn",
    "172.67.": "cloudflare-cdn",
    "13.107.": "microsoft",
    "20.": "microsoft-azure",
    "17.248.": "apple",
    "17.57.": "apple",
    "142.250.": "google",
    "142.251.": "google",
    "172.217.": "google",
    "216.58.": "google",
    "216.239.": "google",
    "74.125.": "google",
    "31.13.": "facebook",
    "157.240.": "facebook/instagram",
    "185.199.": "github",
    "151.101.": "reddit/fastly",
    "52.": "aws",
    "54.": "aws",
    "3.": "aws",
    "34.": "google-cloud",
    "35.": "google-cloud",
    "162.125.": "dropbox",
    "195.210.46.": "mail-server",
    "5.28.195.": "cdn",
    "92.122.": "akamai",
    "23.": "akamai/cloudflare",
}


def reverse_dns(ip):
    """Resolve IP to domain name with multiple methods"""
    if not dns_history_enabled():
        return ip
    if ip in DNS_CACHE:
        return DNS_CACHE[ip]

    # Method 1: Standard reverse DNS
    try:
        host = socket.gethostbyaddr(ip)[0]
        if host != ip and not host.startswith("ip-"):
            DNS_CACHE[ip] = host
            return host
    except:
        pass

    # Method 2: Known IP ranges
    for prefix, service in KNOWN_RANGES.items():
        if ip.startswith(prefix):
            DNS_CACHE[ip] = service + " (" + ip + ")"
            return DNS_CACHE[ip]

    # Method 3: Try HTTP API for unknown IPs (batch, limited)
    try:
        import urllib.request, json as _j
        resp = urllib.request.urlopen(f"http://ip-api.com/json/{ip}?fields=status,org,isp,reverse", timeout=3)
        data = _j.loads(resp.read())
        if data.get("status") == "success":
            rev = data.get("reverse", "")
            org = data.get("org", "") or data.get("isp", "")
            if rev and rev != ip:
                DNS_CACHE[ip] = rev
                return rev
            elif org:
                DNS_CACHE[ip] = org + " (" + ip + ")"
                return DNS_CACHE[ip]
    except:
        pass

    DNS_CACHE[ip] = ip
    return ip


def parse_xray_log(lines):
    """Parse xray access log lines into structured entries"""
    pattern = re.compile(
        r'(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}\.\d+) '
        r'from (?:tcp:)?(\d+\.\d+\.\d+\.\d+):\d+ '
        r'accepted (?:tcp|udp):(\d+\.\d+\.\d+\.\d+):(\d+) '
        r'\[.*?\] email: (\S+)'
    )
    entries = []
    for line in lines:
        m = pattern.match(line.strip())
        if m:
            ts_str, src_ip, dst_ip, dst_port, email = m.groups()
            # Extract username from email format: uuid_Name
            name = email.split("_", 1)[1] if "_" in email else email
            entries.append({
                "timestamp": ts_str,
                "src_ip": src_ip,
                "dst_ip": dst_ip,
                "dst_port": int(dst_port),
                "email": email,
                "user_name": name
            })
    return entries


async def parse_and_store(db, max_lines=5000):
    """Parse recent xray log and store user activity in MongoDB"""
    if not dns_history_enabled():
        return {"parsed": 0, "new_sites": 0, "disabled": True}
    _load_dns_mappings()
    try:
        with open(LOG_FILE, "r") as f:
            lines = f.readlines()

        # Get last processed position
        meta = await db.xray_log_meta.find_one({"key": "last_line"}, {"_id": 0})
        last_count = meta.get("value", 0) if meta else 0

        # Only parse new lines
        new_lines = lines[last_count:]
        if not new_lines:
            return {"parsed": 0, "new_sites": 0}

        # Limit processing
        if len(new_lines) > max_lines:
            new_lines = new_lines[-max_lines:]

        entries = parse_xray_log(new_lines)

        # Group by user + destination
        user_sites = defaultdict(lambda: defaultdict(lambda: {"count": 0, "ports": set(), "first_seen": None, "last_seen": None}))

        for e in entries:
            if e["dst_port"] == 53:  # Skip DNS queries
                continue
            key = e["dst_ip"]
            u = user_sites[e["email"]][key]
            u["count"] += 1
            u["ports"].add(e["dst_port"])
            if not u["first_seen"]:
                u["first_seen"] = e["timestamp"]
            u["last_seen"] = e["timestamp"]

        # Resolve IPs to domains (batch, with limit)
        all_ips = set()
        for user_data in user_sites.values():
            all_ips.update(user_data.keys())

        # Resolve top IPs (limit to avoid slowness)
        for ip in list(all_ips)[:500]:
            if ip not in DNS_CACHE:
                reverse_dns(ip)

        # Load RKN blocked domains
        rkn_domains = set()
        async for doc in db.rkn_blocked_domains.find({}, {"_id": 0, "domain": 1}):
            rkn_domains.add(doc.get("domain", "").lower())

        # Store activity
        now = datetime.now(timezone.utc).isoformat()
        new_sites = 0
        rkn_violations = 0

        for email, sites in user_sites.items():
            for ip, data in sites.items():
                domain = DNS_CACHE.get(ip, ip)

                # Check RKN
                is_blocked = False
                for rkn_d in rkn_domains:
                    if rkn_d in domain.lower() or domain.lower().endswith("." + rkn_d):
                        is_blocked = True
                        break

                if is_blocked:
                    rkn_violations += 1

                # Upsert activity
                await db.xray_activity.update_one(
                    {"email": email, "dst_ip": ip},
                    {"$set": {
                        "domain": domain,
                        "dst_port": list(data["ports"]),
                        "last_seen": data["last_seen"],
                        "is_rkn_blocked": is_blocked,
                        "updated_at": now
                    },
                    "$inc": {"hit_count": data["count"]},
                    "$setOnInsert": {
                        "first_seen": data["first_seen"],
                        "email": email,
                        "dst_ip": ip
                    }},
                    upsert=True
                )
                new_sites += 1

        # Update position
        await db.xray_log_meta.update_one(
            {"key": "last_line"},
            {"$set": {"value": len(lines), "updated_at": now}},
            upsert=True
        )

        # Store RKN violations as alerts
        if rkn_violations > 0:
            logger.info(f"Found {rkn_violations} RKN violations")

        return {"parsed": len(entries), "new_sites": new_sites, "rkn_violations": rkn_violations}

    except Exception as e:
        logger.error(f"Log parse error: {e}")
        return {"error": str(e)}
