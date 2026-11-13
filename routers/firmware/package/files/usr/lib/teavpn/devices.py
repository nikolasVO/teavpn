"""Bounded local device policies and their kernel enforcement.

Nothing runs in the background: the API and OpenWrt hotplug hooks reconcile
these settings when they change. Names are display labels, never shell/UCI
identifiers. A MAC identifies the device as seen by this router.
"""
import ipaddress
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import socket
import tempfile
import time
import unicodedata

import core
from core import Error, command

ROLES = ("2g", "5g", "Vpn5g")
MAX_DEVICES = 256
ASSOCIATION_TTL = 10
MAX_OBSERVATIONS = 1024
TABLE = "teavpn_devices"
LEASES = Path("/tmp/dhcp.leases")
ACL_DIR = Path("/etc/teavpn-device-acl")
HOSTAPD_RUN = Path("/var/run")
WIRELESS_CONFIG = Path("/etc/config/wireless")
NET_DEVICES = Path("/sys/class/net")


def mac_address(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5}", value):
        raise Error("Некорректный MAC-адрес устройства")
    value = value.lower()
    if int(value[:2], 16) & 1 or value == "00:00:00:00:00:00":
        raise Error("Нужен индивидуальный MAC-адрес устройства")
    return value


def validate_update(mac, value, existing=None):
    """Validate a partial API update, rejecting silently ignored fields."""
    mac_address(mac)
    if not isinstance(value, dict) or not value or set(value) - {"name", "internetBlocked", "allowedWifi"}:
        raise Error("Некорректные настройки устройства")
    result = {"name": "", "internetBlocked": False, "allowedWifi": list(ROLES)}
    if existing:
        result.update(existing)
    if "name" in value:
        name = value["name"]
        if (not isinstance(name, str) or len(name) > 64
                or any(unicodedata.category(char).startswith("C") for char in name)):
            raise Error("Название устройства: до 64 символов без управляющих знаков")
        result["name"] = name.strip()
    if "internetBlocked" in value:
        if not isinstance(value["internetBlocked"], bool):
            raise Error("Некорректное ограничение интернета")
        result["internetBlocked"] = value["internetBlocked"]
    if "allowedWifi" in value:
        roles = value["allowedWifi"]
        if (not isinstance(roles, list) or len(roles) > len(ROLES)
                or any(not isinstance(role, str) or role not in ROLES for role in roles)
                or len(set(roles)) != len(roles)):
            raise Error("Выберите разрешённые Wi-Fi-сети")
        result["allowedWifi"] = [role for role in ROLES if role in roles]
    return result


def policy_path():
    return core.CONFIG / "devices.json"


def policies():
    stored = core.read_json(policy_path(), {"version": 1, "devices": {}})
    try:
        if (not isinstance(stored, dict) or stored.get("version") != 1
                or not isinstance(stored.get("devices"), dict) or len(stored["devices"]) > MAX_DEVICES):
            raise ValueError()
        result = {}
        for mac, value in stored["devices"].items():
            normalized = mac_address(mac)
            if normalized in result or not isinstance(value, dict) or set(value) != {"name", "internetBlocked", "allowedWifi"}:
                raise ValueError()
            result[normalized] = validate_update(normalized, value)
        return result
    except (ValueError, TypeError, Error):
        # A malformed policy must never silently remove an existing block.
        raise Error("Не удалось прочитать правила устройств", 503) from None


def save_policies(value):
    if not isinstance(value, dict) or len(value) > MAX_DEVICES:
        raise Error("Можно настроить не более 256 устройств")
    checked = {}
    for mac, item in value.items():
        normalized = mac_address(mac)
        if normalized in checked:
            raise Error("MAC-адрес устройства повторяется")
        checked[normalized] = validate_update(normalized, item)
    core.write_json(policy_path(), {"version": 1, "devices": checked})


def _ip(value):
    try:
        address = ipaddress.ip_address(value)
        return str(address) if not address.is_unspecified and not address.is_multicast else None
    except (ValueError, TypeError):
        return None


