#!/usr/bin/python3
"""Outbound fleet agent with typed jobs and separately authorized service sessions.

Management enrollment is separate from a customer's VPN subscription. Secrets
stay in a root-only file and are never returned by status or diagnostics.
"""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import ssl
import stat
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import core

BOARD = "xiaomi,mi-router-ax3000t"
MODEL = "xiaomi-rd23"
ACTIONS = ("diagnostics", "refresh", "vpn_enable", "vpn_disable", "set_country", "reboot", "bypass_add", "bypass_remove", "lan_vpn_enable", "lan_vpn_disable")
OWNER_ACTIONS = ("vpn_enable", "vpn_disable", "bypass_add", "bypass_remove", "set_country", "lan_vpn_enable", "lan_vpn_disable")
CAPABILITIES = (*ACTIONS, "owner_control_v1", "owner_country_v1", "owner_networks_v1")
MAX_REPLY = 131072
OTA_UPDATER = Path("/usr/libexec/teavpn-ota/updater.py")
OTA_LAUNCH = Path("/usr/libexec/teavpn-ota/launch")
OTA_KEYS = Path("/etc/teavpn/ota-keys")
OTA_CAPABILITY = "runtime_update_v1"


class FleetError(Exception):
    """Public fixed code, without HTTP response bodies, secrets or raw logs."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def endpoint():
    parsed = urllib.parse.urlsplit(core.defaults().get("website_url", ""))
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise FleetError("invalid_management_origin")
    return urllib.parse.urlunsplit(("https", parsed.netloc, "/api/router/fleet/v1/agent", "", ""))


def cloud(path, body, token=None, method="POST"):
    allowed = r"/(?:enroll|heartbeat|revoke|jobs/claim|jobs/[a-zA-Z0-9_-]{1,96}/result|ota/report|support/claim|support/commands/[a-zA-Z0-9_-]{1,96}/result)"
    if not (method == "POST" and re.fullmatch(allowed, path) or method == "GET" and path == "/ota/offer"):
        raise FleetError("invalid_management_endpoint")
    headers = {"Content-Type": "application/json", "Accept": "application/json",
               "User-Agent": "TeaVPN-Fleet-Agent/1"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = json.dumps(body, separators=(",", ":")).encode() if method == "POST" else None
    if data is not None and len(data) > 32768:
        raise FleetError("management_request_too_large")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(),
                                        urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    try:
        request = urllib.request.Request(endpoint() + path, data=data, headers=headers, method=method)
        with opener.open(request, timeout=10) as response:
            raw = response.read(MAX_REPLY + 1)
            if len(raw) > MAX_REPLY:
                raise FleetError("management_reply_too_large")
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise FleetError("invalid_management_reply")
            return value
    except urllib.error.HTTPError as exc:
        raise FleetError("management_http_" + str(exc.code)) from None
    except (OSError, ValueError, urllib.error.URLError):
        raise FleetError("management_unavailable") from None


def credentials():
    path = core.CONFIG / "fleet.json"
    if not path.exists():
        return None
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid()
            or path.parent.is_symlink() or path.parent.stat().st_mode & 0o077):
        raise FleetError("management_credentials_not_private")
    data = core.read_json(path, {})
    if (not isinstance(data, dict) or data.get("version") != 1
            or not all(isinstance(data.get(key), str) and 1 <= len(data[key]) <= 256
                       for key in ("agent_id", "router_id", "agent_token"))):
        raise FleetError("invalid_management_credentials")
    return data


def read_text(path, default=""):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return default


def identity():
    board = core.ubus("system", "board")
    if board.get("board_name") != BOARD or board.get("rootfs_type") != "squashfs":
        raise FleetError("unsupported_managed_board")
    value = {"model": MODEL, "board_name": BOARD, "platform": "openwrt",
             "name": "TeaVPN RD23", "firmware_version": str(core.defaults().get("version", "unknown"))[:80]}
    mac = read_text("/sys/class/net/br-lan/address").lower()
    if re.fullmatch(r"[0-9a-f]{2}(?::[0-9a-f]{2}){5}", mac):
        value["mac"] = mac
    serial = read_text("/proc/device-tree/serial-number").strip("\x00")
    if re.fullmatch(r"[a-zA-Z0-9_./-]{1,96}", serial):
        value["serial"] = serial
    return value


def boot_id():
    value = read_text("/proc/sys/kernel/random/boot_id")
    try:
        return str(uuid.UUID(value))
    except (ValueError, AttributeError):
        raise FleetError("boot_identity_unavailable") from None


def telemetry():
    # Pair identity and settings must be one snapshot: a concurrent local
    # unpair/re-pair cannot attribute the former owner's domains to a new owner.
    # Read atomically replaced snapshots without waiting for a stuck VPN worker.
    # Recheck pair identity before publishing any owner-specific information.
    state = core.local_vpn_state()
    device = core.read_json(core.CONFIG / "device.json", {})
    from networking import network_status
    try:
        networks = network_status()
    except core.Error:
        networks = None  # Network introspection must not break VPN controls.
    if device != core.read_json(core.CONFIG / "device.json", {}):
        device = {}
        state["bypassDomains"] = []
    wan = core.ubus("network.interface.wan", "status", check=False)
    memory = dict(line.split(":", 1) for line in read_text("/proc/meminfo").splitlines() if ":" in line)
    ownership = {"owner_device_id": device["id"]} if device.get("id") and device.get("access_token") else {}
    return {**ownership, "bypass_domains": list(state["bypassDomains"]), "networks": networks,
            "vpn": {"enabled": state["enabled"], "connected": state["connected"],
                     "country": state.get("selectedCountry")},
            "uptime_seconds": max(0, int(float(read_text("/proc/uptime", "0").split()[0]))),
            "internet_online": bool(wan.get("up") and wan.get("ipv4-address")),
            "load_average_1m": max(0, float(read_text("/proc/loadavg", "0").split()[0])),
            "mem_available_kb": max(0, int(memory.get("MemAvailable", "0 kB").split()[0]))}


def diagnostics():
    from service_console import diagnostic_text
    info, state = identity(), telemetry()
    return {key: value for key, value in {
        **info, "uptime_seconds": state["uptime_seconds"], "internet_online": state["internet_online"],
        "vpn_enabled": state["vpn"]["enabled"], "vpn_connected": state["vpn"]["connected"],
        "country": state["vpn"]["country"], "boot_id": boot_id(),
        "bypass_domains": state["bypass_domains"], "owner_device_id": state.get("owner_device_id"),
        "networks": state["networks"],
        "diagnostic_text": diagnostic_text(),
        "mem_available_kb": state["mem_available_kb"], "load_average_1m": state["load_average_1m"],
    }.items() if key not in ("name", "platform") and value is not None}


def public_status():
    value = credentials()
    runtime = core.read_json(core.RUN / "fleet-status.json", {})
    return {"enrolled": bool(value), "enabled": bool(value and not value.get("disabled")),
            "identity": identity(),
            "independent_management": independent_available(),
            "agent_id": value.get("agent_id") if value else None,
            "router_id": value.get("router_id") if value else None,
            "last_contact_at": runtime.get("last_contact_at"), "error_code": runtime.get("error_code"),
            "capabilities": capabilities()}


def ota_available():
    """An old image must not advertise an updater it cannot actually execute."""
    try:
        return (OTA_UPDATER.is_file() and not OTA_UPDATER.is_symlink()
                and not OTA_UPDATER.stat().st_mode & 0o022
                and OTA_LAUNCH.is_file() and not OTA_LAUNCH.is_symlink()
                and not OTA_LAUNCH.stat().st_mode & 0o022
                and OTA_KEYS.is_dir() and not OTA_KEYS.is_symlink()
                and any(path.is_file() and not path.is_symlink() for path in OTA_KEYS.glob("*.pub")))
    except OSError:
        return False


def independent_available():
    return (Path('/usr/lib/teavpn/fleet-controller.uc').is_file()
            and Path('/usr/lib/teavpn/service_console.py').is_file()
            and 'fleet-controller.uc' in read_text('/etc/init.d/teavpn-fleet'))


def capabilities():
    return [*CAPABILITIES, *([OTA_CAPABILITY] if ota_available() else []),
            *(['service_console_v1'] if independent_available() else [])]


def validate_update_policy(value):
    if not isinstance(value, dict) or set(value) != {"mode", "channel", "window_start", "window_end"}:
        raise FleetError("invalid_update_policy")
    mode, channel = value["mode"], value["channel"]
    start, end = value["window_start"], value["window_end"]
    if (mode not in ("automatic", "notify", "manual") or channel not in ("pilot", "stable")
            or type(start) is not int or type(end) is not int or not 0 <= start <= 23 or not 0 <= end <= 23):
        raise FleetError("invalid_update_policy")
    return {"mode": mode, "channel": channel, "window_start": start, "window_end": end}


def update_policy():
    default = {"mode": "automatic", "channel": "stable", "window_start": 3, "window_end": 5}
    return validate_update_policy(core.read_json(core.CONFIG / "updates.json", default))


def update_window(policy):
    start, end, hour = policy["window_start"], policy["window_end"], time.localtime().tm_hour
    return start == end or (start <= hour < end if start < end else hour >= start or hour < end)


def ota_cycle(registration, manual=False, expected_release=None):
    """Only dispatch a fixed trusted installer; no shell or network image URL.

    The detached one-shot installer waits for this transient fleet worker to
    finish, owns its durable lock, and recovers independently at next boot.
    Both the automatic cycle and local API hold fleet-enrollment while calling.
    """
    if manual and (not isinstance(expected_release, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", expected_release)):
        raise FleetError("invalid_update_release")
    if not ota_available():
        if manual:
            raise FleetError("update_unavailable")
        return {"scheduled": False, "reason": "updater_unavailable"}
    current = credentials()
    if (not current or current.get("disabled") or not isinstance(registration, dict)
            or current.get("agent_token") != registration.get("agent_token")):
        if manual:
            raise FleetError("update_management_unavailable")
        return {"scheduled": False, "reason": "management_disabled"}
    state = core.read_json(core.CONFIG / "ota/state.json", {})
    if isinstance(state, dict) and all(isinstance(state.get(key), str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", state[key])
                                       for key in ("campaign_id", "release_id")):
        names = {"downloading", "verified", "installing", "awaiting_health", "healthy", "rolled_back", "failed", "deferred"}
        if state.get("state") in names:
            report = {key: state[key] for key in ("campaign_id", "release_id", "state")}
            error = state.get("error_code")
            if isinstance(error, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", error):
                report["error_code"] = error
            sequence = state.get("installed_sequence")
            if type(sequence) is int and 0 <= sequence <= 2147483647:
                report["installed_sequence"] = sequence
            if core.read_json(core.RUN / "ota-report.json", {}) != report:
                try:
                    cloud("/ota/report", report, registration["agent_token"])
                except FleetError as exc:
                    # A retired assignment may reject its delayed receipt. It
                    # must not block fetching the next authorized release.
                    if str(exc) not in ("management_http_404", "management_http_409"):
                        raise
                core.write_json(core.RUN / "ota-report.json", report)
    offered = cloud("/ota/offer", None, registration["agent_token"], method="GET").get("offer")
    if offered is None:
        (core.RUN / "ota-offer.json").unlink(missing_ok=True)
        if manual:
            raise FleetError("update_offer_unavailable")
        return {"scheduled": False, "reason": "no_offer"}
    if not isinstance(offered, dict) or any(not isinstance(offered.get(key), str) or
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", offered[key])
            for key in ("campaign_id", "release_id")) or offered.get("channel") not in ("pilot", "stable"):
        raise FleetError("invalid_update_offer")
    core.write_json(core.RUN / "ota-offer.json", {key: offered.get(key) for key in ("release_id", "campaign_id", "channel")})
    if manual and offered["release_id"] != expected_release:
        raise FleetError("update_offer_changed")
    policy = update_policy()
    result = {"scheduled": False, "release_id": offered["release_id"]}
    if policy["channel"] != offered["channel"]:
        if manual:
            raise FleetError("update_channel_mismatch")
        return {**result, "reason": "channel_mismatch"}
    if not manual and (policy["mode"] != "automatic" or not update_window(policy)):
        return {**result, "reason": "policy_deferred"}
    if isinstance(state, dict) and state.get("release_id") == offered["release_id"]:
        if state.get("state") in ("healthy", "failed", "rolled_back"):
            return {**result, "reason": "already_installed" if state["state"] == "healthy" else "quarantined"}
        retry = state.get("next_attempt_at", 0)
        if isinstance(retry, (float, int)) and retry > time.time():
            return {**result, "reason": "retry_scheduled"}
    dispatched = core.read_json(core.RUN / "ota-dispatch.json", {})
    pid = dispatched.get("pid") if isinstance(dispatched, dict) else None
    if type(pid) is int and pid > 1:
        # PID reuse is harmless: only an actual fixed installer suppresses work.
        command = read_text(Path("/proc") / str(pid) / "cmdline").split("\x00")
        if str(OTA_LAUNCH) in command:
            return {**result, "reason": "already_running"}
    current = credentials()
    if not current or current.get("disabled") or current.get("agent_token") != registration["agent_token"]:
        if manual:
            raise FleetError("update_management_unavailable")
        return {**result, "reason": "management_disabled"}
    try:
        child = subprocess.Popen(["/bin/ash", str(OTA_LAUNCH), "--release", offered["release_id"],
                                  "--campaign", offered["campaign_id"]], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True, close_fds=True)
    except OSError:
        raise FleetError("update_launch_failed") from None
    core.write_json(core.RUN / "ota-dispatch.json", {"pid": child.pid, "release_id": offered["release_id"]})
    return {"scheduled": True, "release_id": offered["release_id"]}


def enroll(code):
    with core.lock("fleet-enrollment"):
        return _enroll(code)


def _enroll(code):
    if credentials():
        raise FleetError("management_already_enrolled")
    if not isinstance(code, str) or not 8 <= len(code.strip()) <= 128:
        raise FleetError("invalid_enrollment_code")
    response = cloud("/enroll", {"enrollment_code": code.strip(), "kind": "router", "identity": identity()})
    if not all(isinstance(response.get(key), str) and 1 <= len(response[key]) <= 256
               for key in ("agent_id", "router_id", "agent_token")):
        raise FleetError("invalid_enrollment_response")
    value = {key: response[key] for key in ("agent_id", "router_id", "agent_token")}
    value.update(version=1, disabled=False)
    core.write_json(core.CONFIG / "fleet.json", value)
    return public_status()


def disable():
    with core.lock("fleet-enrollment"):
        return _disable()


def _disable():
    value = credentials()
    if value:
        # Stop accepting commands even when the WAN cannot acknowledge revocation.
        value["disabled"] = True
        core.write_json(core.CONFIG / "fleet.json", value)
        try:
            cloud("/revoke", {}, value["agent_token"])
        except FleetError as exc:
            # An already revoked/expired credential cannot acknowledge its own
            # revocation. It is safe to forget only these terminal auth replies.
            if str(exc) not in ("management_http_401", "management_http_410"):
                return {"enabled": False, "revocation_pending": True}
        (core.CONFIG / "fleet.json").unlink(missing_ok=True)
    return {"enabled": False, "revocation_pending": False}


def validate_job(job, registration):
    if (not isinstance(job, dict) or not isinstance(job.get("id"), str)
            or not re.fullmatch(r"[a-zA-Z0-9_-]{1,96}", job["id"])
            or job.get("router_id") != registration["router_id"]
            or job.get("action") not in ACTIONS
            or not isinstance(job.get("lease_token"), str) or not 16 <= len(job["lease_token"]) <= 256):
        raise FleetError("invalid_management_job")
    expires = core.timestamp(job.get("expires_at"))
    if not expires or not time.time() < expires <= time.time() + 600:
        raise FleetError("expired_management_job")
    params = job.get("parameters", {})
    allowed = {"country"} if job["action"] == "set_country" else {"domain"} if job["action"] in ("bypass_add", "bypass_remove") else set()
    if not isinstance(params, dict) or set(params) - allowed:
        raise FleetError("unsupported_management_parameters")
    if job["action"] == "set_country" and not re.fullmatch(r"[A-Z]{2}", str(params.get("country", ""))):
        raise FleetError("invalid_management_country")
    if job["action"] in ("bypass_add", "bypass_remove"):
        params = {"domain": core.domain_name(params.get("domain"))}
    if "owner_device_id" in job:
        if (job["action"] not in OWNER_ACTIONS or not isinstance(job["owner_device_id"], str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", job["owner_device_id"])):
            raise FleetError("invalid_owner_job")
    return params


def require_owner(job):
    """Call under state lock, also held by local unpair/pair operations."""
    if "owner_device_id" in job:
        device = core.read_json(core.CONFIG / "device.json", {})
        if not device.get("access_token") or device.get("id") != job["owner_device_id"]:
            raise FleetError("OWNER_CHANGED")


def link_owner(registration):
    """Prove possession of both keys; never confuse enrollment with payment."""
    with core.lock("fleet-enrollment"):
        current = credentials()
        if not current or current.get("disabled") or current.get("agent_token") != registration["agent_token"]:
            return
        with core.lock():
            device = core.read_json(core.CONFIG / "device.json", {})
        if not device.get("id") or not device.get("access_token"):
            (core.RUN / "fleet-link.json").unlink(missing_ok=True)
            return
        proof = hashlib.sha256((device["access_token"] + ":" + registration["agent_token"]).encode()).hexdigest()
        cached = core.read_json(core.RUN / "fleet-link.json", {})
        if cached.get("proof") == proof and cached.get("refresh_at", 0) > time.time():
            return
        response = core.cloud("/management/link", {"management_token": registration["agent_token"]}, token=device["access_token"])
        if (response.get("linked") is not True or response.get("device_id") != device["id"]
                or response.get("agent_id") != registration["agent_id"]):
            raise FleetError("invalid_owner_link_response")
        with core.lock():
            latest = core.read_json(core.CONFIG / "device.json", {})
            if latest.get("id") == device["id"] and latest.get("access_token") == device["access_token"]:
                core.write_json(core.RUN / "fleet-link.json", {"proof": proof, "refresh_at": time.time() + 300})


def journal():
    value = core.read_json(core.CONFIG / "fleet-jobs.json", {})
    if not isinstance(value, dict) or len(value) > 256:
        raise FleetError("invalid_job_journal")
    return value


def record(job, state, result=None):
    values = journal()
    values[job["id"]] = {"state": state, "action": job["action"], "at": time.time(),
                         "boot_id": boot_id(), "result": result}
    values = dict(sorted(values.items(), key=lambda item: item[1].get("at", 0))[-200:])
    core.write_json(core.CONFIG / "fleet-jobs.json", values)


def send_result(job, status, result, registration):
    return cloud("/jobs/" + job["id"] + "/result",
                 {"lease_token": job["lease_token"], "status": status, "result": result}, registration["agent_token"])


def execute(job, registration):
    # Serialize the final credential check and all writes with owner disable.
    # Lock order is enrollment -> state; fleet API handlers hold neither lock.
    with core.lock("fleet-enrollment"):
        return _execute(job, registration)


def _execute(job, registration):
    current = credentials()
    if (not current or current.get("disabled") or current.get("agent_id") != registration["agent_id"]
            or current.get("agent_token") != registration["agent_token"]):
        raise FleetError("management_disabled")
    params = validate_job(job, registration)
    previous = journal().get(job["id"])
    if previous:
        # Retrying a lost acknowledgement must never repeat a reboot or a write.
        if previous.get("state") in ("succeeded", "failed"):
            return send_result(job, previous["state"], previous.get("result") or {}, registration)
        return send_result(job, "failed", {"error_code": "OUTCOME_UNKNOWN"}, registration)
    record(job, "started")
    mutation_attempted = False
    mutation_returned = False
    try:
        action = job["action"]
        if action == "reboot":
            result = {"boot_id": boot_id()}
            send_result(job, "awaiting_reconnect", result, registration)
            record(job, "awaiting_reconnect", result)
            core.command(["reboot"], timeout=5)
            return
        if action in ("lan_vpn_enable", "lan_vpn_disable"):
            from networking import set_lan_vpn
            mutation_attempted = True
            set_lan_vpn(action == "lan_vpn_enable", owner_check=lambda: require_owner(job))
            mutation_returned = True
        elif action in ("vpn_enable", "vpn_disable", "set_country", "bypass_add", "bypass_remove"):
            import api
            with core.lock():
                require_owner(job)
                mutation_attempted = True
                if action in ("bypass_add", "bypass_remove"):
                    api.update_bypass(action, params)
                else:
                    changes = {"country": params["country"]} if action == "set_country" else {"enabled": action == "vpn_enable"}
                    api.update_vpn(changes)
                mutation_returned = True
        elif action == "refresh":
            with core.lock():
                cached = core.read_json(core.RUN / "cloud.json", {})
                cached["refresh_at"] = 0
                mutation_attempted = True
                core.write_json(core.RUN / "cloud.json", cached)
                mutation_returned = True
        result = diagnostics()
        record(job, "succeeded", result)
        return send_result(job, "succeeded", result, registration)
    except (core.Error, FleetError, OSError, ValueError) as exc:
        # No raw local or cloud error strings may enter the central audit log.
        code = str(exc).upper()[:64] if isinstance(exc, FleetError) else "LOCAL_OPERATION_FAILED"
        if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", code):
            code = "LOCAL_OPERATION_FAILED"
        # update_vpn's 400/403 validation rejects before the first write. Any
        # other exception after entering a mutation, including diagnostics or a
        # receipt write after it returned, leaves its actual outcome uncertain.
        rejected_before_write = (not mutation_returned and isinstance(exc, core.Error)
                                 and exc.status in (400, 403))
        if mutation_attempted and not rejected_before_write:
            code = "OUTCOME_UNKNOWN"
        result = {"error_code": code}
        # A lost result acknowledgement does not turn a successful write into a
        # failed operation. Its durable receipt is replayed without execution.
        receipt = journal().get(job["id"], {})
        if receipt.get("state") not in ("succeeded", "awaiting_reconnect"):
            record(job, "failed", result)
            return send_result(job, "failed", result, registration)
        raise


def cycle(independent=False):
    # Older installed controllers still queue a fleet worker. After the local
    # management-only upgrade, leave polling to its independent supervisor.
    # This permits upgrading management without restarting the VPN controller.
    if not independent and independent_available():
        return 30
    registration = credentials()
    if not registration:
        return 30
    if registration.get("disabled"):
        disable()
        return 60
    info = identity()
    response = cloud("/heartbeat", {"boot_id": boot_id(), "identity": info,
                     "capabilities": capabilities(), "telemetry": telemetry()}, registration["agent_token"])
    core.write_json(core.RUN / "fleet-status.json", {"last_contact_at": time.time(), "error_code": None})
    if independent:
        import service_console
        try:
            if service_console.cycle(__import__(__name__), registration):
                return 5
        except (FleetError, core.Error, OSError, ValueError):
            # A console/API outage must not disable existing fleet commands.
            pass
    claimed = cloud("/jobs/claim", {}, registration["agent_token"])
    if claimed.get("job") is not None:
        execute(claimed["job"], registration)
    try:
        link_owner(registration)
    except (core.Error, FleetError):
        pass
    # A missing/paused release server must not prevent existing typed jobs.
    try:
        with core.lock("fleet-enrollment"):
            ota_cycle(registration)
    except (FleetError, core.Error, OSError, ValueError):
        core.write_json(core.RUN / "ota-contact.json", {"error_code": "UPDATE_SERVICE_UNAVAILABLE"})
    return max(10, min(300, int(response.get("poll_after", 30))))


def run(once=False, independent=False):
    if not once:
        # This compatibility init entry starts the one ucode controller and
        # queues its fleet task; it never calls this Python entry point again.
        core.command(["/etc/init.d/teavpn-fleet", "start"])
        return
    def snapshot():
        with core.lock():
            cached = core.read_json(core.RUN / "cloud.json", {})
            return (core.settings(), core.read_json(core.CONFIG / "device.json", {}),
                    core.read_json(core.RUN / "lease.json", {}), cached.get("refresh_at"))
    with core.lock("fleet-agent"):
        before = snapshot() if not independent else None
        try:
            cycle(independent=True) if independent else cycle()
        except (FleetError, core.Error, OSError, ValueError):
            core.write_json(core.RUN / "fleet-status.json", {"error_code": "MANAGEMENT_UNAVAILABLE"})
        after = snapshot() if not independent else None
    if before != after:
        # The rare manual --once path also needs prompt reconciliation after
        # a typed job. Reuse the durable notification written by API mutations,
        # after releasing fleet/state locks; never run another worker inline.
        import api
        identity = before[1] != after[1] or before[3] != after[3]
        api.notify_controller({"REQUEST_METHOD": "POST", "PATH_INFO": "/pair" if identity else "/vpn"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("enroll", "disable", "status", "run"))
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--independent", action="store_true")
    args = parser.parse_args()
    try:
        if args.action == "enroll":
            result = enroll(getpass.getpass("Одноразовый код подключения к TeaVPN: "))
            core.command(["/etc/init.d/teavpn-fleet", "enable"])
            core.command(["/etc/init.d/teavpn-fleet", "start"])
        elif args.action == "disable":
            result = disable()
        elif args.action == "status":
            result = public_status()
        else:
            run(args.once, args.independent)
            return
        print(json.dumps(result, ensure_ascii=False))
    except (FleetError, core.Error, OSError, ValueError):
        print(json.dumps({"error": "FLEET_OPERATION_FAILED"}))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
