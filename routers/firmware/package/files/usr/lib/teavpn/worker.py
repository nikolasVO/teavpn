#!/usr/bin/python3
"""Bounded controller tasks. No resident Python loop and no child-owned Xray.

ucode serializes these tasks; the state lock also serializes mutations made by
the authenticated API and fleet jobs. Xray belongs to its own procd service.
"""
import argparse
import contextlib
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import time

import core
import engine
import pinned_ru

SERVICE = "/etc/init.d/teavpn-xray"
STATE = "runtime-state.json"
RESULT = "worker-result.json"
RETRY_SECONDS = 5
RECOVERY_COOLDOWN = 120
FALLBACK_PROBE = "https://cp.cloudflare.com/generate_204"


class WorkerTimeout(BaseException):
    """Bypass library error recovery and unwind subprocess.run child cleanup."""


class WorkerBusy(Exception):
    """A previous controller's transient worker still owns the task lock."""


@contextlib.contextmanager
def exclusive_worker():
    core.private_dir(core.RUN)
    fd = os.open(str(core.RUN / "worker.lock"), os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(fd, "w") as stream:
        os.fchmod(stream.fileno(), 0o600)
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise WorkerBusy() from None
        yield


def timed_out(*_):
    raise WorkerTimeout()


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def runtime():
    value = core.read_json(core.RUN / STATE, {})
    return value if isinstance(value, dict) and value.get("version") == 1 else {"version": 1}


def persist(value):
    if value != core.read_json(core.RUN / STATE, {}):
        core.write_json(core.RUN / STATE, value)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def process_alive(pid):
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 1:
        return False
    try:
        os.kill(pid, 0)
        args = Path("/proc") / str(pid) / "cmdline"
        command = args.read_bytes().split(b"\0")
        return (Path(os.fsdecode(command[0])).name == "xray" and b"run" in command
                and os.fsencode(str(core.RUN / "xray.json")) in command)
    except (OSError, ValueError):
        return False


def service_running():
    """A successful init command or a stale PID file is not proof of liveness."""
    value = core.ubus("service", "list", {"name": "teavpn-xray"})
    instances = value.get("teavpn-xray", {}).get("instances", {}) if isinstance(value, dict) else {}
    return any(isinstance(item, dict) and item.get("running") is True and process_alive(item.get("pid"))
               for item in instances.values()) if isinstance(instances, dict) else False


def service(action):
    if action not in ("start", "stop", "restart"):
        raise ValueError("unsupported service action")
    core.command([SERVICE, action], timeout=10)


def stop_service(state, running=None):
    # procd may still have a respawn pending when no instance PID is alive.
    # A previously installed config must therefore be explicitly stopped too.
    if (running if running is not None else service_running()):
        service("stop")
        changed = True
    elif state.get("fingerprint") is not None:
        service("stop")
        changed = True
    else:
        changed = False
    if changed:
        for _ in range(50):
            if not service_running():
                break
            time.sleep(0.1)
        else:
            raise core.Error("Служба VPN ещё завершается", 503)
    state.pop("fingerprint", None)
    state.pop("xrayFileDigest", None)
    return changed


def portal_intent(config, lease):
    # Shared with boot/API/fw4 guard writes; kept out of the resident ucode
    # loop and read-only CGI path. It performs no DNS or network requests.
    import portal
    return portal.intent(config, lease)


def protect(state, enabled, intercept=False, deadline=None, portal=None):
    portal_enabled = bool(enabled and isinstance(portal, dict) and portal.get("enabled"))
    portal_dns_sample = digest(core.read_json(core.RUN / "portal-dns.json", {})) if portal_enabled else None
    mode = [bool(enabled), bool(intercept), core.vpn_device() if enabled else None,
            deadline if enabled and intercept else None]
    strict_mode = pinned_ru.enrolled()
    receipt = core.read_json(core.RUN / "firewall-state.json", {})
    generation = receipt.get("generation") if isinstance(receipt, dict) else None
    # API mutations and fw4 hooks also own legitimate firewall transitions.
    # A local remembered mode alone cannot prove that interception still exists
    # after a rapid disable/enable or a network configuration reload.
    if (state.get("firewallMode") == mode and state.get('strictFirewallMode', False) == strict_mode
            and state.get("portalEnabled", False) == portal_enabled
            and state.get("portalDnsSample") == portal_dns_sample
            and isinstance(generation, str) and generation
            and state.get("firewallGeneration") == generation):
        return False
    options = {"portal": {"enabled": portal_enabled}}
    if intercept:
        engine.firewall(enabled, intercept=True, lease_until=deadline, **options)
    else:
        engine.firewall(enabled, intercept=False, **options)
    state["firewallMode"] = mode
    state['strictFirewallMode'] = strict_mode
    state["portalEnabled"] = portal_enabled
    state["portalDnsSample"] = portal_dns_sample
    receipt = core.read_json(core.RUN / "firewall-state.json", {})
    state["firewallGeneration"] = receipt.get("generation") if isinstance(receipt, dict) else None
    return True


def status(connected=False, error=None, ru_available=None):
    core.write_json(core.RUN / "status.json", {"connected": bool(connected), "checked_at": time.time(), "error": error,
                                              **({'ru_available': ru_available} if isinstance(ru_available, bool) else {})})


def valid_lease(config, lease):
    if not isinstance(lease, dict):
        return False
    deadline = core.timestamp(lease.get("valid_until"))
    return bool(config["enabled"] and lease.get("country") == config["country"]
                and time.time() < deadline <= time.time() + 960
                and not portal_intent(config, lease).get("enabled"))


def confirmed_no_access(cached):
    """A confirmed denial needs renewal polling, not a missing-lease loop."""
    if not isinstance(cached, dict):
        return False
    subscription = cached.get("subscription", {})
    subscription = subscription if isinstance(subscription, dict) else {}
    expiry = core.timestamp(subscription.get("expires_at"))
    return bool(cached.get("access_rejected") in ("revoked", "denied")
                or subscription.get("status") == "unpaid"
                or (expiry and expiry <= time.time()))


def seal_portal_access():
    """Revoke the previous tunnel before any potentially blocking DNS work."""
    with core.lock():
        config = core.settings()
        lease = core.read_json(core.RUN / "lease.json", {})
        portal = portal_intent(config, lease)
        if not portal.get("enabled") or not core.vpn_guard_enabled(config):
            return False, False
        state = runtime()
        changed = False
        try:
            # Use only cached garden addresses here. An inaccessible resolver
            # cannot postpone a cloud revocation or leave old interception live.
            changed |= protect(state, True, portal=portal)
        finally:
            # Cancel pending procd respawns too. Even a failed firewall write
            # must not retain a process whose entitlement has been rejected.
            changed |= stop_service(state, running=True)
            state.update(leaseExpiresAt=None, configCountry=config["country"], retryApplyAt=None)
            status(error="Нет действующей конфигурации VPN. Обычный интернет доступен в tea_5 и tea_2.4.")
            persist(state)
        return changed, True


def recovery_ready(health, generation, country):
    """Only sustained egress failure with working WAN permits a tunnel reset."""
    if not isinstance(health, dict) or not isinstance(generation, str):
        return False
    checked = number(health.get("checked_at"))
    since = number(health.get("failed_since"))
    failures = number(health.get("failures"))
    now = time.time()
    return bool(health.get("generation") == generation and health.get("country") == country
                and health.get("reason") == "vpn_unavailable" and health.get("internet_online") is True
                and checked is not None and 0 <= now - checked <= 45
                # The latest probe, rather than the beginning of a continuous
                # outage, must be fresh. Otherwise a stalled tunnel becomes
                # permanently ineligible for recovery after five minutes.
                and since is not None and 40 <= now - since
                and failures is not None and failures >= 3)


def apply(recovery_generation=None):
    """Reconcile once; unchanged leases never allocate a second Xray runtime."""
    changed, refresh_portal = seal_portal_access()
    # Name resolution belongs to this bounded one-shot worker and runs only
    # after access is sealed, outside the global desired-state lock. Re-read
    # desired state below: an administrator may enable direct mode or renew
    # access while DNS is pending, and that newer choice must win.
    if refresh_portal:
        import portal
        portal.refresh_garden()
    with core.lock():
        state = runtime()
        config = core.settings()
        lease = core.read_json(core.RUN / "lease.json", {})
        portal = portal_intent(config, lease)
        if not config["enabled"]:
            guarded = core.vpn_guard_enabled(config)
            # Install a guard before stopping an existing tunnel. Explicit
            # direct mode is the sole desired state that removes this guard.
            changed |= protect(state, guarded, portal=portal)
            changed |= stop_service(state)
            state.update(leaseExpiresAt=None, configCountry=config["country"], retryApplyAt=None)
            status(error="Сеть VPN защищена. Обычный интернет доступен в tea_5 и tea_2.4." if guarded else None)
            persist(state)
            return changed
        if not valid_lease(config, lease) or portal.get("enabled"):
            try:
                changed |= protect(state, True, portal=portal)
            finally:
                # Revocation/expiry cannot leave an independently supervised
                # process alive, even if replacing an existing guard failed.
                changed |= stop_service(state, running=True)
                state.update(leaseExpiresAt=None, configCountry=config["country"], retryApplyAt=None)
                status(error="Нет действующей конфигурации VPN. Обычный интернет доступен в tea_5 и tea_2.4.")
                persist(state)
            return changed

        deadline = core.timestamp(lease["valid_until"])
        # Startup always protects the dedicated VPN bridge before render or
        # validation. Existing interception remains safe until a change needs
        # a restart; its own kernel deadline also protects controller crashes.
        if not state.get("firewallMode"):
            changed |= protect(state, True, portal=portal)
        # A bus error is not proof that Xray died. Preserve a valid running
        # tunnel and let the next scheduled task retry the observation.
        running = service_running()
        guard_failed = False
        try:
            rendered = core.xray_config(lease, config["bypass_domains"])
            if pinned_ru.enrolled():
                engine.strict_preflight()
            wanted = digest(rendered)
            saved = core.read_json(core.RUN / "xray.json", None)
            same = state.get("fingerprint") == wanted and isinstance(saved, dict) and digest(saved) == wanted
            last_recovery = number(state.get("lastRecoveryAt"))
            recover = bool(recovery_generation == wanted and same and running
                           and recovery_ready(core.read_json(core.RUN / "probe-health.json", {}), wanted, config["country"])
                           and core.read_json(core.RUN / "status.json", {}).get("connected") is False
                           and (last_recovery is None or time.time() - last_recovery >= RECOVERY_COOLDOWN))
            if not same or not running or recover:
                if number(state.get("retryApplyAt")) and state["retryApplyAt"] > time.time():
                    persist(state)
                    return changed
                # The old runtime is reaped before validation allocates one.
                # If installing the guard fails, preserve a still-valid old
                # tunnel instead of creating a direct forwarding window.
                try:
                    changed |= protect(state, True, portal=portal)
                except core.Error:
                    guard_failed = True
                    raise
                # Also cancel a pending procd respawn before validation, even
                # when service.list currently has no live instance.
                stop_service(state, running=True)
                state["retryApplyAt"] = time.time() + RETRY_SECONDS
                if recover:
                    state["lastRecoveryAt"] = time.time()
                core.write_json(core.RUN / "probe-health.json", {"checked_at": time.time(), "failures": 0,
                                "generation": wanted, "country": config["country"], "reason": "starting"})
                persist(state)  # no stale fingerprint survives a crash
                core.write_json(core.RUN / "xray.json", rendered)
                core.command(["xray", "run", "-test", "-config", str(core.RUN / "xray.json")], timeout=15)
                if not valid_lease(config, lease):
                    raise core.Error("Конфигурация VPN истекла", 403)
                state.update(fingerprint=wanted, xrayFileDigest=hashlib.sha256((core.RUN / "xray.json").read_bytes()).hexdigest(),
                             configCountry=config["country"], leaseExpiresAt=deadline)
                persist(state)  # procd gate can verify config before start
                service("start")
                # procd starts asynchronously. This bounded wait runs only on
                # actual restart, never on an idle health probe or lease renew.
                for _ in range(20):
                    if service_running():
                        break
                    time.sleep(0.1)
                else:
                    raise core.Error("Служба VPN не запустилась", 503)
                if not valid_lease(config, lease):
                    raise core.Error("Конфигурация VPN истекла", 403)
                changed = True
                if lease.get('pinned_ru') is not None:
                    pinned_ru.mark_applied()
                status(error="Проверяется соединение через VPN")
            # Renew the kernel deadline when the server renews a lease, without
            # revalidating/restarting an unchanged Xray configuration.
            changed |= protect(state, True, intercept=True, deadline=deadline, portal=portal)
            state.update(leaseExpiresAt=deadline, configCountry=config["country"], retryApplyAt=None)
            persist(state)
            return changed
        except (core.Error, OSError, ValueError):
            # A config validation/start failure keeps drop-only VPN routing.
            # Other bridges and fw4 are untouched by engine.firewall.
            if guard_failed:
                state["retryApplyAt"] = time.time() + RETRY_SECONDS
                persist(state)
                status(error="Не удалось защитить сеть VPN перед изменением настроек")
                raise
            try:
                protect(state, True, portal=portal)
            finally:
                stop_service(state)
                state["retryApplyAt"] = time.time() + RETRY_SECONDS
                persist(state)
                status(error="Не удалось запустить VPN. Обычный интернет доступен в tea_5 и tea_2.4.")
            raise


def probe_egress(port, *, direct=False):
    """Use an independent HTTPS origin before declaring the path unavailable.

    Keep only bounded status codes; curl stderr may contain private addresses.
    Each request is bounded and the fallback is only used after a failed first
    origin, so healthy probes retain their normal one-request cost.
    """
    rows = []
    targets = [("primary", core.defaults()["probe_url"]), ("fallback", FALLBACK_PROBE)]
    if direct:
        targets = targets[1:]
    for name, url in targets:
        args = ["curl", "--disable", "--silent", "--output", "/dev/null", "--write-out", "%{http_code}",
                "--max-time", "6", "--connect-timeout", "4", "--proto", "=https"]
        if not direct:
            args += ["--proxy", "socks5h://127.0.0.1:" + str(port)]
        try:
            result = core.command(args + [url], timeout=8, check=False)
            code = result.stdout.strip()
            code = code if len(code) == 3 and code.isdigit() else "000"
            row = {"target": name, "curl_code": result.returncode, "http_code": code}
        except core.Error:
            row = {"target": name, "curl_code": None, "http_code": "000"}
        rows.append(row)
        if row["curl_code"] == 0 and row["http_code"] == "204":
            return True, rows
    return False, rows


def path_endpoints(config):
    """Inspect only validated lease endpoints; never probe arbitrary targets.

    REALITY is deliberately tested at TCP only: a Python TLS handshake would
    not test REALITY authentication and could give a misleading result.
    """
    import ipaddress
    endpoints = {}
    for route in config['outbounds']:
        if route.get('protocol') != 'vless':
            continue
        peer = route['settings']['vnext'][0]
        try:
            address = ipaddress.ip_address(peer['address'])
        except ValueError:
            continue  # DNS endpoints need a separately bounded resolver.
        if not address.is_global or address.is_multicast:
            continue
        if type(peer['port']) is not int or not 1 <= peer['port'] <= 65535:
            continue
        stream = route['streamSettings']
        if stream.get('security') not in ('reality', 'tls'):
            continue
        https = stream['network'] == 'xhttp' and stream['security'] == 'tls'
        name = core.domain_name(stream.get('tlsSettings', {}).get('serverName', '')) if https else ''
        key = (str(address), peer['port'], name)
        endpoints[key] = {'address': str(address), 'port': peer['port'], 'server_name': name,
                          'transport': 'xhttp-tls' if https else 'reality-tcp'}
    return list(endpoints.values())[:16]


def probe_endpoint(endpoint):
    """No credentials, URLs, response bodies or curl stderr enter the receipt."""
    import socket
    address, port = endpoint['address'], endpoint['port']
    identity = hashlib.sha256(json.dumps(endpoint, sort_keys=True).encode()).hexdigest()[:16]
    row = {'endpoint_id': identity, 'transport': endpoint['transport']}
    if not endpoint['server_name']:
        try:
            family = socket.AF_INET6 if ':' in address else socket.AF_INET
            with socket.socket(family, socket.SOCK_STREAM) as connection:
                connection.settimeout(2)
                connection.connect((address, port))
            row['stage'] = 'tcp_reachable'
        except OSError:
            row['stage'] = 'tcp_unreachable'
        return row
    name = endpoint['server_name']
    resolved = '[' + address + ']' if ':' in address else address
    args = ['curl', '--disable', '--silent', '--head', '--output', '/dev/null',
            '--noproxy', '*', '--proxy', '', '--proto', '=https', '--max-time', '3',
            '--connect-timeout', '2', '--resolve', name + ':' + str(port) + ':' + resolved,
            '--write-out', '%{http_code} %{time_connect} %{time_appconnect}',
            'https://' + name + ':' + str(port) + '/']
    try:
        result = core.command(args, timeout=4, check=False)
        parts = result.stdout.split()
        if len(parts) != 3 or not (len(parts[0]) == 3 and parts[0].isdigit()):
            raise ValueError()
        tcp, tls = float(parts[1]), float(parts[2])
        if not all(math.isfinite(value) and 0 <= value <= 10 for value in (tcp, tls)):
            raise ValueError()
        row.update(curl_code=result.returncode, http_code=parts[0])
        row['stage'] = ('https_reachable' if result.returncode == 0 and 100 <= int(parts[0]) <= 599
                        else 'http_unavailable' if tls > 0 else 'tls_unavailable' if tcp > 0
                        else 'tcp_unreachable')
    except (core.Error, ValueError, TypeError):
        row['stage'] = 'unknown'
    return row


def diagnose_paths(config, lease, generation, failed):
    """Rate-limited first-hop evidence, separate from authenticated VPN health.

    At most four endpoints and twelve seconds per round. Rotate through larger
    pools, keep only RAM receipts, and discard results after any lease change.
    A successful website HEAD never proves that its XHTTP tunnel works.
    """
    if pinned_ru.enrolled(lease):
        return  # Strict policy has its own authorized service probes.
    try:
        with core.lock():
            if (core.settings() != config or core.read_json(core.RUN / 'lease.json', {}) != lease
                    or runtime().get('fingerprint') != generation or not valid_lease(config, lease)):
                return
        source = core.RUN / 'xray.json'
        if source.stat().st_size > 262144:
            return
        raw = source.read_bytes()
        if hashlib.sha256(raw).hexdigest() != runtime().get('xrayFileDigest'):
            return
        endpoints = path_endpoints(json.loads(raw))
        if not endpoints:
            return
        wan = core.ubus('network.interface.wan', 'status', check=False)
        if not wan.get('up') or not wan.get('ipv4-address'):
            return
        network = {key: wan.get(key) for key in ('l3_device', 'ipv4-address', 'route')}
        network_id = hashlib.sha256(json.dumps(network, sort_keys=True).encode()).hexdigest()[:16]
        previous = core.read_json(core.RUN / 'path-health.json', {})
        previous = previous if isinstance(previous, dict) else {}
        same = previous.get('network_id') == network_id and previous.get('generation') == generation
        checked = number(previous.get('checked_at'))
        interval = 300 if failed else 1800
        if same and checked is not None and 0 <= time.time() - checked < interval:
            return
        cursor = previous.get('next_endpoint', 0) if same else 0
        cursor = cursor if type(cursor) is int and 0 <= cursor < len(endpoints) else 0
        selected = (endpoints + endpoints)[cursor:cursor + min(4, len(endpoints))]
        rows = [probe_endpoint(endpoint) for endpoint in selected]
        with core.lock():
            if (core.settings() != config or core.read_json(core.RUN / 'lease.json', {}) != lease
                    or runtime().get('fingerprint') != generation or not valid_lease(config, lease)):
                return
            receipt = {'version': 1, 'checked_at': time.time(), 'network_id': network_id,
                       'generation': generation, 'country': config['country'],
                       'vpn_failed': bool(failed), 'endpoint_count': len(endpoints),
                       'next_endpoint': (cursor + len(selected)) % len(endpoints), 'endpoints': rows}
            core.write_json(core.RUN / 'path-health.json', receipt)
            history = core.read_json(core.RUN / 'path-events.json', {})
            events = history.get('events', []) if isinstance(history, dict) else []
            events = events if isinstance(events, list) else []
            core.write_json(core.RUN / 'path-events.json', {'events': (events + [receipt])[-16:]})
    except (core.Error, OSError, ValueError, TypeError, KeyError, AttributeError, IndexError):
        pass  # Optional evidence must not invalidate successful VPN health.


def probe():
    """Observe actual SOCKS egress only; never rebuild config or firewall."""
    with core.lock():
        config = core.settings()
        lease = core.read_json(core.RUN / "lease.json", {})
        state = runtime()
        generation = state.get("fingerprint")
        if not valid_lease(config, lease):
            status(error="VPN выключен или срок конфигурации истёк")
            return
    try:
        running = service_running()
    except core.Error:
        # Unknown bus state must neither report connected nor trigger a heavy
        # restart of a potentially healthy service.
        status(error="Не удалось проверить службу VPN")
        return
    connected = False
    observations, ru_observations, direct_observations = [], [], []
    internet_online = None
    forwarding = engine.forwarding_ready() if running else None
    if running and forwarding is True:
        connected, observations = probe_egress(10808)
        if not connected:
            internet_online, direct_observations = probe_egress(None, direct=True)
    ru_available = None
    if connected and lease.get('resilience'):
        ru_available, ru_observations = probe_egress(10809)
    with core.lock():
        latest = runtime()
        # A delayed result must not assert connectivity after a country change,
        # disable or lease revocation that happened while curl was running.
        current = core.settings()
        current_lease = core.read_json(core.RUN / "lease.json", {})
        unchanged = (latest.get("fingerprint") == generation and config == current and lease == current_lease
                     and valid_lease(current, current_lease))
        if not unchanged:
            connected = False
        if unchanged and running and forwarding is False:
            # A WAN/fw4 transition may remove kernel state without changing
            # our private receipt. Force only a guarded routing reconciliation.
            latest["firewallGeneration"] = None
        if not running or (unchanged and forwarding is False):
            latest["retryApplyAt"] = time.time()
            persist(latest)
        if unchanged:
            previous = core.read_json(core.RUN / "probe-health.json", {})
            previous = previous if isinstance(previous, dict) else {}
            previous_at = number(previous.get("checked_at"))
            previous_count = number(previous.get("failures")) or 0
            sustained = (previous.get("generation") == generation and previous.get("reason") == "vpn_unavailable"
                         and previous_at is not None and 0 <= time.time() - previous_at <= 90)
            reason = ("ru_unavailable" if connected and ru_available is False
                      else "healthy" if connected else "service_unavailable" if not running
                      else "routing_unavailable" if forwarding is False
                      else "routing_unknown" if forwarding is None
                      else "internet_unavailable" if internet_online is False else "vpn_unavailable")
            failed = reason == "vpn_unavailable" and internet_online is True
            health = {"checked_at": time.time(), "generation": generation, "country": config["country"],
                      "connected": connected, "ru_available": ru_available,
                      "reason": reason, "internet_online": internet_online,
                      "failures": int(min(previous_count + 1, 1000)) if failed and sustained else 1 if failed else 0,
                      "failed_since": previous.get("failed_since") if failed and sustained else time.time() if failed else None,
                      "vpn": observations, "ru": ru_observations, "direct": direct_observations}
            core.write_json(core.RUN / "probe-health.json", health)
            # Keep RU-only outages and their recovery even while the foreign
            # fallback keeps the main path healthy. Never restart on this alone.
            if (not connected or previous.get("connected") is not True
                    or ru_available is False or previous.get("ru_available") is False):
                history = core.read_json(core.RUN / "probe-events.json", {})
                events = history.get("events", []) if isinstance(history, dict) else []
                events = events if isinstance(events, list) else []
                core.write_json(core.RUN / "probe-events.json", {"events": (events + [health])[-64:]})
        error = ("Маршрутизация VPN восстанавливается" if running and forwarding is False
                 else "Не удалось проверить маршрутизацию VPN" if running and forwarding is None
                 else "Нет подтверждённого соединения через VPN")
        status(connected, None if connected else error, ru_available if unchanged else None)
    if unchanged and running and forwarding is True:
        diagnose_paths(config, lease, generation, not connected or ru_available is False)


def cloud():
    # A successful cached /state response is not itself a valid config lease.
    # Do not let poll_cloud's normal refresh cache turn a missing/expired lease
    # into an immediate controller loop that never actually asks the server.
    with core.lock():
        config = core.settings()
        lease = core.read_json(core.RUN / "lease.json", {})
        cached = core.read_json(core.RUN / "cloud.json", {})
        recovery = core.read_json(core.RUN / "recover-route.json", {})
        requested = number(recovery.get("requested_at")) if isinstance(recovery, dict) else None
        refresh_route = bool(config["enabled"] and requested is not None
                             and time.time() - 90 <= requested <= time.time() + 5
                             and recovery.get("country") == config["country"])
        generation = runtime().get("fingerprint") if refresh_route else None
        (core.RUN / "recover-route.json").unlink(missing_ok=True)
        if (config["enabled"] and (not valid_lease(config, lease) or refresh_route) and isinstance(cached, dict)
                and cached.get("refresh_at") and not confirmed_no_access(cached)):
            cached["refresh_at"] = 0
            core.write_json(core.RUN / "cloud.json", cached)
    error = engine.poll_cloud()
    with core.lock():
        state = runtime()
        state["cloudRetryAt"] = time.time() + 30 if error else None
        persist(state)
    return apply(recovery_generation=generation), error


def fleet():
    import fleet_agent
    with core.lock():
        before = (core.settings(), core.read_json(core.CONFIG / "device.json", {}),
                  core.read_json(core.RUN / "lease.json", {}), core.read_json(core.RUN / "firewall-state.json", {}))
    try:
        with core.lock("fleet-agent"):
            delay = fleet_agent.cycle()
    except (fleet_agent.FleetError, core.Error, OSError, ValueError):
        core.write_json(core.RUN / "fleet-status.json", {"error_code": "MANAGEMENT_UNAVAILABLE"})
        delay = 30
    with core.lock():
        state = runtime()
        state["nextFleetAt"] = time.time() + max(10, min(300, int(delay)))
        persist(state)
        after = (core.settings(), core.read_json(core.CONFIG / "device.json", {}),
                 core.read_json(core.RUN / "lease.json", {}), core.read_json(core.RUN / "firewall-state.json", {}))
    # Typed fleet jobs use the same API desired-state writes. Reconcile once
    # after the batch, including the case where its acknowledgment was lost.
    return apply() if after != before else False


def deadlines(task, error=None, applied=False):
    now = time.time()
    with core.lock():
        state = runtime()
        config = core.settings()
        lease = core.read_json(core.RUN / "lease.json", {})
        device = core.read_json(core.CONFIG / "device.json", {})
        cached = core.read_json(core.RUN / "cloud.json", {})
        cloud_at = None
        if device.get("device_code") and number(device.get("expires_at")) and device["expires_at"] > now:
            pair = core.read_json(core.RUN / "pair-poll.json", {})
            cloud_at = number(pair.get("next_poll")) or now
        elif device.get("access_token"):
            cloud_at = number(cached.get("refresh_at")) or now
            if (config["enabled"] and not confirmed_no_access(cached)
                    and (cached.get("config_country") != config["country"] or not valid_lease(config, lease))):
                cloud_at = now
        if cloud_at is None and portal_intent(config, lease).get("enabled"):
            # Even an unpaired router needs a bounded payment DNS refresh;
            # there is still no fast retry or permanent Python service.
            cloud_at = now + 300
        retry = number(state.get("cloudRetryAt"))
        if cloud_at is not None and retry and retry > now:
            cloud_at = max(cloud_at, retry)
        registration = core.read_json(core.CONFIG / "fleet.json", {})
        fleet_at = (number(state.get("nextFleetAt")) or now) if registration else None
        deadline = core.timestamp(lease.get("valid_until")) if config["enabled"] else None
        return {"task": task, "nextCloudAt": cloud_at, "leaseExpiresAt": deadline or None,
                "nextFleetAt": fleet_at, "error": error, "applied": bool(applied),
                "retryApplyAt": number(state.get("retryApplyAt")),
                "stopRequired": bool(config["enabled"] and not valid_lease(config, lease))}


def run(task):
    if task not in ("apply", "cloud", "probe", "fleet"):
        raise ValueError("unsupported worker task")
    error, applied = None, False
    # A controller killed by OOM/SIGKILL cannot reap its current task. Never
    # accumulate Python processes waiting behind that orphan across respawns.
    with exclusive_worker():
        try:
            if task == "cloud":
                applied, error = cloud()
            elif task == "probe":
                probe()
            elif task == "fleet":
                applied = fleet()
            else:
                applied = apply()
        except (core.Error, OSError, ValueError, TypeError, AttributeError):
            # Never export raw exception/subprocess bodies or credentials.
            error = "Не удалось выполнить задачу управления VPN"
            if task != "probe":
                try:
                    with core.lock():
                        state = runtime()
                        state["retryApplyAt"] = time.time() + RETRY_SECONDS
                        persist(state)
                except (core.Error, OSError, ValueError, TypeError, AttributeError):
                    pass
            status(error=error)
        try:
            result = deadlines(task, error, applied)
        except (core.Error, OSError, ValueError, TypeError, AttributeError):
            result = {"task": task, "nextCloudAt": time.time() + 30, "leaseExpiresAt": None,
                      "nextFleetAt": None, "error": "Состояние управления VPN недоступно", "applied": False,
                      "retryApplyAt": time.time() + RETRY_SECONDS, "stopRequired": True}
        result["workerId"] = os.environ.get("TEAVPN_WORKER_ID", "")[:160]
        core.write_json(core.RUN / RESULT, result)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("apply", "cloud", "probe", "fleet"))
    # Unwind subprocess.run so its child is killed/reaped too. Ordinary library
    # error recovery cannot swallow this process-wide task deadline. No result
    # means the controller retains its previous lease deadline and retries.
    signal.signal(signal.SIGALRM, timed_out)
    signal.alarm(55)
    try:
        run(parser.parse_args().task)
    except WorkerBusy:
        raise SystemExit(75) from None
    except WorkerTimeout:
        raise SystemExit(124) from None
    finally:
        signal.alarm(0)


if __name__ == "__main__":
    main()
