#!/usr/bin/python3
"""VPN configuration/firewall helpers and legacy controller entry point."""
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import core
import pinned_ru
from core import CONFIG, RUN, Error, cloud, command, lock, read_json, settings, timestamp, write_json

MARK = "0x5445"
TABLE = "21577"
PRIORITY = "10066"
PRIVATE = "{ 0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, 172.16.0.0/12, 192.168.0.0/16, 224.0.0.0/4, 240.0.0.0/4 }"


def parent_death_signal(parent_pid):
    # procd in this release supervises the Python PID, not its child cgroup.
    # Linux must kill Xray even if Python is SIGKILLed or selected by the OOM killer.
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(1, signal.SIGKILL, 0, 0, 0) != 0 or os.getppid() != parent_pid:
        os._exit(127)


def nft_rules(interface, intercept=True, lease_seconds=None, portal=None, garden=None, garden_seconds=0, strict=False):
    if not __import__("re").fullmatch(r"[a-zA-Z0-9_.:-]{1,15}", interface):
        raise Error("Некорректный LAN-интерфейс")
    lan = json.dumps(interface)
    local_return = ('fib daddr type local tcp dport { 22, 80, 443 } return' if strict else f'ip daddr {PRIVATE} return')
    transport = f"meta mark set {MARK} tproxy ip to :12345 accept" if intercept else "drop"
    live_set = ""
    capture_lan = lan
    expired_dns = ""
    expired_transport = ""
    replies_guard = ""
    portal = portal or {}
    supported = portal.get("supported") is True
    captive = supported and portal.get("enabled") is True
    if captive:
        intercept = False
        transport = "drop"
    portal_sets, portal_nat, portal_dns, portal_http, garden_capture, garden_forward = "", "", "", "", "", ""
    if intercept and lease_seconds is not None:
        if (not isinstance(lease_seconds, (int, float)) or isinstance(lease_seconds, bool)
                or not 0 < lease_seconds <= 960):
            raise Error("Некорректный срок защиты VPN", 503)
        milliseconds = max(1, int(lease_seconds * 1000))
        live_set = (" set live_vpn { type ifname; flags timeout; elements = { " + lan
                    + " timeout " + str(milliseconds) + "ms }; }\n")
        capture_lan = "@live_vpn"
        expired_dns = f"  iifname {lan} meta nfproto ipv4 meta l4proto {{ tcp, udp }} th dport 53 drop\n"
        expired_transport = f"  iifname {lan} meta nfproto ipv4 meta l4proto {{ tcp, udp }} drop\n"
    if supported and (captive or (intercept and lease_seconds is not None)):
        live_return = "  iifname @live_vpn return\n" if intercept else ""
        dns_redirect = (f"  iifname {lan} meta nfproto ipv4 udp dport 53 redirect to :53\n"
                        f"  iifname {lan} meta nfproto ipv4 tcp dport 53 redirect to :53\n") if not strict else ""
        portal_nat = f""" chain portal_nat {{
  type nat hook prerouting priority -101; policy accept;
{live_return}{dns_redirect}  iifname {lan} fib daddr type local return
  iifname {lan} meta nfproto ipv4 tcp dport 80 redirect to :2080
 }}
"""
        # Only DNS redirected by our NAT chain is local during captivity. Paid
        # VPN DNS still uses Xray while the live lease set contains the bridge.
        if not strict:
            portal_dns = f"  iifname {lan} meta nfproto ipv4 ct status dnat fib daddr type local meta l4proto {{ tcp, udp }} th dport 53 return\n"
        else:
            # A local portal may remain available without forwarding client
            # DNS through the router's ordinary WAN resolver.
            portal_http = f"  iifname {lan} meta nfproto ipv4 ct status dnat fib daddr type local tcp dport 2080 return\n"
    if captive and not strict:
        import ipaddress
        addresses = []
        for raw in (garden or [])[:32]:
            try:
                address = ipaddress.IPv4Address(raw)
                if not address.is_global or address.is_multicast:
                    raise ValueError()
            except (ValueError, TypeError):
                raise Error("Некорректный адрес сайта продления", 503) from None
            addresses.append(str(address))
        if addresses and (not isinstance(garden_seconds, (int, float)) or isinstance(garden_seconds, bool)
                          or not 0 < garden_seconds <= 900):
            raise Error("Некорректный срок доступа к сайту продления", 503)
        elements = (" elements = { " + ", ".join(value + " timeout " + str(max(1, int(garden_seconds * 1000))) + "ms" for value in sorted(set(addresses))) + " };") if addresses else ""
        portal_sets = " set portal_web_v4 { type ipv4_addr; flags timeout;" + elements + " }\n"
        garden_capture = f"  iifname {lan} ip daddr @portal_web_v4 tcp dport 443 return\n"
        garden_forward = garden_capture
    dns_capture = f"  iifname {capture_lan} meta nfproto ipv4 meta l4proto {{ tcp, udp }} th dport 53 {transport}\n"
    if portal_dns and intercept:
        # Conntrack retains a captive DNS DNAT binding after renewal. Capture
        # live VPN DNS first, including those old bindings, so only an expired
        # lease may use the local resolver. Xray routes port 53 to dns-out.
        portal_dns = dns_capture + portal_dns
        dns_capture = ""
    if not intercept or lease_seconds is not None:
        active_replies = "  oifname @live_vpn return\n" if intercept else ""
        # Xray's transparent responses are locally generated OUTPUT packets,
        # so the forwarding guard alone cannot cut an existing download.
        replies_guard = f""" chain lease_replies {{
  type filter hook output priority -151; policy accept;
{active_replies}  oifname {lan} fib saddr type local return
  oifname {lan} meta nfproto {{ ipv4, ipv6 }} counter drop
 }}
"""
    # Linux executes the shared NAT hook at -100, regardless of the nft NAT
    # chain's relative lookup priority. Capture must follow actual DNAT: doing
    # TPROXY first assigns Xray's socket even after a portal redirect, and an
    # unpaid drop first would prevent HTTP/DNS from ever reaching the portal.
    # Device restrictions still run earlier at -152.
    return f"""table inet teavpn {{
{live_set}{portal_sets}\
{portal_nat}\
 chain capture {{
  type filter hook prerouting priority -99; policy accept;
  iifname {lan} meta nfproto ipv6 meta l4proto {{ tcp, udp }} th dport 53 drop
{portal_dns}\
{portal_http}\
{dns_capture}\
{expired_dns}\
  iifname {lan} meta nfproto ipv4 {local_return}
{garden_capture}\
  iifname {capture_lan} meta nfproto ipv4 meta l4proto {{ tcp, udp }} {transport}
{expired_transport}\
 }}
 chain guard {{
  type filter hook forward priority -10; policy accept;
  iifname {lan} meta nfproto ipv6 counter drop
  iifname {lan} meta nfproto ipv4 {local_return}
{garden_forward}\
  iifname {lan} counter drop
 }}
{replies_guard}\
}}
"""


