"""Same-origin CGI API. Native rpcd root sessions, CSRF, private local credentials."""
import hashlib
import hmac
from http import HTTPStatus
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import secrets
import sys
import time
from urllib.parse import urlsplit

import core
from core import CONFIG, RUN, Error, command, lock, read_json, settings, ubus, write_json

COOKIE = "teavpn_session"
TRAFFIC_SYSFS = Path("/sys/class/net")
TRAFFIC_BOOT_ID = Path("/proc/sys/kernel/random/boot_id")
TRAFFIC_WINDOW = 60
TRAFFIC_MAX_SAMPLES = TRAFFIC_WINDOW + 2


def setup_required():
    try:
        return any(line.startswith("root::") for line in Path("/etc/shadow").read_text().splitlines())
    except OSError:
        raise Error("Не удалось проверить пароль администратора", 503) from None


def csrf(sid):
    with lock("auth"):
        value = read_json(RUN / "csrf.json", {})
        if not value.get("secret"):
            value = {"secret": secrets.token_hex(32)}
            write_json(RUN / "csrf.json", value)
    return hmac.new(bytes.fromhex(value["secret"]), sid.encode(), hashlib.sha256).hexdigest()


def origin_check(env):
    host = env.get("HTTP_HOST", "")
    try:
        parsed = urlsplit("http://" + host)
        if not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
            raise ValueError()
        name = parsed.hostname.lower()
        if name not in ("teavpn.lan", "openwrt.lan", "router.lan", "miwifi.com", "router.miwifi.com"):
            address = ipaddress.ip_address(name)
            if not (address.is_private or address.is_loopback or address.is_link_local):
                raise ValueError()
        remote = ipaddress.ip_address(env.get("REMOTE_ADDR", ""))
        if not (remote.is_private or remote.is_loopback or remote.is_link_local):
            raise ValueError()
    except ValueError:
        raise Error("Панель доступна только из локальной сети", 403) from None
    origin = env.get("HTTP_ORIGIN")
    scheme = "https" if env.get("HTTPS") == "on" else "http"
    if origin and origin != scheme + "://" + host:
        raise Error("Запрос с другого сайта запрещён", 403)
    if env.get("HTTP_SEC_FETCH_SITE") == "cross-site":
        raise Error("Запрос с другого сайта запрещён", 403)


def session_id(env):
    for part in env.get("HTTP_COOKIE", "").split(";"):
        key, _, value = part.strip().partition("=")
        if key == COOKIE and re.fullmatch(r"[a-f0-9]{32}", value):
            return value
    return None


def authenticated(sid):
    if not sid:
        return False
    session = ubus("session", "list", {"ubus_rpc_session": sid}, check=False)
    return session.get("ubus_rpc_session") == sid and session.get("data", {}).get("username") == "root"


def notify_controller(env):
    """Coalesced asynchronous work after a successful local mutation only."""
    if env.get("REQUEST_METHOD") not in ("POST", "DELETE"):
        return
    route = env.get("PATH_INFO", "").strip("/")
    scope = {"vpn": "settings", "bypass": "settings", "pair": "identity", "unpair": "identity",
             "wifi": "network", "wifi/ensure": "network", "wan": "network", "lan": "network", "devices": "devices",
             "fleet/enroll": "fleet", "fleet/disable": "fleet", "updates": "fleet"}.get(route)
    if scope:
        # A busy/unavailable bus must not lose the change. Each scope has its
        # own generation so concurrent device and VPN writes cannot overwrite
        # one another; the controller observes these tiny files without a fork.
        write_json(RUN / ("changed-" + scope + ".json"),
                   {"generation": core.uuid.uuid4().hex, "requestedAt": time.time()})
        try:
            command(["ubus", "-t", "2", "call", "teavpn", "changed", json.dumps({"scope": scope})],
                    check=False, timeout=3)
        except Error:
            # Saved desired state is picked up at controller startup; the
            # kernel lease still expires if the controller is unavailable.
            pass