def merge_inventory(observations, configured=None, current_ip=None):
    """Combine IPv4/IPv6 and association records without counting devices twice."""
    configured = policies() if configured is None else configured
    grouped = {}
    for observation in observations:
        try:
            mac = mac_address(observation.get("mac"))
        except (AttributeError, Error):
            continue
        row = grouped.setdefault(mac, {"name": "Устройство", "mac": mac, "ips": [], "connection": "LAN / Wi-Fi", "online": False})
        addresses = observation.get("ips", [])
        if not isinstance(addresses, list):
            addresses = []
        for address in [observation.get("ip")] + addresses:
            address = _ip(address)
            if address and address not in row["ips"]:
                row["ips"].append(address)
        name = observation.get("name")
        if isinstance(name, str) and name.strip() and name not in ("*", "Устройство"):
            row["name"] = name[:64]
        row["online"] = row["online"] or observation.get("online", True) is True
        # Association data provides an exact role; neighbours only know bridges.
        role = observation.get("wifiRole")
        if role in ROLES:
            row["wifiRole"] = role
            row["connection"] = observation.get("connection") or ("Wi-Fi · VPN" if role == "Vpn5g" else "Wi-Fi")
        elif not row.get("wifiRole") and observation.get("connection"):
            row["connection"] = observation["connection"]
    for mac in configured:
        grouped.setdefault(mac, {"name": "Устройство", "mac": mac, "ips": [], "connection": "Не подключено", "online": False})
    current_ip = _ip(current_ip)
    for mac, row in grouped.items():
        policy = configured.get(mac, {"name": "", "internetBlocked": False, "allowedWifi": list(ROLES)})
        row["name"] = policy.get("name") or row["name"]
        row["ips"].sort(key=lambda item: (ipaddress.ip_address(item).version, ipaddress.ip_address(item).is_link_local, item))
        row["ip"] = row["ips"][0] if row["ips"] else ""
        row["internetBlocked"] = policy["internetBlocked"]
        row["allowedWifi"] = list(policy["allowedWifi"])
        row["isCurrent"] = bool(current_ip and current_ip in row["ips"])
        row["currentWifi"] = row.get("wifiRole") if row["isCurrent"] else None
    return sorted(grouped.values(), key=lambda row: (not row["online"], row["name"].casefold(), row["mac"]))


def runtime_access_points(wifi):
    """Return UCI role -> current hostapd interface, never infer from PHY names."""
    try:
        wireless = core.ubus("network.wireless", "status", check=False)
    except Error:
        return {}
    sections = {value[0]: role for role, value in wifi.items() if role in ROLES}
    found = {}
    if not isinstance(wireless, dict):
        return found
    for radio in wireless.values():
        if not isinstance(radio, dict):
            continue
        for interface in radio.get("interfaces", []):
            if not isinstance(interface, dict):
                continue
            role, ifname = sections.get(interface.get("section")), interface.get("ifname")
            if role and isinstance(ifname, str) and re.fullmatch(r"[a-zA-Z0-9_.:-]{1,15}", ifname):
                found[role] = ifname
    return found


def association_records(wifi, refresh=False):
    """Share a short association snapshot between tabs and overlapping requests."""
    signature = {role: value[0] for role, value in wifi.items() if role in ROLES}
    path = core.RUN / "device-associations.json"
    with core.lock("device-associations"):
        now = time.monotonic()
        try:
            cached = core.read_json(path, {})
            sampled = cached.get("sampledAt")
            if (not refresh and cached.get("signature") == signature and isinstance(sampled, (int, float))
                    and not isinstance(sampled, bool) and math.isfinite(sampled) and 0 <= now - sampled < ASSOCIATION_TTL
                    and isinstance(cached.get("clients"), list) and len(cached["clients"]) <= MAX_OBSERVATIONS):
                return cached["clients"]
        except (Error, AttributeError):
            pass
        records = []
        for role, ifname in runtime_access_points(wifi).items():
            if len(records) >= MAX_OBSERVATIONS:
                break
            try:
                clients = core.ubus("hostapd." + ifname, "get_clients", check=False).get("clients", {})
                for mac, client in clients.items():
                    if isinstance(client, dict) and client.get("assoc", True):
                        records.append({"mac": mac, "wifiRole": role, "online": True})
                        if len(records) >= MAX_OBSERVATIONS:
                            break
            except (Error, AttributeError):
                continue
        try:
            core.write_json(path, {"sampledAt": now, "signature": signature, "clients": records})
        except (OSError, Error):
            pass
        return records