def firewall(enabled, intercept=True, lease_until=None, portal=None):
    import pinned_ru
    if not enabled and pinned_ru.enrolled():
        enabled, intercept, lease_until = True, False, None
    with lock("firewall"):
        active = _firewall(enabled, intercept, lease_until, portal)
        # Explicit API/hotplug guards also update this receipt. A transient
        # worker must not trust its earlier cached mode after an external write.
        write_json(RUN / "firewall-state.json", {"generation": core.uuid.uuid4().hex,
                   "enabled": bool(enabled), "intercept": bool(active),
                   "leaseUntil": lease_until if active else None})
        return active


def strict_preflight(root=Path('/')):
    release = (root/'etc/openwrt_release').read_text()
    if not __import__('re').search(r"DISTRIB_RELEASE=['\"]25\.12\.6['\"]", release):
        raise Error('Эта сборка OpenWrt не проверена для строгого режима', 503)
    version = command(['xray', 'version']).stdout
    if not __import__('re').search(r'Xray 26\.10\.(21|31)-teavpn-persistent-fakedns-v1\b', version):
        raise Error('Эта версия Xray не проверена для строгого режима', 503)
    try:
        binary = root/'usr/bin/xray'
        metadata = json.loads((root/'usr/share/teavpn/strict-core.json').read_text())
        binary_digest = hashlib.sha256()
        with binary.open('rb') as stream:
            for chunk in iter(lambda: stream.read(262144), b''):
                binary_digest.update(chunk)
        if (binary.is_symlink() or metadata.get('sha256') != pinned_ru.CORE_SHA256
                or binary_digest.hexdigest() != pinned_ru.CORE_SHA256):
            raise ValueError()
    except (OSError, ValueError):
        raise Error('Ядро строгого режима не совпадает с проверенной сборкой', 503) from None
    ruleset = json.loads(command(['nft', '-j', 'list', 'ruleset']).stdout)
    if any('flowtable' in entry for entry in ruleset.get('nftables', [])):
        raise Error('Строгий режим требует предварительного отключения flow offload на тестовом роутере', 503)