def rate_limit(env):
    with lock("auth"):
        filename = RUN / "login-limits.json"
        now = time.time()
        counts = {k: v for k, v in read_json(filename, {}).items() if v[0] > now - 300}
        address = env.get("REMOTE_ADDR", "unknown")
        value = counts.get(address, [now, 0])
        if value[1] >= 10:
            raise Error("Слишком много попыток. Повторите через 5 минут", 429)
        value[1] += 1
        counts[address] = value
        write_json(filename, counts)


def password_value(body, creating=False):
    value = body.get("password")
    minimum = 10 if creating else 1
    if not isinstance(value, str) or not minimum <= len(value) <= 128 or any(ord(c) < 32 for c in value):
        raise Error("Пароль администратора должен содержать 10–128 символов" if creating else "Введите пароль администратора")
    return value


def wireless_config():
    from networking import wifi_roles
    values = ubus("uci", "get", {"config": "wireless"}).get("values", {})
    return wifi_roles(values)


def wifi_security(value):
    return "open" if value.get("encryption") == "none" else "protected"


def valid_wifi_password(value):
    return (isinstance(value, str) and 8 <= len(value) <= 63 and value == value.strip(" ")
            and all(32 <= ord(c) <= 126 for c in value))


def wan_traffic(wan):
    """Sample real WAN traffic on dashboard polls; no probe or background worker.

    RX/TX on the L3 device also work for PPPoE. A separate, small /tmp cache
    shares monotonic samples between CGI requests without holding the VPN lock.
    Unknown rates stay null until two samples span at least one second.
    """
    unavailable = {"downloadMbps": None, "uploadMbps": None, "sampleSeconds": 0,
                   "windowSeconds": TRAFFIC_WINDOW, "available": False}
    interface = wan.get("l3_device")
    path = RUN / "wan-traffic.json"
    try:
        with lock("traffic"):
            if (not wan.get("up") or not isinstance(interface, str)
                    or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.:-]{0,14}", interface)):
                path.unlink(missing_ok=True)
                return unavailable
            directory = TRAFFIC_SYSFS / interface / "statistics"
            rx = int((directory / "rx_bytes").read_text())
            tx = int((directory / "tx_bytes").read_text())
            if not all(0 <= value < 2 ** 64 for value in (rx, tx)):
                raise ValueError()
            now = time.monotonic()
            boot = TRAFFIC_BOOT_ID.read_text().strip()
            if not boot or len(boot) > 128 or not math.isfinite(now):
                raise ValueError()
            cache = {}
            try:
                if path.stat().st_size <= 16384:
                    cache = read_json(path, {})
            except (OSError, Error):
                pass
            samples = cache.get("samples", []) if isinstance(cache, dict) else []
            valid = (isinstance(cache, dict) and cache.get("device") == interface
                     and cache.get("boot") == boot and isinstance(samples, list)
                     and len(samples) <= TRAFFIC_MAX_SAMPLES)
            if valid:
                previous = -1
                for sample in samples:
                    if (not isinstance(sample, list) or len(sample) != 3
                            or not isinstance(sample[0], (int, float)) or isinstance(sample[0], bool)
                            or not math.isfinite(sample[0]) or not previous < sample[0] <= now
                            or not all(isinstance(value, int) and not isinstance(value, bool)
                                       and 0 <= value < 2 ** 64 for value in sample[1:])):
                        valid = False
                        break
                    previous = sample[0]
            if (not valid or (samples and (now - samples[-1][0] > TRAFFIC_WINDOW
                                          or rx < samples[-1][1] or tx < samples[-1][2]))):
                samples = []
            # Multiple tabs cannot fill the history with subsecond samples or
            # continually rewrite it. The displayed interval is the real span.
            if not samples or now - samples[-1][0] >= 1:
                samples = [sample for sample in samples if sample[0] >= now - TRAFFIC_WINDOW]
                samples.append([now, rx, tx])
                samples = samples[-TRAFFIC_MAX_SAMPLES:]
                write_json(path, {"device": interface, "boot": boot, "samples": samples})
            if len(samples) < 2:
                return unavailable
            elapsed = samples[-1][0] - samples[0][0]
            if elapsed < 1:
                return unavailable
            return {"downloadMbps": round((samples[-1][1] - samples[0][1]) * 8 / elapsed / 1_000_000, 3),
                    "uploadMbps": round((samples[-1][2] - samples[0][2]) * 8 / elapsed / 1_000_000, 3),
                    "sampleSeconds": round(elapsed, 3), "windowSeconds": TRAFFIC_WINDOW, "available": True}
    except (OSError, ValueError, Error):
        # Telemetry cannot make the admin panel unavailable or retain a stale
        # speed when netifd removes an interface during reconnection.
        try:
            with lock("traffic"):
                path.unlink(missing_ok=True)
        except (OSError, Error):
            pass
        return unavailable


