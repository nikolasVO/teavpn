#!/usr/bin/env python3
"""Owner-invoked final RD23 installation; default mode checks local files only."""
from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import socket
import sys
import time

from backup_rd23 import parse_mtd, private_json
from install_rd23_initial import (InstallFailure, PROFILE, SSID, NEW_IP, check_local as check_initial,
    hashes, open_private, private_path, read_json, remote, require, upload, wrap_command)
from preflight_router import command, parse_ipv4, parse_ports, parse_route
from xmir_terminal import COMMIT, DEFAULT_TOOL_ROOT

FINGERPRINT = "SHA256:hCFo65XDrua6go8xGZRiCNl5csZ0pF7XKEw/vpqLxRU"
IMAGE_NAME = "teavpn-wifi-openwrt-25.12.6-mediatek-filogic-xiaomi_mi-router-ax3000t-squashfs-sysupgrade.bin"
IMAGE_SIZE = 24647968
IMAGE_SHA256 = "2542fbccea14448ce93777c72c0aa5f1559dccc61861ae146a153deca5322493"
BOARD = "xiaomi,mi-router-ax3000t"
NETWORK = ipaddress.IPv4Network("192.168.32.0/24")
MTD_LAYOUT = [
    ("BL2", 1048576, 0), ("Nvram", 262144, 1048576), ("Bdata", 262144, 1310720),
    ("Factory", 2097152, 1572864), ("FIP", 2097152, 3670016),
    ("crash", 262144, 5767168), ("crash_log", 262144, 6029312),
    ("KF", 262144, 123731968), ("ubi_kernel", 35651584, 6291456), ("ubi", 81788928, 41943040),
]


def check_local(backup_dir, release_dir):
    context = check_initial(backup_dir, release_dir)
    metadata = read_json(context["release"] / "release.json")
    candidates = [item for item in metadata.get("images", []) if item.get("name") == IMAGE_NAME]
    require(len(candidates) == 1 and candidates[0] == {"name": IMAGE_NAME, "size": IMAGE_SIZE,
        "sha256": IMAGE_SHA256, "role": "teavpn-secure-wifi-sysupgrade"}, "final_image_metadata_failed")
    image = context["release"] / IMAGE_NAME
    with open_private(image) as source:
        size, sha, md5 = hashes(source)
    require((size, sha) == (IMAGE_SIZE, IMAGE_SHA256), "final_image_readback_failed")
    return {**context, "image": image, "image_md5": md5}


def evaluate_network(ports, route, text):
    interface = route.get("interface", "")
    flags = {value.strip().upper() for value in route.get("flags", "").strip("<>").split(",")}
    addresses = parse_ipv4(text)
    return bool(re.fullmatch(r"en[0-9]+", interface)
        and re.fullmatch(r"Wi-?Fi|AirPort", ports.get(interface, ""), re.IGNORECASE)
        and "status: active" in text and "UP" in flags
        and not flags.intersection({"GATEWAY", "REJECT", "BLACKHOLE"})
        and any(address.network == NETWORK and str(address.ip) != NEW_IP
                and address.ip not in (NETWORK.network_address, NETWORK.broadcast_address) for address in addresses))


def direct_wifi_ready():
    require(sys.platform == "darwin", "macos_required")
    ports = parse_ports(command(["networksetup", "-listallhardwareports"]).stdout)
    previous = None
    for _ in range(2):
        route = parse_route(command(["route", "-n", "get", NEW_IP]).stdout)
        interface = route.get("interface", "")
        require(bool(re.fullmatch(r"en[0-9]+", interface)), "direct_wifi_route_failed")
        text = command(["ifconfig", interface]).stdout
        require(evaluate_network(ports, route, text), "direct_wifi_subnet_failed")
        require(previous is None or interface == previous, "direct_wifi_route_changed")
        previous = interface


def verify_hostkey(session, tool_root):
    key, key_type = session.hostkey()
    require(bool(key), "missing_ssh_hostkey")
    fingerprint = "SHA256:" + base64.b64encode(hashlib.sha256(key).digest()).decode("ascii").rstrip("=")
    require(fingerprint == FINGERPRINT, "initial_stage_hostkey_failed")
    # This fingerprint was independently confirmed by the owner's successful
    # native SSH login. Do not call the factory verifier pinned to 192.168.31.1.
    pin = {"host": NEW_IP, "port": 22, "fingerprint": FINGERPRINT, "key_type": key_type}
    path = tool_root / "ssh-initial-openwrt-hostkey-pin.json"
    if path.exists() or path.is_symlink():
        require(read_json(path) == pin, "saved_initial_stage_hostkey_failed")
    else:
        private_json(path, pin)