def collect_inventory(wifi, current_ip=None):
    records, names = [], {}
    try:
        for line in LEASES.read_text().splitlines():
            expiry, mac, address, name, *_ = line.split()
            if expiry == "0" or float(expiry) > time.time():
                names[mac.lower()] = name if name != "*" else "Устройство"
                records.append({"mac": mac, "ip": address, "name": names[mac.lower()], "online": False})
    except (OSError, ValueError):
        pass
    interfaces = [(core.lan_device(), "LAN / Wi-Fi")]
    if "Vpn5g" in wifi:
        interfaces.append((core.vpn_device(), "Wi-Fi · VPN"))
    for interface, connection in interfaces:
        try:
            neighbors = json.loads(command(["ip", "-j", "neigh", "show", "dev", interface], check=False).stdout or "[]")
            for neighbor in neighbors:
                state = neighbor.get("state", [])
                if isinstance(state, str):
                    state = state.split()
                if set(state).intersection({"FAILED", "INCOMPLETE"}):
                    continue
                mac = neighbor.get("lladdr", "").lower()
                records.append({"mac": mac, "ip": neighbor.get("dst"), "name": names.get(mac), "connection": connection,
                                "online": bool(set(state).intersection({"REACHABLE", "DELAY", "PROBE", "PERMANENT"}))})
        except (Error, ValueError, TypeError, AttributeError):
            continue
    for client in association_records(wifi):
        if not isinstance(client, dict):
            continue
        role, mac = client.get("wifiRole"), client.get("mac")
        if role in ROLES and role in wifi and isinstance(mac, str):
            records.append({**client, "name": names.get(mac.lower()),
                            "connection": "Wi-Fi · " + str(wifi[role][1].get("ssid") or role)})
    return merge_inventory(records, current_ip=current_ip)


