#!/usr/bin/env python3
"""Explicit, local Terminal-only factory RD23 diagnostics and read-only MTD backup.

Nothing in this entry point unlocks SSH, writes to the router, or installs an
image. Files and credentials remain on the owner's Mac. No XMiR module is used.
"""
from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import sys
import tempfile
from datetime import datetime, timezone

from preflight_router import ROUTER_IP, add_transport_argument, audit
from xmir_terminal import COMMIT, DEFAULT_TOOL_ROOT

MAX_PARTITION_BYTES = 512 * 1024 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024 * 1024
MAX_KNOWN_HOSTS_BYTES = 2 * 1024 * 1024
REQUIRED_NAMES = {"bl2", "nvram", "bdata", "factory", "fip", "ubi", "ubi1"}
HASH_CAPABILITY = "if command -v sha256sum >/dev/null 2>&1; then printf sha256; elif command -v md5sum >/dev/null 2>&1; then printf md5; else printf none; fi"
READ_COMMANDS = {
    "cat /proc/mtd", "cat /proc/cmdline", "cat /tmp/sysinfo/board_name",
    "cat /proc/device-tree/model", "cat /sys/class/mtd/mtd0/type",
    "swconfig list", "dmesg", "nvram get flag_boot_rootfs", "nvram get flag_last_success",
    HASH_CAPABILITY,
}


class ReadFailure(Exception):
    """A remote read did not complete; its raw output must not be logged."""


def allowed_command(command):
    return command in READ_COMMANDS or bool(re.fullmatch(r"(?:dd if=/dev/mtd[0-9]{1,3} bs=65536|(?:sha256sum|md5sum) /dev/mtd[0-9]{1,3})", command))


class ReadOnlySSH:
    def __init__(self, session):
        self.session = session

    def stream(self, command, sink, limit):
        if not allowed_command(command):
            raise ValueError("Remote command is not a permitted read")
        channel = self.session.open_session()
        total = 0
        # A marker is needed because libssh2's get_exit_status() also returns 0
        # when no exit-status message was received. Stderr is never displayed.
        wrapped = command + "; TEAVPN_READ_RC=$?; printf '\\nTEAVPN_READ_RC=%s\\n' \"$TEAVPN_READ_RC\" >&2; exit \"$TEAVPN_READ_RC\""
        try:
            channel.execute(wrapped)
            while True:
                size, data = channel.read(65536)
                if size < 0 or size != len(data):
                    raise ReadFailure("SSH stdout read failed")
                if not size:
                    break
                total += size
                if total > limit:
                    raise ReadFailure("Read exceeded expected limit")
                sink(data)
            stderr = bytearray()
            while True:
                size, data = channel.read_stderr(4096)
                if size < 0 or size != len(data):
                    raise ReadFailure("SSH stderr read failed")
                if not size:
                    break
                stderr.extend(data)
                if len(stderr) > 16384:
                    raise ReadFailure("Read diagnostics exceeded limit")
            channel.wait_eof()
            channel.close()
            channel.wait_closed()
            marker = re.search(rb"\nTEAVPN_READ_RC=([0-9]{1,3})\n$", bytes(stderr))
            if not marker or int(marker.group(1)) != 0 or channel.get_exit_status() != 0:
                raise ReadFailure("Remote read returned an error or no status")
            return total
        finally:
            try:
                channel.close()
            except Exception:
                pass

    def read(self, command, limit=65536):
        data = io.BytesIO()
        self.stream(command, data.write, limit)
        return data.getvalue()


