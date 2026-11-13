#!/usr/bin/python3
"""Idempotent three-SSID migration with one rollback across the UCI packages."""
import ipaddress
from pathlib import Path
import re
import shlex
import sys
import time

import core
from core import Error, command

CONFIG_DIR = Path("/etc/config")
VPN_NETWORK = "teavpn"
VPN_BRIDGE = "br-teavpn"
DEFAULT_SSIDS = {"2g": "tea_2.4", "5g": "tea_5", "Vpn5g": "teavpn_5"}
PACKAGES = ("network", "dhcp", "firewall", "wireless")
SYS_NET = Path("/sys/class/net")


def networks(value):
    network = value.get("network", [])
    return network.split() if isinstance(network, str) else network if isinstance(network, list) else []


def wifi_roles(values):
    """Map the fixed routing roles independently of arbitrary UCI section names."""
    devices = {key: value for key, value in values.items() if value.get(".type") == "wifi-device"}
    result = {}
    # Secure bootstrap disables factory APs but keeps their sections. Prefer
    # the active APs so migration cannot revive an old open factory network.
    for key, value in sorted(values.items(), key=lambda item: str(item[1].get("disabled", "0")) == "1"):
        if (value.get(".type") != "wifi-iface" or value.get("mode") != "ap"
                or not re.fullmatch(r"[a-zA-Z0-9_]+", key)):
            continue
        radio = devices.get(value.get("device"), {})
        band = radio.get("band") or {"11g": "2g", "11a": "5g"}.get(radio.get("hwmode"))
        attached = networks(value)
        role = "Vpn5g" if band == "5g" and VPN_NETWORK in attached else band if "lan" in attached else None
        if role in ("2g", "5g", "Vpn5g"):
            result.setdefault(role, (key, value))
    return result


def read_packages():
    # The first-boot hook runs before rpcd; use UCI directly, without a daemon.
    packages = {}
    for name in PACKAGES:
        values = {}
        for line in command(["uci", "-q", "show", name]).stdout.splitlines():
            target, separator, raw = line.partition("=")
            parts = target.split(".")
            if not separator or parts[0] != name or len(parts) not in (2, 3):
                raise Error("Некорректные настройки сети", 503)
            try:
                fields = shlex.split(raw)
            except ValueError:
                raise Error("Некорректные настройки сети", 503) from None
            value = fields[0] if len(fields) == 1 else fields
            section = values.setdefault(parts[1], {})
            section[".type" if len(parts) == 2 else parts[2]] = value
        packages[name] = values
    return packages


def _address(values):
    existing = values.get(VPN_NETWORK, {})
    used = []
    for key, value in values.items():
        if key == VPN_NETWORK or value.get(".type") != "interface":
            continue
        addresses = value.get("ipaddr", [])
        addresses = addresses.split() if isinstance(addresses, str) else addresses
        for address in addresses:
            try:
                used.append(ipaddress.ip_interface(address if "/" in address else address + "/" + value.get("netmask", "24")).network)
            except (ValueError, TypeError):
                continue
    candidates = [existing.get("ipaddr")] + ["192.168." + str(part) + ".1" for part in range(33, 64)]
    for address in candidates:
        try:
            interface = ipaddress.ip_interface(str(address) + "/24")
        except ValueError:
            continue
        if interface.version == 4 and interface.ip.is_private and not any(interface.network.overlaps(network) for network in used if network.version == 4):
            return str(interface.ip)
    raise Error("Не удалось выбрать отдельную подсеть VPN", 503)