def nft_rules(configured, bridges):
    """Render a dedicated table; the VPN's earlier capture must not bypass it."""
    if (not bridges or any(not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,15}", name) for name in bridges)):
        raise Error("Некорректный интерфейс домашней сети", 503)
    blocked = sorted(mac_address(mac) for mac, value in configured.items() if value["internetBlocked"])
    interfaces = "{ " + ", ".join(json.dumps(name) for name in sorted(set(bridges))) + " }"
    elements = " elements = { " + ", ".join(blocked) + " };" if blocked else ""
    return f"""table inet {TABLE} {{
 set internet_blocked {{ type ether_addr;{elements} }}
 chain before_vpn {{
  type filter hook prerouting priority -152; policy accept;
  iifname {interfaces} ether saddr @internet_blocked meta nfproto ipv4 udp sport 68 udp dport 67 return
  iifname {interfaces} ether saddr @internet_blocked meta nfproto ipv6 udp sport 546 udp dport 547 return
  iifname {interfaces} ether saddr @internet_blocked meta l4proto {{ tcp, udp }} th dport 53 counter drop
  iifname {interfaces} ether saddr @internet_blocked fib daddr type local return
  iifname {interfaces} ether saddr @internet_blocked fib daddr oifname {interfaces} return
  iifname {interfaces} ether saddr @internet_blocked counter drop
 }}
 chain direct {{
  type filter hook forward priority -20; policy accept;
  iifname {interfaces} oifname {interfaces} return
  iifname {interfaces} ether saddr @internet_blocked counter drop
 }}
}}
"""


def apply_firewall(configured=None):
    configured = policies() if configured is None else configured
    with core.lock("device-firewall"):
        blocked = any(value["internetBlocked"] for value in configured.values())
        prefix = ""
        for family in ("inet", "netdev"):
            if command(["nft", "list", "table", family, TABLE], check=False).returncode == 0:
                prefix += "delete table " + family + " " + TABLE + "\n"
        if not blocked:
            if prefix:
                command(["nft", "-c", "-f", "-"], data=prefix)
                command(["nft", "-f", "-"], data=prefix)
            return
        bridges = [core.lan_device(), core.vpn_device()]
        if blocked:
            offload = command(["uci", "-q", "show", "firewall"]).stdout
            if any(re.fullmatch(r"firewall\.[^.]+\.flow_offloading(?:_hw)?='?(?:1|true|on|yes)'?", line.strip(), re.IGNORECASE) for line in offload.splitlines()):
                raise Error("Отключите ускорение потока перед ограничением интернета устройств", 409)
            active = command(["nft", "-j", "list", "table", "inet", "fw4"], check=False)
            if not active.returncode:
                try:
                    if any("flowtable" in entry for entry in json.loads(active.stdout).get("nftables", [])):
                        raise Error("Сначала примените отключение ускорения потока в настройках межсетевого экрана", 409)
                except (ValueError, AttributeError, TypeError):
                    raise Error("Не удалось проверить ускорение потока", 503) from None
        existing = [bridge for bridge in bridges if (NET_DEVICES / bridge).exists()]
        prefixes = connected_prefixes(existing)
        batch = prefix + nft_rules(configured, bridges) + nft_egress_rules(configured, existing, prefixes)
        # Both check and mutation use the same batch under the same lock. nft's
        # netlink transaction keeps the old table intact on either failure.
        command(["nft", "-c", "-f", "-"], data=batch)
        command(["nft", "-f", "-"], data=batch)


def connected_prefixes(bridges):
    """Only actual client networks exempt local replies, never all RFC1918."""
    result = {4: set(), 6: {"fe80::/10"}}
    for bridge in sorted(set(bridges)):
        try:
            records = json.loads(command(["ip", "-j", "addr", "show", "dev", bridge]).stdout)
            for record in records:
                for address in record.get("addr_info", []):
                    if address.get("family") not in ("inet", "inet6"):
                        continue
                    network = ipaddress.ip_network(str(address["local"]) + "/" + str(address["prefixlen"]), strict=False)
                    if network.prefixlen == 0 or network.is_multicast or network.is_loopback:
                        continue
                    result[network.version].add(str(network))
        except (ValueError, TypeError, KeyError, Error):
            raise Error("Не удалось определить домашние подсети для ограничения доступа", 503) from None
    return {version: sorted(networks) for version, networks in result.items()}


def nft_egress_rules(configured, bridges, prefixes):
    blocked = sorted(mac_address(mac) for mac, value in configured.items() if value["internetBlocked"])
    elements = " elements = { " + ", ".join(blocked) + " };" if blocked else ""
    lines = ["table netdev " + TABLE + " {", " set internet_blocked { type ether_addr;" + elements + " }"]
    for index, bridge in enumerate(sorted(set(bridges))):
        if not isinstance(bridge, str) or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,15}", bridge):
            raise Error("Некорректный интерфейс домашней сети", 503)
        lines.extend([" chain replies_" + str(index) + " {",
                      "  type filter hook egress device " + json.dumps(bridge) + " priority -10; policy accept;"])
        for version, expression in ((4, "ip"), (6, "ip6")):
            networks = []
            for raw in prefixes.get(version, []):
                try:
                    value = ipaddress.ip_network(raw)
                except (ValueError, TypeError):
                    raise Error("Некорректная домашняя подсеть", 503) from None
                if value.version != version or value.prefixlen == 0:
                    raise Error("Некорректная домашняя подсеть", 503)
                networks.append(str(value))
            if networks:
                lines.append("  ether daddr @internet_blocked " + expression + " saddr { " + ", ".join(networks) + " } return")
        lines.extend(["  ether daddr @internet_blocked ether type { ip, ip6 } counter drop", " }"])
    lines.append("}\n")
    return "\n".join(lines)


class HostapdControl:
    """One private datagram client; never request credentials or GET_CONFIG."""
    def __init__(self, ifname):
        if not isinstance(ifname, str) or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,15}", ifname):
            raise Error("Некорректный Wi-Fi-интерфейс", 503)
        self.ifname, self.socket = ifname, None

    def __enter__(self):
        try:
            self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            self.socket.settimeout(3)
            # An unprivileged hostapd must be able to send the response. A
            # Linux abstract socket needs no access to TeaVPN's private /tmp.
            self.socket.bind("\0teavpn-acl-" + secrets.token_hex(16))
            self.socket.connect(str(HOSTAPD_RUN / "hostapd" / self.ifname))
            return self
        except OSError:
            self.__exit__(None, None, None)
            raise Error("Wi-Fi-служба недоступна; повторите после её запуска", 503) from None

    def __exit__(self, *_):
        if self.socket:
            self.socket.close()

    def request(self, text):
        if not re.fullmatch(r"(?:ACCEPT|DENY)_ACL (?:SHOW|(?:ADD_MAC|DEL_MAC) [0-9a-f:]{17}(?: VLAN_ID=[0-9]{1,4})?)", text):
            raise Error("Некорректная команда управления Wi-Fi", 503)
        try:
            self.socket.send(text.encode("ascii"))
            raw = self.socket.recv(65536)
            if len(raw) >= 65536:
                raise ValueError()
            result = raw.decode("ascii")
        except (OSError, UnicodeError, ValueError):
            raise Error("Не удалось применить правила Wi-Fi", 503) from None
        if result.startswith(("FAIL", "UNKNOWN COMMAND")):
            raise Error("Wi-Fi-служба не поддерживает изменение правил доступа", 503)
        return result