def router_status(current_ip=None):
    try:
        wan = ubus("network.interface.wan", "status", check=False)
    except Error:
        wan = {}
    wan_known = isinstance(wan, dict) and isinstance(wan.get("up"), bool)
    if not isinstance(wan, dict):
        wan = {}
    addresses = wan.get("ipv4-address", [])
    default_route = next((route for route in wan.get("route", [])
                          if route.get("target") == "0.0.0.0" and route.get("mask") == 0), {})
    connected = bool(wan_known and wan.get("up") and addresses)
    wan_error = ("Не удалось прочитать состояние WAN. Обновите страницу." if not wan_known else
                 None if connected and default_route else "Нет маршрута к провайдеру" if connected else
                 "Кабель WAN подключён, но провайдер не выдал IPv4-адрес" if wan.get("up") else
                 "Нет подключения к провайдеру. Проверьте кабель и настройки DHCP или PPPoE")
    try:
        uptime = int(float(Path("/proc/uptime").read_text().split()[0]))
    except (OSError, ValueError, IndexError):
        uptime = 0
    wifi = wireless_config()
    from devices import collect_inventory
    devices = collect_inventory(wifi, current_ip=current_ip)
    wifi_status = {"splitConfigured": all(role in wifi for role in ("2g", "5g", "Vpn5g"))}
    for suffix in ("2g", "5g", "Vpn5g"):
        value = wifi.get(suffix, (None, {}))[1]
        mode = wifi_security(value)
        wifi_status.update({"ssid" + suffix: value.get("ssid", ""), "security" + suffix: mode,
                            "hasPassword" + suffix: mode == "protected" and valid_wifi_password(value.get("key"))})
    return {"router": {"model": core.defaults()["model"], "firmware": "TeaVPN " + core.defaults()["version"],
                       "uptime": uptime, "wanIp": addresses[0].get("address") if addresses else None,
                       "online": connected and bool(default_route), "wanConnected": connected, "wanKnown": wan_known,
                       "wanGateway": default_route.get("nexthop"), "wanDns": wan.get("dns-server", []),
                       "wanProtocol": wan.get("proto", "dhcp"), "wanError": wan_error,
                       "internetVerified": False, "traffic": wan_traffic(wan)},
            "wifi": wifi_status, "devices": devices}


def apply_uci(config, changes, reload_args):
    path = Path("/etc/config") / config
    original = path.read_bytes()
    try:
        for key, value in changes:
            if not re.fullmatch(r"[a-zA-Z0-9_@.\[\]-]+", key):
                raise Error("Неподдерживаемая настройка")
            if value is None:
                command(["uci", "-q", "delete", config + "." + key], check=False)
            else:
                command(["uci", "set", config + "." + key + "=" + value])
        command(["uci", "commit", config])
        command(reload_args, timeout=15)
    except Error:
        path.write_bytes(original)
        command(["uci", "revert", config], check=False)
        command(reload_args, check=False, timeout=15)
        raise


