#!/usr/bin/env python3
"""Read-only RD23 preparation checks; never authenticates or changes networking.

The public factory API is queried only after the explicitly selected direct LAN
route is proven. Ethernet remains the default; Wi-Fi requires an explicit flag.
Only sanitized identity fields are returned, never raw router responses/NVRAM.
"""
from __future__ import annotations

import ipaddress
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import urllib.error
import urllib.request

ROUTER_IP = "192.168.31.1"
EXPECTED_MODEL = "RD23"
EXPECTED_VERSION = "1.0.90"
FACTORY_NETWORK = ipaddress.IPv4Network("192.168.31.0/24")


def add_transport_argument(parser):
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--transport", choices=("ethernet", "wifi"), help="Direct factory LAN transport; default: ethernet")
    group.add_argument("--allow-wifi", dest="transport", action="store_const", const="wifi", help="Explicitly select the router's direct factory Wi-Fi instead of Ethernet")
    parser.set_defaults(transport="ethernet")


def command(args):
    return subprocess.run(args, capture_output=True, text=True, timeout=8)


def parse_ports(text):
    ports = {}
    for section in text.split("\n\n"):
        name = device = None
        for line in section.splitlines():
            if line.startswith("Hardware Port:"):
                name = line.partition(":")[2].strip()
            elif line.startswith("Device:"):
                device = line.partition(":")[2].strip()
        if name and device:
            ports[device] = name
    return ports


def parse_route(text):
    allowed = {"interface", "flags"}
    result = {}
    for line in text.splitlines():
        key, separator, value = line.strip().partition(":")
        if separator and key in allowed:
            result[key] = value.strip()
    return result


def parse_ipv4(text):
    values = []
    for address, mask in re.findall(r"^\s*inet ([0-9.]+) netmask ([0-9a-fx.]+)", text, re.MULTILINE):
        try:
            if mask.startswith("0x"):
                mask = str(ipaddress.IPv4Address(int(mask, 16)))
            values.append(ipaddress.IPv4Interface(address + "/" + mask))
        except ValueError:
            continue
    return values


def evaluate_direct_network(ports, route, interface_text, transport="ethernet"):
    if transport not in ("ethernet", "wifi"):
        raise ValueError("Unsupported direct transport")
    interface = route.get("interface", "")
    name = ports.get(interface, "")
    wired = bool(re.fullmatch(r"en[0-9]+", interface) and re.search(r"Ethernet|LAN|10/|1000", name, re.IGNORECASE))
    wireless = bool(re.fullmatch(r"en[0-9]+", interface) and re.fullmatch(r"Wi-?Fi|AirPort", name, re.IGNORECASE))
    local = parse_ipv4(interface_text)
    same_subnet = any(item.network == FACTORY_NETWORK and item.ip not in
                      (FACTORY_NETWORK.network_address, FACTORY_NETWORK.broadcast_address, ipaddress.IPv4Address(ROUTER_IP))
                      for item in local)
    active = "status: active" in interface_text
    flags = {value.strip().upper() for value in route.get("flags", "").strip("<>").split(",")}
    no_gateway = bool(flags and "UP" in flags and not flags.intersection({"GATEWAY", "REJECT", "BLACKHOLE"}))
    selected = wired if transport == "ethernet" else wireless
    ready = bool(selected and same_subnet and active and no_gateway)
    return {
        "ready": ready,
        "interface": interface or None,
        "hardware_port": name or None,
        "direct_wired_route": bool(wired and no_gateway),
        "direct_wifi_route": bool(wireless and no_gateway),
        "transport": transport,
        "link_active": active,
        "same_subnet": same_subnet,
        "ipv4": [str(item.ip) for item in local],
    }


def evaluate_direct_ethernet(ports, route, interface_text):
    return evaluate_direct_network(ports, route, interface_text, "ethernet")


def evaluate_direct_wifi(ports, route, interface_text):
    return evaluate_direct_network(ports, route, interface_text, "wifi")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def identity_from_public_info(data):
    model = data.get("hardware")
    version = data.get("romversion")
    initialized = data.get("inited") == 1
    valid = data.get("code") == 0 and model == EXPECTED_MODEL and version == EXPECTED_VERSION and initialized
    def clean(value):
        return value if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_.-]{1,32}", value) else None
    return {"ready": bool(valid), "model": clean(model), "firmware": clean(version), "initialized": initialized}


def public_identity():
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    url = "http://" + ROUTER_IP + "/cgi-bin/luci/api/xqsystem/init_info"
    req = urllib.request.Request(url, headers={"User-Agent": "TeaVPN-readonly-preflight/0.1", "Accept": "application/json"})
    try:
        with client.open(req, timeout=4) as response:
            raw = response.read(65537)
            if len(raw) > 65536:
                raise ValueError("Response too large")
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object")
            result = identity_from_public_info(data)
            result["http_status"] = response.status
            return result
    except urllib.error.HTTPError as error:
        return {"ready": False, "http_status": error.code, "error": "Public factory API rejected request"}
    except (OSError, ValueError, urllib.error.URLError):
        return {"ready": False, "error": "Public factory identity could not be verified"}


def network_facts(ports, transport):
    route = parse_route(command(["route", "-n", "get", ROUTER_IP]).stdout)
    interface = route.get("interface", "")
    text = command(["ifconfig", interface]).stdout if re.fullmatch(r"[a-zA-Z0-9]+", interface) else ""
    return evaluate_direct_network(ports, route, text, transport)


def audit(transport="ethernet"):
    if sys.platform != "darwin":
        return {"ready": False, "read_only": True, "error": "This network gate is for macOS"}
    ports = parse_ports(command(["networksetup", "-listallhardwareports"]).stdout)
    lan = network_facts(ports, transport)
    identity = public_identity() if lan["ready"] else {"ready": False, "checked": False, "error": "Selected direct factory LAN is not ready"}
    if lan["ready"]:
        fresh = network_facts(ports, transport)
        stable = fresh["ready"] and fresh["interface"] == lan["interface"] and fresh["ipv4"] == lan["ipv4"]
        lan["route_stable"] = bool(stable)
        lan["ready"] = bool(lan["ready"] and stable)
    listener = command(["lsof", "-nP", "-iTCP:8080", "-sTCP:LISTEN", "-F", "c"])
    busy = any(line.startswith("c") for line in listener.stdout.splitlines())
    return {
        "ready": bool(lan["ready"] and identity["ready"] and not busy),
        "read_only": True,
        "target": ROUTER_IP,
        "transport": transport,
        "network": lan,
        ("ethernet" if transport == "ethernet" else "wifi"): lan,
        "factory_identity": identity,
        "callback_tcp_8080_free": not busy,
        "flash_authorized": False,
        "note": "Readiness does not enable SSH, validate backups, or authorize flash commands",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_transport_argument(parser)
    args = parser.parse_args()
    try:
        result = audit() if args.transport == "ethernet" else audit(transport=args.transport)
    except (OSError, subprocess.SubprocessError):
        result = {"ready": False, "read_only": True, "error": "Local network facts could not be read"}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ready"] else 2


if __name__ == "__main__":
    sys.exit(main())