def check_board(data):
    require(isinstance(data, dict) and data.get("board_name") == BOARD
            and data.get("rootfs_type") == "initramfs"
            and data.get("kernel") == "6.12.112"
            and data.get("release", {}).get("version") == "25.12.6"
            and data.get("release", {}).get("target") == "mediatek/filogic", "initial_stage_board_failed")


def check_wifi(data):
    require(isinstance(data, dict) and any(isinstance(radio, dict) and radio.get("up") is True
        and radio.get("disabled") is not True for radio in data.values()), "no_active_wifi_radio")


def validate_mtd(raw):
    table = parse_mtd(raw)
    expected = [{"device": "mtd" + str(index), "name": name, "size": size, "erase_size": 131072}
        for index, (name, size, _) in enumerate(MTD_LAYOUT)]
    require(table == expected, "initial_mtd_layout_failed")
    return table


def runtime_guards(mtd_raw, table):
    q = shlex.quote
    lines = ["board=$(ubus call system board)",
        'test "$(printf \'%s\' "$board" | jsonfilter -e \'@.board_name\')" = ' + q(BOARD),
        'test "$(printf \'%s\' "$board" | jsonfilter -e \'@.rootfs_type\')" = initramfs',
        'test "$(printf \'%s\' "$board" | jsonfilter -e \'@.kernel\')" = 6.12.112',
        'test "$(printf \'%s\' "$board" | jsonfilter -e \'@.release.version\')" = 25.12.6',
        'test "$(printf \'%s\' "$board" | jsonfilter -e \'@.release.target\')" = mediatek/filogic',
        'test "$(wifi status | jsonfilter -e \'@.*.up\' | grep -c \'^true$\')" -ge 1',
        'test "$(cat /proc/mtd)" = ' + q(mtd_raw.decode("ascii").rstrip("\n")),
        "for tool in sysupgrade sha256sum md5sum wc jsonfilter sleep sync; do command -v \"$tool\" >/dev/null || exit 41; done"]
    for item, (_, _, offset) in zip(table, MTD_LAYOUT):
        base = "/sys/class/mtd/" + item["device"] + "/"
        for name, value in (("name", item["name"]), ("size", str(item["size"])),
                            ("erasesize", str(item["erase_size"])), ("offset", str(offset))):
            lines.append('test "$(cat ' + base + name + ')" = ' + q(value))
    return "\n".join(line + " || exit 41" for line in lines) + "\n"


def verify_image_commands(folder, image_md5):
    image = shlex.quote(folder + "/final.bin")
    return ('test "$(wc -c < ' + image + ')" -eq ' + str(IMAGE_SIZE)
        + '\ntest "$(sha256sum ' + image + " | cut -d' ' -f1)\" = " + IMAGE_SHA256
        + '\ntest "$(md5sum ' + image + " | cut -d' ' -f1)\" = " + image_md5 + "\n")


def transaction_script(context, mtd_raw, table, folder):
    q = shlex.quote
    status = q(folder + "/status")
    image = q(folder + "/final.bin")
    return ("#!/bin/sh\nset -eu\numask 077\nstage=GATES\n"
        "trap 'rc=$?; test \"$rc\" = 0 || printf \"FAILED:%s\\n\" \"$stage\" > " + status + "' 0\n"
        + runtime_guards(mtd_raw, table)
        + "stage=IMAGE\n" + verify_image_commands(folder, context["image_md5"])
        + "stage=COMPATIBILITY\n/sbin/sysupgrade -T " + image + "\n"
        + "printf 'UPGRADING\\n' > " + status + "\nsync\nsleep 3\nstage=SYSUPGRADE\n"
        + "/sbin/sysupgrade -n " + image + "\n"
        + "printf 'RETURNED\\n' > " + status + "\n")


def poll_status(session, folder, timeout=90):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            status = remote(session, "test ! -f " + shlex.quote(folder + "/status")
                + " || cat " + shlex.quote(folder + "/status"), 128).decode("ascii").strip()
        except Exception:
            return "UNKNOWN"
        if status == "UPGRADING" or status == "RETURNED" or status.startswith("FAILED:"):
            return status
        time.sleep(1)
    return "UNKNOWN"


