"""Shared TeaVPN router primitives. No shell commands or browser-visible credentials."""
import contextlib
import copy
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime

CONFIG = Path("/etc/teavpn")
RUN = Path("/tmp/teavpn")
DEFAULT_SETTINGS = {"enabled": False, "country": None, "bypass_domains": [], "allow_vpn_direct": False}


class Error(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def command(args, data=None, check=True, timeout=10):
    try:
        result = subprocess.run(args, input=data, text=True, capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        raise Error("Системная служба недоступна", 503) from None
    if check and result.returncode:
        # Do not relay subprocess output: it may contain UUIDs or Wi-Fi credentials.
        raise Error("Не удалось применить настройки роутера", 503)
    return result


def ubus(obj, method, payload=None, check=True):
    result = command(["ubus", "call", obj, method, json.dumps(payload or {})], check=check)
    try:
        return json.loads(result.stdout) if not result.returncode and result.stdout.strip() else {}
    except ValueError:
        raise Error("Некорректный ответ системной службы", 503) from None


def read_json(path, default=None):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return copy.deepcopy(default)
    except (OSError, ValueError):
        raise Error("Не удалось прочитать настройки роутера", 503) from None


def private_dir(path):
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    path.chmod(0o700)


def write_json(path, value):
    private_dir(path.parent)
    fd, temporary = tempfile.mkstemp(prefix=".write-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w") as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump(value, stream, ensure_ascii=False, separators=(",", ":"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


@contextlib.contextmanager
def lock(name="state"):
    private_dir(RUN)
    fd = os.open(str(RUN / (name + ".lock")), os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(fd, "w") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def settings():
    value = read_json(CONFIG / "settings.json", DEFAULT_SETTINGS)
    return {**DEFAULT_SETTINGS, **value}


def defaults():
    return read_json(CONFIG / "defaults.json", {})


def timestamp(value):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.timestamp() if parsed.tzinfo else 0
    except (ValueError, AttributeError, TypeError):
        return 0


def domain_name(value):
    if not isinstance(value, str):
        raise Error("Введите домен сайта")
    raw = value.strip().lower().rstrip(".")
    if not raw or re.search(r"[\s/:@?#*\\]", raw):
        raise Error("Укажите домен без https://, пути и символа *")
    try:
        name = raw.encode("idna").decode("ascii")
    except UnicodeError:
        raise Error("Некорректный домен") from None
    if len(name) > 253 or "." not in name or not all(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
        for label in name.split(".")
    ) or name.split(".")[-1].isdigit():
        raise Error("Некорректный домен")
    return name


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def cloud(path, payload=None, token=None, method=None):
    base = defaults()["api_url"]
    if not base.startswith("https://") or not path.startswith("/"):
        raise Error("Некорректный адрес сервиса TeaVPN", 503)
    headers = {"Accept": "application/json", "User-Agent": "TeaVPN-Router/0.2.1"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    try:
        request = urllib.request.Request(base + path, data=data, headers=headers, method=method)
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=8) as response:
            raw = response.read(262145)
            if len(raw) > 262144:
                raise ValueError()
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise ValueError()
            return value
    except urllib.error.HTTPError as exc:
        messages = {401: "Привязка TeaVPN истекла или отозвана", 403: "Нужна оплаченная подписка TeaVPN",
                    410: "Код подключения истёк", 422: "Страна сейчас недоступна", 429: "Повторите запрос позже"}
        raise Error(messages.get(exc.code, "Сервис TeaVPN временно недоступен"), exc.code) from None
    except (OSError, ValueError, urllib.error.URLError):
        raise Error("Нет связи с сервисом TeaVPN", 503) from None


def local_vpn_state():
    import pinned_ru
    strict_status = pinned_ru.public_status()
    config = settings()
    device = read_json(CONFIG / "device.json", {})
    cached = read_json(RUN / "cloud.json", {})
    runtime = read_json(RUN / "status.json", {})
    lease = read_json(RUN / "lease.json", {})
    observed = timestamp(lease.get('route_observed_at'))
    effective = lease.get('effective_country') if (lease.get('country') == config['country']
        and re.fullmatch(r'[A-Z]{2}', str(lease.get('effective_country', '')))
        and observed and 0 <= time.time() - observed <= 180
        and timestamp(lease.get('valid_until')) > time.time()) else None
    pairing = {"paired": bool(device.get("access_token"))}
    if pairing["paired"] and re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", str(device.get("id", ""))):
        # A public identity lets the installer verify a resumed binding against
        # the signed-in account. The bearer credential stays private on disk.
        pairing["deviceId"] = device["id"]
    if device.get("device_code") and device.get("expires_at", 0) > time.time():
        pairing.update(userCode=device.get("user_code"), verificationUri=device.get("verification_uri"),
                       verificationUriComplete=device.get("verification_uri_complete"),
                       expiresAt=datetime.fromtimestamp(device["expires_at"]).astimezone().isoformat(), interval=5)
    subscription = cached.get("subscription", {})
    expiry = timestamp(subscription.get("expires_at"))
    expired = bool(subscription.get("expires_at") and expiry and expiry <= time.time())
    invalid_expiry = bool(subscription.get("expires_at") and not expiry)
    status = "unknown"
    if subscription.get("status") == "unpaid" or expired or cached.get("access_rejected") in ("revoked", "denied"):
        status = "unpaid"
    elif subscription.get("status") == "active" and not invalid_expiry:
        status = {"max_forever": "lifetime", "max_12m": "annual"}.get(subscription.get("plan_code"), "active")
    return {
        "enabled": bool(config["enabled"]),
        "directAllowed": bool(config.get("allow_vpn_direct") and not config["enabled"] and not strict_status.get('enrolled')),
        "connected": bool(config["enabled"] and runtime.get("connected") and runtime.get("checked_at", 0) > time.time() - 45),
        "error": runtime.get("error"), "selectedCountry": config["country"],
        "effectiveCountry": effective,
        "failoverActive": bool(effective and effective != config['country']),
        "directFallbackActive": bool(lease.get('resilience') and config['enabled']
            and timestamp(lease.get('valid_until')) > time.time() and runtime.get('connected')
            and runtime.get('checked_at', 0) > time.time() - 45 and runtime.get('ru_available') is False),
        "russianServicesAvailable": runtime.get('ru_available') if lease.get('resilience')
            and runtime.get('checked_at', 0) > time.time() - 45 else None,
        "countries": [{"id": c["code"], "name": c["name"]} for c in cached.get("countries", [])],
        "subscription": {"status": status, "label": subscription.get("label"), "expired": bool(expired),
                         "expiresAt": subscription.get("expires_at"), "paymentUrl": defaults()["website_url"]},
        "pairing": pairing, "bypassDomains": config["bypass_domains"],
        "strictPolicy": strict_status,
        "bypassCompatibility": 'retained_inactive_in_strict_mode' if strict_status.get('enrolled') else 'active',
    }


def xray_config(remote, bypass):
    """Accept a bounded canonical VLESS outbound, never a complete cloud routing config."""
    import pinned_ru
    strict = pinned_ru.enrolled(remote)
    if strict:
        try:
            strict_policy = pinned_ru.verify(remote)
        except (ValueError, OSError):
            raise Error('Не удалось проверить обязательную политику российского маршрута', 503) from None
    if remote.get("version") != 1 or timestamp(remote.get("valid_until")) <= time.time():
        raise Error("Конфигурация VPN истекла", 403)
    if timestamp(remote["valid_until"]) > time.time() + 960:
        raise Error("Некорректный срок конфигурации VPN", 503)
    outbound = copy.deepcopy(remote.get("outbound", {}))
    try:
        node = outbound["settings"]["vnext"][0]
        if len(outbound["settings"]["vnext"]) != 1 or len(node["users"]) != 1:
            raise ValueError()
        uuid.UUID(node["users"][0]["id"])
        if not isinstance(node["address"], str) or len(node["address"]) > 253:
            raise ValueError()
        try:
            if not ipaddress.ip_address(node["address"]).is_global:
                raise ValueError()
        except ValueError:
            domain_name(node["address"])
        if not isinstance(node["port"], int) or isinstance(node["port"], bool) or not 1 <= node["port"] <= 65535:
            raise ValueError()
        stream = outbound["streamSettings"]
        if outbound["protocol"] != "vless" or stream["network"] not in ("tcp", "raw", "xhttp"):
            raise ValueError()
        if (stream["security"] not in ("tls", "reality") or stream.get("tlsSettings", {}).get("allowInsecure")
                or stream.get("tlsSettings", {}).get("allowInsecureIfPinnedPeerCertificate")):
            raise ValueError()
    except (KeyError, IndexError, TypeError, ValueError, Error):
        raise Error("Сервис вернул неподдерживаемую конфигурацию VPN", 503) from None
    # Only the transport and protocol portions of the signed-in service response are used.
    outbound = {key: outbound[key] for key in ("protocol", "settings", "streamSettings")}
    outbound["tag"] = "proxy"
    outbound["streamSettings"].pop("sockopt", None)
    rules = [{"type": "field", "inboundTag": ["transparent"], "port": "53", "outboundTag": "dns-out"},
             {"type": "field", "inboundTag": ["dns-internal", "probe"], "outboundTag": "proxy"}]
    if bypass and not strict:
        rules.append({"type": "field", "domain": ["domain:" + domain_name(d) for d in bypass], "outboundTag": "direct"})
    rules.append({"type": "field", "network": "tcp,udp", "outboundTag": "proxy"})
    result = {
        "log": {"loglevel": "warning"},
        "dns": {"tag": "dns-internal", "queryStrategy": "UseIPv4", "servers": ["https://1.1.1.1/dns-query"]},
        "inbounds": [
            {"tag": "transparent", "listen": "0.0.0.0", "port": 12345, "protocol": "dokodemo-door",
             "settings": {"network": "tcp,udp", "followRedirect": True},
             "streamSettings": {"sockopt": {"tproxy": "tproxy"}},
             # SNI can choose a routing rule, but must not replace the actual
             # destination IP of a nested VPN or other explicitly addressed TLS
             # connection. Strict FakeDNS applies its separate trusted restore.
             "sniffing": {"enabled": True, "destOverride": ["http", "tls", "quic"], "routeOnly": True}},
            {"tag": "probe", "listen": "127.0.0.1", "port": 10808, "protocol": "socks",
             "settings": {"auth": "noauth", "udp": False}},
        ],
        "outbounds": [outbound, {"tag": "direct", "protocol": "freedom", "settings": {"domainStrategy": "UseIPv4"}},
                      {"tag": "dns-out", "protocol": "dns", "settings": {}}],
        "routing": {"domainStrategy": "AsIs", "rules": rules},
    }
    if strict:
        result['remarks'] = 'PINNED_RU_STRICT policy ' + str(strict_policy['policy_version'])
        return pinned_ru.configure(result)
    if remote.get('resilience'):
        import resilience
        spec = copy.deepcopy(remote['resilience'])
        if (spec.get('version') != 1 or not isinstance(spec.get('blocked_domains'), list)
                or len(spec['blocked_domains']) > 512):
            raise Error('Некорректная политика резервного VPN', 503)
        for group, prefix in [('ru_routes', 'tea-ru-'), ('foreign_routes', 'tea-foreign-')]:
            routes = spec.get(group)
            if not isinstance(routes, list) or not 1 <= len(routes) <= 8:
                raise Error('Некорректные резервные маршруты', 503)
            for i, route in enumerate(routes):
                normalized = xray_config({**remote, 'resilience': None, 'outbound': route}, [])['outbounds'][0]
                normalized['tag'] = prefix + str(i)
                routes[i] = normalized
        spec['blocked_domains'] = sorted(set(spec['blocked_domains']) | {domain_name(d) for d in bypass})
        result = resilience.compile_config(result, spec)
        result['outbounds'].append({'tag': 'dns-out', 'protocol': 'dns', 'settings': {}})
        result['inbounds'].append({'tag': 'tea-ru-health', 'listen': '127.0.0.1', 'port': 10809,
            'protocol': 'socks', 'settings': {'auth': 'noauth', 'udp': False}})
        result['routing']['rules'][0:0] = [
            {'type': 'field', 'inboundTag': ['transparent'], 'port': '53', 'outboundTag': 'dns-out'},
            {'type': 'field', 'inboundTag': ['tea-ru-health'], 'balancerTag': 'tea-ru-only'}]
        # Private metadata is for our compiler only, never an Xray option.
        result.pop('teavpn', None)
    return result


def lan_device():
    data = ubus("network.interface.lan", "status", check=False)
    name = data.get("l3_device", "br-lan")
    if not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,15}", name):
        raise Error("Неподдерживаемый LAN-интерфейс", 503)
    return name


def vpn_device():
    """Only the VPN SSID is captured after migration; retain legacy LAN routing."""
    # uci-defaults and the VPN service run before rpcd exposes ubus UCI.
    section = command(["uci", "-q", "get", "network.teavpn"], check=False)
    if section.returncode or section.stdout.strip() != "interface":
        return lan_device()
    device = command(["uci", "-q", "get", "network.teavpn.device"], check=False)
    name = device.stdout.strip() if not device.returncode else "br-teavpn"
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,15}", name):
        raise Error("Неподдерживаемый VPN-интерфейс", 503)
    return name


def vpn_guard_enabled(config=None):
    import pinned_ru
    if pinned_ru.enrolled():
        return True
    config = config if config is not None else settings()
    if config["enabled"]:
        return True
    if config.get("allow_vpn_direct"):
        return False
    # An unpaired split VPN network must not silently become an ordinary SSID.
    # Existing installations without a dedicated network keep their old switch.
    return vpn_device() != lan_device()
