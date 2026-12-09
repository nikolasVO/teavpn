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


def _macos_ports():
    ports = {}
    for block in run(["networksetup", "-listallhardwareports"]).split("\n\n"):
        name = re.search(r"^Hardware Port: (.+)$", block, re.M)
        device = re.search(r"^Device: (en[0-9]+)$", block, re.M)
        if name and device:
            if re.fullmatch(r"Wi-?Fi|AirPort", name[1], re.I):
                ports[device[1]] = "wifi"
            elif re.search(r"Ethernet|LAN|10/|1000", name[1], re.I):
                ports[device[1]] = "ethernet"
    return ports


def router_target(ip):
    """Resolve an explicit router address to its physical, direct connection."""
    ip = str(private_ip(ip))
    if sys.platform != "darwin":
        raise StationError("MACOS_OR_WINDOWS_REQUIRED")
    raw = run(["route", "-n", "get", ip])
    match = re.search(r"^\s*interface:\s*(en[0-9]+)\s*$", raw, re.M)
    ports = _macos_ports()
    if not match or match[1] not in ports:
        raise StationError("DIRECT_ISOLATED_LAN_REQUIRED")
    target = {"ip": ip, "interface": match[1], "transport": ports[match[1]]}
    audit(target)
    return target


def connected_router_targets():
    """Read connected physical gateways, without scanning or changing the LAN.

    DHCP supplies the router even when a VPN owns the default route. Scoped
    default routes also cover manually configured IPv4 connections. Every
    candidate must pass the same direct-LAN audit as an explicitly entered IP.
    Factory identity is checked separately before selecting any device.
    """
    if sys.platform != "darwin":
        raise StationError("MACOS_OR_WINDOWS_REQUIRED")
    targets = []
    for interface, transport in list(_macos_ports().items())[:16]:
        addresses = []
        try:
            addresses.extend(run(["ipconfig", "getoption", interface, "router"]).split())
        except StationError:
            pass
        if not addresses:
            try:
                raw = run(["route", "-n", "get", "-ifscope", interface, "default"])
                match = re.search(r"^\s*gateway:\s*([0-9.]+)\s*$", raw, re.M)
                if match:
                    addresses.append(match[1])
            except StationError:
                pass
        for value in dict.fromkeys(addresses):
            try:
                target = {"ip": str(private_ip(value)), "interface": interface, "transport": transport}
                audit(target)
            except StationError:
                continue
            targets.append(target)
    return targets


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


def _macos_snapshot(target, interface, transport):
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
    return {"addresses": addresses, "route_interface": route.get("interface"), "gateway": gateway,
            "hardware": hardware, "active": "status: active" in text,
            "route_via_gateway": "GATEWAY" in flags}


def macos(target, interface, transport):
    facts = _macos_snapshot(target, interface, transport)
    return evaluate(target, interface, facts["addresses"], facts["route_interface"], facts["gateway"],
                    facts["hardware"], facts["active"])


def _windows_matching_routes(target, data):
    ip = private_ip(target)
    routes = []
    for route in data.get("routes", []):
        try:
            net = ipaddress.IPv4Network(route["DestinationPrefix"])
            if ip in net:
                routes.append((net.prefixlen, int(route["RouteMetric"]) + int(route.get("InterfaceMetric") or 0), route))
        except (ValueError, KeyError, TypeError):
            continue
    routes.sort(key=lambda item: (-item[0], item[1]))
    return routes


def evaluate_windows(target, interface, data):
    routes = _windows_matching_routes(target, data)
    if not routes:
        raise StationError("DIRECT_ISOLATED_LAN_REQUIRED")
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


def _windows_snapshot():
    script = r"""$ErrorActionPreference='Stop';[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);$OutputEncoding=[Console]::OutputEncoding;@{
routes=@(Get-NetRoute -AddressFamily IPv4 -PolicyStore ActiveStore | Select-Object DestinationPrefix,InterfaceAlias,NextHop,RouteMetric,InterfaceMetric);
addresses=@(Get-NetIPAddress -AddressFamily IPv4 | Select-Object InterfaceAlias,IPAddress,PrefixLength);
adapters=@(Get-NetAdapter | Select-Object Name,InterfaceDescription,HardwareInterface,Virtual,Status)
}|ConvertTo-Json -Depth 5 -Compress"""
    try:
        data = json.loads(run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script]))
        if not isinstance(data, dict) or any(not isinstance(data.get(key), list) or
                                            any(not isinstance(item, dict) for item in data[key])
                                            for key in ("routes", "addresses", "adapters")):
            raise ValueError()
        return data
    except (ValueError, TypeError):
        raise StationError("LOCAL_NETWORK_INSPECTION_FAILED") from None


def windows(target, interface):
    return evaluate_windows(target, interface, _windows_snapshot())


def _target(target):
    ip = str(private_ip(target.get("ip")))
    interface = target.get("interface")
    transport = target.get("transport", "ethernet")
    if not isinstance(interface, str) or not 1 <= len(interface) <= 80 or any(ord(c) < 32 for c in interface):
        raise StationError("LOCAL_INTERFACE_REQUIRED")
    if transport not in ("ethernet", "wifi"):
        raise StationError("UNSUPPORTED_TRANSPORT")
    return ip, interface, transport


def audit(target):
    ip, interface, transport = _target(target)
    if sys.platform == "darwin":
        return macos(ip, interface, transport)
    if sys.platform == "win32":
        return windows(ip, interface)
    raise StationError("MACOS_OR_WINDOWS_REQUIRED")


def diagnose(target):
    """Describe only local IPv4 routing; this never authorizes a router operation.

    Addresses are normalized IPv4 CIDRs for the configured interface. The route
    may point elsewhere, including a VPN. No SSIDs, credentials, router requests
    or network configuration writes are collected or performed.
    """
    ip, interface, transport = _target(target)
    if sys.platform == "darwin":
        facts = _macos_snapshot(ip, interface, transport)
        addresses = facts["addresses"]
        route_interface = facts["route_interface"]
        route_via_gateway = facts["route_via_gateway"]
        vpn_route = bool(VPN.search(route_interface or ""))
        try:
            evaluate(ip, interface, addresses, route_interface, facts["gateway"], facts["hardware"], facts["active"])
            indirect_route = False
        except StationError:
            indirect_route = True
    elif sys.platform == "win32":
        data = _windows_snapshot()
        routes = _windows_matching_routes(ip, data)
        route = routes[0][2] if routes else {}
        route_interface = route.get("InterfaceAlias")
        addresses = [str(item.get("IPAddress")) + "/" + str(item.get("PrefixLength"))
                     for item in data["addresses"] if item.get("InterfaceAlias") == interface]
        route_via_gateway = bool(route and route.get("NextHop") != "0.0.0.0")
        route_adapters = [item for item in data["adapters"] if item.get("Name") == route_interface]
        vpn_route = bool(VPN.search(route_interface or "") or
                         any(VPN.search(str(item.get("InterfaceDescription", ""))) for item in route_adapters))
        try:
            evaluate_windows(ip, interface, data)
            indirect_route = False
        except StationError:
            indirect_route = True
    else:
        raise StationError("MACOS_OR_WINDOWS_REQUIRED")
    normalized = []
    for address in addresses:
        try:
            normalized.append(str(ipaddress.IPv4Interface(address)))
        except ValueError:
            continue
    return {"target": ip, "interface": interface, "addresses": normalized,
            "route_interface": route_interface, "route_via_gateway": route_via_gateway,
            "vpn_route": vpn_route, "indirect_route": indirect_route}