def update_wifi(body):
    wifi = wireless_config()
    roles = ("2g", "5g", "Vpn5g") if "Vpn5g" in wifi else ("2g", "5g")
    if "ssidVpn5g" in body and "Vpn5g" not in wifi:
        raise Error("Сначала создайте отдельные сети VPN и обычного интернета", 409)
    changes = []
    names = {}
    for suffix in roles:
        ssid = body.get("ssid" + suffix, wifi.get(suffix, (None, {}))[1].get("ssid"))
        if (not isinstance(ssid, str) or not 1 <= len(ssid.encode()) <= 32
                or any(ord(c) < 32 or 127 <= ord(c) <= 159 or c in "\u2028\u2029" for c in ssid)):
            raise Error("Имя Wi-Fi: от 1 до 32 байт")
        if suffix not in wifi:
            raise Error("Не найдены оба Wi-Fi диапазона", 503)
        names[suffix] = ssid
        key, value = wifi[suffix]
        security_field = "security" + suffix if "security" + suffix in body else "security"
        security = body.get(security_field)
        if security_field in body and security not in ("open", "protected"):
            raise Error("Выберите открытую сеть или сеть с паролем")
        password = body.get("password" + suffix, body.get("password"))
        if security == "open" and password not in (None, ""):
            raise Error("Для открытой сети пароль Wi-Fi не задаётся")
        if security != "open" and password is not None and not valid_wifi_password(password):
            raise Error("Пароль Wi-Fi: 8–63 печатных символа латиницы")
        mode = security if security is not None else wifi_security(value)
        changes.append((key + ".ssid", ssid))
        if mode == "open":
            if password:
                raise Error("Чтобы задать пароль, выберите сеть с паролем")
            changes.extend([(key + ".encryption", "none"), (key + ".key", None), (key + ".ieee80211w", None)])
        else:
            key_value = password if password is not None else value.get("key") if wifi_security(value) == "protected" else None
            if not valid_wifi_password(key_value):
                raise Error("Задайте пароль Wi-Fi: минимум 8 символов")
            changes.extend([(key + ".key", key_value),
                            (key + ".encryption", "psk2+ccmp" if security == "protected" else value.get("encryption", "psk2+ccmp"))])
            if security == "protected":
                changes.append((key + ".ieee80211w", "1"))
        changes.extend([(key + ".disabled", "0"), (value["device"] + ".disabled", "0")])
    if "Vpn5g" in names and names["Vpn5g"] in (names["2g"], names["5g"]):
        raise Error("Задайте сети VPN отдельное имя, отличное от обычных сетей")
    apply_uci("wireless", changes, ["/sbin/wifi", "reload"])
    return {"ok": True}


def update_wan(body):
    mode = body.get("mode")
    if mode not in ("dhcp", "pppoe"):
        raise Error("Доступны DHCP и PPPoE; другие режимы — в расширенных настройках")
    changes = [("wan.proto", mode)]
    for field in ("username", "password"):
        value = body.get(field)
        if mode == "pppoe" and (not isinstance(value, str) or not 1 <= len(value) <= 128
                                or any(ord(c) < 32 for c in value)):
            raise Error("Укажите логин и пароль PPPoE")
        changes.append(("wan." + field, value if mode == "pppoe" else None))
    apply_uci("network", changes, ["ubus", "call", "network", "reload"])
    # The owner may have moved an upstream cable from LAN to WAN. A cached
    # dnsmasq conflict otherwise survives netifd's normal reload indefinitely.
    from networking import recheck_dhcp
    recheck_dhcp()
    return {"ok": True}


