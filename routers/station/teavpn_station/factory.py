"""Local-operator RD23 driver. Cloud jobs cannot invoke this module.

Every context is built from that unit's private 13-partition backup, SSH pins and
new personalized release. No pilot fingerprint, secret, image hash or profile ID
is imported. Unknown outcomes remain blocked rather than being retried.
"""
import argparse
import base64
from datetime import datetime, timezone
import getpass
import hashlib
import importlib.util
import io
import json
import lzma
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import sys
import time
import ssl
import tempfile
import urllib.error
import urllib.request

from . import StationError
from . import network, private, readiness

BUNDLED_BUILD = Path(__file__).resolve().parents[1] / "verifiers"
BUILD = BUNDLED_BUILD if (BUNDLED_BUILD / "release-lock.json").is_file() else Path(__file__).resolve().parents[2] / "firmware" / "build"
FACTORY_LAYOUT = [("spi0.0", 134217728), ("BL2", 1048576), ("Nvram", 262144), ("Bdata", 262144),
                  ("Factory", 2097152), ("FIP", 2097152), ("crash", 262144), ("crash_log", 262144),
                  ("ubi", 35651584), ("ubi1", 35651584), ("overlay", 33554432), ("data", 12582912), ("KF", 262144)]
FINAL_LAYOUT = [("BL2", 1048576, 0), ("Nvram", 262144, 1048576), ("Bdata", 262144, 1310720),
                ("Factory", 2097152, 1572864), ("FIP", 2097152, 3670016), ("crash", 262144, 5767168),
                ("crash_log", 262144, 6029312), ("KF", 262144, 123731968), ("ubi_kernel", 35651584, 6291456),
                ("ubi", 81788928, 41943040)]
FLAGS = {"flag_boot_rootfs": "0", "flag_last_success": "0", "flag_boot_success": "1", "flag_try_sys1_failed": "0", "flag_try_sys2_failed": "0"}


def require(value, code):
    if not value:
        raise StationError(code)


def source_module(name):
    """Import pure verifier modules, never the instance-pinned installer entry points."""
    path = BUILD / (name + ".py")
    require(path.is_file() and not path.is_symlink(), "FIRMWARE_VERIFIER_SOURCES_REQUIRED")
    key = "teavpn_station_verifier_" + name
    if key not in sys.modules:
        spec = importlib.util.spec_from_file_location(key, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[key] = module
        spec.loader.exec_module(module)
    return sys.modules[key]


def private_file(path):
    path = Path(path).expanduser().absolute()
    require(not path.is_symlink() and not any(p.is_symlink() for p in path.parents), "PRIVATE_PATH_SYMLINK")
    require(path.is_file(), "PRIVATE_FILE_REQUIRED")
    if sys.platform == "win32":
        private.protect(path)
    else:
        require(not path.stat().st_mode & 0o077, "PRIVATE_FILE_PERMISSIONS")
    return path


def digest(path):
    sha, md5, size = hashlib.sha256(), hashlib.md5(), 0
    with private_file(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1048576), b""):
            sha.update(chunk); md5.update(chunk); size += len(chunk)
    return {"size": size, "sha256": sha.hexdigest(), "md5": md5.hexdigest()}


def mtd(raw):
    require(isinstance(raw, bytes) and len(raw) <= 8192, "MTD_TABLE_INVALID")
    result = []
    for line in raw.decode("ascii").splitlines():
        if line.startswith("dev:") or not line:
            continue
        match = re.fullmatch(r'mtd(\d+): ([0-9a-f]{8}) ([0-9a-f]{8}) "([A-Za-z0-9_.-]+)"', line)
        require(match is not None, "MTD_TABLE_INVALID")
        result.append({"device": "mtd" + match[1], "name": match[4], "size": int(match[2], 16), "erase_size": int(match[3], 16)})
    return result


def table(layout):
    return [{"device": "mtd" + str(i), "name": v[0], "size": v[1], "erase_size": 131072} for i, v in enumerate(layout)]