def install(context, tool_root):
    require(sys.stdin.isatty() and sys.stdout.isatty()
        and os.environ.get("TERM_PROGRAM") in {"Apple_Terminal", "iTerm.app"}, "local_terminal_required")
    tool_root = private_path(tool_root, True)
    require(tool_root.name == "xmir-patcher-" + COMMIT, "tool_directory_failed")
    direct_wifi_ready()
    from ssh2.session import Session
    connection, session, launched = None, None, False
    try:
        connection = socket.create_connection((NEW_IP, 22), timeout=8)
        connection.settimeout(None)
        session = Session()
        session.set_timeout(60000)
        session.handshake(connection)
        verify_hostkey(session, tool_root)
        password = getpass.getpass("New OpenWrt root password from ACCESS.txt (not saved): ")
        require(bool(password), "empty_password_rejected")
        try:
            session.userauth_password("root", password)
        finally:
            password = None
        check_board(json.loads(remote(session, "ubus call system board")))
        check_wifi(json.loads(remote(session, "wifi status")))
        mtd_raw = remote(session, "cat /proc/mtd")
        table = validate_mtd(mtd_raw)
        remote(session, "set -eu\n" + runtime_guards(mtd_raw, table))
        minimum_kb = (IMAGE_SIZE + 1023) // 1024 + 16384
        remote(session, 'test "$(df -Pk /tmp | tail -n 1 | awk \'{print $4}\')" -ge ' + str(minimum_kb))
        print("FINAL TeaVPN installation on " + NEW_IP + ".")
        print("OpenWrt sysupgrade rewrites both firmware partitions; a working stock bank will not be retained.")
        print("Settings are reset; the embedded profile restores the same protected Wi-Fi and passwords.")
        print("Keep power connected. VPN activation is performed after installation.")
        require(input("To install final TeaVPN, type INSTALL TEAVPN: ").strip() == "INSTALL TEAVPN", "owner_confirmation_missing")
        folder = remote(session, "umask 077; mkdir /tmp/teavpn-final-rd23.lock && mktemp -d /tmp/teavpn-final.XXXXXX", 256).decode("ascii").strip()
        require(bool(re.fullmatch(r"/tmp/teavpn-final\.[A-Za-z0-9]{6}", folder)), "remote_staging_directory_failed")
        with open_private(context["image"]) as source:
            require(upload(session, folder + "/final.bin", source) == IMAGE_SHA256, "upload_source_hash_failed")
        script = transaction_script(context, mtd_raw, table, folder).encode("ascii")
        require(upload(session, folder + "/install.sh", io.BytesIO(script)) == hashlib.sha256(script).hexdigest(), "script_upload_hash_failed")
        remote(session, "set -eu\n" + verify_image_commands(folder, context["image_md5"])
            + 'test "$(sha256sum ' + shlex.quote(folder + "/install.sh") + " | cut -d' ' -f1)\" = " + hashlib.sha256(script).hexdigest()
            + "\n/sbin/sysupgrade -T " + shlex.quote(folder + "/final.bin")
            + "\nchmod 500 " + shlex.quote(folder + "/install.sh")
            + "\nchmod 400 " + shlex.quote(folder + "/final.bin"))
        print("Image and compatibility verified. Starting final sysupgrade; keep power connected.", flush=True)
        launched = True
        remote(session, "( trap '' HUP; /bin/sh " + shlex.quote(folder + "/install.sh")
            + " ) </dev/null >" + shlex.quote(folder + "/install.log") + " 2>&1 &")
        status = poll_status(session, folder)
        if status == "UPGRADING":
            print("Final image and compatibility verified; sysupgrade is scheduled to start. Completion is not yet confirmed.")
            print("Wait 3-5 minutes, reconnect to " + SSID + ", then open http://" + NEW_IP + "/teavpn/.")
            print("Passwords: " + str(context["release"].parent / "ACCESS.txt"))
            return 0
        if status.startswith("FAILED:") or status == "RETURNED":
            print("Installer stopped at " + status + ". Do not retry or reboot; report this result.")
            return 2
        raise InstallFailure("outcome_unknown_do_not_retry_or_reboot")
    except Exception:
        if launched:
            print("Installation outcome is UNKNOWN. Do not retry or reboot; check Wi-Fi after 3-5 minutes and report this result.", file=sys.stderr)
        raise
    finally:
        if session is not None:
            try:
                session.disconnect()
            except Exception:
                pass
        if connection is not None:
            connection.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Validate local files only (default)")
    mode.add_argument("--install-final", action="store_true", help="Owner-invoked final installation")
    parser.add_argument("--backup-dir", type=Path, required=True)
    parser.add_argument("--release-dir", type=Path, required=True)
    parser.add_argument("--tool-root", type=Path, default=DEFAULT_TOOL_ROOT)
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        context = check_local(args.backup_dir, args.release_dir)
        if not args.install_final:
            print(json.dumps({"local_checks_passed": True, "backup_partitions_verified": 13,
                "final_image_verified": True, "router_contacted": False, "flash_authorized": False}, indent=2))
            return 0
        return install(context, args.tool_root)
    except KeyboardInterrupt:
        print("Interrupted. Do not retry a started installation without reviewing its outcome.", file=sys.stderr)
    except InstallFailure as error:
        print("Stopped: " + str(error), file=sys.stderr)
    except Exception as error:
        print("Stopped (" + type(error).__name__ + "). No automatic retry.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