def _acl_entries(control, kind):
    result = {}
    raw = control.request(kind + "_ACL SHOW")
    # hostapd's internal reply buffer is 8192 bytes and truncates at a complete
    # entry, so a syntactically valid near-full reply is still unsafe to trust.
    if len(raw) >= 7900:
        raise Error("Исходный список Wi-Fi слишком велик для безопасного изменения", 409)
    for line in raw.splitlines():
        match = re.fullmatch(r"([0-9a-fA-F:]{17})(?: VLAN_ID=([0-9]{1,4}))?", line.strip())
        if not match or int(match[2] or "0") > 4094:
            raise Error("Не удалось прочитать правила Wi-Fi", 503)
        mac = mac_address(match[1])
        result[mac] = mac + (" VLAN_ID=" + str(int(match[2])) if match[2] else "")
    return result


def _acl_delta(control, kind, before, after):
    for mac in sorted(before):
        if mac not in after or before[mac] != after[mac]:
            if control.request(kind + "_ACL DEL_MAC " + mac) != "OK\n":
                raise Error("Не удалось применить правила Wi-Fi", 503)
    for mac in sorted(after):
        if mac not in before or before[mac] != after[mac]:
            if control.request(kind + "_ACL ADD_MAC " + after[mac]) != "OK\n":
                raise Error("Не удалось применить правила Wi-Fi", 503)


def _overlay_lines(section):
    if not re.fullmatch(r"[a-zA-Z0-9_]+", section):
        raise Error("Некорректный Wi-Fi-профиль", 503)
    return ["accept_mac_file=" + str(ACL_DIR / (section + ".accept")),
            "deny_mac_file=" + str(ACL_DIR / (section + ".deny"))]


def _bss_options(value):
    options = value.get("hostapd_bss_options", [])
    return [options] if isinstance(options, str) else list(options)


def _native_signature(section, value):
    owned = set(_overlay_lines(section))
    native = {key: value.get(key) for key in ("macfilter", "maclist", "macfile")}
    native["hostapd_bss_options"] = [line for line in _bss_options(value) if line not in owned]
    digest = hashlib.sha256(json.dumps(native, sort_keys=True).encode())
    files = [value["macfile"]] if value.get("macfile") else []
    for line in native["hostapd_bss_options"]:
        if line.startswith(("accept_mac_file=", "deny_mac_file=")):
            files.append(line.partition("=")[2])
    try:
        for filename in files:
            path = Path(filename)
            if path.stat().st_size > 524288:
                raise ValueError()
            content = path.read_bytes()
            digest.update(len(content).to_bytes(8, "big") + content)
    except (OSError, ValueError, TypeError):
        raise Error("Не удалось прочитать исходные правила Wi-Fi", 503) from None
    return digest.hexdigest()


