#!/usr/bin/env python3
"""Owner-invoked, instance-pinned first-stage installer. Default: local checks only.

This does not install the final TeaVPN firmware or provision a VPN. Never import
or invoke this entry point to run an installation on the owner's behalf.
"""
from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import socket
import stat
import sys
import time

from backup_rd23 import ReadFailure, ReadOnlySSH, parse_mtd, private_json, verify_hostkey
from preflight_router import ROUTER_IP, audit
from xmir_terminal import COMMIT, DEFAULT_TOOL_ROOT

FINGERPRINT = "SHA256:nQRm9iEO7sceIKemAWSjfD5qydTSYUAeKzmeRKtDOHM"
PROFILE = "bee945d72d551738"
SSID = "TeaVPN-Setup-bee945d7"
NEW_IP = "192.168.32.1"
IMAGE_NAME = "teavpn-wifi-openwrt-25.12.6-mediatek-filogic-xiaomi_mi-router-ax3000t-initramfs-factory.ubi"
IMAGE_SHA256 = "349d4e970b1b712a903200b40e490f5ecb53bf46f3eae5ec5485f49146661bf7"
IMAGE_SIZE = 10485760
EXPECTED = [
    ("spi0.0", 134217728), ("BL2", 1048576), ("Nvram", 262144),
    ("Bdata", 262144), ("Factory", 2097152), ("FIP", 2097152),
    ("crash", 262144), ("crash_log", 262144), ("ubi", 35651584),
    ("ubi1", 35651584), ("overlay", 33554432), ("data", 12582912), ("KF", 262144),
]
STATIC_HASHES = {
    "mtd1": "815324214e6dae391582ae11a60b418735ea77e336c4a5381083d6ff28838261",
    "mtd2": "69205f6cf2aefc8f6006594c12ff1604af0cf0e818d943e20f9ab4e6739c8f7c",
    "mtd3": "14c47229eee6d115c6d2bbfeccf022bb89348992b07f5fcaebac2a89bef8ff0e",
    "mtd4": "c4d02062701e9133598adad079c14ac0cbc73b18cb8f4f0cee252270a159c5c5",
    "mtd5": "31f22d901549fe14fefbd8e8bb578072e76b93e87e44571ab58180ec44aa7fce",
}
FLAGS = {"flag_boot_rootfs": "0", "flag_last_success": "0", "flag_boot_success": "1",
         "flag_try_sys1_failed": "0", "flag_try_sys2_failed": "0"}


class InstallFailure(Exception):
    """A safe, fixed error code; never contains private remote output."""


def require(condition, reason):
    if not condition:
        raise InstallFailure(reason)


def private_path(path, directory=False):
    path = Path(path).absolute()
    require(not any(item.is_symlink() for item in (path, *path.parents)), "symlink_rejected")
    info = path.stat()
    require((stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))
            and not info.st_mode & 0o077, "private_regular_path_required")
    return path


def open_private(path):
    path = private_path(path)
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    source = os.fdopen(descriptor, "rb")
    info = os.fstat(source.fileno())
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
        source.close()
        raise InstallFailure("private_regular_file_required")
    return source


def read_json(path):
    with open_private(path) as source:
        raw = source.read(131073)
    require(len(raw) <= 131072, "metadata_too_large")
    return json.loads(raw)


def hashes(source):
    sha, md5, size = hashlib.sha256(), hashlib.md5(), 0
    for chunk in iter(lambda: source.read(1024 * 1024), b""):
        size += len(chunk)
        sha.update(chunk)
        md5.update(chunk)
    return size, sha.hexdigest(), md5.hexdigest()


def expected_table():
    return [{"device": "mtd" + str(index), "name": name, "size": size, "erase_size": 131072}
            for index, (name, size) in enumerate(EXPECTED)]


