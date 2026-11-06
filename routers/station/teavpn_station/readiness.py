"""Bounded, read-only identity checks and per-device preparation receipts."""
import hashlib
import http.client
import ipaddress
import json
from pathlib import Path
import re
import stat
import sys

from . import StationError
from . import network, private

IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}\Z")
BOARD = "xiaomi,mi-router-ax3000t"
REQUIRED_PARTITIONS = {"BL2", "Nvram", "Bdata", "Factory", "FIP", "ubi", "ubi1"}
PUBLIC_FIELDS = {"model", "board_name", "firmware_version", "serial", "mac", "prepared", "backup_verified",
                 "manual_required", "error_code", "station_state", "local_route_verified"}


def identifier(value):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise StationError("INVALID_IDENTIFIER")
    return value


def local_targets(config):
    targets = config.get("targets", {})
    if not isinstance(targets, dict) or len(targets) > 500:
        raise StationError("LOCAL_TARGET_MAP_INVALID")
    used = set()
    for router_id, target in targets.items():
        identifier(router_id)
        if not isinstance(target, dict):
            raise StationError("LOCAL_TARGET_MAP_INVALID")
        ip = str(network.private_ip(target.get("ip")))
        isolation = identifier(target.get("isolation_id", ""))
        interface = target.get("interface")
        if not isinstance(interface, str) or not interface or len(interface) > 80:
            raise StationError("LOCAL_INTERFACE_REQUIRED")
        key = (interface, ip)
        if key in used or any(t.get("isolation_id") == isolation for rid, t in targets.items() if rid != router_id):
            raise StationError("AMBIGUOUS_LOCAL_TARGET")
        used.add(key)
    return targets


def factory_identity(target, route):
    connection = http.client.HTTPConnection(route["target"], 80, timeout=4, source_address=(route["source_ip"], 0))
    try:
        connection.request("GET", "/cgi-bin/luci/api/xqsystem/init_info", headers={"Accept": "application/json", "User-Agent": "TeaVPN-Station/0.1"})
        response = connection.getresponse()
        if response.status != 200:
            return None
        raw = response.read(65537)
        if len(raw) > 65536:
            raise StationError("ROUTER_RESPONSE_TOO_LARGE")
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("code") != 0 or data.get("hardware") != "RD23" or data.get("romversion") != "1.0.90":
            return None
        result = {"model": "RD23", "board_name": BOARD, "firmware_version": "1.0.90", "station_state": "factory_identified",
                  "initialized": data.get("inited") == 1}
        for source, dest, pattern in (("mac", "mac", r"(?:[\da-fA-F]{2}:){5}[\da-fA-F]{2}"),
                                      ("sn", "serial", r"[A-Za-z0-9/_-]{1,64}")):
            value = data.get(source)
            if isinstance(value, str) and re.fullmatch(pattern, value):
                result[dest] = value
        # MiWiFi commonly names its serial number "id", not "sn".
        if "serial" not in result and isinstance(data.get("id"), str) and re.fullmatch(r"[A-Za-z0-9/_-]{1,64}", data["id"]):
            result["serial"] = data["id"]
        return result
    except (OSError, ValueError, http.client.HTTPException):
        return None
    finally:
        connection.close()


def openwrt_identity(target, route):
    """Optional OpenSSH key auth: one constant read command, explicit pinned trust."""
    ssh = target.get("ssh", {})
    if not isinstance(ssh, dict) or not ssh.get("identity_file") or not ssh.get("known_hosts_file"):
        return None
    for field in ("identity_file", "known_hosts_file"):
        path = Path(ssh[field]).expanduser().absolute()
        if path.is_symlink() or not path.is_file():
            raise StationError("LOCAL_SSH_FILES_REQUIRED")
        if sys.platform != "win32" and path.stat().st_mode & 0o077:
            raise StationError("PRIVATE_FILE_PERMISSIONS")
    null = "NUL" if sys.platform == "win32" else "/dev/null"
    args = ["ssh", "-F", null, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "IdentitiesOnly=yes",
            "-o", "ConnectTimeout=5", "-o", "GlobalKnownHostsFile=" + null,
            "-o", "UserKnownHostsFile=" + str(Path(ssh["known_hosts_file"]).expanduser().absolute()),
            "-i", str(Path(ssh["identity_file"]).expanduser().absolute()), "-b", route["source_ip"],
            "root@" + route["target"], "ubus call system board"]
    try:
        raw = network.run(args)
        if len(raw.encode()) > 65536:
            raise StationError("ROUTER_RESPONSE_TOO_LARGE")
        value = json.loads(raw)
        if value.get("board_name") != BOARD or not re.fullmatch(r"[A-Za-z0-9_.+-]{1,40}", value.get("release", {}).get("version", "")):
            return None
        return {"model": "RD23", "board_name": BOARD, "firmware_version": value["release"]["version"], "station_state": "openwrt_identified"}
    except (ValueError, TypeError, AttributeError, StationError):
        return None