def verify_release(release, unit, cache_dir=None):
    """Portable validation of the same personalized stock-loader proof chain.

    POSIX permissions are checked locally; Windows uses private DACLs. Actual
    final SquashFS modes are established by the builder's hash-bound native proof.
    """
    release = Path(release).absolute()
    require(release.is_dir() and not release.is_symlink(), "PRIVATE_RELEASE_REQUIRED")
    if sys.platform == "win32":
        private.protect(release, directory=True)
    else:
        require(not release.stat().st_mode & 0o077, "PRIVATE_FILE_PERMISSIONS")
    build, initial, profile_tools = (source_module(x) for x in ("build", "initial_wifi", "wifi_profile"))
    lock = build.validate_lock(build.read_json(BUILD / "release-lock.json"))
    require(private.read_json(release / "release-lock.json") == lock, "RELEASE_LOCK_MISMATCH")
    meta = private.read_json(release / "release.json")
    require((meta.get("release"), meta.get("target"), meta.get("profile"), meta.get("bootloader")) ==
            (lock["release"], lock["target"], lock["profile"], "xiaomi-stock"), "RELEASE_PLATFORM_MISMATCH")
    require(meta.get("personalized_private_image") is True and meta.get("profile_id") == unit.get("profile_id")
            and re.fullmatch(r"[a-f0-9]{16}", meta.get("profile_id", "")), "PERSONALIZED_PROFILE_REQUIRED")
    owner = private.read_json(release.parent / "station-owner.json")
    require(all(owner.get(k) == unit.get(k) for k in ("router_id", "factory_fingerprint", "profile_id"))
            and owner.get("created_by") == "station-new-profile-v1", "PROFILE_OWNER_BINDING_REQUIRED")
    by_role = {}
    for item in meta.get("images", []):
        name = item.get("name", "")
        require(name and Path(name).name == name and "ubootmod" not in name and item.get("role") not in by_role, "IMAGE_METADATA_INVALID")
        value = digest(release / name)
        require(value["size"] == item.get("size") and value["sha256"] == item.get("sha256"), "IMAGE_DIGEST_MISMATCH")
        by_role[item["role"]] = {**item, **value, "path": release / name}
    require(set(by_role) == {"teavpn-secure-wifi-initial-install", "teavpn-secure-wifi-sysupgrade"}, "BOTH_PERSONALIZED_STAGES_REQUIRED")
    first, final = by_role["teavpn-secure-wifi-initial-install"], by_role["teavpn-secure-wifi-sysupgrade"]
    require(1048576 <= first["size"] < 35651584 and first["size"] % 131072 == 0, "INITIAL_IMAGE_GEOMETRY_INVALID")
    proof = private.read_json(release / "initial-wifi-proof.json")
    require(proof.get("source_official_sha256") == lock["initial_image"]["sha256"]
            and proof.get("profile_id") == meta["profile_id"] and proof.get("sha256") == first["sha256"]
            and proof.get("size") == first["size"], "INITIAL_SOURCE_PROOF_INVALID")
    candidates = [Path(cache_dir) / lock["initial_image"]["name"]] if cache_dir is not None else []
    if BUILD != BUNDLED_BUILD:
        candidates.append(BUILD.parent / "artifacts" / "cache" / lock["initial_image"]["name"])
    official = next((p for p in candidates if p.is_file() and not p.is_symlink()), None)
    require(official is not None and build.sha256(official) == lock["initial_image"]["sha256"], "VERIFIED_OFFICIAL_SOURCE_CACHE_REQUIRED")
    _, _, kernel, dtb, ramdisk = initial.inspect_fit(initial.extract_ubi(first["path"].read_bytes()))
    _, _, source_kernel, source_dtb, source_ramdisk = initial.inspect_fit(initial.extract_ubi(official.read_bytes()))
    require(kernel.props == source_kernel.props and dtb.props == source_dtb.props, "OFFICIAL_KERNEL_DTB_CHANGED")
    entries = {e.name: e for e in initial.parse_cpio(lzma.decompress(ramdisk.props["data"]))}
    original = {e.name: e for e in initial.parse_cpio(lzma.decompress(source_ramdisk.props["data"]))}
    for name, entry in original.items():
        other = entries.get(name)
        require(other is not None and other.data == entry.data and other.fields == entry.fields, "OFFICIAL_INITRAMFS_CHANGED")
    added_files = {name for name, entry in entries.items() if name not in original and entry.fields[1] & 0o170000 != 0o040000}
    require(added_files == set(profile_tools.BOOTSTRAP_FILES), "UNEXPECTED_INITRAMFS_FILES")
    overlay = private.read_json(release / "release.json")  # Metadata only; no credentials leave this function.
    overlay_items = json.loads(private_file(release / "overlay-manifest.json").read_text())
    require(build.sha256(release / "overlay-manifest.json") == overlay.get("overlay_sha256"), "OVERLAY_PROOF_INVALID")
    overlay_map = {item["path"]: item for item in overlay_items}
    packed = json.loads(private_file(release / "payload-verified.json").read_text())
    require({i["path"]: i["sha256"] for i in packed} == {i["path"]: i["sha256"] for i in overlay_items}, "PACKED_PAYLOAD_PROOF_INVALID")
    # Resuming a unit reuses its immutable release. Self-consistent older
    # manifests must still contain the protections required by this installer.
    wan_hook = "etc/hotplug.d/iface/95-teavpn-dhcp-recheck"
    require(set(build.REQUIRED_OVERLAY) | {wan_hook} <= overlay_map.keys(), "CURRENT_RUNTIME_OVERLAY_REQUIRED")
    require(overlay_map[wan_hook].get("mode") == "0755", "WAN_DHCP_HOOK_EXECUTABLE_REQUIRED")
    for name in build.REQUIRED_EXECUTABLES:
        require(overlay_map.get(name, {}).get("mode") == "0755", "CURRENT_RUNTIME_EXECUTABLE_REQUIRED")
    bootstrap = {i["path"]: i for i in proof.get("bootstrap_manifest", [])}
    require(set(bootstrap) == set(profile_tools.BOOTSTRAP_FILES), "BOOTSTRAP_PROOF_INVALID")
    for name, mode in profile_tools.BOOTSTRAP_FILES.items():
        entry = entries[name]
        sha = hashlib.sha256(entry.data).hexdigest()
        require(sha == bootstrap[name]["sha256"] == overlay_map[name]["sha256"]
                and entry.fields[1] & 0o777 == mode and overlay_map[name]["mode"] == format(mode, "04o"), "BOOTSTRAP_PAIR_MISMATCH")
    profile = profile_tools.validate_profile(json.loads(entries["etc/teavpn/bootstrap.json"].data))
    require(profile["profile_id"] == unit["profile_id"] and profile["lan_ip"] == meta.get("lan_ip") and profile["ssid"] == meta.get("ssid"), "BOOTSTRAP_IDENTITY_MISMATCH")
    final_proof_path = private_file(release / "final-wifi-proof.json")
    require(build.sha256(final_proof_path) == meta.get("final_payload_proof_sha256"), "FINAL_PROOF_DIGEST_MISMATCH")
    final_proof = private.read_json(final_proof_path)
    require(final_proof.get("sysupgrade_sha256") == final["sha256"] and final_proof.get("sysupgrade_size") == final["size"]
            and final_proof.get("keep_d_retains_bootstrap") is True and final_proof.get("markers_absent") is True, "FINAL_PROOF_INVALID")
    native = {i["path"]: i for i in final_proof.get("files", [])}
    require(set(native) == set(profile_tools.BOOTSTRAP_FILES) and len(final_proof.get("files", [])) == 3, "FINAL_BOOTSTRAP_PROOF_INVALID")
    for name, mode in profile_tools.BOOTSTRAP_FILES.items():
        item, expected = native[name], overlay_map[name]
        require(item.get("sha256") == expected["sha256"] and item.get("size") == expected["size"] and item.get("mode") == format(mode, "04o")
                and item.get("uid") == 0 and item.get("gid") == 0 and item.get("type") == "regular", "FINAL_BOOTSTRAP_PERMISSIONS_INVALID")
    require(final_proof.get("keep_d_sha256") == overlay_map["lib/upgrade/keep.d/teavpn"]["sha256"], "UPGRADE_RETENTION_PROOF_INVALID")
    build.validate_sysupgrade_archive(final["path"], lock)
    build.validate_firmware_metadata(private.read_json(release / "firmware-metadata.json"), lock)
    versions = dict(line.split(" - ", 1) for line in private_file(release / "packages.manifest").read_text().splitlines() if " - " in line)
    require(build.REQUIRED_PACKAGES <= versions.keys() and all(versions.get(k) == v for k, v in lock["package_versions"].items()), "PINNED_RUNTIME_PACKAGES_REQUIRED")
    return {"initial": first, "final": final, "profile_id": meta["profile_id"], "lan_ip": meta["lan_ip"], "ssid": meta["ssid"],
            "bootstrap_sha256": bootstrap["etc/teavpn/bootstrap.json"]["sha256"], "release": lock["release"]}