def check_local(backup_dir, release_dir):
    backup, release = private_path(backup_dir, True), private_path(release_dir, True)
    report = read_json(backup / "diagnostics.json")
    require(all(report.get(key) == value for key, value in {
        "target": ROUTER_IP, "model": "RD23", "factory_firmware": "1.0.90",
        "remote_hostkey": FINGERPRINT, "complete": True, "read_only": True,
        "missing_expected_partition_names": [],
    }.items()), "backup_identity_or_completion_failed")
    partitions = report.get("partitions", [])
    table = expected_table()
    require(len(partitions) == len(table), "backup_partition_count_failed")
    digests = {}
    for item, expected in zip(partitions, table):
        device = expected["device"]
        require(all(item.get(k) == v for k, v in expected.items()) and item.get("complete") is True
                and item.get("bytes") == expected["size"] and item.get("file") == device + ".bin"
                and item.get("local_readback_sha256_matches") is True
                and item.get("remote_hash_matches") is True
                and item.get("remote_hash_algorithm") in {"md5", "sha256"}, "backup_partition_evidence_failed")
        with open_private(backup / item["file"]) as source:
            size, sha, md5 = hashes(source)
        require(size == expected["size"] and sha == item.get("sha256"), "backup_readback_failed")
        require(device not in STATIC_HASHES or sha == STATIC_HASHES[device], "backup_instance_digest_failed")
        digests[device] = md5
    metadata = read_json(release / "release.json")
    require(all(metadata.get(k) == v for k, v in {
        "bootloader": "xiaomi-stock", "profile": "xiaomi_mi-router-ax3000t", "profile_id": PROFILE,
        "lan_ip": NEW_IP, "ssid": SSID, "personalized_private_image": True,
    }.items()), "release_profile_failed")
    candidates = [item for item in metadata.get("images", []) if item.get("name") == IMAGE_NAME]
    require(len(candidates) == 1 and candidates[0] == {"name": IMAGE_NAME,
        "role": "teavpn-secure-wifi-initial-install", "sha256": IMAGE_SHA256, "size": IMAGE_SIZE},
        "initial_image_metadata_failed")
    with open_private(release / IMAGE_NAME) as source:
        size, sha, md5 = hashes(source)
    require((size, sha) == (IMAGE_SIZE, IMAGE_SHA256), "initial_image_readback_failed")
    return {"backup": backup, "release": release, "image": release / IMAGE_NAME,
            "image_md5": md5, "partition_md5": digests, "table": table}


def remote(session, command, limit=65536):
    """Bounded fixed-command runner. Output/errors are never printed."""
    channel = session.open_session()
    output, errors = bytearray(), bytearray()
    try:
        channel.execute(wrap_command(command))
        for method, sink, bound in ((channel.read, output, limit), (channel.read_stderr, errors, 16384)):
            while True:
                count, data = method(65536)
                require(count >= 0 and count == len(data), "remote_read_failed")
                if not count:
                    break
                sink.extend(data)
                require(len(sink) <= bound, "remote_output_exceeded")
        channel.wait_eof()
        channel.close()
        channel.wait_closed()
        require(errors.endswith(b"\nTEAVPN_RC=0\n") and channel.get_exit_status() == 0, "remote_command_failed")
        return bytes(output)
    finally:
        try:
            channel.close()
        except Exception:
            pass


def wrap_command(command):
    # A command may end in '&'; '&;' would be invalid shell syntax.
    return command + "\nrc=$?; printf '\\nTEAVPN_RC=%s\\n' \"$rc\" >&2; exit \"$rc\""


def read_guards(context, mtd_raw):
    """Read-only gates, also embedded immediately before the one NAND write."""
    q = shlex.quote
    lines = ["test \"$(cat /proc/mtd)\" = " + q(mtd_raw.decode("ascii").rstrip("\n")),
             "bank=; for token in $(cat /proc/cmdline); do case \"$token\" in firmware=*) test -z \"$bank\" || exit 41; bank=$token;; esac; done",
             "test \"$bank\" = firmware=0"]
    lines += ['test "$(nvram get ' + key + ')" = ' + value for key, value in FLAGS.items()]
    for name, value in (("mtd0/type", "nand"), ("mtd0/bad_blocks", "0"), ("mtd9/name", "ubi1"),
                        ("mtd9/size", "35651584"), ("mtd9/erasesize", "131072"), ("mtd9/offset", "41943040")):
        lines.append('test "$(cat /sys/class/mtd/' + name + ')" = ' + q(value))
    lines.append('for file in /sys/class/ubi/ubi[0-9]*/mtd_num; do test ! -e "$file" || test "$(cat "$file")" != 9 || exit 41; done')
    for device in ("mtd1", "mtd3", "mtd4", "mtd5", "mtd9"):
        lines.append('test "$(md5sum /dev/' + device + ' | cut -d\' \' -f1)" = ' + context["partition_md5"][device])
    lines += ["for tool in ubiformat md5sum wc sync reboot nvram sleep; do command -v \"$tool\" >/dev/null || exit 41; done",
              "test \"$(df -Pk /tmp | tail -n 1 | awk '{print $4}')\" -ge 24576"]
    # Every guard must stop both the preflight shell and detached shell on failure.
    return "\n".join(line + " || exit 41" for line in lines) + "\n"


