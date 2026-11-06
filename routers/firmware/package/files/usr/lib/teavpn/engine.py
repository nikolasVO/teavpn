#!/usr/bin/python3
"""procd-supervised Xray controller; desired state and live health stay distinct."""
import hashlib
import json
import os
import signal
import subprocess
import sys
import time

import core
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


def nft_rules(interface, intercept=True):
    if not __import__("re").fullmatch(r"[a-zA-Z0-9_.:-]{1,15}", interface):
        raise Error("Некорректный LAN-интерфейс")
    lan = json.dumps(interface)
    transport = f"meta mark set {MARK} tproxy ip to :12345 accept" if intercept else "drop"
    return f"""table inet teavpn {{
 chain capture {{
  type filter hook prerouting priority -151; policy accept;
  iifname {lan} meta nfproto ipv6 meta l4proto {{ tcp, udp }} th dport 53 drop
  iifname {lan} meta nfproto ipv4 meta l4proto {{ tcp, udp }} th dport 53 {transport}
  iifname {lan} meta nfproto ipv4 ip daddr {PRIVATE} return
  iifname {lan} meta nfproto ipv4 meta l4proto {{ tcp, udp }} {transport}
 }}
 chain guard {{
  type filter hook forward priority -10; policy accept;
  iifname {lan} meta nfproto ipv6 counter drop
  iifname {lan} meta nfproto ipv4 ip daddr {PRIVATE} return
  iifname {lan} counter drop
 }}
}}
"""


def firewall(enabled, intercept=True):
    with lock("firewall"):
        return _firewall(enabled, intercept)


def _firewall(enabled, intercept=True):
    exists = command(["nft", "list", "table", "inet", "teavpn"], check=False).returncode == 0
    if not enabled:
        if exists:
            command(["nft", "delete", "table", "inet", "teavpn"])
        command(["ip", "rule", "del", "priority", PRIORITY, "fwmark", MARK + "/0xffff", "lookup", TABLE], check=False)
        command(["ip", "route", "flush", "table", TABLE], check=False)
        return
    rules = nft_rules(core.lan_device(), intercept)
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
        state["refresh_at"] = now + 300
        if not isinstance(state.get("countries"), list) or not isinstance(state.get("subscription"), dict):
            raise Error("Некорректный ответ TeaVPN", 503)
        with lock():
            if read_json(CONFIG / "device.json", {}).get("access_token") != device["access_token"]:
                return None
            config = settings()
            countries = [c.get("code") for c in state["countries"]]
            if config["country"] not in countries:
                config["country"] = countries[0] if countries else None
                write_json(CONFIG / "settings.json", config)
            if state["subscription"].get("status") != "active":
                (RUN / "lease.json").unlink(missing_ok=True)
            write_json(RUN / "cloud.json", state)
        if config["enabled"] and config["country"] and state["subscription"].get("status") == "active":
            lease = cloud("/config?country=" + config["country"], token=device["access_token"])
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
        mode = (enabled, intercept)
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
            self.protect(False)
            write_json(RUN / "status.json", {"connected": False, "checked_at": time.time(), "error": self.error})
            return
        # Block direct forwarding before any network request, config validation or restart.
        if self.firewall_mode is None:
            self.protect(True, False)
        lease = read_json(RUN / "lease.json", {})
        if lease.get("country") != config["country"] or timestamp(lease.get("valid_until")) <= time.time():
            self.stop_xray()
            self.protect(True, False)
            write_json(RUN / "status.json", {"connected": False, "checked_at": time.time(),
                                              "error": self.error or "VPN недоступен. Доступ в интернет защищён от обхода VPN; выключите VPN для прямого подключения."})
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
            command(["xray", "run", "-test", "-config", str(RUN / "xray.json")], timeout=15)
            self.stop_xray()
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
        # Separate lock: the daemon holds 'engine' for its entire lifetime.
        # TPROXY + forward guard is safe even while the listener is restarting.
        with lock():
            firewall(settings()["enabled"], intercept=True)
        return
    with lock("engine"):
        running = [True]
        signal.signal(signal.SIGTERM, lambda *_: running.__setitem__(0, False))
        signal.signal(signal.SIGINT, lambda *_: running.__setitem__(0, False))
        engine = Engine()
        try:
            while running[0]:
                try:
                    # Install startup kill switch before contacting the cloud.
                    engine.reconcile()
                    engine.error = poll_cloud()
                    engine.reconcile()
                except Error as exc:
                    engine.error = str(exc)
                    write_json(RUN / "status.json", {"connected": False, "checked_at": time.time(), "error": str(exc)})
                time.sleep(2)
        finally:
            with lock():
                engine.stop_xray()
                # Desired enabled state retains its guard across restart or a crash.
                firewall(settings()["enabled"], intercept=False)


if __name__ == "__main__":
    main()
