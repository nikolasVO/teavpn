#!/usr/bin/env python3
"""DNS query sniffer - captures domain->IP mappings from DNS traffic"""
import subprocess
import re
import json
import os
import signal
import sys

MAPPING_FILE = "/var/log/xray/dns_mappings.json"
mappings = {}

# Load existing
if os.path.exists(MAPPING_FILE):
    try:
        with open(MAPPING_FILE) as f:
            mappings = json.load(f)
    except:
        pass

def save():
    with open(MAPPING_FILE, "w") as f:
        json.dump(mappings, f)

def handle_signal(sig, frame):
    save()
    sys.exit(0)

signal.signal(signal.SIGTERM, handle_signal)
signal.signal(signal.SIGINT, handle_signal)

# Use tshark or dig to resolve common domains periodically
common_domains = [
    "vpntea.store", "google.com", "youtube.com", "instagram.com",
    "facebook.com", "telegram.org", "t.me", "whatsapp.com",
    "twitter.com", "x.com", "tiktok.com", "vk.com", "yandex.ru",
    "mail.ru", "ok.ru", "github.com", "stackoverflow.com",
    "reddit.com", "netflix.com", "amazon.com", "apple.com",
    "icloud.com", "microsoft.com", "linkedin.com", "spotify.com",
    "twitch.tv", "discord.com", "dropbox.com", "zoom.us",
    "rutracker.org", "pornhub.com", "4chan.org", "2ip.ru",
    "habr.com", "pikabu.ru", "lenta.ru", "rbc.ru",
]

import socket
for domain in common_domains:
    try:
        ips = socket.getaddrinfo(domain, 443, socket.AF_INET)
        for ip_info in ips:
            ip = ip_info[4][0]
            mappings[ip] = domain
    except:
        pass

save()
print(f"Resolved {len(mappings)} IP->domain mappings")