def compatible(identity, expected):
    if not isinstance(expected, dict) or set(expected) - {"asset_tag", "model", "board_name", "serial", "mac"}:
        raise StationError("EXPECTED_IDENTITY_INVALID")
    for field in ("model", "board_name", "serial", "mac"):
        value = expected.get(field)
        if value:
            actual = identity.get(field)
            if field == "model" and value in ("xiaomi-rd23", "Xiaomi Mi Router AX3000T", "Xiaomi Router AX3000T", "Xiaomi AX3000T RD23", "Xiaomi Router AX3000T RD23", "AX3000T RD23", "AX3000T", "RD23"):
                value = "RD23"
            if field == "mac" and isinstance(value, str) and isinstance(actual, str):
                value, actual = value.lower(), actual.lower()
            if actual != value:
                raise StationError("ROUTER_IDENTITY_MISMATCH")


def file_digest(path):
    if path.is_symlink() or not path.is_file():
        raise StationError("LOCAL_ARTIFACT_INVALID")
    if sys.platform != "win32" and path.stat().st_mode & 0o077:
        raise StationError("PRIVATE_FILE_PERMISSIONS")
    digest, size = hashlib.sha256(), 0
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1048576), b""):
            digest.update(chunk)
            size += len(chunk)
    return size, digest.hexdigest()


def verify_backup(workspace, router_id):
    """Receipts must bind all 13 private copies to this inventory device."""
    backup = workspace / "backup"
    receipt = backup / "station-backup.json"
    if not receipt.exists():
        return False
    try:
        value = private.read_json(receipt)
        items = value.get("partitions", [])
        if value.get("version") != 1 or value.get("router_id") != router_id or value.get("complete") is not True or len(items) != 13:
            return False
        names, devices = set(), set()
        for part in items:
            filename = part.get("file", "")
            if not re.fullmatch(r"mtd(?:[0-9]|1[0-2])\.bin", filename) or part.get("remote_hash_matches") is not True:
                return False
            device = filename[:-4]
            if device in devices:
                return False
            devices.add(device)
            names.add(part.get("name"))
            size, digest = file_digest(backup / filename)
            if size != part.get("size") or digest != part.get("sha256"):
                return False
        return REQUIRED_PARTITIONS <= names and len(devices) == 13
    except (StationError, OSError, ValueError, TypeError, AttributeError):
        return False


def verify_profile(workspace, router_id, release_id=None):
    manifest = workspace / "device-profile.json"
    if not manifest.exists():
        return False
    try:
        value = private.read_json(manifest)
        return (value.get("version") == 1 and value.get("router_id") == router_id
                and bool(re.fullmatch(r"[a-f0-9]{16}", value.get("profile_id", "")))
                and value.get("personalized") is True
                and (release_id is None or value.get("release_id") == release_id)
                and value.get("pilot_image") is False)
    except (StationError, TypeError):
        return False


def inspect(home, config, router_id, expected=None, prepare=False, release_id=None):
    target = local_targets(config).get(identifier(router_id))
    if target is None:
        raise StationError("ROUTER_NOT_IN_LOCAL_SCOPE")
    workspace = private.directory(Path(home) / "devices" / router_id)
    route = network.audit(target)
    identity = factory_identity(target, route) or openwrt_identity(target, route)
    if identity is None:
        raise StationError("SUPPORTED_ROUTER_IDENTITY_UNVERIFIED")
    compatible(identity, expected or {})
    if network.audit(target) != route:
        raise StationError("LOCAL_ROUTE_CHANGED")
    backup = verify_backup(workspace, router_id)
    result = {**identity, "local_route_verified": True, "prepared": False, "backup_verified": backup,
              "manual_required": True, "error_code": "MANUAL_FACTORY_HANDOFF"}
    if prepare:
        result["station_state"] = "manual_handoff"
        plan_ready = False
        if (workspace / "factory-unit.json").exists():
            try:
                from .factory import plan
                plan(home, config, router_id)
                plan_ready = True
                result.update(prepared=True, backup_verified=True, station_state="prepared", error_code="LOCAL_OPERATOR_APPROVAL_REQUIRED")
            except (StationError, OSError, ValueError, KeyError, TypeError):
                pass
        private.write_json(workspace / "installer-adapter.json", {
            "version": 1, "adapter_id": "rd23-manual-v1", "router_id": router_id,
            "generic_driver_verified": plan_ready, "offline_plan_validated": plan_ready,
            "physical_install_verified": False, "flash_authorized": False, "remote_execution_supported": False,
            "backup_verified": backup, "personalized_profile_present": verify_profile(workspace, router_id, release_id),
            "release_id": release_id, "required": ["own_13_partition_backup", "own_ssh_host_pin", "own_personalized_release_proof", "local_operator_approval"],
            "handoff": "Factory installation needs an instance-bound operator driver. The existing Mac pilot installer must not be reused for another device.",
        })
    private.write_json(workspace / "readiness.json", result)
    return {key: value for key, value in result.items() if key in PUBLIC_FIELDS}