def split_plan(packages):
    """Return only TeaVPN-owned changes, retaining upstream and LAN settings."""
    wireless = packages["wireless"]
    wifi = wifi_roles(wireless)
    if "2g" not in wifi or not ("5g" in wifi or "Vpn5g" in wifi):
        raise Error("Не найдены оба Wi-Fi диапазона", 503)
    split = "Vpn5g" in wifi
    vpn_key, vpn = wifi.get("Vpn5g", wifi.get("5g"))
    direct_key, direct = wifi.get("5g", ("teavpn_direct_5g", {})) if split else ("teavpn_direct_5g", {})
    if direct_key == vpn_key:
        raise Error("VPN и обычной сети нужны разные Wi-Fi интерфейсы", 503)
    if not direct and direct_key in wireless:
        raise Error("Имя интерфейса обычной сети уже используется", 503)
    address = _address(packages["network"])
    plan = {
        "network": [("teavpn_bridge", "device"), ("teavpn_bridge.name", VPN_BRIDGE), ("teavpn_bridge.type", "bridge"),
                    ("teavpn_bridge.bridge_empty", "1"), ("teavpn_bridge.ipv6", "0"),
                    (VPN_NETWORK, "interface"), ("teavpn.proto", "static"), ("teavpn.device", VPN_BRIDGE),
                    ("teavpn.ipaddr", address), ("teavpn.netmask", "255.255.255.0"), ("teavpn.delegate", "0"),
                    ("teavpn.ip6assign", None)],
        "dhcp": [(VPN_NETWORK, "dhcp"), ("teavpn.interface", VPN_NETWORK), ("teavpn.start", "100"),
                 ("teavpn.limit", "150"), ("teavpn.leasetime", "12h"), ("teavpn.ignore", "0"),
                 ("teavpn.dhcpv6", "disabled"), ("teavpn.ra", "disabled"), ("teavpn.ndp", "disabled")],
        "firewall": [("teavpn_zone", "zone"), ("teavpn_zone.name", VPN_NETWORK), ("teavpn_zone.network", [VPN_NETWORK]),
                     ("teavpn_zone.input", "ACCEPT"), ("teavpn_zone.output", "ACCEPT"), ("teavpn_zone.forward", "REJECT"),
                     ("teavpn_wan", "forwarding"), ("teavpn_wan.src", VPN_NETWORK), ("teavpn_wan.dest", "wan")],
        "wireless": [(vpn_key + ".network", VPN_NETWORK), (vpn_key + ".disabled", "0"),
                     (wifi["2g"][0] + ".disabled", "0"), (vpn["device"] + ".disabled", "0"),
                     (wifi["2g"][1]["device"] + ".disabled", "0")],
    }
    if not split:
        plan["wireless"].extend([(vpn_key + ".ssid", DEFAULT_SSIDS["Vpn5g"]),
                                 (wifi["2g"][0] + ".ssid", DEFAULT_SSIDS["2g"])])
    if not direct:
        plan["wireless"].extend([(direct_key, "wifi-iface"), (direct_key + ".device", vpn["device"]),
                                 (direct_key + ".mode", "ap"), (direct_key + ".network", "lan"),
                                 (direct_key + ".ssid", DEFAULT_SSIDS["5g"])])
        for option in ("encryption", "key", "ieee80211w", "sae_require_mfp"):
            if option in vpn:
                plan["wireless"].append((direct_key + "." + option, vpn[option]))
    plan["wireless"].append((direct_key + ".disabled", "0"))
    return plan


def _set(config, key, value):
    if not re.fullmatch(r"[a-zA-Z0-9_@.\[\]-]+", key):
        raise Error("Неподдерживаемая настройка")
    target = config + "." + key
    if value is None or isinstance(value, list):
        command(["uci", "-q", "delete", target], check=False)
    if isinstance(value, list):
        for item in value:
            command(["uci", "add_list", target + "=" + str(item)])
    elif value is not None:
        command(["uci", "set", target + "=" + str(value)])


def reload_services(check=True):
    for args in (["ubus", "call", "network", "reload"], ["/etc/init.d/firewall", "reload"],
                 ["/etc/init.d/dnsmasq", "restart"], ["/sbin/wifi", "reload"], ["/etc/init.d/teavpn", "restart"]):
        command(args, check=check, timeout=30)


def recheck_dhcp():
    """Reprobe DHCP conflicts after a WAN reconnect, using OpenWrt's stop path.

    dnsmasq reload keeps cached conflict results. Its native restart stops the
    old server and clears those stamps before checking for other DHCP servers
    again; an actual conflict still suppresses the affected local DHCP pool.
    """
    with core.lock("dhcp-recheck"):
        command(["/etc/init.d/dnsmasq", "restart"], timeout=30)


def apply_plan(plan, reload=True):
    originals = None
    try:
        with core.lock():
            if callable(plan):
                plan = plan()
            originals = {name: (CONFIG_DIR / name).read_bytes() for name in plan}
            for name, changes in plan.items():
                for key, value in changes:
                    _set(name, key, value)
            for name in plan:
                command(["uci", "commit", name])
            if reload:
                # Replace a legacy all-LAN guard before direct SSIDs reconnect.
                from engine import firewall
                firewall(core.vpn_guard_enabled(), intercept=False)
        if reload:
            # fw4 synchronously invokes engine --firewall, which takes the same
            # state lock. Never wait for service reloads while holding it.
            reload_services()
    except Error:
        if originals is None:
            raise
        with core.lock():
            for name, original in originals.items():
                (CONFIG_DIR / name).write_bytes(original)
                command(["uci", "revert", name], check=False)
            if reload:
                from engine import firewall
                firewall(core.vpn_guard_enabled(), intercept=False)
        if reload:
            reload_services(check=False)
        raise


def ensure_split_networks(reload=True):
    with core.lock("network-change"):
        apply_plan(lambda: split_plan(read_packages()), reload=reload)
    return {"ok": True, "splitConfigured": True}