def plan(home, config, router_id):
    readiness.identifier(router_id)
    target = readiness.local_targets(config).get(router_id)
    require(target is not None, "ROUTER_NOT_IN_LOCAL_SCOPE")
    workspace = Path(home) / "devices" / router_id
    unit = private.read_json(workspace / "factory-unit.json")
    require(unit.get("version") == 1 and unit.get("router_id") == router_id
            and re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", unit.get("factory_fingerprint", "")), "UNIT_IDENTITY_INVALID")
    for other in (Path(home) / "devices").glob("*/factory-unit.json"):
        if other.parent.name != router_id:
            record = private.read_json(other)
            require(not unit.get("profile_id") or record.get("profile_id") != unit["profile_id"], "PROFILE_REUSED_BY_ANOTHER_UNIT")
    backup = Path(unit["backup_dir"])
    report = private.read_json(backup / "diagnostics.json")
    require(all(report.get(k) == v for k, v in {"target": target["ip"], "model": "RD23", "factory_firmware": "1.0.90", "remote_hostkey": unit["factory_fingerprint"],
            "complete": True, "read_only": True, "missing_expected_partition_names": []}.items()), "OWN_BACKUP_REQUIRED")
    items = report.get("partitions", [])
    require(len(items) == 13, "THIRTEEN_PARTITIONS_REQUIRED")
    hashes = {}
    for item, expected in zip(items, table(FACTORY_LAYOUT)):
        require(all(item.get(k) == v for k, v in expected.items()) and item.get("complete") is True and item.get("bytes") == expected["size"]
                and item.get("file") == expected["device"] + ".bin" and item.get("remote_hash_matches") is True
                and item.get("remote_hash_algorithm") in ("md5", "sha256") and item.get("local_readback_sha256_matches") is True, "OWN_BACKUP_EVIDENCE_INVALID")
        value = digest(backup / item["file"])
        require(value["size"] == expected["size"] and value["sha256"] == item.get("sha256"), "BACKUP_READBACK_MISMATCH")
        hashes[expected["device"]] = value["md5"]
    release = verify_release(unit["release_dir"], unit, Path(home) / "cache")
    return {"unit": unit, "workspace": workspace, "target": target, "partition_md5": hashes, "table": table(FACTORY_LAYOUT), **release}


class SSH:
    """Optional Paramiko transport with an explicit fingerprint before auth."""
    def __init__(self, route, fingerprint=None):
        try:
            import paramiko
        except ImportError:
            raise StationError("INSTALL_OPTIONAL_PARAMIKO_FIRST") from None
        self.socket = socket.create_connection((route["target"], 22), timeout=8, source_address=(route["source_ip"], 0))
        self.transport = paramiko.Transport(self.socket)
        try:
            self.transport.start_client(timeout=8)
            key = self.transport.get_remote_server_key().asbytes()
            self.fingerprint = "SHA256:" + base64.b64encode(hashlib.sha256(key).digest()).decode().rstrip("=")
            if fingerprint is not None:
                require(self.fingerprint == fingerprint, "UNIT_SSH_HOSTKEY_MISMATCH")
        except Exception:
            self.close()
            raise

    def authenticate(self, password=None):
        password = password if password is not None else getpass.getpass("Текущий пароль root этого роутера (ввод скрыт): ")
        require(bool(password), "ROOT_PASSWORD_REQUIRED")
        try:
            self.transport.auth_password("root", password)
        finally:
            password = None
        require(self.transport.is_authenticated(), "ROOT_AUTHENTICATION_FAILED")

    def command(self, command, limit=65536, sink=None, payload=None, timeout=120):
        channel = self.transport.open_session(timeout=8)
        channel.settimeout(15)
        output, errors, size = bytearray(), bytearray(), 0
        wrapped = command + '\nrc=$?; printf "\\nTEAVPN_RC=%s\\n" "$rc" >&2; exit "$rc"'
        deadline = time.monotonic() + timeout
        try:
            channel.exec_command(wrapped)
            if payload is not None:
                for chunk in iter(lambda: payload.read(65536), b""):
                    channel.sendall(chunk)
            channel.shutdown_write()
            while True:
                require(time.monotonic() < deadline, "SSH_OPERATION_TIMEOUT")
                if channel.recv_ready():
                    data = channel.recv(65536); size += len(data)
                    require(size <= limit, "SSH_OUTPUT_TOO_LARGE")
                    if sink:
                        sink(data)
                    else:
                        output.extend(data)
                if channel.recv_stderr_ready():
                    errors.extend(channel.recv_stderr(4096))
                    require(len(errors) <= 16384, "SSH_DIAGNOSTICS_TOO_LARGE")
                if channel.exit_status_ready() and not channel.recv_ready() and not channel.recv_stderr_ready():
                    break
                time.sleep(0.005)
            require(channel.recv_exit_status() == 0 and errors.endswith(b"\nTEAVPN_RC=0\n"), "SSH_COMMAND_FAILED")
            return bytes(output)
        finally:
            channel.close()

    def upload(self, path, source, expected):
        self.command("umask 077; cat > " + shlex.quote(path), payload=source, limit=0)
        checks = self.command("wc -c < " + shlex.quote(path) + "; md5sum " + shlex.quote(path)).decode().split()
        require(len(checks) >= 2 and checks[0] == str(expected["size"]) and checks[1] == expected["md5"], "REMOTE_UPLOAD_DIGEST_MISMATCH")

    def close(self):
        if hasattr(self, "transport"):
            self.transport.close()
        if hasattr(self, "socket"):
            self.socket.close()


def workspace_unit(home, config, router_id):
    readiness.identifier(router_id)
    target = readiness.local_targets(config).get(router_id)
    require(target is not None, "ROUTER_NOT_IN_LOCAL_SCOPE")
    workspace = private.directory(Path(home) / "devices" / router_id)
    path = workspace / "factory-unit.json"
    unit = private.read_json(path) if path.exists() else {"version": 1, "router_id": router_id}
    require(unit.get("router_id") == router_id and unit.get("version") == 1, "UNIT_IDENTITY_INVALID")
    return {"workspace": workspace, "unit": unit, "target": target}


def trust(home, config, router_id, initial=False, connector=SSH, confirm_fingerprint=None):
    operator_terminal()
    context = plan(home, config, router_id) if initial else workspace_unit(home, config, router_id)
    target = dict(context["target"])
    if initial:
        target["ip"] = context["lan_ip"]
    route = network.audit(target)
    if not initial:
        require(readiness.factory_identity(target, route) is not None, "FACTORY_RD23_1_0_90_REQUIRED")
    field = "initial_fingerprint" if initial else "factory_fingerprint"
    require(field not in context["unit"], "UNIT_SSH_PIN_ALREADY_EXISTS")
    ssh = connector(route)
    try:
        if not confirm_fingerprint:
            print("Отпечаток SSH устройства " + router_id + ": " + ssh.fingerprint)
            print("Сверьте его с независимо полученным отпечатком этого устройства. Этот шаг ещё не вводит пароль.")
        answer = (confirm_fingerprint(router_id, "initial" if initial else "factory", ssh.fingerprint)
                  if confirm_fingerprint else input("Для явного первого доверия введите полный SHA256 отпечаток: "))
        require(isinstance(answer, str) and answer.strip() == ssh.fingerprint, "LOCAL_HOSTKEY_CONFIRMATION_MISSING")
        require(network.audit(target) == route, "LOCAL_ROUTE_CHANGED")
        context["unit"][field] = ssh.fingerprint
        save_unit(context)
        print("Локальный SSH pin сохранён. Пароль и прошивка не менялись.")
    finally:
        ssh.close()


def backup(home, config, router_id, connector=SSH):
    """Only reads the router; never enables SSH or changes its password/NVRAM."""
    operator_terminal()
    context = workspace_unit(home, config, router_id)
    pin = context["unit"].get("factory_fingerprint")
    require(bool(pin), "TRUST_FACTORY_HOSTKEY_FIRST")
    route = network.audit(context["target"])
    require(readiness.factory_identity(context["target"], route) is not None, "FACTORY_RD23_1_0_90_REQUIRED")
    destination = context["workspace"] / "backup"
    expected_report = {"target": context["target"]["ip"], "model": "RD23", "factory_firmware": "1.0.90", "router_id": router_id,
              "remote_hostkey": pin, "read_only": True, "complete": False, "flash_authorized": False, "partitions": [],
              "missing_expected_partition_names": []}
    if destination.exists():
        private.directory(destination)
        report = private.read_json(destination / "diagnostics.json")
        require(all(report.get(key) == expected_report[key] for key in
                    ("target", "model", "factory_firmware", "router_id", "remote_hostkey", "read_only", "flash_authorized", "missing_expected_partition_names")),
                "EXISTING_BACKUP_IDENTITY_MISMATCH")
        require(isinstance(report.get("partitions"), list) and len(report["partitions"]) <= len(FACTORY_LAYOUT), "EXISTING_BACKUP_REPORT_INVALID")
    else:
        private.directory(destination)
        report = expected_report
        private.write_json(destination / "diagnostics.json", report)
    ssh = None
    try:
        ssh = connector(route, pin)
        ssh.authenticate()
        raw = ssh.command("cat /proc/mtd")
        require(mtd(raw) == table(FACTORY_LAYOUT), "FACTORY_MTD_LAYOUT_MISMATCH")
        ssh.command("grep -aq 'mediatek,mt7981' /proc/device-tree/compatible")
        verified = report["partitions"]
        for index, item in enumerate(table(FACTORY_LAYOUT)):
            name = item["device"]
            if index < len(verified):
                previous = verified[index]
                require(all(previous.get(key) == value for key, value in item.items()) and previous.get("file") == name + ".bin"
                        and previous.get("complete") is True and previous.get("bytes") == item["size"]
                        and previous.get("remote_hash_matches") is True and previous.get("remote_hash_algorithm") == "md5"
                        and previous.get("local_readback_sha256_matches") is True, "EXISTING_BACKUP_REPORT_INVALID")
                value = digest(destination / previous["file"])
                remote_md5 = ssh.command("md5sum /dev/" + name).decode("ascii").split()[0]
                require(value["size"] == item["size"] and value["sha256"] == previous.get("sha256") and value["md5"] == remote_md5,
                        "EXISTING_BACKUP_READBACK_OR_REMOTE_MISMATCH")
                print(name + ": reverified", flush=True)
                continue
            existing = destination / (name + ".bin")
            if existing.exists():
                # A crash can occur between atomic .partial rename and receipt
                # update. Adopt that complete read only after live comparison.
                value = digest(existing)
                remote_md5 = ssh.command("md5sum /dev/" + name).decode("ascii").split()[0]
                require(value["size"] == item["size"] and value["md5"] == remote_md5, "UNRECEIPTED_BACKUP_MISMATCH")
                report["partitions"].append({**item, "file": existing.name, "complete": True, "bytes": value["size"], "sha256": value["sha256"],
                    "local_readback_sha256_matches": True, "remote_hash_algorithm": "md5", "remote_hash_matches": True})
                private.write_json(destination / "diagnostics.json", report)
                print(name + ": recovered and verified", flush=True)
                continue
            temp = destination / (name + ".partial")
            if temp.exists():
                private_file(temp)
                # Retain interrupted read evidence; firmware/boot metadata are
                # never retried automatically, but this operation only reads.
                retained = destination / (name + ".partial-" + str(time.time_ns()))
                temp.rename(retained)
            descriptor = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(descriptor, "wb") as output:
                private.protect(temp)
                ssh.command("dd if=/dev/" + name + " bs=65536", limit=item["size"], sink=output.write)
                output.flush(); os.fsync(output.fileno())
            value = digest(temp)
            remote_md5 = ssh.command("md5sum /dev/" + name).decode("ascii").split()[0]
            require(value["size"] == item["size"] and value["md5"] == remote_md5, "BACKUP_STREAM_OR_REMOTE_HASH_MISMATCH")
            filename = name + ".bin"
            temp.rename(destination / filename)
            again = digest(destination / filename)
            require(value == again, "BACKUP_LOCAL_READBACK_MISMATCH")
            report["partitions"].append({**item, "file": filename, "complete": True, "bytes": value["size"], "sha256": value["sha256"],
                "local_readback_sha256_matches": True, "remote_hash_algorithm": "md5", "remote_hash_matches": True})
            private.write_json(destination / "diagnostics.json", report)
            print(name + ": verified", flush=True)
        require(network.audit(context["target"]) == route, "LOCAL_ROUTE_CHANGED")
        report["complete"] = True
        private.write_json(destination / "diagnostics.json", report)
        private.write_json(destination / "station-backup.json", {"version": 1, "router_id": router_id, "complete": True,
                           "partitions": report["partitions"]})
        context["unit"]["backup_dir"] = str(destination)
        save_unit(context)
        print("Все 13 разделов этого устройства сохранены и проверены. Записи на роутер не выполнялись.")
        return report
    finally:
        if ssh:
            ssh.close()


def create_profile(home, config, router_id, **credentials):
    context = workspace_unit(home, config, router_id)
    require(context["unit"].get("factory_fingerprint") and context["unit"].get("backup_dir"), "OWN_PIN_AND_BACKUP_REQUIRED")
    require("profile_id" not in context["unit"], "UNIT_PROFILE_ALREADY_CREATED")
    require(sys.platform != "win32", "PREPARE_PERSONALIZED_RELEASE_ON_BUILDER_MACHINE")
    module = source_module("wifi_profile")
    profile_dir, metadata = module.create_profile(context["workspace"] / "profiles", **credentials)
    context["unit"].update(profile_id=metadata["profile_id"], release_dir=str(profile_dir / "release"))
    private.write_json(profile_dir / "station-owner.json", {
        "router_id": router_id, "factory_fingerprint": context["unit"]["factory_fingerprint"],
        "profile_id": metadata["profile_id"], "created_by": "station-new-profile-v1"})
    save_unit(context)
    print("Создан новый личный профиль. Пароли находятся только в его ACCESS.txt.")
    print("Папка профиля: " + str(profile_dir))
    print("Соберите пару существующим проверенным build_wifi.py --profile с этой папкой. Старые образы не используются.")
    return profile_dir


def link_release(home, config, router_id, release):
    """Link a private bundle prepared for this exact unit on a separate builder."""
    context = workspace_unit(home, config, router_id)
    require(context["unit"].get("factory_fingerprint"), "TRUST_FACTORY_HOSTKEY_FIRST")
    release = Path(release).absolute()
    owner = private.read_json(release.parent / "station-owner.json")
    require(owner.get("router_id") == router_id and owner.get("factory_fingerprint") == context["unit"]["factory_fingerprint"]
            and owner.get("created_by") == "station-new-profile-v1", "PROFILE_OWNER_BINDING_REQUIRED")
    candidate = {**context["unit"], "release_dir": str(release), "profile_id": owner.get("profile_id")}
    verify_release(release, candidate, Path(home) / "cache")
    context["unit"].update(candidate)
    save_unit(context)
    print("Личная сборка привязана к этому устройству; разрешения на прошивку это не даёт.")


def guards(context, raw):
    q = shlex.quote
    require(mtd(raw) == context["table"], "FACTORY_MTD_LAYOUT_MISMATCH")
    lines = ['test "$(cat /proc/mtd)" = ' + q(raw.decode("ascii").rstrip("\n")),
             "bank=; for token in $(cat /proc/cmdline); do case \"$token\" in firmware=*) test -z \"$bank\" || exit 41; bank=$token;; esac; done",
             'test "$bank" = firmware=0', "grep -aq 'mediatek,mt7981' /proc/device-tree/compatible"]
    lines += ['test "$(nvram get ' + k + ')" = ' + v for k, v in FLAGS.items()]
    for name, value in (("mtd0/type", "nand"), ("mtd0/bad_blocks", "0"), ("mtd9/name", "ubi1"), ("mtd9/size", "35651584"),
                        ("mtd9/erasesize", "131072"), ("mtd9/offset", "41943040")):
        lines.append('test "$(cat /sys/class/mtd/' + name + ')" = ' + q(value))
    lines.append('for f in /sys/class/ubi/ubi[0-9]*/mtd_num; do test ! -e "$f" || test "$(cat "$f")" != 9 || exit 41; done')
    for device in ("mtd1", "mtd3", "mtd4", "mtd5", "mtd9"):
        expected = context["partition_md5"][device]
        require(re.fullmatch(r"[a-f0-9]{32}", expected), "BACKUP_DIGEST_INVALID")
        lines.append('test "$(md5sum /dev/' + device + " | cut -d' ' -f1)\" = " + expected)
    needed_kb = (context["initial"]["size"] + 1023) // 1024 + 14336
    lines.extend(["for tool in ubiformat md5sum wc sync reboot nvram sleep; do command -v \"$tool\" >/dev/null || exit 41; done",
                  'test "$(df -Pk /tmp | tail -n 1 | awk \'{print $4}\')" -ge ' + str(needed_kb)])
    return "\n".join(line + " || exit 41" for line in lines) + "\n"


def initial_script(context, raw, folder):
    require(bool(re.fullmatch(r"/tmp/teavpn-station\.[A-Za-z0-9]{6}", folder)), "REMOTE_STAGING_PATH_INVALID")
    q = shlex.quote
    image, status = q(folder + "/image.bin"), q(folder + "/status")
    stage = context["initial"]
    return ("#!/bin/sh\nset -eu\numask 077\nstage=GATES\ntrap 'rc=$?; test \"$rc\" = 0 || printf \"FAILED:%s\\n\" \"$stage\" > " + status + "' 0\n"
            + guards(context, raw)
            + 'test "$(wc -c < ' + image + ')" -eq ' + str(stage["size"]) + "\n"
            + 'test "$(md5sum ' + image + " | cut -d' ' -f1)\" = " + stage["md5"] + "\n"
            + "stage=FLASH\nubiformat /dev/mtd9 -y -f " + image + "\nstage=FLAGS\n"
            + "nvram set boot_wait=on\nnvram set uart_en=1\nnvram set flag_boot_rootfs=1\nnvram set flag_last_success=1\nnvram set flag_boot_success=1\nnvram set flag_try_sys1_failed=0\nnvram set flag_try_sys2_failed=0\nnvram commit\n"
            + "\n".join('test "$(nvram get ' + k + ')" = ' + v for k, v in {**FLAGS, "flag_boot_rootfs": "1", "flag_last_success": "1", "boot_wait": "on", "uart_en": "1"}.items())
            + "\nsync\nprintf 'REBOOTING\\n' > " + status + "\nsync\nsleep 3\nreboot\n")


def final_guards(context, raw, check_space=True):
    require(mtd(raw) == table(FINAL_LAYOUT), "INITIAL_OPENWRT_MTD_LAYOUT_MISMATCH")
    q = shlex.quote
    lines = ["board=$(ubus call system board)", 'test "$(printf \'%s\' "$board" | jsonfilter -e \'@.board_name\')" = ' + q(readiness.BOARD),
             'test "$(printf \'%s\' "$board" | jsonfilter -e \'@.rootfs_type\')" = initramfs',
             'test "$(printf \'%s\' "$board" | jsonfilter -e \'@.kernel\')" = 6.12.112',
             'test "$(printf \'%s\' "$board" | jsonfilter -e \'@.release.version\')" = ' + q(context["release"]),
             'test "$(printf \'%s\' "$board" | jsonfilter -e \'@.release.target\')" = mediatek/filogic',
             'test "$(wifi status | jsonfilter -e \'@.*.up\' | grep -c \'^true$\')" -ge 1',
             'test "$(cat /proc/mtd)" = ' + q(raw.decode("ascii").rstrip("\n")),
             'test "$(sha256sum /etc/teavpn/bootstrap.json | cut -d\' \' -f1)" = ' + context["bootstrap_sha256"],
             'test "$(md5sum /dev/mtd3 | cut -d\' \' -f1)" = ' + context["partition_md5"]["mtd4"],
             "for tool in sysupgrade sha256sum md5sum wc jsonfilter sleep sync; do command -v \"$tool\" >/dev/null || exit 41; done"]
    for i, (name, size, offset) in enumerate(FINAL_LAYOUT):
        for key, value in (("name", name), ("size", str(size)), ("erasesize", "131072"), ("offset", str(offset))):
            lines.append('test "$(cat /sys/class/mtd/mtd' + str(i) + '/' + key + ')" = ' + q(value))
    if check_space:
        needed = (context["final"]["size"] + 1023) // 1024 + 16384
        lines.append('test "$(df -Pk /tmp | tail -n 1 | awk \'{print $4}\')" -ge ' + str(needed))
    return "\n".join(line + " || exit 41" for line in lines) + "\n"


def final_script(context, raw, folder):
    require(bool(re.fullmatch(r"/tmp/teavpn-station\.[A-Za-z0-9]{6}", folder)), "REMOTE_STAGING_PATH_INVALID")
    q = shlex.quote
    image, status, stage = q(folder + "/image.bin"), q(folder + "/status"), context["final"]
    return ("#!/bin/sh\nset -eu\numask 077\nstage=GATES\ntrap 'rc=$?; test \"$rc\" = 0 || printf \"FAILED:%s\\n\" \"$stage\" > " + status + "' 0\n"
            + final_guards(context, raw) + "stage=IMAGE\n"
            + 'test "$(wc -c < ' + image + ')" -eq ' + str(stage["size"]) + "\n"
            + 'test "$(sha256sum ' + image + " | cut -d' ' -f1)\" = " + stage["sha256"] + "\n"
            + 'test "$(md5sum ' + image + " | cut -d' ' -f1)\" = " + stage["md5"] + "\n"
            + "stage=COMPATIBILITY\n/sbin/sysupgrade -T " + image
            + "\nprintf 'UPGRADING\\n' > " + status + "\nsync\nsleep 3\nstage=SYSUPGRADE\n/sbin/sysupgrade -n " + image
            + "\nprintf 'RETURNED\\n' > " + status + "\n")


def operator_terminal():
    require(sys.stdin.isatty() and sys.stdout.isatty(), "LOCAL_OPERATOR_TERMINAL_REQUIRED")


def save_unit(context):
    private.write_json(context["workspace"] / "factory-unit.json", context["unit"])


def recover_final_staging(context, connector=SSH):
    """Recover an interrupted upload only after proving no flash was launched.

    A launched, uncertain or merely in-progress attempt is never rearmed. The
    next install still requires all original gates and local final approval.
    """
    operator_terminal()
    unit = context["unit"]
    attempt = unit.get("final_attempt", {})
    require(attempt.get("state") == "staging_failed" and attempt.get("launch_requested") is not True,
            "FINAL_TRANSFER_RECOVERY_REQUIRES_REVIEW")
    target = dict(context["target"], ip=context["lan_ip"])
    route = network.audit(target)
    pin = unit.get("initial_fingerprint")
    require(bool(pin), "UNIT_PHASE_SSH_PIN_REQUIRED")
    ssh = connector(route, pin)
    try:
        ssh.authenticate()
        raw = ssh.command("cat /proc/mtd")
        # An incomplete upload can itself consume the free space needed by the
        # full gate. Only this check is deferred until the partial file is gone.
        ssh.command("set -eu\n" + final_guards(context, raw, check_space=False))
        active = ssh.command("processes=$(ps w) || exit 41\nprintf '%s\\n' \"$processes\" | grep -E '[s]ysupgrade|[u]biformat|[/]bin/sh /tmp/teavpn-station\\.[A-Za-z0-9]{6}/install.sh' || true")
        require(not active.strip(), "FINAL_TRANSFER_RECOVERY_REQUIRES_REVIEW")
        folders = ssh.command('for folder in /tmp/teavpn-station.??????; do test ! -d "$folder" || printf \'%s\\n\' "$folder"; done').decode("ascii").splitlines()
        require(len(folders) <= 1 and all(re.fullmatch(r"/tmp/teavpn-station\.[A-Za-z0-9]{6}", folder) for folder in folders),
                "FINAL_TRANSFER_RECOVERY_REQUIRES_REVIEW")
        cleanup = ["set -eu"]
        for folder in folders:
            q = shlex.quote(folder)
            files = ssh.command("find " + q + " -mindepth 1 -maxdepth 1 -print").decode("ascii").splitlines()
            # Any script, status or unexpected artifact needs manual review.
            require(set(files) <= {folder + "/image.bin"}, "FINAL_TRANSFER_RECOVERY_REQUIRES_REVIEW")
            cleanup += ["test ! -L " + q,
                        "test ! -e " + q + "/install.sh", "test ! -e " + q + "/status",
                        "test ! -L " + q + "/image.bin",
                        "if test -e " + q + "/image.bin; then test -f " + q + "/image.bin; rm " + q + "/image.bin; fi",
                        "rmdir " + q]
        cleanup += ["test ! -L /tmp/teavpn-station-flash.lock",
                    "if test -e /tmp/teavpn-station-flash.lock; then rmdir /tmp/teavpn-station-flash.lock; fi"]
        require(network.audit(target) == route, "LOCAL_ROUTE_CHANGED")
        ssh.command("\n".join(cleanup))
        ssh.command("set -eu\n" + final_guards(context, raw))
        require(network.audit(target) == route, "LOCAL_ROUTE_CHANGED")
        unit.setdefault("final_transfer_history", []).append({**attempt,
            "recovered_at": datetime.now(timezone.utc).isoformat(), "recovery": "verified_initramfs_upload_only"})
        del unit["final_attempt"]
        save_unit(context)
        print("Прерванная передача образа проверена: запись не запускалась. Частичный файл удалён. Финальная установка снова потребует вашего подтверждения.")
    finally:
        ssh.close()


def install(context, phase, connector=SSH, confirm_install=None):
    operator_terminal()
    require(phase in ("initial", "final"), "INSTALL_PHASE_INVALID")
    unit = context["unit"]
    attempt = phase + "_attempt"
    require(attempt not in unit, "PREVIOUS_FLASH_ATTEMPT_REQUIRES_REVIEW")
    target = dict(context["target"])
    if phase == "final":
        target["ip"] = context["lan_ip"]
    route = network.audit(target)
    if phase == "initial":
        require(readiness.factory_identity(target, route) is not None, "FACTORY_RD23_1_0_90_REQUIRED")
    fingerprint = unit.get("factory_fingerprint" if phase == "initial" else "initial_fingerprint")
    require(fingerprint and re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", fingerprint), "UNIT_PHASE_SSH_PIN_REQUIRED")
    ssh, launched = None, False
    try:
        ssh = connector(route, fingerprint)
        ssh.authenticate()
        raw = ssh.command("cat /proc/mtd")
        guard = guards(context, raw) if phase == "initial" else final_guards(context, raw)
        ssh.command("set -eu\n" + guard)
        require(network.audit(target) == route, "LOCAL_ROUTE_CHANGED")
        if confirm_install is not None:
            require(callable(confirm_install) and confirm_install(unit["router_id"], phase, context["profile_id"]) is True,
                    "LOCAL_OPERATOR_CONFIRMATION_MISSING")
        else:
            phrase = ("INSTALL RD23 " if phase == "initial" else "INSTALL TEAVPN ") + unit["router_id"]
            print("Устройство: " + unit["router_id"] + "; профиль: " + context["profile_id"])
            print("Первый этап пишет только ubi1. Финальный sysupgrade заменяет оба firmware-раздела. Питание не отключать.")
            require(input("Для записи введите " + phrase + ": ").strip() == phrase, "LOCAL_OPERATOR_CONFIRMATION_MISSING")
        unit[attempt] = {"state": "staging", "created_at": datetime.now(timezone.utc).isoformat(), "launch_requested": False}
        save_unit(context)
        folder = ssh.command("umask 077; mkdir /tmp/teavpn-station-flash.lock && mktemp -d /tmp/teavpn-station.XXXXXX", limit=256).decode("ascii").strip()
        require(re.fullmatch(r"/tmp/teavpn-station\.[A-Za-z0-9]{6}", folder), "REMOTE_STAGING_PATH_INVALID")
        unit[attempt]["folder"] = folder
        save_unit(context)
        stage = context[phase]
        # Re-read the source after approval; an edited local image must not upload.
        require(digest(stage["path"])["sha256"] == stage["sha256"], "IMAGE_CHANGED_AFTER_PLAN")
        with private_file(stage["path"]).open("rb") as source:
            ssh.upload(folder + "/image.bin", source, stage)
        script = (initial_script(context, raw, folder) if phase == "initial" else final_script(context, raw, folder)).encode("ascii")
        script_meta = {"size": len(script), "md5": hashlib.md5(script).hexdigest()}
        ssh.upload(folder + "/install.sh", io.BytesIO(script), script_meta)
        check = "set -eu\n" + guard + "\nchmod 500 " + shlex.quote(folder + "/install.sh") + "\nchmod 400 " + shlex.quote(folder + "/image.bin")
        if phase == "final":
            check += "\n/sbin/sysupgrade -T " + shlex.quote(folder + "/image.bin")
        ssh.command(check)
        unit[attempt].update(state="launching", folder=folder, launch_requested=True)
        save_unit(context)
        launched = True
        ssh.command("( trap '' HUP; /bin/sh " + shlex.quote(folder + "/install.sh") + " ) </dev/null >" + shlex.quote(folder + "/install.log") + " 2>&1 &")
        deadline = time.monotonic() + 90
        status = "UNKNOWN"
        while time.monotonic() < deadline:
            status = ssh.command("test ! -f " + shlex.quote(folder + "/status") + " || cat " + shlex.quote(folder + "/status"), limit=128).decode("ascii").strip()
            if status in ("REBOOTING", "UPGRADING", "RETURNED") or status.startswith("FAILED:"):
                break
            time.sleep(1)
        if status not in ("REBOOTING", "UPGRADING"):
            raise StationError("FLASH_OUTCOME_UNKNOWN_OR_FAILED_DO_NOT_RETRY")
        unit[attempt]["state"] = "scheduled"
        save_unit(context)
        print("Запись запущена; окончание ещё не подтверждено. Не повторяйте установку. Через 3–5 минут подключитесь к " + context["ssid"] + ".")
        return status
    except Exception:
        if attempt in unit:
            unit[attempt]["state"] = "unknown" if launched else "staging_failed"
            save_unit(context)
        if launched:
            raise StationError("FLASH_OUTCOME_UNKNOWN_DO_NOT_RETRY") from None
        raise
    finally:
        if ssh:
            ssh.close()


def check_final(context, connector=SSH, confirm_fingerprint=None):
    operator_terminal()
    target = {**context["target"], "ip": context["lan_ip"]}
    route = network.audit(target)
    pin = context["unit"].get("final_fingerprint")
    ssh = connector(route, pin)
    try:
        if not pin:
            if not confirm_fingerprint:
                print("Отпечаток финального OpenWrt: " + ssh.fingerprint)
            answer = (confirm_fingerprint(context["unit"]["router_id"], "final", ssh.fingerprint)
                      if confirm_fingerprint else input("Введите полный SHA256 отпечаток для явного доверия: "))
            require(isinstance(answer, str) and answer.strip() == ssh.fingerprint, "LOCAL_HOSTKEY_CONFIRMATION_MISSING")
        ssh.authenticate()
        board = json.loads(ssh.command("ubus call system board"))
        require(board.get("board_name") == readiness.BOARD and board.get("rootfs_type") == "squashfs"
                and board.get("release", {}).get("version") == context["release"]
                and board.get("release", {}).get("target") == "mediatek/filogic", "FINAL_BOOT_NOT_CONFIRMED")
        ssh.command('set -eu\ntest "$(sha256sum /etc/teavpn/bootstrap.json | cut -d\' \' -f1)" = ' + context["bootstrap_sha256"]
                    + '\ntest "$(md5sum /dev/mtd3 | cut -d\' \' -f1)" = ' + context["partition_md5"]["mtd4"])
        require(network.audit(target) == route, "LOCAL_ROUTE_CHANGED")
        context["unit"]["final_fingerprint"] = ssh.fingerprint
        context["unit"]["final_boot_verified"] = True
        save_unit(context)
        result = {"final_boot_verified": True, "router_id": context["unit"]["router_id"], "profile_verified": True, "vpn_activated": False}
        print(json.dumps(result))
        return result
    finally:
        ssh.close()


def fetch_official(home, opener=None):
    """Explicit bounded fetch of one pinned public image, never a cloud job URL."""
    build = source_module("build")
    lock = build.validate_lock(build.read_json(BUILD / "release-lock.json"))
    cache = private.directory(Path(home) / "cache")
    destination = cache / lock["initial_image"]["name"]
    if destination.exists():
        require(not destination.is_symlink() and build.sha256(destination) == lock["initial_image"]["sha256"], "OFFICIAL_CACHE_DIGEST_MISMATCH")
        return destination
    from .client import NoRedirect
    client = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    url = lock["base_url"] + lock["initial_image"]["name"]
    request = urllib.request.Request(url, headers={"User-Agent": "TeaVPN-Station-Official-Source/0.1"})
    descriptor, name = tempfile.mkstemp(prefix=".official-", dir=cache)
    temporary = Path(name)
    size, sha = 0, hashlib.sha256()
    try:
        with os.fdopen(descriptor, "wb") as target:
            private.protect(temporary)
            with client.open(request, timeout=20) as response:
                require(response.status == 200 and response.geturl() == url, "OFFICIAL_SOURCE_REDIRECT_REJECTED")
                for chunk in iter(lambda: response.read(65536), b""):
                    size += len(chunk)
                    require(size <= 64 * 1024 * 1024, "OFFICIAL_SOURCE_TOO_LARGE")
                    target.write(chunk); sha.update(chunk)
            target.flush(); os.fsync(target.fileno())
        require(sha.hexdigest() == lock["initial_image"]["sha256"], "OFFICIAL_SOURCE_DIGEST_MISMATCH")
        os.replace(temporary, destination)
        private.protect(destination)
        return destination
    except (urllib.error.URLError, OSError) as exc:
        if isinstance(exc, urllib.error.HTTPError):
            exc.close()
        raise StationError("OFFICIAL_SOURCE_DOWNLOAD_FAILED") from None
    finally:
        temporary.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Локальный RD23 driver; без облачного запуска и автоматических повторов.")
    parser.add_argument("action", choices=("fetch-official", "trust-factory", "backup", "create-profile", "link-release", "plan", "install-initial", "trust-initial", "install-final", "check-final"))
    parser.add_argument("--home", type=Path)
    parser.add_argument("--router-id")
    parser.add_argument("--release-dir", type=Path, help="Local personalized release folder for link-release only")
    args = parser.parse_args(argv)
    try:
        home = private.directory(args.home or private.default_home())
        if args.action == "fetch-official":
            fetch_official(home)
            print("Официальный initial-image сохранён и проверен по закреплённому SHA256. Устройство не подключалось.")
            return 0
        require(bool(args.router_id), "EXPLICIT_ROUTER_ID_REQUIRED")
        config = private.read_json(home / "config.json")
        if args.action == "trust-factory":
            trust(home, config, args.router_id)
        elif args.action == "backup":
            backup(home, config, args.router_id)
        elif args.action == "create-profile":
            create_profile(home, config, args.router_id)
        elif args.action == "link-release":
            require(args.release_dir is not None, "EXPLICIT_PRIVATE_RELEASE_REQUIRED")
            link_release(home, config, args.router_id, args.release_dir)
        elif args.action == "trust-initial":
            trust(home, config, args.router_id, initial=True)
        else:
            context = plan(home, config, args.router_id)
            if args.action == "plan":
                print(json.dumps({"validated": True, "router_id": args.router_id, "profile_id": context["profile_id"],
                                  "backup_partitions_verified": 13, "both_images_verified": True, "flash_authorized": False}))
            elif args.action == "check-final":
                check_final(context)
            else:
                install(context, "initial" if args.action == "install-initial" else "final")
        return 0
    except KeyboardInterrupt:
        print("Остановлено. Если запись уже запускалась, исход неизвестен: не повторять и не перезагружать.", file=sys.stderr)
    except StationError as exc:
        print(exc.code, file=sys.stderr)
    except Exception:
        # Paramiko, JSON and verifier exceptions may contain private values.
        print("LOCAL_FACTORY_OPERATION_FAILED_NO_AUTOMATIC_RETRY", file=sys.stderr)
    return 2