def _firewall(enabled, intercept=True, lease_until=None, portal=None):
    exists = command(["nft", "list", "table", "inet", "teavpn"], check=False).returncode == 0
    if not enabled:
        if exists:
            command(["nft", "delete", "table", "inet", "teavpn"])
        command(["ip", "rule", "del", "priority", PRIORITY, "fwmark", MARK + "/0xffff", "lookup", TABLE], check=False)
        command(["ip", "route", "flush", "table", TABLE], check=False)
        return False
    remaining = None
    if intercept and lease_until is not None:
        remaining = lease_until - time.time()
        if remaining <= 0:
            intercept = False
            remaining = None
    import portal as subscription_portal
    descriptor = subscription_portal.intent() if portal is None else dict(portal)
    interface = core.vpn_device()
    descriptor["supported"] = interface != core.lan_device()
    if descriptor.get("enabled") and descriptor["supported"]:
        intercept, remaining = False, None
    addresses = subscription_portal.garden_ipv4() if descriptor.get("enabled") and descriptor["supported"] else []
    garden_seconds = subscription_portal.garden_timeout() if addresses else 0
    if garden_seconds <= 0:
        addresses = []
    import pinned_ru
    strict = pinned_ru.enrolled()
    rules = nft_rules(interface, intercept, remaining, descriptor, addresses, garden_seconds, strict=strict)
    prefix = "delete table inet teavpn\n" if exists else ""
    # nft applies an entire batch atomically; never flush fw4 or unrelated rules.
    command(["nft", "-c", "-f", "-"], data=prefix + rules)
    command(["nft", "-f", "-"], data=prefix + rules)
    if intercept:
        command(["ip", "route", "replace", "local", "0.0.0.0/0", "dev", "lo", "table", TABLE])
        present = command(["ip", "-j", "rule", "show"]).stdout
        if not any(str(rule.get("priority")) == PRIORITY and str(rule.get("table")) == TABLE
                   and rule.get("fwmark") in (MARK, int(MARK, 16)) for rule in json.loads(present)):
            command(["ip", "rule", "add", "priority", PRIORITY, "fwmark", MARK + "/0xffff", "lookup", TABLE])
    return bool(intercept)