def parse_mtd(raw):
    text = raw.decode("ascii", errors="strict")
    lines = text.strip().splitlines()
    if not lines or not re.fullmatch(r"dev:\s+size\s+erasesize\s+name", lines[0].strip()):
        raise ValueError("Unrecognized /proc/mtd header")
    result = []
    seen = set()
    for line in lines[1:]:
        match = re.fullmatch(r'mtd([0-9]{1,3}):\s+([0-9a-fA-F]{8,16})\s+([0-9a-fA-F]{8,16})\s+"([a-zA-Z0-9 _.:/-]{1,64})"', line.strip())
        if not match:
            raise ValueError("Unrecognized /proc/mtd entry")
        number, size, erase, name = match.groups()
        number, size, erase = int(number), int(size, 16), int(erase, 16)
        if number in seen or not 0 < size <= MAX_PARTITION_BYTES or not 0 < erase <= size or size % erase:
            raise ValueError("Invalid or duplicate MTD partition")
        seen.add(number)
        result.append({"device": "mtd" + str(number), "name": name, "size": size, "erase_size": erase})
    if not result or len(result) > 64 or sum(item["size"] for item in result) > MAX_TOTAL_BYTES:
        raise ValueError("Unexpected MTD table bounds")
    return result


def safe_text(raw, maximum=128):
    value = raw.decode("utf-8", errors="replace").strip("\x00\r\n ")
    return value if re.fullmatch(r"[a-zA-Z0-9 _.,:/()+-]{1," + str(maximum) + r"}", value) else None


def sanitized_facts(reader):
    def optional(command, limit=16384):
        try:
            return reader.read(command, limit)
        except Exception:
            return b""
    cmdline = optional("cat /proc/cmdline").decode("ascii", errors="replace")
    firmware = re.findall(r"(?:^|\s)firmware=([01])(?=\s|$)", cmdline)
    ubi_mtd = re.findall(r"(?:^|\s)ubi\.mtd=([a-zA-Z0-9_,.-]{1,32})(?=\s|$)", cmdline)
    flags = {}
    for name in ("flag_boot_rootfs", "flag_last_success"):
        value = optional("nvram get " + name).strip()
        flags[name] = value.decode("ascii") if value in {b"0", b"1"} else None
    switches = []
    for line in optional("swconfig list").splitlines():
        value = safe_text(line)
        if value and re.fullmatch(r"Found:\s+switch[0-9]+\s+-\s+[a-zA-Z0-9 _.,:/()+-]+", value):
            switches.append(value)
    boot = firmware[0] if len(firmware) == 1 else None
    # Kernel logs can contain MACs and other private data. Keep only these
    # recognized chip identifiers, never the original log lines.
    kernel = optional("dmesg", 1024 * 1024).decode("ascii", errors="replace")
    chip_ids = sorted(set(value.upper() for value in re.findall(r"\b(?:AN8855|MT753[01]|MT7981[A-Z]?|W25N[0-9A-Z]{3,20}|GD5F[0-9A-Z]{3,24}|MT29F[0-9A-Z]{3,24}|F50L[0-9A-Z]{3,20})\b", kernel, re.IGNORECASE)))
    nand_vendors = sorted({vendor for vendor in ("Winbond", "GigaDevice", "Macronix", "Micron", "ESMT") if any(re.search(r"\b" + vendor + r"\b", line, re.IGNORECASE) and re.search(r"\bnand\b", line, re.IGNORECASE) for line in kernel.splitlines())})
    return {
        "board_name": safe_text(optional("cat /tmp/sysinfo/board_name")),
        "device_tree_model": safe_text(optional("cat /proc/device-tree/model")),
        "mtd0_type": safe_text(optional("cat /sys/class/mtd/mtd0/type"), 32),
        "kernel_firmware_bank": boot,
        "kernel_ubi_mtd": ubi_mtd[0] if len(ubi_mtd) == 1 else None,
        "boot_flags": flags,
        "boot_bank_consistent": boot is not None and boot == flags["flag_boot_rootfs"],
        "switches": switches,
        "recognized_chip_identifiers": chip_ids,
        "recognized_nand_vendors": nand_vendors,
        "note": "Missing facts remain unknown; full NVRAM and kernel command line are not saved",
    }