def lan_layout(packages):
    """Only move known DSA LAN ports, never Wi-Fi attachments or the uplink."""
    values = packages["network"]
    direct = values.get("lan", {}).get("device")
    protected = values.get(VPN_NETWORK, {}).get("device")
    bridges = {value.get("name"): (key, value) for key, value in values.items()
               if value.get(".type") == "device" and value.get("type") == "bridge"}
    if (not all(role in wifi_roles(packages["wireless"]) for role in DEFAULT_SSIDS)
            or direct == protected or protected != VPN_BRIDGE or direct not in bridges or protected not in bridges):
        raise Error("Для выбора LAN нужны три настроенные сети TeaVPN", 409)
    direct_key, direct_bridge = bridges[direct]
    vpn_key, vpn_bridge = bridges[protected]
    def ports(bridge):
        raw = bridge.get("ports", [])
        return raw.split() if isinstance(raw, str) else list(raw)
    direct_ports, vpn_ports = ports(direct_bridge), ports(vpn_bridge)
    combined = direct_ports + vpn_ports
    if (not combined or len(combined) != len(set(combined)) or direct_ports and vpn_ports
            or any(not re.fullmatch(r"lan[1-9][0-9]*", port) for port in combined)
            or any(not re.fullmatch(r"[a-zA-Z0-9_]+", key) for key in (direct_key, vpn_key))
            or any(value.get("device") in combined for key, value in values.items()
                   if key not in ("lan", VPN_NETWORK) and value.get(".type") == "interface")):
        raise Error("Эта конфигурация проводных портов не поддерживает переключение LAN", 409)
    return direct_key, vpn_key, combined, bool(vpn_ports)


def network_status(packages=None):
    packages = read_packages() if packages is None else packages
    wifi = wifi_roles(packages["wireless"])
    try:
        lan_vpn = lan_layout(packages)[3] if lan_runtime_matches(packages) else None
    except Error:
        lan_vpn = None
    return {"split_configured": all(role in wifi for role in DEFAULT_SSIDS),
            "ssid_2g": wifi.get("2g", (None, {}))[1].get("ssid", ""),
            "ssid_5g": wifi.get("5g", (None, {}))[1].get("ssid", ""),
            "ssid_vpn": wifi.get("Vpn5g", (None, {}))[1].get("ssid", ""), "lan_vpn": lan_vpn}


def lan_runtime_matches(packages):
    direct, protected, ports, enabled = lan_layout(packages)
    expected = packages["network"][protected if enabled else direct]["name"]
    return all((SYS_NET / port / "master").is_symlink() and
               (SYS_NET / port / "master").resolve().name == expected for port in ports)


def set_lan_vpn(enabled, owner_check=None):
    if type(enabled) is not bool:
        raise Error("Выберите режим LAN: через VPN или напрямую")
    # Serialize complete reload/rollback cycles, but release the state lock for
    # fw4's synchronous hook. Fleet calls must retain their owner fence.
    with core.lock("network-change"):
        with core.lock():
            if owner_check:
                owner_check()
            packages = read_packages()
            direct, protected, ports, current = lan_layout(packages)
            if current == enabled and lan_runtime_matches(packages):
                return {"ok": True, "networks": network_status(packages)}
            original = (CONFIG_DIR / "network").read_bytes()
            core.write_json(core.RUN / "changed-network.json", {"generation": core.uuid.uuid4().hex, "requestedAt": time.time()})
            from engine import firewall
            # Protect the destination bridge before netifd attaches any ports.
            firewall(core.vpn_guard_enabled(), intercept=False)
            try:
                _set("network", direct + ".ports", [] if enabled else ports)
                _set("network", protected + ".ports", ports if enabled else [])
                command(["uci", "commit", "network"])
            except Error:
                (CONFIG_DIR / "network").write_bytes(original)
                command(["uci", "revert", "network"], check=False)
                raise
        try:
            reload_lan_services()
            for attempt in range(20):
                if lan_runtime_matches(read_packages()):
                    break
                time.sleep(0.15)
            with core.lock():
                observed = network_status()
                if observed["lan_vpn"] is not enabled:
                    raise Error("Роутер не подтвердил режим LAN", 503)
                return {"ok": True, "networks": observed}
        except Error:
            with core.lock():
                (CONFIG_DIR / "network").write_bytes(original)
                command(["uci", "revert", "network"], check=False)
                firewall(core.vpn_guard_enabled(), intercept=False)
            reload_lan_services(check=False)
            raise


def reload_lan_services(check=True):
    # Do not restart the supervisor executing this fleet job, or reload radios.
    for args in (["ubus", "call", "network", "reload"], ["/etc/init.d/firewall", "reload"],
                 ["/etc/init.d/dnsmasq", "restart"]):
        command(args, check=check, timeout=15)


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--recheck-dhcp"]:
            recheck_dhcp()
        else:
            ensure_split_networks(reload="--no-reload" not in sys.argv)
    except Error as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