def upload(session, path, source):
    """Send bytes through exec stdin, checking every partial libssh2 write."""
    channel = session.open_session()
    sha = hashlib.sha256()
    try:
        channel.execute("umask 077; cat > " + shlex.quote(path)
                        + "; rc=$?; printf '\\nTEAVPN_UPLOAD_RC=%s\\n' \"$rc\" >&2; exit \"$rc\"")
        for chunk in iter(lambda: source.read(65536), b""):
            sha.update(chunk)
            offset = 0
            while offset < len(chunk):
                result = channel.write(chunk[offset:])
                code, count = result if isinstance(result, tuple) else (0, result)
                require(code >= 0 and 0 < count <= len(chunk) - offset, "remote_upload_failed")
                offset += count
        channel.send_eof()
        output, errors = bytearray(), bytearray()
        for method, sink in ((channel.read, output), (channel.read_stderr, errors)):
            while True:
                count, data = method(4096)
                require(count >= 0 and count == len(data), "remote_upload_read_failed")
                if not count:
                    break
                sink.extend(data)
                require(len(sink) <= 4096, "remote_upload_output_exceeded")
        channel.wait_eof()
        channel.close()
        channel.wait_closed()
        require(not output and errors.endswith(b"\nTEAVPN_UPLOAD_RC=0\n")
                and channel.get_exit_status() == 0, "remote_upload_failed")
        return sha.hexdigest()
    finally:
        try:
            channel.close()
        except Exception:
            pass


def transaction_script(context, mtd_raw, folder):
    q = shlex.quote
    image, status = q(folder + "/initial.ubi"), q(folder + "/status")
    return ("#!/bin/sh\nset -eu\numask 077\nstage=GATES\n"
        "trap 'rc=$?; test \"$rc\" = 0 || printf \"FAILED:%s\\n\" \"$stage\" > " + status + "' 0\n"
        + read_guards(context, mtd_raw)
        + 'test "$(wc -c < ' + image + ')" -eq ' + str(IMAGE_SIZE) + "\n"
        + 'test "$(md5sum ' + image + " | cut -d' ' -f1)\" = " + context["image_md5"] + "\n"
        + "stage=FLASH\nubiformat /dev/mtd9 -y -f " + image + "\n"
        + "stage=FLAGS\nnvram set boot_wait=on\nnvram set uart_en=1\n"
        + "nvram set flag_boot_rootfs=1\nnvram set flag_last_success=1\n"
        + "nvram set flag_boot_success=1\nnvram set flag_try_sys1_failed=0\n"
        + "nvram set flag_try_sys2_failed=0\nnvram commit\n"
        + "\n".join('test "$(nvram get ' + key + ')" = ' + value
                      for key, value in {**FLAGS, "flag_boot_rootfs": "1", "flag_last_success": "1",
                                         "boot_wait": "on", "uart_en": "1"}.items())
        + "\nsync\nprintf 'PREPARED\\n' > " + status + "\nsync\nstage=REBOOT\n"
        + "printf 'REBOOTING\\n' > " + status + "\nsync\nsleep 3\nreboot\n")


def poll_status(session, folder, timeout=180):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            status = remote(session, "test ! -f " + shlex.quote(folder + "/status")
                            + " || cat " + shlex.quote(folder + "/status"), 128).decode("ascii").strip()
        except Exception:
            return "UNKNOWN"
        if status == "REBOOTING" or status.startswith("FAILED:"):
            return status
        time.sleep(1)
    return "UNKNOWN"