def update_vpn(body):
    """Apply desired VPN state under core.lock(), shared by CGI and fleet agent.

    Authentication/CSRF remain the CGI caller's responsibility. The root-only
    fleet worker calls this only after validating its scoped, leased job.
    """
    config = settings()
    old_config = dict(config)
    if "allowDirect" in body and (not isinstance(body["allowDirect"], bool) or body.get("enabled") is not False):
        raise Error("Прямой доступ можно настроить только при выключении VPN")
    if "enabled" in body:
        if not isinstance(body["enabled"], bool):
            raise Error("Некорректное состояние VPN")
        if body["enabled"] and (not core.local_vpn_state()["pairing"]["paired"]
                                or core.local_vpn_state()["subscription"]["status"] in ("unpaid", "unknown")):
            raise Error("Подключите роутер к оплаченной подписке TeaVPN", 403)
        config["enabled"] = body["enabled"]
        config["allow_vpn_direct"] = body.get("allowDirect", True) if not body["enabled"] else False
    if "country" in body:
        countries = {c["id"] for c in core.local_vpn_state()["countries"]}
        if body["country"] not in countries:
            raise Error("Выбранная страна недоступна")
        config["country"] = body["country"]
    if config["enabled"] and (not old_config["enabled"] or config["country"] != old_config["country"]):
        from engine import firewall
        firewall(True, intercept=False)
        write_json(RUN / "status.json", {"connected": False, "checked_at": time.time(), "error": None})
    write_json(CONFIG / "settings.json", config)
    if body.get("enabled") is False:
        from engine import firewall
        if config["allow_vpn_direct"]:
            firewall(False)
        else:
            firewall(core.vpn_guard_enabled(config), intercept=False)
        write_json(RUN / "status.json", {"connected": False, "checked_at": time.time(), "error": None})
    return core.local_vpn_state()


def update_bypass(action, body):
    """Apply one validated exception under core.lock(), shared by CGI/fleet."""
    if action not in ("bypass_add", "bypass_remove"):
        raise Error("Неизвестное действие с исключением")
    config = settings()
    name = core.domain_name(body.get("domain"))
    values = list(config["bypass_domains"])
    if action == "bypass_add" and name not in values:
        if len(values) >= 100:
            raise Error("Можно добавить до 100 исключений")
        values.append(name)
    if action == "bypass_remove":
        values = [value for value in values if value != name]
    config["bypass_domains"] = values
    write_json(CONFIG / "settings.json", config)
    return core.local_vpn_state()


def start_pairing():
    if read_json(CONFIG / "device.json", {}).get("access_token"):
        raise Error("Роутер уже привязан. Сначала отключите аккаунт", 409)
    data = core.cloud("/pair/start", {"name": "Домашний роутер TeaVPN", "model": core.defaults()["model"],
                                       "firmware_version": core.defaults()["version"]})
    if not all(isinstance(data.get(key), str) for key in ("device_code", "user_code", "verification_uri", "verification_uri_complete")):
        raise Error("Не удалось получить код подключения", 503)
    site = urlsplit(core.defaults()["website_url"])
    if any(urlsplit(data[key]).scheme != "https" or urlsplit(data[key]).netloc != site.netloc
           for key in ("verification_uri", "verification_uri_complete")):
        raise Error("Некорректная ссылка подключения", 503)
    data["expires_at"] = time.time() + min(int(data.get("expires_in", 600)), 600)
    data["next_poll"] = 0
    write_json(CONFIG / "device.json", data)
    return core.local_vpn_state()["pairing"]