def _write_file(path, data, mode, owner=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if owner is None and path.exists():
        current = path.stat()
        owner = current.st_uid, current.st_gid
    fd, temporary = tempfile.mkstemp(prefix=".acl-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), mode)
            if owner is not None:
                os.fchown(stream.fileno(), *owner)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _patch_runtime_bss(raw, ifname, lines):
    """Append only within the selected BSS; never rewrite another BSS or keys."""
    value = raw.decode()
    chunks = value.splitlines(keepends=True)
    starts = [(index, line.strip().partition("=")[2]) for index, line in enumerate(chunks)
              if line.startswith(("interface=", "bss="))]
    for position, (start, name) in enumerate(starts):
        if name != ifname:
            continue
        end = starts[position + 1][0] if position + 1 < len(starts) else len(chunks)
        body = [line for line in chunks[start:end] if line.strip() not in set(lines)]
        if body and not body[-1].endswith("\n"):
            body[-1] += "\n"
        body.extend(line + "\n" for line in lines)
        return "".join(chunks[:start] + body + chunks[end:]).encode()
    return raw


def _file_snapshot(path):
    try:
        metadata = path.stat()
        return path.read_bytes(), metadata.st_mode & 0o777, metadata.st_uid, metadata.st_gid
    except FileNotFoundError:
        return None


def _restore_files(originals):
    for path, original in originals.items():
        if original is None:
            path.unlink(missing_ok=True)
        else:
            _write_file(path, original[0], original[1], original[2:] or None)


def _acl_plan(wifi, configured):
    state_path = core.CONFIG / "devices-acl-state.json"
    state = core.read_json(state_path, {"version": 1, "sections": {}})
    if not isinstance(state, dict) or state.get("version") != 1 or not isinstance(state.get("sections"), dict):
        raise Error("Не удалось прочитать исходные правила устройств", 503)
    access_points = runtime_access_points(wifi)
    plans, next_sections = [], {}
    for role in ROLES:
        forbidden = sorted(mac for mac, policy in configured.items() if role not in policy["allowedWifi"])
        if role not in wifi:
            if forbidden:
                raise Error("Wi-Fi-сеть недоступна для настройки", 503)
            continue
        section, value = wifi[role]
        previous = state["sections"].get(section, {})
        if not forbidden and not previous.get("owned"):
            continue
        signature = _native_signature(section, value)
        if previous.get("owned") and previous.get("signature") != signature:
            raise Error("Исходные правила Wi-Fi изменены. Сначала согласуйте их с правилами устройств", 409)
        if role not in access_points:
            raise Error("Дождитесь запуска Wi-Fi-сети перед изменением доступа", 503)
        with HostapdControl(access_points[role]) as control:
            before_accept, before_deny = _acl_entries(control, "ACCEPT"), _acl_entries(control, "DENY")
        after_accept, after_deny = dict(before_accept), dict(before_deny)
        owned = {}
        for mac, original in previous.get("owned", {}).items():
            if mac in forbidden:
                owned[mac] = original
            else:
                if original["accept"] is None:
                    after_accept.pop(mac, None)
                else:
                    after_accept[mac] = original["accept"]
                if original["deny"] is None:
                    after_deny.pop(mac, None)
                else:
                    after_deny[mac] = original["deny"]
        for mac in forbidden:
            if mac not in owned:
                owned[mac] = {"accept": before_accept.get(mac), "deny": before_deny.get(mac)}
            after_accept.pop(mac, None)
            after_deny[mac] = owned[mac]["deny"] or mac
        if owned:
            next_sections[section] = {"signature": signature, "owned": owned}
        options = [line for line in _bss_options(value) if line not in set(_overlay_lines(section))]
        # Keep empty owned overlays even on release so an already-running
        # hostapd config can be restarted safely before netifd regenerates it.
        options.extend(_overlay_lines(section))
        plans.append({"role": role, "section": section, "ifname": access_points[role], "forbidden": forbidden,
                      "options": options, "beforeAccept": before_accept, "beforeDeny": before_deny,
                      "afterAccept": after_accept, "afterDeny": after_deny})
    return plans, {"version": 1, "sections": next_sections}


def _apply_acl_plan(plans, next_state, originals, live_applied):
    from networking import _set
    if not plans:
        return
    ACL_DIR.mkdir(parents=True, exist_ok=True)
    ACL_DIR.chmod(0o755)
    for plan in plans:
        section = plan["section"]
        for suffix, data in (("accept", "".join("-" + mac + "\n" for mac in plan["forbidden"])),
                             ("deny", "".join(plan["afterDeny"][mac].replace(" VLAN_ID=", " ") + "\n" for mac in plan["forbidden"]))):
            path = ACL_DIR / (section + "." + suffix)
            originals.setdefault(path, _file_snapshot(path))
            _write_file(path, data.encode(), 0o644)
        _set("wireless", section + ".hostapd_bss_options", plan["options"])
    command(["uci", "commit", "wireless"])
    matched = set()
    for path in HOSTAPD_RUN.glob("hostapd-*.conf"):
        original = path.read_bytes()
        updated = original
        for plan in plans:
            if any(line in ("interface=" + plan["ifname"], "bss=" + plan["ifname"]) for line in updated.decode().splitlines()):
                matched.add(plan["ifname"])
            updated = _patch_runtime_bss(updated, plan["ifname"], _overlay_lines(plan["section"]))
        if updated != original:
            originals.setdefault(path, _file_snapshot(path))
            _write_file(path, updated, path.stat().st_mode & 0o777)
    if matched != {plan["ifname"] for plan in plans}:
        raise Error("Не удалось сохранить действующие правила Wi-Fi", 503)
    for plan in plans:
        # Record before the first change: a timeout may mean the daemon applied
        # a command but the response was lost, so rollback still reconciles it.
        live_applied.append(plan)
        with HostapdControl(plan["ifname"]) as control:
            _acl_delta(control, "ACCEPT", plan["beforeAccept"], plan["afterAccept"])
            _acl_delta(control, "DENY", plan["beforeDeny"], plan["afterDeny"])
    state_path = core.CONFIG / "devices-acl-state.json"
    originals.setdefault(state_path, _file_snapshot(state_path))
    core.write_json(state_path, next_state)


def _rollback_acls(plans):
    failed = False
    for plan in reversed(plans):
        try:
            with HostapdControl(plan["ifname"]) as control:
                _acl_delta(control, "ACCEPT", _acl_entries(control, "ACCEPT"), plan["beforeAccept"])
                _acl_delta(control, "DENY", _acl_entries(control, "DENY"), plan["beforeDeny"])
        except Error:
            failed = True
    return not failed


def update_device(mac, payload, current_ip=None, wifi=None):
    """Validate first, then persist and reconcile with one rollback boundary."""
    mac = mac_address(mac)
    with core.lock():
        before = policies()
        if mac not in before and len(before) >= MAX_DEVICES:
            raise Error("Можно настроить не более 256 устройств")
        previous = before.get(mac, {"name": "", "internetBlocked": False, "allowedWifi": list(ROLES)})
        policy = validate_update(mac, payload, previous)
        after = {**before, mac: policy}
        wifi_changed = policy["allowedWifi"] != previous["allowedWifi"]
        firewall_changed = policy["internetBlocked"] != previous["internetBlocked"]
        if not wifi_changed and not firewall_changed:
            save_policies(after)
            return {"ok": True, "device": {"mac": mac, **policy}}
        if wifi is None:
            from networking import read_packages, wifi_roles
            wifi = wifi_roles(read_packages()["wireless"])
        if wifi_changed and current_ip:
            current = next((row for row in collect_inventory(wifi, current_ip) if row["mac"] == mac and row["isCurrent"]), None)
            if current:
                fresh = [client for client in association_records(wifi, refresh=True) if client.get("mac", "").lower() == mac]
                current_roles = {client.get("wifiRole") for client in fresh}
                if not current_roles and set(policy["allowedWifi"]) != set(ROLES):
                    raise Error("Не удалось определить текущее подключение. Сначала подключитесь к другой сети", 409)
                if current_roles - set(policy["allowedWifi"]):
                    raise Error("Нельзя запретить Wi-Fi-сеть, через которую сейчас открыта панель", 409)
        originals = {policy_path(): _file_snapshot(policy_path())}
        plans, next_state = _acl_plan(wifi, after) if wifi_changed else ([], None)
        if plans:
            if command(["uci", "changes", "wireless"]).stdout.strip():
                raise Error("Сначала сохраните другие изменения Wi-Fi", 409)
            originals[WIRELESS_CONFIG] = _file_snapshot(WIRELESS_CONFIG)
        live_applied, firewall_applied = [], False
        try:
            if firewall_changed:
                apply_firewall(after)
                firewall_applied = True
            _apply_acl_plan(plans, next_state, originals, live_applied)
            save_policies(after)
        except (Error, OSError, ValueError) as exc:
            # Restore files before runtime ACLs so any daemon restart sees the
            # previous rules. Neither rollback nor normal apply reloads Wi-Fi.
            restored = True
            try:
                _restore_files(originals)
                if plans:
                    command(["uci", "revert", "wireless"], check=False)
            except (Error, OSError):
                restored = False
            restored = _rollback_acls(live_applied) and restored
            if firewall_applied:
                try:
                    apply_firewall(before)
                except Error:
                    restored = False
            if not restored:
                raise Error("Не удалось полностью восстановить правила. Проверьте доступ устройств", 503) from None
            if isinstance(exc, Error) and exc.status == 409:
                raise exc
            raise Error("Изменения не применены; прежние правила восстановлены", 503) from None
        (core.RUN / "device-associations.json").unlink(missing_ok=True)
        return {"ok": True, "device": {"mac": mac, **policy}}


def reconcile():
    """Kernel rules survive fw4 reload independently of the VPN controller."""
    apply_firewall()


if __name__ == "__main__":
    try:
        reconcile()
    except Error:
        raise SystemExit(1)
