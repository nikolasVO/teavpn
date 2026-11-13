#!/usr/bin/env python3
"""Offline, read-only connection evidence for the owner's pinned TeaVPN pilot."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import http.client
import ipaddress
import json
from pathlib import Path
import re
import shlex
import socket
import subprocess

from reflash_pilot import (DEFAULT_BUNDLE, DEFAULT_CARD, DEFAULT_PIN, DEVICE_ID,
    FACTORY_SHA256, FINAL_FINGERPRINT, HOST, VPN_HOST, private_write, python_call, read_json)
from update_network_split import read_password, remote

CANDIDATES = (HOST, VPN_HOST, "192.168.1.1")


def local_command(args):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=5)
        return result.stdout[:65536] if result.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def ipv4(value):
    try:
        return str(ipaddress.IPv4Address(value))
    except (ValueError, TypeError):
        return None


def parse_interfaces(text):
    result = []
    for block in re.split(r"(?m)^(?=[a-zA-Z0-9_.-]+:)", text):
        match = re.match(r"([a-zA-Z0-9_.-]{1,20}):", block)
        if not match:
            continue
        addresses = []
        for address, mask in re.findall(r"\binet ([0-9.]+) netmask (0x[0-9a-fA-F]+|[0-9.]+)", block):
            try:
                mask = str(ipaddress.IPv4Address(int(mask, 16))) if mask.startswith("0x") else mask
                interface = ipaddress.IPv4Interface(address + "/" + mask)
                addresses.append({"address": str(interface.ip), "netmask": str(interface.netmask)})
            except ValueError:
                continue
        result.append({"name": match[1], "active": "status: active" in block,
                       "ipv4": addresses, "tunnel": match[1].startswith("utun")})
    return result[:40]


def parse_route(text):
    fields = dict(line.strip().split(":", 1) for line in text.splitlines() if ":" in line)
    interface = fields.get("interface", "").strip()
    result = {"interface": interface if re.fullmatch(r"[a-zA-Z0-9_.-]{1,20}", interface) else None,
              "flags": re.findall(r"\b[A-Z_]+\b", fields.get("flags", ""))[:20]}
    for name in ("gateway", "destination", "mask"):
        address = ipv4(fields.get(name, "").strip())
        if address:
            result[name] = address
    return result


def parse_dhcp(text):
    result = {}
    for name in ("server_identifier", "yiaddr", "subnet_mask", "router"):
        line = next((line for line in text.splitlines() if re.match(r"\s*" + name + r"\b", line)), "")
        values = [address for token in re.findall(r"\b(?:[0-9]{1,3}\.){3}[0-9]{1,3}\b", line)
                  if (address := ipv4(token))]
        if values:
            result[name] = values if name == "router" else values[0]
    return result


def direct_route(host, route, interfaces):
    interface = route.get("interface") or ""
    if not re.fullmatch(r"en[0-9]+", interface) or "UP" not in route.get("flags", []) or set(route.get("flags", [])).intersection({"GATEWAY", "REJECT", "BLACKHOLE"}):
        return False
    for entry in interfaces:
        if entry["name"] != interface or not entry["active"]:
            continue
        for value in entry["ipv4"]:
            network = ipaddress.IPv4Network((value["address"], value["netmask"]), strict=False)
            if ipaddress.IPv4Address(host) in network and value["address"] != host:
                return True
    return False


def http_probe(host):
    connection = http.client.HTTPConnection(host, timeout=2)
    try:
        # Status only. Never fetch or retain router response bodies/cookies.
        connection.request("HEAD", "/teavpn/")
        response = connection.getresponse()
        return {"reachable": True, "status": response.status}
    except (OSError, http.client.HTTPException):
        return {"reachable": False}
    finally:
        connection.close()


def router_facts():
    """Runs on a pinned pilot only; every command below reads existing state."""
    import ipaddress
    import json
    from pathlib import Path
    import re
    import subprocess

    def run(args):
        try:
            value = subprocess.run(args, capture_output=True, text=True, timeout=4)
            return value.stdout[:65536] if value.returncode == 0 else ""
        except (OSError, subprocess.SubprocessError):
            return ""

    def address(value):
        try:
            return str(ipaddress.IPv4Address(value))
        except (TypeError, ValueError):
            return None

    def identifier(value):
        return value if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_.:@/-]{1,40}", value) else None

    def load(raw):
        try:
            value = json.loads(raw)
            return value if isinstance(value, dict) else {}
        except ValueError:
            return {}

    def file_json(name):
        try:
            path = Path(name)
            return load(path.read_text()) if not path.is_symlink() and path.stat().st_size <= 262144 else {}
        except OSError:
            return {}

    def uci(key):
        return run(["uci", "-q", "get", key]).strip()

    raw_board = load(run(["ubus", "call", "system", "board"]))
    board = {key: identifier(raw_board.get(key)) for key in ("board_name", "rootfs_type", "kernel")}
    # A comma is part of OpenWrt's board name, but never a private identity.
    if raw_board.get("board_name") == "xiaomi,mi-router-ax3000t":
        board["board_name"] = raw_board["board_name"]
    board["release"] = identifier(raw_board.get("release", {}).get("version"))
    networks, dhcp = {}, {}
    for name in ("lan", "wan", "teavpn"):
        values = {}
        for option in ("proto", "device", "type"):
            values[option] = identifier(uci("network." + name + "." + option))
        for option in ("ipaddr", "netmask", "gateway"):
            values[option] = address(uci("network." + name + "." + option))
        status = load(run(["ubus", "call", "network.interface." + name, "status"]))
        values["status"] = {"up": status.get("up") is True, "pending": status.get("pending") is True,
                            "device": identifier(status.get("device")), "l3_device": identifier(status.get("l3_device")),
                            "ipv4": [value for entry in status.get("ipv4-address", [])
                                     if isinstance(entry, dict) and (value := address(entry.get("address")))]}
        values["status"]["default_gateway"] = next((value for entry in status.get("route", [])
            if isinstance(entry, dict) and entry.get("target") == "0.0.0.0" and entry.get("mask") == 0
            and (value := address(entry.get("nexthop")))), None)
        networks[name] = values
        dhcp[name] = {"interface": identifier(uci("dhcp." + name + ".interface")),
                      "ignore": uci("dhcp." + name + ".ignore") == "1"}
    bridges = []
    for index in range(6):
        prefix = "network.@device[" + str(index) + "]."
        name, kind = identifier(uci(prefix + "name")), identifier(uci(prefix + "type"))
        if name:
            bridges.append({"name": name, "type": kind, "ports": [port for raw in uci(prefix + "ports").split() if (port := identifier(raw))]})
    services = {}
    for name in ("teavpn", "teavpn-fleet", "dnsmasq", "network"):
        data = load(run(["ubus", "call", "service", "list", json.dumps({"name": name})]))
        instances = data.get(name, {}).get("instances", {})
        services[name] = {"running_instances": sum(1 for value in instances.values()
                                                  if isinstance(value, dict) and value.get("running") is True)}
    services["xray"] = {"running": bool(run(["pidof", "xray"]).strip())}
    links = {}
    try:
        for path in Path("/sys/class/net").iterdir():
            if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,20}", path.name):
                continue
            values = {}
            for field in ("carrier", "operstate"):
                try:
                    raw = (path / field).read_text().strip()
                    values[field] = raw if raw in ("0", "1", "up", "down", "unknown", "dormant", "lowerlayerdown", "notpresent", "testing") else None
                except OSError:
                    values[field] = None
            values["bridge_ports"] = sorted(item.name for item in (path / "brif").iterdir()
                if re.fullmatch(r"[a-zA-Z0-9_.-]{1,20}", item.name)) if (path / "brif").is_dir() else []
            links[path.name] = values
    except OSError:
        pass
    runtime = file_json("/tmp/teavpn/status.json")
    settings = file_json("/etc/teavpn/settings.json")
    cloud = file_json("/tmp/teavpn/cloud.json").get("subscription", {})
    markers = {name: Path("/etc/teavpn/" + name).is_file()
               for name in ("bootstrap-applied", "bootstrap-root-applied")}
    logs = run(["logread", "-l", "100"]).lower()
    categories = []
    for category, patterns in {
        "bootstrap_incomplete": ("secure first-boot setup incomplete", "wi-fi remains disabled"),
        "wifi_band_detection_failed": ("не найдены оба wi-fi диапазона",),
        "split_network_failed": ("не удалось выбрать отдельную подсеть vpn",),
        "dhcp_error": ("no address range available", "failed to create listening socket",),
        "firewall_error": ("failed to load ruleset", "syntax error, unexpected",),
    }.items():
        if any(pattern in logs for pattern in patterns):
            categories.append(category)
    return {"board": board, "networks": networks, "dhcp": dhcp, "bridges": bridges, "links": links,
            "services": services, "bootstrap_markers": markers, "log_categories": categories,
            "vpn": {"enabled": settings.get("enabled") is True, "connected": runtime.get("connected") is True,
                    "runtime_error_present": bool(runtime.get("error")), "country": identifier(settings.get("country")),
                    "subscription_status": cloud.get("status") if cloud.get("status") in ("active", "unpaid") else "unknown",
                    "lifetime_plan": cloud.get("plan_code") == "max_forever" and not cloud.get("expires_at")}}


def ssh_probe(host, route, interfaces, pin, card):
    if host not in CANDIDATES:
        return {"attempted": False, "reason": "target_address_not_allowed"}
    if not direct_route(host, route, interfaces):
        return {"attempted": False, "reason": "not_direct_local_route"}
    value = read_json(pin)
    if not (value.get("host") == HOST and value.get("fingerprint") == FINAL_FINGERPRINT
            and value.get("factory_sha256") == FACTORY_SHA256
            and value.get("physical_factory_bytes_match_verified_backup") is True):
        return {"attempted": False, "reason": "invalid_pilot_pin"}
    import logging
    import paramiko
    logging.getLogger("paramiko").setLevel(logging.CRITICAL)
    transport = None
    try:
        transport = paramiko.Transport(socket.create_connection((host, 22), timeout=2))
        transport.start_client(timeout=3)
        actual = "SHA256:" + base64.b64encode(hashlib.sha256(transport.get_remote_server_key().asbytes()).digest()).decode().rstrip("=")
        if actual != FINAL_FINGERPRINT:
            return {"attempted": True, "pilot_key_matches": False, "authenticated": False}
        # Recheck the route before sending the root password. A VPN/tunnel or
        # gateway route is rejected, including during a Wi-Fi network change.
        current = parse_route(local_command(["/sbin/route", "-n", "get", host]))
        current_interfaces = parse_interfaces(local_command(["/sbin/ifconfig", "-a"]))
        if not direct_route(host, current, current_interfaces):
            return {"attempted": True, "pilot_key_matches": True, "authenticated": False, "reason": "route_changed"}
        transport.auth_password("root", read_password(card))
        facts = json.loads(remote(transport, "/usr/bin/python3 -", python_call(router_facts)))
        return {"attempted": True, "pilot_key_matches": True, "authenticated": True, "router": facts}
    except Exception:
        return {"attempted": True, "authenticated": False, "reason": "ssh_unavailable_or_read_failed"}
    finally:
        if transport is not None:
            transport.close()


def diagnose(pin, card):
    interfaces = parse_interfaces(local_command(["/sbin/ifconfig", "-a"]))
    result = {"schema": 1, "captured_utc": datetime.now(timezone.utc).isoformat(), "read_only": True,
              "interfaces": interfaces, "dhcp": {}, "default_route": parse_route(local_command(["/sbin/route", "-n", "get", "default"])), "candidates": {}}
    for entry in interfaces:
        if entry["active"] and re.fullmatch(r"en[0-9]+", entry["name"]):
            result["dhcp"][entry["name"]] = parse_dhcp(local_command(["/usr/sbin/ipconfig", "getpacket", entry["name"]]))
    for host in CANDIDATES:
        route = parse_route(local_command(["/sbin/route", "-n", "get", host]))
        result["candidates"][host] = {"route": route, "direct": direct_route(host, route, interfaces),
            "http": http_probe(host), "ssh": ssh_probe(host, route, interfaces, pin, card)}
    pilot = [host for host, value in result["candidates"].items() if value["ssh"].get("authenticated")]
    result["pilot_found_at"] = pilot
    result["instructions"] = (["Диагностика TeaVPN сохранена. Вернитесь в рабочую домашнюю сеть и напишите: диагностика готова."] if pilot else [
        "SSH роутера TeaVPN не подтверждён. Перепрошивку повторно не запускайте.",
        "Если проверка запущена в домашней сети, выберите Wi-Fi с точным именем tea_5 и запустите Diagnose-Router.command ещё раз.",
        "Если tea_5 уже выбран, сохранённого отчёта достаточно: вернитесь в рабочую сеть и напишите: диагностика готова."])
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_BUNDLE / "latest-connection-diagnostics.json")
    parser.add_argument("--pin", type=Path, default=DEFAULT_PIN)
    parser.add_argument("--card", type=Path, default=DEFAULT_CARD)
    parser.add_argument("--prepare-launcher", action="store_true")
    args = parser.parse_args(argv)
    if args.prepare_launcher:
        python = DEFAULT_BUNDLE.parent / "tools/quick-installer-venv/bin/python"
        command = " ".join(shlex.quote(str(value)) for value in (python, Path(__file__).resolve(), "--output", args.output))
        data = ("#!/bin/bash\nset -u\nprintf 'Проверяю подключение TeaVPN. Интернет не требуется; настройки не изменяются.\\n'\n"
            + command + "\nresult=$?\nprintf '\\nНажмите Enter, чтобы закрыть окно.'\nread -r _\nexit \"$result\"\n")
        path = args.output.parent / "Diagnose-Router.command"
        private_write(path, data.encode())
        path.chmod(0o700)
        print("Diagnose-Router.command подготовлен; роутер не проверялся и не изменён.")
        return 0
    try:
        result = diagnose(args.pin, args.card)
        private_write(args.output, json.dumps(result, ensure_ascii=False, indent=2).encode())
        addresses = [entry["name"] + " " + value["address"] for entry in result["interfaces"] for value in entry["ipv4"] if entry["active"]]
        print("IPv4 Mac: " + (", ".join(addresses) or "не получен"))
        print("TeaVPN подтверждён: " + (", ".join(result["pilot_found_at"]) or "пока не найден"))
        print("Отчёт сохранён: " + str(args.output))
        for instruction in result["instructions"]:
            print(instruction)
        return 0
    except Exception:
        print("Не удалось сохранить диагностику. Закройте окно и сообщите об этом; перепрошивку повторно не запускайте.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