def updates_state():
    """Read bounded public update state without starting the installer."""
    from fleet_agent import FleetError, credentials, ota_available, update_policy
    try:
        policy = update_policy()
    except FleetError:
        raise Error("Не удалось прочитать настройки обновлений", 503) from None
    raw = read_json(CONFIG / "ota/state.json", {})
    raw = raw if isinstance(raw, dict) else {}
    public = {}
    for key in ("release_id", "campaign_id"):
        if isinstance(raw.get(key), str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", raw[key]):
            public[key] = raw[key]
    if raw.get("state") in ("idle", "downloading", "verified", "installing", "awaiting_health", "healthy", "rolled_back", "failed", "deferred"):
        public["state"] = raw["state"]
    if isinstance(raw.get("error_code"), str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", raw["error_code"]):
        public["error_code"] = raw["error_code"]
    for key in ("attempts", "installed_sequence"):
        if type(raw.get(key)) is int and 0 <= raw[key] <= 2147483647:
            public[key] = raw[key]
    retry = raw.get("next_attempt_at")
    if type(retry) in (int, float) and 0 <= retry <= 32503680000 and math.isfinite(retry):
        public["next_attempt_at"] = retry
    try:
        registration = credentials()
    except FleetError:
        registration = None
    offered = read_json(RUN / "ota-offer.json", {})
    offer = None
    if (isinstance(offered, dict) and offered.get("channel") in ("pilot", "stable")
            and all(isinstance(offered.get(key), str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", offered[key])
                    for key in ("release_id", "campaign_id"))):
        offer = {key: offered[key] for key in ("release_id", "campaign_id", "channel")}
    return {"policy": policy, "status": public, "enrolled": bool(registration and not registration.get("disabled")),
            "updaterAvailable": ota_available(), "offer": offer}


def update_updates(body):
    from fleet_agent import FleetError, validate_update_policy
    try:
        policy = validate_update_policy({key: value for key, value in body.items() if key != "_csrf"})
    except FleetError:
        raise Error("Проверьте режим, канал и часы обновления (0–23)", 400) from None
    with lock("fleet-enrollment"):
        write_json(CONFIG / "updates.json", policy)
        # Persist the rename before acknowledging a policy that disables auto
        # installation; sudden power loss must not restore the default policy.
        descriptor = os.open(str(CONFIG), os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        return updates_state()


def install_updates(body):
    from fleet_agent import FleetError, credentials, ota_cycle
    payload = {key: value for key, value in body.items() if key != "_csrf"}
    if (set(payload) != {"release_id"} or not isinstance(payload["release_id"], str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", payload["release_id"])):
        raise Error("Выберите доступный пакет обновления", 400)
    messages = {
        "update_unavailable": (503, "Сначала установите модуль обновлений TeaVPN"),
        "update_management_unavailable": (409, "Удалённое управление TeaVPN не подключено или выключено"),
        "update_offer_unavailable": (409, "Сейчас нет доступного обновления. Обновите состояние страницы"),
        "update_offer_changed": (409, "Доступное обновление изменилось. Проверьте новый пакет перед установкой"),
        "update_channel_mismatch": (409, "Пакет относится к другому каналу обновлений. Сначала сохраните нужный канал"),
        "invalid_update_policy": (409, "Проверьте сохранённые настройки обновлений"),
        "invalid_update_release": (400, "Выберите доступный пакет обновления"),
    }
    with lock("fleet-enrollment"):
        try:
            registration = credentials()
            if not registration or registration.get("disabled"):
                raise FleetError("update_management_unavailable")
            result = ota_cycle(registration, manual=True, expected_release=payload["release_id"])
        except FleetError as error:
            status, message = messages.get(str(error), (503, "Не удалось проверить или запустить обновление. Проверьте связь с сервером TeaVPN"))
            raise Error(message, status) from None
    return {"ok": True, **result}


def handle(env, body):
    origin_check(env)
    method = env.get("REQUEST_METHOD", "GET")
    path = env.get("PATH_INFO", "").strip("/")
    sid = session_id(env)
    if method == "GET" and path == "bootstrap":
        sid = sid or secrets.token_hex(16)
        return {"authenticated": authenticated(sid), "setupRequired": setup_required(), "csrfToken": csrf(sid)}, sid
    if method not in ("GET", "POST", "DELETE"):
        raise Error("Метод не поддерживается", 405)
    # uhttpd exports a fixed CGI header list and omits X-CSRF-Token.
    # The same secret is therefore also accepted inside the JSON request body.
    request_csrf = env.get("HTTP_X_CSRF_TOKEN") or body.get("_csrf")
    if method != "GET" and (not sid or not isinstance(request_csrf, str) or not hmac.compare_digest(request_csrf, csrf(sid))):
        raise Error("Обновите страницу перед изменением настроек", 403)
    if path in ("login", "setup") and method == "POST":
        rate_limit(env)
        with lock("password"):
            if path == "setup":
                if not setup_required():
                    raise Error("Пароль администратора уже установлен", 409)
                password = password_value(body, creating=True)
                command(["passwd", "root"], data=password + "\n" + password + "\n")
            else:
                password = password_value(body)
                if setup_required():
                    raise Error("Сначала задайте пароль администратора", 409)
            session = ubus("session", "login", {"username": "root", "password": password, "timeout": 1800}, check=False)
            sid = session.get("ubus_rpc_session")
            if not sid or not re.fullmatch(r"[a-f0-9]{32}", sid):
                raise Error("Неверный пароль администратора", 401)
        return {"authenticated": True, "setupRequired": False, "csrfToken": csrf(sid)}, sid
    if not authenticated(sid):
        raise Error("Войдите в панель роутера", 401)
    if path == "logout" and method == "POST":
        ubus("session", "destroy", {"ubus_rpc_session": sid})
        sid = secrets.token_hex(16)
        return {"authenticated": False, "setupRequired": False, "csrfToken": csrf(sid)}, sid
    if path == "luci-session" and method == "POST":
        from luci_bridge import ensure_session
        return ensure_session(sid), None
    if path == "status" and method == "GET":
        return router_status(current_ip=env.get("REMOTE_ADDR")), None
    if path == "devices" and method == "POST":
        from devices import collect_inventory, update_device, merge_inventory, policies
        current_ip = env.get("REMOTE_ADDR")
        wifi = wireless_config()
        before = collect_inventory(wifi, current_ip=current_ip)
        update_device(body.get("mac"), {key: value for key, value in body.items() if key not in ("mac", "_csrf")},
                      current_ip=current_ip, wifi=wifi)
        # A Wi-Fi restriction can disconnect its target immediately. Return the
        # verified policy over the observation snapshot captured before writes.
        return {"ok": True, "devices": merge_inventory(before, configured=policies(), current_ip=current_ip)}, None
    if path == "vpn" and method == "GET":
        return core.local_vpn_state(), None
    if path == "fleet" and method == "GET":
        from fleet_agent import public_status
        return public_status(), None
    if path == "updates" and method == "GET":
        with lock("fleet-enrollment"):
            return updates_state(), None
    if path == "updates" and method == "POST":
        return update_updates(body), None
    if path == "updates/install" and method == "POST":
        return install_updates(body), None
    if path == "fleet/enroll" and method == "POST":
        from fleet_agent import enroll
        try:
            value = enroll(body.get("enrollment_code"))
        except Exception:
            raise Error("Не удалось подключить удалённое управление TeaVPN", 400) from None
        command(["/etc/init.d/teavpn-fleet", "enable"])
        command(["/etc/init.d/teavpn-fleet", "start"])
        return value, None
    if path == "fleet/disable" and method == "POST":
        from fleet_agent import disable
        return disable(), None
    if path == "wifi/ensure" and method == "POST":
        from networking import ensure_split_networks
        return ensure_split_networks(), None
    if path == "lan" and method == "GET":
        from networking import network_status
        with lock():
            return {"networks": network_status()}, None
    if path == "lan" and method == "POST":
        from networking import set_lan_vpn
        if set(body) - {"vpn", "_csrf"}:
            raise Error("Неподдерживаемые настройки LAN")
        return set_lan_vpn(body.get("vpn")), None
    if path == "wan" and method == "POST":
        with core.lock("network-change"), lock():
            return update_wan(body), None
    with lock():
        if path == "pair" and method == "POST":
            return start_pairing(), None
        if path == "unpair" and method == "POST":
            device = read_json(CONFIG / "device.json", {})
            if device.get("access_token"):
                try:
                    core.cloud("/device", token=device["access_token"], method="DELETE")
                except Error as exc:
                    if exc.status != 401:
                        # Keep the credential on network failure so the paid slot
                        # can still be released with a later retry.
                        raise Error("Не удалось отвязать аккаунт. Проверьте интернет и повторите; VPN можно выключить отдельно.", 503) from None
            config = settings()
            config.update(enabled=False, country=None, allow_vpn_direct=False)
            write_json(CONFIG / "settings.json", config)
            write_json(CONFIG / "device.json", {})
            for filename in ("cloud.json", "lease.json", "status.json", "pair-poll.json"):
                (RUN / filename).unlink(missing_ok=True)
            from engine import firewall
            firewall(core.vpn_guard_enabled(), intercept=False)
            return core.local_vpn_state(), None
        if path == "vpn" and method == "POST":
            return update_vpn(body), None
        if path == "bypass" and method in ("POST", "DELETE"):
            return update_bypass("bypass_add" if method == "POST" else "bypass_remove", body), None
        if path == "wifi" and method == "POST":
            return update_wifi(body), None
        if path == "wan" and method == "POST":
            return update_wan(body), None
    raise Error("Страница не найдена", 404)


def main():
    os.umask(0o077)
    sid = None
    status = 200
    try:
        length = int(os.environ.get("CONTENT_LENGTH") or "0")
        if not 0 <= length <= 16384:
            raise Error("Слишком большой запрос", 413)
        if length and os.environ.get("CONTENT_TYPE", "").split(";")[0] != "application/json":
            raise Error("Ожидается JSON", 415)
        body = json.loads(sys.stdin.read(length)) if length else {}
        if not isinstance(body, dict):
            raise Error("Некорректный запрос")
        result, sid = handle(os.environ, body)
        notify_controller(os.environ)
    except Error as exc:
        status, result = exc.status, {"error": {"message": str(exc)}}
    except (ValueError, UnicodeError):
        status, result = 400, {"error": {"message": "Некорректный запрос"}}
    except Exception:
        # Never leak root paths, passwords or cloud token details in a traceback.
        status, result = 503, {"error": {"message": "Служба TeaVPN временно недоступна"}}
    try:
        reason = HTTPStatus(status).phrase
    except ValueError:
        reason = "Error"
    headers = [f"Status: {status} {reason}", "Content-Type: application/json; charset=utf-8", "Cache-Control: no-store",
               "X-Content-Type-Options: nosniff", "X-Frame-Options: DENY", "Referrer-Policy: same-origin"]
    if sid is not None:
        secure = "; Secure" if os.environ.get("HTTPS") == "on" else ""
        headers.append(f"Set-Cookie: {COOKIE}={sid}; Path=/; HttpOnly; SameSite=Strict; Max-Age={1800 if sid else 0}{secure}")
    if status == 200 and os.environ.get("REQUEST_METHOD") == "POST":
        path = os.environ.get("PATH_INFO", "").strip("/")
        if path == "luci-session":
            from luci_bridge import cookie_headers
            headers.extend(name + ": " + value for name, value in cookie_headers(
                session_id(os.environ), secure=os.environ.get("HTTPS") == "on"))
        elif path in ("login", "setup", "logout"):
            from luci_bridge import clear_cookie_headers
            headers.extend(name + ": " + value for name, value in clear_cookie_headers(
                secure=os.environ.get("HTTPS") == "on"))
    sys.stdout.write("\r\n".join(headers) + "\r\n\r\n" + json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
