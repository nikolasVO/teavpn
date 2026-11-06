"""Explicit-target, direct-LAN checks. No scanning or network configuration writes."""
import ipaddress
import json
import re
import subprocess
import sys

from . import StationError

PRIVATE_NETWORKS = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
VPN = re.compile(r"VPN|Tunnel|TAP|TUN|Wintun|WireGuard|Tailscale|ZeroTier|Virtual|Hyper-V", re.I)


def private_ip(value):
    try:
        ip = ipaddress.IPv4Address(value)
        if not any(ip in n for n in PRIVATE_NETWORKS):
            raise ValueError()
        return ip
    except (ValueError, TypeError):
        raise StationError("TARGET_PRIVATE_IPV4_REQUIRED") from None


def run(args):
    try:
        result = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="strict", timeout=10)
    except (OSError, UnicodeError, subprocess.SubprocessError):
        raise StationError("LOCAL_NETWORK_INSPECTION_FAILED") from None
    if result.returncode:
        raise StationError("LOCAL_NETWORK_INSPECTION_FAILED")
    return result.stdout


def evaluate(target, interface, addresses, route_interface, gateway, hardware, active, ambiguous=False):
    ip = private_ip(target)
    if interface != route_interface or gateway or not hardware or not active or ambiguous or VPN.search(interface):
        raise StationError("DIRECT_ISOLATED_LAN_REQUIRED")
    for item in addresses:
        try:
            local = ipaddress.IPv4Interface(item)
            if ip in local.network and ip not in (local.ip, local.network.network_address, local.network.broadcast_address):
                return {"verified": True, "interface": interface, "source_ip": str(local.ip), "target": str(ip)}
        except ValueError:
            pass
    raise StationError("DIRECT_ISOLATED_LAN_REQUIRED")


def macos(target, interface, transport):
    route = {}
    for line in run(["route", "-n", "get", target]).splitlines():
        key, sep, value = line.strip().partition(":")
        if sep:
            route[key] = value.strip()
    ports = {}
    for block in run(["networksetup", "-listallhardwareports"]).split("\n\n"):
        name = re.search(r"^Hardware Port: (.+)$", block, re.M)
        device = re.search(r"^Device: (.+)$", block, re.M)
        if name and device:
            ports[device[1]] = name[1]
    name = ports.get(interface, "")
    hardware = bool(re.fullmatch(r"en\d+", interface) and
                    (re.search(r"Ethernet|LAN|10/|1000", name, re.I) if transport == "ethernet" else re.fullmatch(r"Wi-?Fi|AirPort", name, re.I)))
    text = run(["ifconfig", interface]) if re.fullmatch(r"en\d+", interface) else ""
    addresses = []
    for address, mask in re.findall(r"^\s*inet ([\d.]+) netmask ([\da-fx.]+)", text, re.M):
        try:
            if mask.startswith("0x"):
                mask = str(ipaddress.IPv4Address(int(mask, 16)))
            addresses.append(address + "/" + mask)
        except ValueError:
            continue
    flags = route.get("flags", "").upper()
    gateway = "UP" not in flags or any(x in flags for x in ("GATEWAY", "REJECT", "BLACKHOLE"))
    return evaluate(target, interface, addresses, route.get("interface"), gateway, hardware, "status: active" in text)


def evaluate_windows(target, interface, data):
    ip = private_ip(target)
    routes = []
    for route in data.get("routes", []):
        try:
            net = ipaddress.IPv4Network(route["DestinationPrefix"])
            if ip in net:
                routes.append((net.prefixlen, int(route["RouteMetric"]) + int(route.get("InterfaceMetric") or 0), route))
        except (ValueError, KeyError, TypeError):
            continue
    if not routes:
        raise StationError("DIRECT_ISOLATED_LAN_REQUIRED")
    routes.sort(key=lambda item: (-item[0], item[1]))
    best = routes[0]
    ties = [r for r in routes if r[:2] == best[:2]]
    route = best[2]
    adapters = [a for a in data.get("adapters", []) if a.get("Name") == interface]
    adapter = adapters[0] if len(adapters) == 1 else {}
    hardware = adapter.get("HardwareInterface") is True and not adapter.get("Virtual", True) and not VPN.search(adapter.get("InterfaceDescription", ""))
    addresses = [str(a.get("IPAddress")) + "/" + str(a.get("PrefixLength"))
                 for a in data.get("addresses", []) if a.get("InterfaceAlias") == interface]
    return evaluate(target, interface, addresses, route.get("InterfaceAlias"), route.get("NextHop") != "0.0.0.0",
                    hardware, adapter.get("Status") == "Up", len(ties) != 1)


def windows(target, interface):
    script = r"""$ErrorActionPreference='Stop';[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);$OutputEncoding=[Console]::OutputEncoding;@{
routes=@(Get-NetRoute -AddressFamily IPv4 -PolicyStore ActiveStore | Select-Object DestinationPrefix,InterfaceAlias,NextHop,RouteMetric,InterfaceMetric);
addresses=@(Get-NetIPAddress -AddressFamily IPv4 | Select-Object InterfaceAlias,IPAddress,PrefixLength);
adapters=@(Get-NetAdapter | Select-Object Name,InterfaceDescription,HardwareInterface,Virtual,Status)
}|ConvertTo-Json -Depth 5 -Compress"""
    try:
        data = json.loads(run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script]))
        return evaluate_windows(target, interface, data)
    except (ValueError, TypeError):
        raise StationError("LOCAL_NETWORK_INSPECTION_FAILED") from None


def audit(target):
    ip = str(private_ip(target.get("ip")))
    interface = target.get("interface")
    transport = target.get("transport", "ethernet")
    if not isinstance(interface, str) or not 1 <= len(interface) <= 80 or any(ord(c) < 32 for c in interface):
        raise StationError("LOCAL_INTERFACE_REQUIRED")
    if transport not in ("ethernet", "wifi"):
        raise StationError("UNSUPPORTED_TRANSPORT")
    if sys.platform == "darwin":
        return macos(ip, interface, transport)
    if sys.platform == "win32":
        return windows(ip, interface)
    raise StationError("MACOS_OR_WINDOWS_REQUIRED")
