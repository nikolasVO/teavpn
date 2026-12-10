#!/usr/bin/env python3
"""
DNS Monitor - парсит логи dnsmasq и отправляет в MongoDB
"""
import asyncio
import re
import os
from datetime import datetime, timezone, timedelta
from motor.motor_asyncio import AsyncIOMotorClient
import subprocess
from services.privacy import dns_history_enabled

# Домены которые игнорируем в статистике
IGNORED_DOMAINS = [
    "instagram", "facebook", "youtube", "fbcdn", "fbsbx",
    "googlevideo", "ytimg", "ggpht", "cdninstagram"
]

def should_ignore_domain(domain):
    """Проверяет нужно ли игнорировать домен"""
    domain_lower = domain.lower()
    for ignored in IGNORED_DOMAINS:
        if ignored in domain_lower:
            return True
    return False

def categorize_domain(domain):
    """Определяет категорию домена"""
    domain_lower = domain.lower()

    high_risk_keywords = ["torrent", "darknet", "hack", "crack", "warez", "exploit", "onion"]
    high_risk_domains = ["thepiratebay", "1337x", "rarbg", "rutracker", "nnmclub"]

    medium_risk_keywords = ["gambling", "casino", "betting", "poker", "adult", "porn", "xxx"]
    medium_risk_domains = ["pornhub", "xvideos", "xhamster", "1xbet", "betway"]

    social_domains = ["twitter", "tiktok", "vk.com", "telegram", "whatsapp", "snapchat"]
    streaming_domains = ["netflix", "twitch", "spotify", "soundcloud", "deezer"]
    work_domains = ["google", "github", "gitlab", "stackoverflow", "slack", "zoom"]

    for kw in high_risk_keywords:
        if kw in domain_lower:
            return "high_risk", "high"
    for d in high_risk_domains:
        if d in domain_lower:
            return "high_risk", "high"

    for kw in medium_risk_keywords:
        if kw in domain_lower:
            return "medium_risk", "medium"
    for d in medium_risk_domains:
        if d in domain_lower:
            return "medium_risk", "medium"

    for d in social_domains:
        if d in domain_lower:
            return "social", "low"

    for d in streaming_domains:
        if d in domain_lower:
            return "streaming", "low"

    for d in work_domains:
        if d in domain_lower:
            return "work", "low"

    return "other", "low"

def get_vpn_client_mapping():
    """Получает маппинг VPN IP -> сертификат из статуса OpenVPN"""
    mapping = {}
    status_files = [
        "/etc/openvpn/server/logs/vpn-tcp-status.log",
        "/etc/openvpn/server/logs/vpn-udp-status.log"
    ]

    for status_file in status_files:
        try:
            with open(status_file, "r") as f:
                content = f.read()

            for line in content.split("\n"):
                # CLIENT_LIST format: Common Name,Real Address,Virtual Address,...
                if line.startswith("CLIENT_LIST,"):
                    parts = line.split(",")
                    if len(parts) >= 4:
                        common_name = parts[1]
                        vpn_ip = parts[3]  # Virtual Address
                        if vpn_ip and common_name:
                            mapping[vpn_ip] = common_name
                # ROUTING_TABLE format: Virtual Address,Common Name,Real Address,...
                elif line.startswith("ROUTING_TABLE,"):
                    parts = line.split(",")
                    if len(parts) >= 3:
                        vpn_ip = parts[1]
                        common_name = parts[2]
                        if vpn_ip and common_name:
                            mapping[vpn_ip] = common_name

        except Exception as e:
            print(f"Error reading VPN status {status_file}: {e}")

    print(f"Loaded {len(mapping)} VPN client mappings")
    return mapping

async def get_cert_to_user_mapping(db):
    """Получает маппинг сертификат -> user_id из базы"""
    mapping = {}
    async for cert in db.certificates.find({}, {"common_name": 1, "user_id": 1}):
        if cert.get("user_id"):
            mapping[cert["common_name"]] = cert["user_id"]
    print(f"Loaded {len(mapping)} certificate->user mappings")
    return mapping

async def process_dns_logs():
    """Обрабатывает DNS логи и сохраняет в MongoDB"""
    if not dns_history_enabled():
        print("DNS history collection is disabled; no log files or database are accessed")
        return
    client = AsyncIOMotorClient("mongodb://localhost:27017")
    db = client["vpntea_production"]

    vpn_ip_to_cert = get_vpn_client_mapping()
    cert_to_user = await get_cert_to_user_mapping(db)

    log_file = "/var/log/dnsmasq-vpn.log"

    if not os.path.exists(log_file):
        print("DNS log file not found")
        return

    state = await db.dns_monitor_state.find_one({"_id": "last_position"})
    last_position = state.get("position", 0) if state else 0

    with open(log_file, "r") as f:
        f.seek(last_position)
        lines = f.readlines()
        new_position = f.tell()

    pattern = r"(\w+\s+\d+\s+[\d:]+).*query\[(\w+)\]\s+(\S+)\s+from\s+([\d.]+)"

    dns_queries = []
    ignored_count = 0
    now = datetime.now(timezone.utc)

    for line in lines:
        match = re.search(pattern, line)
        if match:
            timestamp_str, query_type, domain, client_ip = match.groups()

            # Пропускаем служебные домены
            if domain.endswith(".in-addr.arpa") or domain.endswith(".local"):
                continue

            # Пропускаем Instagram, Facebook, YouTube
            if should_ignore_domain(domain):
                ignored_count += 1
                continue

            cert_name = vpn_ip_to_cert.get(client_ip, "unknown")
            user_id = cert_to_user.get(cert_name)  # Get user_id from certificate
            category, risk_level = categorize_domain(domain)

            dns_queries.append({
                "timestamp": now.isoformat(),
                "client_ip": client_ip,
                "certificate": cert_name,
                "user_id": user_id,  # Add user_id to log entry
                "domain": domain,
                "query_type": query_type,
                "category": category,
                "risk_level": risk_level
            })

    if dns_queries:
        await db.dns_logs.insert_many(dns_queries)
        print(f"Saved {len(dns_queries)} DNS queries (ignored {ignored_count} from Instagram/Facebook/YouTube)")

    await db.dns_monitor_state.update_one(
        {"_id": "last_position"},
        {"$set": {"position": new_position, "updated_at": now.isoformat()}},
        upsert=True
    )

    cutoff = now - timedelta(days=90)
    result = await db.dns_logs.delete_many({"timestamp": {"$lt": cutoff.isoformat()}})
    if result.deleted_count:
        print(f"Cleaned up {result.deleted_count} old records")

if __name__ == "__main__":
    asyncio.run(process_dns_logs())