def install(context, tool_root):
    require(sys.stdin.isatty() and sys.stdout.isatty()
            and os.environ.get("TERM_PROGRAM") in {"Apple_Terminal", "iTerm.app"}, "local_terminal_required")
    tool_root = private_path(tool_root, True)
    require(tool_root.name == "xmir-patcher-" + COMMIT, "tool_directory_failed")
    readiness = audit(transport="wifi")
    require(readiness.get("network", {}).get("ready") and readiness.get("factory_identity", {}).get("ready"),
            "direct_wifi_factory_preflight_failed")
    from ssh2.session import Session
    connection, session, launched = None, None, False
    try:
        connection = socket.create_connection((ROUTER_IP, 22), timeout=8)
        connection.settimeout(None)
        session = Session()
        session.set_timeout(60000)
        session.handshake(connection)
        key, _ = session.hostkey()
        fingerprint = "SHA256:" + base64.b64encode(hashlib.sha256(key).digest()).decode("ascii").rstrip("=")
        require(fingerprint == FINGERPRINT, "instance_hostkey_failed")
        require(verify_hostkey(session, tool_root / "ssh-hostkey-pin.json") == FINGERPRINT, "trusted_hostkey_failed")
        password = getpass.getpass("Current factory root SSH password (not saved): ")
        require(bool(password), "empty_password_rejected")
        try:
            session.userauth_password("root", password)
        finally:
            password = None
        reader = ReadOnlySSH(session)
        mtd_raw = reader.read("cat /proc/mtd")
        require(parse_mtd(mtd_raw) == context["table"], "live_partition_table_failed")
        remote(session, "set -eu\n" + read_guards(context, mtd_raw))
        print("FIRST STAGE ONLY: " + ROUTER_IP + ", current bank 0 -> /dev/mtd9 (ubi1).")
        print("New Wi-Fi: " + SSID + "; new router address: " + NEW_IP + ".")
        print("Hardware boot/radio has not been tested. Keep router power connected.")
        print("This stage does not activate VPN. Credentials remain in the local ACCESS.txt.")
        require(input("To install the first stage, type INSTALL RD23: ").strip() == "INSTALL RD23", "owner_confirmation_missing")
        # No remote writes occur before all identity, backup, bank and owner gates.
        folder = remote(session, "umask 077; mkdir /tmp/teavpn-initial-rd23.lock && mktemp -d /tmp/teavpn-initial.XXXXXX", 256).decode("ascii").strip()
        require(re.fullmatch(r"/tmp/teavpn-initial\.[A-Za-z0-9]{6}", folder), "remote_staging_directory_failed")
        with open_private(context["image"]) as source:
            require(upload(session, folder + "/initial.ubi", source) == IMAGE_SHA256, "upload_source_hash_failed")
        script = transaction_script(context, mtd_raw, folder).encode("ascii")
        import io
        upload(session, folder + "/install.sh", io.BytesIO(script))
        remote(session, "test \"$(wc -c < " + shlex.quote(folder + "/initial.ubi") + ")\" -eq " + str(IMAGE_SIZE)
               + " && test \"$(md5sum " + shlex.quote(folder + "/initial.ubi")
               + " | cut -d' ' -f1)\" = " + context["image_md5"]
               + " && test \"$(md5sum " + shlex.quote(folder + "/install.sh")
               + " | cut -d' ' -f1)\" = " + hashlib.md5(script).hexdigest()
               + " && chmod 500 " + shlex.quote(folder + "/install.sh")
               + " && chmod 400 " + shlex.quote(folder + "/initial.ubi"))
        print("Upload verified. Starting one guarded flash transaction; do not interrupt power.", flush=True)
        launched = True  # A lost launch acknowledgement is already an uncertain outcome.
        remote(session, "( trap '' HUP; /bin/sh " + shlex.quote(folder + "/install.sh")
               + " ) </dev/null >" + shlex.quote(folder + "/install.log") + " 2>&1 &")
        status = poll_status(session, folder)
        if status == "REBOOTING":
            print("First-stage write and boot flags verified; reboot scheduled in three seconds.")
            print("Reconnect to " + SSID + ", then open SSH at root@" + NEW_IP + ".")
            print("Wi-Fi and new root password: " + str(context["release"].parent / "ACCESS.txt"))
            return 0
        if status.startswith("FAILED:"):
            print("Installer stopped at " + status[7:] + ". Do not retry or reboot; review is required.")
            return 2
        raise InstallFailure("outcome_unknown_do_not_retry_or_reboot")
    except Exception:
        if launched:
            print("Installation outcome is UNKNOWN. Do not retry or reboot. Check for " + SSID + " and report this result.", file=sys.stderr)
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
    mode.add_argument("--check", action="store_true", help="Local file validation only (default)")
    mode.add_argument("--install-initial", action="store_true", help="Owner-invoked first-stage installation")
    parser.add_argument("--backup-dir", type=Path, required=True)
    parser.add_argument("--release-dir", type=Path, required=True)
    parser.add_argument("--tool-root", type=Path, default=DEFAULT_TOOL_ROOT)
    args = parser.parse_args(argv)
    os.umask(0o077)
    try:
        context = check_local(args.backup_dir, args.release_dir)
        if not args.install_initial:
            print(json.dumps({"local_checks_passed": True, "backup_partitions_verified": 13,
                              "initial_image_verified": True, "router_contacted": False,
                              "flash_authorized": False}, indent=2))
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
