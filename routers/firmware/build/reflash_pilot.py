#!/usr/bin/env python3
"""Prepare/check an offline pilot reflash; --apply alone writes the router.

This entry point upgrades the already installed, pinned squashfs OpenWrt. It
never invokes the factory/initramfs installers or replaces the bootloader.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import inspect
import io
import json
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import tarfile
import time
import uuid

import build
import build_wifi
from backup_rd23 import parse_mtd
from update_network_split import (DEFAULT_CARD, DEFAULT_PIN, ROOT, connect,
                                  direct_network, private_write, read_password, remote)

HOST = "192.168.32.1"
VPN_HOST = "192.168.33.1"
BOARD = "xiaomi,mi-router-ax3000t"
FACTORY_SHA256 = "c4d02062701e9133598adad079c14ac0cbc73b18cb8f4f0cee252270a159c5c5"
FINAL_FINGERPRINT = "SHA256:xgIYwPcnebqz/71bf4HlB8L7Jqz65v0uO9lN1lpITjI"
DEVICE_ID = "eecdf0a2-eb28-46af-a36d-381d5b7488e7"
DEFAULT_BUNDLE = ROOT / "artifacts/pilot-reflash"
DEFAULT_BACKUP = ROOT / "artifacts/backups/rd23-20261106-034414-ii6i6pa4"
MTD_LAYOUT = [
    ("BL2", 1048576, 0), ("Nvram", 262144, 1048576), ("Bdata", 262144, 1310720),
    ("Factory", 2097152, 1572864), ("FIP", 2097152, 3670016),
    ("crash", 262144, 5767168), ("crash_log", 262144, 6029312),
    ("KF", 262144, 123731968), ("ubi_kernel", 35651584, 6291456), ("ubi", 81788928, 41943040),
]
FACTORY_LAYOUT = [("spi0.0", 134217728), ("BL2", 1048576), ("Nvram", 262144),
                  ("Bdata", 262144), ("Factory", 2097152), ("FIP", 2097152),
                  ("crash", 262144), ("crash_log", 262144), ("ubi", 35651584),
                  ("ubi1", 35651584), ("overlay", 33554432), ("data", 12582912), ("KF", 262144)]
PRESERVED = ("etc/teavpn/device.json", "etc/teavpn/settings.json", "etc/teavpn/fleet.json", "etc/teavpn/fleet-jobs.json")
KEY_RE = r"etc/dropbear/dropbear_(?:rsa|dss|ecdsa|ed25519)_host_key"


def require(value, code):
    if not value:
        raise ValueError(code)


def private_path(path, directory=False):
    path = Path(path).absolute()
    require(not any(p.is_symlink() for p in (path, *path.parents)), "private_path_symlink")
    require((path.is_dir() if directory else path.is_file()) and not path.stat().st_mode & 0o077,
            "private_path_permissions")
    return path


def digest(path):
    value = hashlib.sha256()
    with private_path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def read_json(path):
    path = private_path(path)
    require(path.stat().st_size <= 1024 * 1024, "metadata_size")
    return json.loads(path.read_bytes())


def verify_backup(directory):
    """Rehash all thirteen original partitions, without old image constants."""
    directory = private_path(directory, True)
    report = read_json(directory / "diagnostics.json")
    require(all(report.get(k) == v for k, v in {"target": "192.168.31.1", "model": "RD23",
        "factory_firmware": "1.0.90", "complete": True, "read_only": True,
        "missing_expected_partition_names": []}.items()), "original_backup_identity")
    partitions = report.get("partitions", [])
    require(len(partitions) == len(FACTORY_LAYOUT), "original_backup_count")
    for index, (record, (name, size)) in enumerate(zip(partitions, FACTORY_LAYOUT)):
        filename = "mtd" + str(index) + ".bin"
        require(all(record.get(k) == v for k, v in {"device": "mtd" + str(index), "name": name,
            "size": size, "bytes": size, "erase_size": 131072, "file": filename, "complete": True,
            "local_readback_sha256_matches": True, "remote_hash_matches": True}.items()), "original_backup_evidence")
        require(record.get("remote_hash_algorithm") in ("md5", "sha256"), "original_backup_remote_hash")
        path = private_path(directory / filename)
        require(path.stat().st_size == size and digest(path) == record.get("sha256"), "original_backup_readback")
        if name == "Factory":
            require(record["sha256"] == FACTORY_SHA256, "original_backup_factory_identity")
    return digest(directory / "diagnostics.json")


def verify_release(directory):
    directory = private_path(directory, True)
    lock = build.validate_lock(build.read_json(build.LOCK_PATH))
    metadata = build_wifi.verify(directory, lock)
    require(metadata.get("ssid") == "teavpn_5" and metadata.get("lan_ip") == HOST,
            "three_network_release_required")
    image = next(i for i in metadata["images"] if i["role"] == build_wifi.FINAL_ROLE)
    require(image["name"].endswith("-squashfs-sysupgrade.bin") and 1024 * 1024 <= image["size"] <= 64 * 1024 * 1024,
            "sysupgrade_image_required")
    return metadata, image


def prepare(bundle, release, backup):
    metadata, image = verify_release(release)
    report_hash = verify_backup(backup)
    bundle = Path(bundle).absolute()
    require(not (bundle / "run-state.json").exists(), "retain_previous_reflash_record")
    plan = {"version": 1, "host": HOST, "device_id": DEVICE_ID, "board": BOARD,
            "factory_sha256": FACTORY_SHA256, "fingerprint": FINAL_FINGERPRINT,
            "release": str(Path(release).absolute()), "release_sha256": digest(Path(release) / "release.json"),
            "backup": str(Path(backup).absolute()), "backup_report_sha256": report_hash,
            "profile_id": metadata["profile_id"], "image": image}
    private_write(bundle / "manifest.json", json.dumps(plan, indent=2).encode())
    python = ROOT / "artifacts/tools/quick-installer-venv/bin/python"
    for name, action in (("Reflash-Router.command", "--apply"), ("Check-Router.command", "--verify-postboot")):
        command = " ".join(shlex.quote(str(v)) for v in (python, Path(__file__).resolve(), "--bundle", bundle, action, "--wait-for-router", "600"))
        # Keep the offline result visible when launched from Finder.
        launcher = "#!/bin/bash\nset -u\n" + command + "\nresult=$?\n"
        if action == "--apply":
            checker = " ".join(shlex.quote(str(v)) for v in (python, Path(__file__).resolve(), "--bundle", bundle,
                "--verify-postboot", "--wait-for-router", "600"))
            launcher += ("if [ \"$result\" -eq 0 ]; then\n"
                "  printf '\\nПодключитесь к tea_5 с прежним паролем Wi-Fi. Проверка после перезагрузки начнётся автоматически.\\n'\n"
                "  sleep 30\n"
                "  for attempt in 1 2 3 4 5 6; do\n"
                "    " + checker + "\n"
                "    result=$?\n"
                "    [ \"$result\" -ne 0 ] || break\n"
                "    sleep 10\n"
                "  done\n"
                "fi\n")
        launcher += "printf '\\nНажмите Enter, чтобы закрыть окно.'\nread -r _\nexit \"$result\"\n"
        private_write(bundle / name, launcher.encode())
        (bundle / name).chmod(0o700)
    return load_bundle(bundle)


def load_bundle(bundle):
    bundle = private_path(bundle, True)
    plan = read_json(bundle / "manifest.json")
    require(all(plan.get(k) == v for k, v in {"version": 1, "host": HOST, "board": BOARD,
        "device_id": DEVICE_ID, "factory_sha256": FACTORY_SHA256, "fingerprint": FINAL_FINGERPRINT}.items()), "pilot_manifest_identity")
    metadata, image = verify_release(plan["release"])
    require(plan["image"] == image and plan["profile_id"] == metadata["profile_id"]
        and plan["release_sha256"] == digest(Path(plan["release"]) / "release.json"), "release_changed")
    require(verify_backup(plan["backup"]) == plan["backup_report_sha256"], "original_backup_changed")
    return plan


def validate_board(value):
    require(value.get("board_name") == BOARD and value.get("rootfs_type") == "squashfs"
        and value.get("kernel") == "6.12.112" and value.get("release", {}).get("version") == "25.12.6"
        and value.get("release", {}).get("target") == "mediatek/filogic", "installed_pilot_board_required")


def validate_mtd(raw):
    expected = [{"device": "mtd" + str(i), "name": name, "size": size, "erase_size": 131072}
                for i, (name, size, _) in enumerate(MTD_LAYOUT)]
    require(parse_mtd(raw) == expected, "installed_pilot_mtd_layout")


def snapshot(device_id, root="/"):
    """Executed unchanged on the router; no credentials go to stdout logs."""
    import base64
    import hashlib
    import json
    from pathlib import Path
    import re

    base = Path(root)
    names = ["etc/teavpn/device.json", "etc/teavpn/settings.json", "etc/teavpn/fleet.json", "etc/teavpn/fleet-jobs.json"]
    key_dir = base / "etc/dropbear"
    if key_dir.is_symlink():
        raise ValueError("hostkey_directory_symlink")
    keys = sorted(key_dir.glob("dropbear_*_host_key"))
    if not keys:
        raise ValueError("missing_preserved_hostkeys")
    names += [str(path.relative_to(base)) for path in keys]
    files, sources = {}, {}
    for name in names:
        if name.startswith("etc/dropbear/") and not re.fullmatch(r"etc/dropbear/dropbear_(?:rsa|dss|ecdsa|ed25519)_host_key", name):
            raise ValueError("unknown_hostkey_file")
        path = base / name
        if any(item.is_symlink() for item in (path, *path.parents)):
            raise ValueError("preservation_symlink")
        if not path.exists():
            if name == "etc/teavpn/device.json":
                raise ValueError("missing_device_binding")
            sources[name] = None
            if name != "etc/teavpn/settings.json":
                continue
            raw = b"{}"
        else:
            if not path.is_file() or path.stat().st_size > 262144:
                raise ValueError("preservation_file_bounds")
            raw = path.read_bytes()
            sources[name] = hashlib.sha256(raw).hexdigest()
        if name.endswith(".json"):
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise ValueError("preservation_json_object")
            if name == "etc/teavpn/device.json" and (value.get("id") != device_id or not isinstance(value.get("access_token"), str) or not value["access_token"]):
                raise ValueError("wrong_pilot_binding")
            if name == "etc/teavpn/settings.json":
                value.update(enabled=True, allow_vpn_direct=False)
                raw = json.dumps(value, separators=(",", ":")).encode()
        files[name] = {"data": base64.b64encode(raw).decode(), "sha256": hashlib.sha256(raw).hexdigest()}
    return {"files": files, "sources": sources}


def preservation_archive(value):
    require("etc/teavpn/device.json" in value["files"] and "etc/teavpn/settings.json" in value["files"], "preservation_identity_required")
    require(any(re.fullmatch(KEY_RE, name) for name in value["files"]), "preservation_hostkey_required")
    result = io.BytesIO()
    with tarfile.open(fileobj=result, mode="w:gz") as archive:
        for name, record in sorted(value["files"].items()):
            require(name in PRESERVED or re.fullmatch(KEY_RE, name), "preservation_path_forbidden")
            raw = base64.b64decode(record["data"], validate=True)
            require(hashlib.sha256(raw).hexdigest() == record["sha256"], "preservation_hash")
            item = tarfile.TarInfo(name)
            item.size, item.mode, item.uid, item.gid = len(raw), 0o600, 0, 0
            archive.addfile(item, io.BytesIO(raw))
    return result.getvalue()


def python_call(function, *args):
    return ("import json\n" + inspect.getsource(function) + "\nprint(json.dumps(" + function.__name__
            + "(" + ", ".join(repr(value) for value in args) + ")))\n").encode()


def board_guards(mtd_raw):
    q = shlex.quote
    lines = ["board=$(ubus call system board)"]
    for field, value in (("board_name", BOARD), ("rootfs_type", "squashfs"), ("kernel", "6.12.112"),
                         ("release.version", "25.12.6"), ("release.target", "mediatek/filogic")):
        lines.append('test "$(printf \'%s\' "$board" | jsonfilter -e ' + q("@." + field) + ')" = ' + q(value))
    lines.append('test "$(cat /proc/mtd)" = ' + q(mtd_raw.decode("ascii").rstrip("\n")))
    for i, (name, size, offset) in enumerate(MTD_LAYOUT):
        for key, value in (("name", name), ("size", size), ("offset", offset), ("erasesize", 131072)):
            lines.append('test "$(cat /sys/class/mtd/mtd' + str(i) + "/" + key + ')" = ' + q(str(value)))
    lines.append('test "$(sha256sum /dev/mtd3 | cut -d\' \' -f1)" = ' + FACTORY_SHA256)
    return "\n".join(line + " || exit 41" for line in lines) + "\n"


def transaction_script(plan, mtd_raw, folder, snapshot_value, archive_hash):
    q = shlex.quote
    image, archive, status = (q(folder + "/" + name) for name in ("image.bin", "preserve.tar.gz", "status"))
    lines = ["#!/bin/sh", "set -eu", "umask 077", "stage=GATES",
        "trap 'rc=$?; test \"$rc\" = 0 || printf \"FAILED:%s\\n\" \"$stage\" > " + status + "' 0",
        board_guards(mtd_raw), "stage=PAYLOAD",
        'test "$(wc -c < ' + image + ')" -eq ' + str(plan["image"]["size"]),
        'test "$(sha256sum ' + image + ' | cut -d\' \' -f1)" = ' + plan["image"]["sha256"],
        'test "$(sha256sum ' + archive + ' | cut -d\' \' -f1)" = ' + archive_hash, "stage=IDENTITY"]
    for name, sha in sorted(snapshot_value["sources"].items()):
        path = q("/" + name)
        lines.append("test ! -L " + path)
        lines.append('test "$(sha256sum ' + path + ' | cut -d\' \' -f1)" = ' + sha if sha else "test ! -e " + path)
    lines += ["stage=COMPATIBILITY", "/sbin/sysupgrade -T -f " + archive + " " + image,
              "printf 'UPGRADING\\n' > " + status, "sync", "sleep 3", "stage=SYSUPGRADE",
              # -f makes the whitelist the complete restored overlay; the old
              # LAN/WAN/firewall/bootstrap settings are never auto-retained.
              "/sbin/sysupgrade -n -f " + archive + " " + image,
              "printf 'RETURNED\\n' > " + status, "exit 42"]
    return "\n".join(lines) + "\n"


def pinned_connect(pin, card, host=HOST, postboot=False):
    # The image uses a separate, directly attached VPN subnet. This alternate
    # address is allowed for read-only postboot checks only, never for flashing.
    require(host == HOST or postboot and host == VPN_HOST, "pilot_target_address_forbidden")
    value = read_json(pin)
    require(value.get("host") == HOST and value.get("fingerprint") == FINAL_FINGERPRINT and value.get("factory_sha256") == FACTORY_SHA256
        and value.get("physical_factory_bytes_match_verified_backup") is True, "final_pilot_pin_required")
    direct_network(host)
    if host == HOST:
        return connect(host, pin, card)
    import logging
    import paramiko
    logging.getLogger("paramiko").setLevel(logging.CRITICAL)
    transport = paramiko.Transport(socket.create_connection((host, 22), timeout=8))
    try:
        transport.start_client(timeout=10)
        fingerprint = "SHA256:" + base64.b64encode(hashlib.sha256(transport.get_remote_server_key().asbytes()).digest()).decode().rstrip("=")
        require(fingerprint == FINAL_FINGERPRINT, "postboot_ssh_hostkey_changed")
        # Authenticate only after the preserved pilot key has been checked.
        transport.auth_password("root", read_password(card))
        return transport
    except BaseException:
        transport.close()
        raise


def local_ipv4_addresses():
    """Show why a wait continues even when macOS hides the current SSID."""
    try:
        result = subprocess.run(["/sbin/ifconfig", "-a"], capture_output=True, text=True, timeout=5)
        addresses = []
        for section in re.split(r"(?m)^(?=[a-zA-Z0-9_.-]+:)", result.stdout):
            match = re.match(r"(en[0-9]+):", section)
            if match and "status: active" in section:
                addresses += [match[1] + " " + address for address in re.findall(r"(?m)^\s+inet ([0-9.]+)\b", section)]
        return ", ".join(addresses) or "IPv4 ещё не получен"
    except (OSError, subprocess.SubprocessError):
        return "IPv4 пока неизвестен"


def reachable_host(postboot=False):
    for host in ((HOST, VPN_HOST) if postboot else (HOST,)):
        try:
            direct_network(host)
            with socket.create_connection((host, 22), timeout=3):
                return host
        except (OSError, ValueError):
            continue
    return None


def wait_for_router(seconds, postboot=False):
    """A Finder launcher may start before the owner switches Wi-Fi networks."""
    deadline = time.monotonic() + seconds
    previous_addresses = None
    while True:
        host = reachable_host(postboot)
        if host:
            return host
        require(time.monotonic() < deadline, "router_not_reachable_connect_TeaVPN_WiFi_or_LAN")
        addresses = local_ipv4_addresses()
        if addresses != previous_addresses:
            print("Ожидаю TeaVPN. Сейчас IPv4 Mac: " + addresses + ".", flush=True)
            if postboot:
                print("Для проверки выберите Wi-Fi с точным именем tea_5 (адрес Mac 192.168.32.x) или teavpn_5 (192.168.33.x).", flush=True)
                print("Адрес 192.168.1.x не соответствует ожидаемым подсетям TeaVPN; через такое подключение проверка пока недоступна.", flush=True)
            else:
                print("Подключите Mac к текущему Wi-Fi или LAN TeaVPN: нужен адрес 192.168.32.x.", flush=True)
            print("Кабель от основного роутера оставьте в WAN TeaVPN.", flush=True)
            previous_addresses = addresses
        time.sleep(3)


def postboot_probe(expected, root="/"):
    """Sanitized health evidence, separate from client Wi-Fi traffic testing."""
    import hashlib
    import json
    from pathlib import Path
    import sys
    import time
    sys.path.insert(0, "/usr/lib/teavpn")
    import core
    import networking
    base = Path(root)
    retained = all((base / name).is_file() and not (base / name).is_symlink()
                   and hashlib.sha256((base / name).read_bytes()).hexdigest() == sha
                   for name, sha in expected.items() if name not in ("etc/teavpn/settings.json", "etc/teavpn/fleet-jobs.json"))
    wifi = networking.wifi_roles(networking.read_packages()["wireless"])
    names = {role: value[1].get("ssid") for role, value in wifi.items() if value[1].get("disabled", "0") == "0"}
    vpn = core.local_vpn_state()
    wan = core.ubus("network.interface.wan", "status", check=False)
    direct = core.command(["curl", "--fail", "--silent", "--show-error", "--connect-timeout", "4", "--max-time", "8", "--output", "/dev/null", "https://www.gstatic.com/generate_204"], check=False, timeout=10)
    return {"retained_identity": retained, "ssids": names, "three_networks": names == networking.DEFAULT_SSIDS,
            "wan_up": wan.get("up") is True, "router_internet": direct.returncode == 0,
            "subscription_lifetime": vpn["subscription"]["status"] == "lifetime" and not vpn["subscription"].get("expiresAt"),
            "vpn_enabled": vpn["enabled"], "vpn_connected": vpn["connected"],
            "vpn_fail_closed": not bool(core.settings().get("allow_vpn_direct")),
            "client_wifi_traffic_verified": False, "checked_at": int(time.time())}


def verify_postboot(bundle, pin, card, host=None):
    state = read_json(bundle / "run-state.json")
    require(state.get("stage") in ("launch_pending", "launched", "verified"), "no_recorded_reflash")
    host = host or reachable_host(postboot=True)
    require(host is not None, "router_not_reachable_connect_tea_5_or_teavpn_5")
    transport = pinned_connect(pin, card, host, postboot=True)
    try:
        validate_board(json.loads(remote(transport, "ubus call system board")))
        result = json.loads(remote(transport, "/usr/bin/python3 -", python_call(postboot_probe, state["preserved"])))
        result["checked_via"] = host
        private_write(bundle / "postboot-result.json", json.dumps(result, indent=2).encode())
        healthy = all(result.get(key) for key in ("retained_identity", "three_networks", "wan_up", "router_internet", "subscription_lifetime", "vpn_enabled", "vpn_connected", "vpn_fail_closed"))
        if healthy:
            state["stage"] = "verified"
            private_write(bundle / "run-state.json", json.dumps(state, indent=2).encode())
        print(json.dumps(result, ensure_ascii=False))
        return 0 if healthy else 2
    finally:
        transport.close()


def apply(bundle, plan, pin, card):
    previous = read_json(bundle / "run-state.json") if (bundle / "run-state.json").exists() else None
    require(previous is None or previous.get("stage") == "staging", "reflash_already_staged_use_Check-Router.command")
    transport = pinned_connect(pin, card)
    try:
        validate_board(json.loads(remote(transport, "ubus call system board")))
        mtd_raw = remote(transport, "cat /proc/mtd")
        validate_mtd(mtd_raw)
        remote(transport, "set -eu\n" + board_guards(mtd_raw))
        if previous:
            # Only a staging failure is retryable. The state is changed to
            # launch_pending before the detached command is ever sent.
            old_job = previous.get("job", "")
            require(re.fullmatch(r"/tmp/teavpn-reflash-[0-9a-f]{16}", old_job), "invalid_staging_record")
            remote(transport, "set -eu\ntest ! -e " + shlex.quote(old_job + "/status") + "\nrm -rf "
                   + shlex.quote(old_job) + "\nrmdir /tmp/teavpn-pilot-reflash.lock")
            (bundle / "run-state.json").unlink()
        required_kb = (plan["image"]["size"] + 1023) // 1024 + 24576
        remote(transport, 'test "$(df -Pk /tmp | tail -n 1 | awk \'{print $4}\')" -ge ' + str(required_kb))
        value = json.loads(remote(transport, "/usr/bin/python3 -", python_call(snapshot, DEVICE_ID)))
        archive = preservation_archive(value)
        archive_hash = hashlib.sha256(archive).hexdigest()
        private_write(bundle / "preserve.tar.gz", archive)
        folder = "/tmp/teavpn-reflash-" + uuid.uuid4().hex[:16]
        remote(transport, "umask 077; mkdir /tmp/teavpn-pilot-reflash.lock && mkdir " + shlex.quote(folder))
        state = {"stage": "staging", "job": folder, "image_sha256": plan["image"]["sha256"],
                 "preserved": {name: record["sha256"] for name, record in value["files"].items()}}
        private_write(bundle / "run-state.json", json.dumps(state, indent=2).encode())
        image = Path(plan["release"]) / plan["image"]["name"]
        require(digest(image) == plan["image"]["sha256"], "image_changed_before_upload")
        remote(transport, "umask 077; cat > " + shlex.quote(folder + "/image.bin"), image.read_bytes())
        remote(transport, "umask 077; cat > " + shlex.quote(folder + "/preserve.tar.gz"), archive)
        script = transaction_script(plan, mtd_raw, folder, value, archive_hash).encode()
        remote(transport, "umask 077; cat > " + shlex.quote(folder + "/install.sh"), script)
        remote(transport, "set -eu\n" + 'test "$(sha256sum ' + shlex.quote(folder + "/install.sh")
            + ' | cut -d\' \' -f1)" = ' + hashlib.sha256(script).hexdigest()
            + "\nchmod 500 " + shlex.quote(folder + "/install.sh"))
        print("Полная перепрошивка подготовлена. Не отключайте питание роутера 5 минут.", flush=True)
        # Write the uncertain state before starting: a lost SSH reply must never
        # make the launcher automatically issue a second sysupgrade.
        state["stage"] = "launch_pending"
        private_write(bundle / "run-state.json", json.dumps(state, indent=2).encode())
        remote(transport, "( trap '' HUP; exec /bin/sh " + shlex.quote(folder + "/install.sh")
            + " ) </dev/null >" + shlex.quote(folder + "/install.log") + " 2>&1 &")
        status = ""
        for _ in range(15):
            status = remote(transport, "test ! -f " + shlex.quote(folder + "/status") + " || cat " + shlex.quote(folder + "/status")).decode().strip()
            if status:
                break
            time.sleep(1)
        require(status == "UPGRADING", "upgrade_not_confirmed_do_not_repeat_" + (status or "unknown"))
        state["stage"] = "launched"
        private_write(bundle / "run-state.json", json.dumps(state, indent=2).encode())
        print("Перепрошивка запущена; завершение ещё не проверено.")
        print("Через 5 минут подключитесь к tea_5 со своим прежним паролем и запустите Check-Router.command.")
        print("Панель: http://192.168.32.1/teavpn/. Повторно Reflash-Router.command не запускайте.")
        return 0
    finally:
        transport.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--prepare", action="store_true")
    action.add_argument("--apply", action="store_true")
    action.add_argument("--verify-postboot", action="store_true")
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE)
    parser.add_argument("--release", type=Path)
    parser.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP)
    parser.add_argument("--pin", type=Path, default=DEFAULT_PIN)
    parser.add_argument("--card", type=Path, default=DEFAULT_CARD)
    parser.add_argument("--wait-for-router", type=int, choices=range(1, 1801), metavar="SECONDS")
    args = parser.parse_args(argv)
    try:
        if args.prepare:
            require(args.release is not None, "release_argument_required")
            prepare(args.bundle, args.release, args.backup_dir)
        else:
            plan = load_bundle(args.bundle)
            host = None
            if args.wait_for_router and (args.apply or args.verify_postboot):
                host = wait_for_router(args.wait_for_router, postboot=args.verify_postboot)
            if args.apply:
                return apply(args.bundle, plan, args.pin, args.card)
            if args.verify_postboot:
                return verify_postboot(args.bundle, args.pin, args.card, host)
        print("Локальная проверка полной прошивки и всех 13 резервных разделов пройдена. Роутер не изменён.")
        return 0
    except Exception as exc:
        # Exception text from SSH, parser or filesystem may contain secrets.
        safe = str(exc) if isinstance(exc, ValueError) and re.fullmatch(r"[a-zA-Z0-9_.:-]+", str(exc)) else "private_diagnostics_hidden"
        print("Операция остановлена: " + safe)
        print("Если перепрошивка уже запускалась, не повторяйте её и не отключайте питание; используйте Check-Router.command.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
