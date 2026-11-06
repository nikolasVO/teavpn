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
DEFAULT_SETTINGS = {"enabled": False, "country": None, "bypass_domains": []}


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
    headers = {"Accept": "application/json", "User-Agent": "TeaVPN-Router/0.1.0"}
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
    config = settings()
    device = read_json(CONFIG / "device.json", {})
    cached = read_json(RUN / "cloud.json", {})
    runtime = read_json(RUN / "status.json", {})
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
    expired = subscription.get("expires_at") and timestamp(subscription["expires_at"]) <= time.time()
    status = "unknown"
    if subscription.get("status") == "unpaid" or expired:
        status = "unpaid"
    elif subscription.get("status") == "active":
        status = {"max_forever": "lifetime", "max_12m": "annual"}.get(subscription.get("plan_code"), "active")
    return {
        "enabled": bool(config["enabled"]),
        "connected": bool(config["enabled"] and runtime.get("connected") and runtime.get("checked_at", 0) > time.time() - 45),
        "error": runtime.get("error"), "selectedCountry": config["country"],
        "countries": [{"id": c["code"], "name": c["name"]} for c in cached.get("countries", [])],
        "subscription": {"status": status, "label": "MAX не оплачен" if expired else subscription.get("label"),
                         "expiresAt": subscription.get("expires_at"), "paymentUrl": defaults()["website_url"]},
        "pairing": pairing, "bypassDomains": config["bypass_domains"],
    }


def xray_config(remote, bypass):
    """Accept a bounded canonical VLESS outbound, never a complete cloud routing config."""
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
        if stream["security"] not in ("tls", "reality") or stream.get("tlsSettings", {}).get("allowInsecure"):
            raise ValueError()
    except (KeyError, IndexError, TypeError, ValueError, Error):
        raise Error("Сервис вернул неподдерживаемую конфигурацию VPN", 503) from None
    # Only the transport and protocol portions of the signed-in service response are used.
    outbound = {key: outbound[key] for key in ("protocol", "settings", "streamSettings")}
    outbound["tag"] = "proxy"
    outbound["streamSettings"].pop("sockopt", None)
    rules = [{"type": "field", "inboundTag": ["transparent"], "port": "53", "outboundTag": "dns-out"},
             {"type": "field", "inboundTag": ["dns-internal", "probe"], "outboundTag": "proxy"}]
    if bypass:
        rules.append({"type": "field", "domain": ["domain:" + domain_name(d) for d in bypass], "outboundTag": "direct"})
    rules.append({"type": "field", "network": "tcp,udp", "outboundTag": "proxy"})
    return {
        "log": {"loglevel": "warning"},
        "dns": {"tag": "dns-internal", "queryStrategy": "UseIPv4", "servers": ["https://1.1.1.1/dns-query"]},
        "inbounds": [
            {"tag": "transparent", "listen": "0.0.0.0", "port": 12345, "protocol": "dokodemo-door",
             "settings": {"network": "tcp,udp", "followRedirect": True},
             "streamSettings": {"sockopt": {"tproxy": "tproxy"}},
             "sniffing": {"enabled": True, "destOverride": ["http", "tls", "quic"], "routeOnly": False}},
            {"tag": "probe", "listen": "127.0.0.1", "port": 10808, "protocol": "socks",
             "settings": {"auth": "noauth", "udp": False}},
        ],
        "outbounds": [outbound, {"tag": "direct", "protocol": "freedom", "settings": {"domainStrategy": "UseIPv4"}},
                      {"tag": "dns-out", "protocol": "dns", "settings": {}}],
        "routing": {"domainStrategy": "AsIs", "rules": rules},
    }


def lan_device():
    data = ubus("network.interface.lan", "status", check=False)
    name = data.get("l3_device", "br-lan")
    if not re.fullmatch(r"[a-zA-Z0-9_.:-]{1,15}", name):
        raise Error("Неподдерживаемый LAN-интерфейс", 503)
    return name