def private_json(path, data):
    temporary = path.with_suffix(path.suffix + ".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as output:
        json.dump(data, output, ensure_ascii=False, indent=2)
        output.write("\n")
        output.flush()
        os.fsync(output.fileno())
    os.replace(temporary, path)


def backup_one(reader, partition, folder, remote_hash):
    device, expected = partition["device"], partition["size"]
    if not re.fullmatch(r"mtd[0-9]{1,3}", device) or not 0 < expected <= MAX_PARTITION_BYTES:
        raise ValueError("Invalid partition read request")
    partial = folder / (device + ".bin.partial")
    stream_sha = hashlib.sha256()
    stream_md5 = hashlib.md5()
    descriptor = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as output:
        def write(data):
            output.write(data)
            stream_sha.update(data)
            stream_md5.update(data)
        count = reader.stream("dd if=/dev/" + device + " bs=65536", write, expected)
        output.flush()
        os.fsync(output.fileno())
    if count != expected or partial.stat().st_size != expected:
        raise ReadFailure("Partition size mismatch")
    readback = hashlib.sha256()
    with partial.open("rb") as source:
        for data in iter(lambda: source.read(1024 * 1024), b""):
            readback.update(data)
    if readback.digest() != stream_sha.digest():
        raise ReadFailure("Local readback hash mismatch")
    remote_verified = False
    if remote_hash in {"sha256", "md5"}:
        command = remote_hash + "sum /dev/" + device
        raw = reader.read(command, 1024).decode("ascii", errors="strict").strip()
        length = 64 if remote_hash == "sha256" else 32
        match = re.fullmatch(r"([0-9a-fA-F]{" + str(length) + r"})\s+\*?/dev/" + device, raw)
        expected_hash = stream_sha.hexdigest() if remote_hash == "sha256" else stream_md5.hexdigest()
        if not match or match.group(1).lower() != expected_hash:
            raise ReadFailure("Independent remote hash mismatch")
        remote_verified = True
    else:
        # Retain useful bytes, but do not label an independently unverified
        # partition complete or rename its .partial file.
        raise ReadFailure("No independent hash utility on factory system")
    final = folder / (device + ".bin")
    os.replace(partial, final)
    return {**partition, "complete": True, "file": final.name, "bytes": count,
            "sha256": stream_sha.hexdigest(), "local_readback_sha256_matches": True,
            "remote_hash_algorithm": remote_hash, "remote_hash_matches": remote_verified}


def backup_all(reader, partitions, folder, facts, fingerprint, transport="ethernet"):
    if transport not in ("ethernet", "wifi"):
        raise ValueError("Unsupported backup transport")
    report = {"target": ROUTER_IP, "model": "RD23", "factory_firmware": "1.0.90",
              "transport": transport,
              "created_utc": datetime.now(timezone.utc).isoformat(), "read_only": True,
              "remote_hostkey": fingerprint, "complete": False, "flash_authorized": False,
              "facts": facts, "partitions": [],
              "missing_expected_partition_names": sorted(REQUIRED_NAMES - {item["name"].lower() for item in partitions}),
              "limitations": "Logical MTD reads, without physical NAND/OOB or a restore test. This report never authorizes NAND writes."}
    report_path = folder / "diagnostics.json"
    private_json(report_path, report)
    try:
        remote_hash = reader.read(HASH_CAPABILITY, 16).decode("ascii").strip()
    except Exception:
        remote_hash = "none"
    interrupted = False
    for partition in partitions:
        item = {**partition, "complete": False}
        try:
            if interrupted:
                item["error"] = "not_attempted_after_interrupt"
            else:
                item = backup_one(reader, partition, folder, remote_hash)
        except KeyboardInterrupt:
            item["error"] = "interrupted"
            interrupted = True
        except Exception as error:
            item["error"] = "read_or_verification_failed:" + type(error).__name__
        partial = folder / (partition["device"] + ".bin.partial")
        if not item["complete"] and partial.exists():
            item["partial_file"] = partial.name
            item["partial_bytes"] = partial.stat().st_size
        report["partitions"].append(item)
        private_json(report_path, report)
        print(partition["device"] + ": " + ("verified" if item["complete"] else "INCOMPLETE"))
    report["complete"] = all(item["complete"] for item in report["partitions"]) and not report["missing_expected_partition_names"]
    private_json(report_path, report)
    return report


def known_host_matches(patterns, host):
    """Match OpenSSH host lists and version-one hashed hostnames locally."""
    aliases = (host, '[' + host + ']:22')
    if patterns.startswith('|'):
        parts = patterns.split('|')
        if len(parts) != 4 or parts[:2] != ['', '1']:
            raise ReadFailure('Unsupported native SSH host hash; manual review is required')
        try:
            salt = base64.b64decode(parts[2], validate=True)
            expected = base64.b64decode(parts[3], validate=True)
        except ValueError:
            raise ReadFailure('Invalid native SSH host hash; manual review is required') from None
        if len(salt) != 20 or len(expected) != 20:
            raise ReadFailure('Invalid native SSH host hash; manual review is required')
        return any(hmac.compare_digest(hmac.new(salt, alias.encode('ascii'), hashlib.sha1).digest(), expected)
                   for alias in aliases)
    matched = False
    for item in patterns.split(','):
        negated = item.startswith('!')
        pattern = item[1:] if negated else item
        # OpenSSH patterns support * and ?, not regular expressions or shell.
        expression = re.escape(pattern).replace(r'\*', '.*').replace(r'\?', '.')
        if pattern and any(re.fullmatch(expression, alias, re.IGNORECASE) for alias in aliases):
            if negated:
                return False
            matched = True
    return matched


def native_hostkey_trusted(key, known_hosts):
    """Reuse existing local trust only; never scan a network or accept a new key."""
    path = Path(known_hosts)
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
    except FileNotFoundError:
        if path.is_symlink():
            raise ReadFailure('Native SSH trust file is unavailable; manual review is required') from None
        return False
    except OSError:
        raise ReadFailure('Native SSH trust file could not be read safely') from None
    with os.fdopen(descriptor, 'rb') as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_KNOWN_HOSTS_BYTES:
            raise ReadFailure('Native SSH trust file is not a bounded regular file')
        contents = source.read(MAX_KNOWN_HOSTS_BYTES + 1)
    if len(contents) > MAX_KNOWN_HOSTS_BYTES:
        raise ReadFailure('Native SSH trust file exceeds the permitted size')
    trusted = False
    for line in contents.decode('utf-8', errors='replace').splitlines():
        fields = line.strip().split()
        if not fields or fields[0].startswith('#'):
            continue
        marker = fields.pop(0) if fields[0].startswith('@') else None
        if not fields or not known_host_matches(fields[0], ROUTER_IP):
            continue
        if marker is not None:
            raise ReadFailure('Native SSH host key is revoked or uses an unsupported trust marker')
        if len(fields) < 3:
            raise ReadFailure('Native SSH host key entry is incomplete')
        try:
            native_key = base64.b64decode(fields[2], validate=True)
        except ValueError:
            raise ReadFailure('Native SSH host key entry is invalid') from None
        algorithm_length = int.from_bytes(key[:4], 'big') if len(key) >= 4 else 0
        algorithm = key[4:4 + algorithm_length]
        if (not 0 < algorithm_length <= 128 or len(key) < 4 + algorithm_length
                or algorithm != fields[1].encode('utf-8')
                or not hmac.compare_digest(native_key, key)):
            raise ReadFailure('SSH host key differs from native SSH trust; manual review is required')
        trusted = True
    return trusted


def verify_hostkey(session, pin_path, known_hosts=None):
    pin_path = Path(pin_path)
    key, key_type = session.hostkey()
    if not key:
        raise ReadFailure("SSH server did not provide a host key")
    fingerprint = "SHA256:" + base64.b64encode(hashlib.sha256(key).digest()).decode("ascii").rstrip("=")
    pin = {"host": ROUTER_IP, "port": 22, "fingerprint": fingerprint, "key_type": key_type}
    if pin_path.is_symlink() or pin_path.exists():
        if pin_path.is_symlink() or not pin_path.is_file() or json.loads(pin_path.read_text()) != pin:
            raise ReadFailure("SSH host key changed; manual review is required")
    else:
        native = Path.home() / '.ssh/known_hosts' if known_hosts is None else Path(known_hosts)
        if native_hostkey_trusted(key, native):
            private_json(pin_path, pin)
            return fingerprint
        print("First SSH connection to " + ROUTER_IP + ". Host-key fingerprint:")
        print(fingerprint)
        print("Compare this key with your own known fingerprint if available. This first manual trust is stored only on this Mac.")
        if input("To trust this device, type the complete SHA256 fingerprint shown above: ").strip() != fingerprint:
            raise ReadFailure("SSH host key was not trusted")
        private_json(pin_path, pin)
    return fingerprint


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tool-root", type=Path, default=DEFAULT_TOOL_ROOT)
    parser.add_argument("--backup", action="store_true", help="Read factory diagnostics and all MTD partitions over already-enabled SSH")
    add_transport_argument(parser)
    args = parser.parse_args()
    if not args.backup:
        print("No action selected. Use --backup only after manual SSH preparation.")
        return 2
    if not sys.stdin.isatty() or not sys.stdout.isatty() or os.environ.get("TERM_PROGRAM") not in {"Apple_Terminal", "iTerm.app"}:
        print("Run Backup-RD23.command in local macOS Terminal; never enter credentials in chat.", file=sys.stderr)
        return 2
    os.umask(0o077)
    root = args.tool_root.resolve()
    if root.name != "xmir-patcher-" + COMMIT or not root.is_dir():
        print("Unexpected private tool directory", file=sys.stderr)
        return 2
    root.chmod(0o700)
    connection = session = None
    try:
        report = audit() if args.transport == "ethernet" else audit(transport=args.transport)
        # The callback port is used by unlock, not by these SSH reads.
        report["callback_tcp_8080_required"] = False
        report["ready"] = bool(report.get("network", report.get("ethernet", {})).get("ready") and report.get("factory_identity", {}).get("ready"))
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if not report["ready"]:
            print("Backup was not started: selected direct factory LAN/identity gates failed.", file=sys.stderr)
            return 2
        # Import only our installed transport; no upstream XMiR code is run.
        from ssh2.session import Session
        connection = socket.create_connection((ROUTER_IP, 22), timeout=8)
        connection.settimeout(None)
        session = Session()
        session.set_timeout(60000)
        session.handshake(connection)
        fingerprint = verify_hostkey(session, root / "ssh-hostkey-pin.json")
        password = getpass.getpass("Current root SSH password (not saved): ")
        if not password:
            raise ReadFailure("Empty password rejected")
        try:
            session.userauth_password("root", password)
        finally:
            password = None
        reader = ReadOnlySSH(session)
        partitions = parse_mtd(reader.read("cat /proc/mtd"))
        facts = sanitized_facts(reader)
        parent = Path(__file__).resolve().parent.parent / "artifacts/backups"
        parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        required = sum(item["size"] for item in partitions) + 128 * 1024 * 1024
        if shutil.disk_usage(parent).free < required:
            raise ReadFailure("Insufficient local disk space for every MTD partition")
        folder = Path(tempfile.mkdtemp(prefix="rd23-" + datetime.now().strftime("%Y%m%d-%H%M%S-"), dir=parent))
        result = backup_all(reader, partitions, folder, facts, fingerprint, transport=args.transport)
        print("Private backup folder: " + str(folder))
        print("All required partitions verified." if result["complete"] else "BACKUP INCOMPLETE. Do not install an image using this backup as evidence.")
        print("For review, share diagnostics.json only. Never share the .bin or .partial files.")
        return 0 if result["complete"] else 2
    except KeyboardInterrupt:
        print("Cancelled. No router writes were made.", file=sys.stderr)
        return 2
    except Exception as error:
        # Exception text can contain remote output or credential-related data.
        print("Read-only backup stopped (" + type(error).__name__ + "). No router writes were made.", file=sys.stderr)
        return 2
    finally:
        if session is not None:
            try:
                session.disconnect()
            except Exception:
                pass
        if connection is not None:
            connection.close()


if __name__ == "__main__":
    sys.exit(main())