def forwarding_ready(interface=None):
    """Observe the kernel path used by Wi-Fi clients, independently of SOCKS.

    False means missing routing state; None means observation failed. Neither
    result renews a lease or authorizes direct WAN forwarding.
    """
    try:
        interface = interface or core.vpn_device()
        values = []
        for args in (["nft", "-j", "list", "table", "inet", "teavpn"],
                     ["ip", "-j", "route", "show", "table", TABLE],
                     ["ip", "-j", "rule", "show"]):
            response = command(args, check=False)
            if response.returncode:
                missing = any(message in response.stderr for message in ("No such file", "does not exist"))
                return False if missing else None
            values.append(json.loads(response.stdout))
        nft, routes, rules = values
        live = False
        captures = 0
        chains = set()
        for entry in nft["nftables"]:
            definition = entry.get("set", {})
            if definition.get("name") == "live_vpn":
                for item in definition.get("elem", []):
                    element = item.get("elem", {}) if isinstance(item, dict) else {}
                    if element.get("val") == interface and element.get("expires", 0) > 0:
                        live = True
            if "chain" in entry:
                chains.add(entry["chain"]["name"])
            rule = entry.get("rule", {})
            if rule.get("chain") == "capture" and any(
                    expression.get("tproxy", {}).get("port") == 12345 for expression in rule.get("expr", [])):
                captures += 1
        local_route = any(row.get("type") == "local" and row.get("dst") == "default"
                          and row.get("dev") == "lo" for row in routes)
        policy = any(str(row.get("priority")) == PRIORITY and str(row.get("table")) == TABLE
                     and int(str(row.get("fwmark", "0")), 0) == int(MARK, 16) for row in rules)
        return live and captures >= 2 and {"capture", "guard", "lease_replies"} <= chains and local_route and policy
    except (Error, OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def poll_cloud():
    """Use short-lived config leases; a cached paid label never extends access."""
    now = time.time()
    with lock():
        device = read_json(CONFIG / "device.json", {})
    if device.get("device_code"):
        if device.get("expires_at", 0) <= now:
            return "Код подключения истёк. Получите новый код."
        poll = read_json(RUN / "pair-poll.json", {})
        if poll.get("device_code") == device["device_code"] and poll.get("next_poll", 0) > now:
            return None
        try:
            write_json(RUN / "pair-poll.json", {"device_code": device["device_code"], "next_poll": now + 5})
            response = cloud("/pair/token", {"device_code": device["device_code"]})
            with lock():
                if read_json(CONFIG / "device.json", {}).get("device_code") != device["device_code"]:
                    return None
                if response.get("status") == "approved" and isinstance(response.get("access_token"), str):
                    write_json(CONFIG / "device.json", {"access_token": response["access_token"], "id": response["device_id"]})
        except Error as exc:
            return str(exc)
        return None
    if not device.get("access_token"):
        return None
    cached = read_json(RUN / "cloud.json", {})
    config = settings()
    if cached.get("refresh_at", 0) > now and (not config["enabled"] or cached.get("config_country") == config["country"]):
        return cached.get("error")
    try:
        state = cloud("/state", token=device["access_token"])
        state.pop("access_rejected", None)
        if not isinstance(state.get("countries"), list) or not isinstance(state.get("subscription"), dict):
            raise Error("Некорректный ответ TeaVPN", 503)
        subscription = state["subscription"]
        paid = subscription.get("status") == "active" and not (subscription.get("expires_at") and timestamp(subscription["expires_at"]) <= now)
        state["refresh_at"] = now + (300 if paid else 30)
        if paid and subscription.get("expires_at"):
            state["refresh_at"] = min(state["refresh_at"], timestamp(subscription["expires_at"]))
        with lock():
            if read_json(CONFIG / "device.json", {}).get("access_token") != device["access_token"]:
                return None
            config = settings()
            countries = [c.get("code") for c in state["countries"]]
            # Health filtering can temporarily remove every country. It must
            # never erase or replace the owner's saved selection.
            if config["country"] is None and countries:
                config["country"] = countries[0]
                write_json(CONFIG / "settings.json", config)
            if paid and config["enabled"] and config["country"] not in countries:
                state["error"] = "Выбранная страна VPN временно недоступна. Повторяем подключение."
                state["refresh_at"] = now + 30
            if state["subscription"].get("status") != "active":
                (RUN / "lease.json").unlink(missing_ok=True)
            write_json(RUN / "cloud.json", state)
        if state.get("error"):
            return state["error"]
        if config["enabled"] and config["country"] and state["subscription"].get("status") == "active":
            import pinned_ru
            lease = cloud("/config?country=" + config["country"] + '&router_version=' + pinned_ru.VERSION + '&capabilities='
                          + ','.join([*pinned_ru.CAPABILITIES, 'ru-foreign-fallback-v1']), token=device["access_token"])
            if pinned_ru.enrolled():
                try:
                    policy = pinned_ru.public_status()
                    report = {key: policy.get(key) for key in ('received_policy_version', 'applied_policy_version',
                              'policy_application_status', 'old_connections_reset_at')}
                    cloud('/policy-status', report, token=device['access_token'])
                except core.Error:
                    pass  # Reporting cannot remove the last trusted route.
            core.xray_config(lease, config["bypass_domains"])
            with lock():
                if read_json(CONFIG / "device.json", {}).get("access_token") != device["access_token"]:
                    return None
                write_json(RUN / "lease.json", lease)
                state["config_country"] = config["country"]
                write_json(RUN / "cloud.json", state)
        return None
    except Error as exc:
        # Authentication/entitlement rejection invalidates an existing lease immediately.
        with lock():
            if read_json(CONFIG / "device.json", {}).get("access_token") != device["access_token"]:
                return None
            if exc.status in (401, 403):
                (RUN / "lease.json").unlink(missing_ok=True)
                cached["access_rejected"] = "revoked" if exc.status == 401 else "denied"
            cached["refresh_at"] = now + 30
            cached["error"] = str(exc)
            write_json(RUN / "cloud.json", cached)
        return str(exc)


class Engine:
    def __init__(self):
        self.process = None
        self.fingerprint = None
        self.firewall_mode = None
        self.probe_at = 0
        self.retry_at = 0
        self.error = None

    def stop_xray(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=3)
        self.process = None
        self.fingerprint = None

    def protect(self, enabled, intercept=False):
        # A live migration must replace an old br-lan guard even if the desired
        # enabled/intercept state has not changed.
        mode = (enabled, intercept, core.vpn_device() if enabled else None)
        exists = command(["nft", "list", "table", "inet", "teavpn"], check=False).returncode == 0
        if self.firewall_mode != mode or exists != enabled:
            firewall(enabled, intercept)
            self.firewall_mode = mode

    def reconcile(self):
        # Serialize with API enable/disable so a stale disabled snapshot cannot
        # remove a guard that an enable request has just installed.
        with lock():
            self._reconcile()

    def _reconcile(self):
        config = settings()
        if not config["enabled"]:
            self.stop_xray()
            guarded = core.vpn_guard_enabled(config)
            self.protect(guarded)
            write_json(RUN / "status.json", {"connected": False, "checked_at": time.time(),
                                             "error": self.error or ("Сеть VPN защищена: подключите подписку и включите VPN. Обычный интернет доступен в tea_5 и tea_2.4." if guarded else None)})
            return
        # Block direct forwarding before any network request, config validation or restart.
        if self.firewall_mode is None:
            self.protect(True, False)
        lease = read_json(RUN / "lease.json", {})
        if lease.get("country") != config["country"] or timestamp(lease.get("valid_until")) <= time.time():
            self.stop_xray()
            self.protect(True, False)
            write_json(RUN / "status.json", {"connected": False, "checked_at": time.time(),
                                              "error": self.error or "VPN недоступен. Подключитесь к обычной сети Wi-Fi или выключите VPN для прямого доступа."})
            return
        rendered = core.xray_config(lease, config["bypass_domains"])
        fingerprint = hashlib.sha256(json.dumps(rendered, sort_keys=True).encode()).hexdigest()
        if self.process and self.process.poll() is not None:
            self.stop_xray()
            self.protect(True, False)
            self.retry_at = time.time() + 5
            write_json(RUN / "status.json", {"connected": False, "checked_at": time.time(), "error": "Служба VPN перезапускается"})
        if self.fingerprint != fingerprint and time.time() >= self.retry_at:
            self.protect(True, False)
            write_json(RUN / "xray.json", rendered)
            # Validation constructs another Xray runtime. On 256 MB routers,
            # stop the old process under the guard before allocating that one.
            self.stop_xray()
            try:
                command(["xray", "run", "-test", "-config", str(RUN / "xray.json")], timeout=15)
            except Error:
                # A rejected config keeps the guard and no stale fingerprint;
                # retry without repeatedly allocating a validator every loop.
                self.retry_at = time.time() + 5
                raise
            parent_pid = os.getpid()
            self.process = subprocess.Popen(["xray", "run", "-config", str(RUN / "xray.json")],
                                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                            preexec_fn=lambda: parent_death_signal(parent_pid),
                                            env={**os.environ, "XRAY_LOCATION_ASSET": "/usr/share/xray"})
            self.fingerprint = fingerprint
            self.probe_at = 0
            self.protect(True, True)
        if self.process and self.process.poll() is None:
            self.protect(True, True)
            if time.time() >= self.probe_at:
                probe = command(["curl", "--disable", "--silent", "--output", "/dev/null", "--write-out", "%{http_code}",
                                 "--proxy", "socks5h://127.0.0.1:10808", "--max-time", "6", "--connect-timeout", "4",
                                 "--proto", "=https", core.defaults()["probe_url"]], timeout=8, check=False)
                connected = probe.returncode == 0 and probe.stdout.strip() == "204"
                write_json(RUN / "status.json", {"connected": connected, "checked_at": time.time(),
                                                  "error": None if connected else "Нет подтверждённого соединения через VPN"})
                self.probe_at = time.time() + 20


def main():
    core.private_dir(RUN)
    if "--firewall" in sys.argv:
        # fw4 invokes this bounded helper, never another resident controller.
        with lock():
            config = settings()
            lease = read_json(RUN / "lease.json", {})
            deadline = timestamp(lease.get("valid_until"))
            active = bool(config["enabled"] and lease.get("country") == config["country"]
                          and deadline > time.time())
            firewall(core.vpn_guard_enabled(config), intercept=active,
                     lease_until=deadline if active else None)
        return
    # Old operator commands remain compatible without bringing back a second
    # Python daemon or spawning an Xray child outside its own procd service.
    command(["/etc/init.d/teavpn", "start"])


if __name__ == "__main__":
    main()
