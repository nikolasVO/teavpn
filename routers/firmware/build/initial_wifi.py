#!/usr/bin/env python3
"""Repack the pinned stock-loader OpenWrt initial FIT with a private bootstrap.

Only the separate initrd and its FIT hashes change. Kernel, DTB, boot addresses,
UBI geometry and Xiaomi bootloader layout stay byte-for-byte identical. This
program never connects to a router or writes physical flash.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import hashlib
import json
import lzma
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import tempfile
import zlib

HERE = Path(__file__).resolve().parent
PROFILE = "xiaomi_mi-router-ax3000t"
DEVICE = "xiaomi,mi-router-ax3000t"
EXPECTED_SOURCE_SHA256 = "4ec4eb9d5d9e03cf437c0942d9389343e3b70536fbe3a84827db04fcb8482c2f"
IMAGE_NAME = "teavpn-wifi-openwrt-25.12.6-mediatek-filogic-xiaomi_mi-router-ax3000t-initramfs-factory.ubi"
PEB = 131072
VID_OFFSET = 2048
DATA_OFFSET = 4096
LAYOUT_VOLUME = 0x7FFFEFFF
BOOTSTRAP_FILES = {"etc/uci-defaults/95-teavpn-secure-wifi": 0o755,
                   "usr/lib/teavpn/bootstrap.sh": 0o755,
                   "etc/teavpn/bootstrap.json": 0o600}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def align4(number):
    return (number + 3) & ~3


@dataclass
class Node:
    name: str
    props: dict = field(default_factory=dict)
    children: list = field(default_factory=list)

    def child(self, name):
        result = [item for item in self.children if item.name == name]
        if len(result) != 1:
            raise ValueError("Missing or duplicate FDT node: " + name)
        return result[0]


def parse_fdt(data):
    if len(data) < 40:
        raise ValueError("Truncated FDT")
    magic, total, off_struct, off_strings, off_reserve, version, compatible, cpu, strings_size, struct_size = struct.unpack_from(">10I", data)
    if magic != 0xD00DFEED or not 40 <= total <= len(data) or version != 17 or compatible > 17:
        raise ValueError("Unsupported FDT header")
    if not 40 <= off_reserve < off_struct or off_struct + struct_size > total or off_strings + strings_size > total:
        raise ValueError("Invalid FDT bounds")
    reserved_end = off_reserve
    while reserved_end + 16 <= off_struct:
        entry = struct.unpack_from(">2Q", data, reserved_end)
        reserved_end += 16
        if entry == (0, 0):
            break
    else:
        raise ValueError("Unterminated FDT reservations")
    strings = data[off_strings:off_strings + strings_size]
    structure = data[off_struct:off_struct + struct_size]
    root = None
    stack = []
    cursor = 0
    ended = False
    while cursor + 4 <= len(structure):
        token = struct.unpack_from(">I", structure, cursor)[0]
        cursor += 4
        if token == 1:
            end = structure.find(b"\0", cursor)
            if end < cursor or end - cursor > 255:
                raise ValueError("Invalid FDT node name")
            name = structure[cursor:end].decode("ascii")
            cursor = align4(end + 1)
            node = Node(name)
            if stack:
                if any(item.name == name for item in stack[-1].children):
                    raise ValueError("Duplicate FDT child")
                stack[-1].children.append(node)
            elif root is None and name == "":
                root = node
            else:
                raise ValueError("Unexpected FDT root")
            stack.append(node)
        elif token == 2:
            if not stack:
                raise ValueError("Unexpected FDT node end")
            stack.pop()
        elif token == 3:
            if not stack or cursor + 8 > len(structure):
                raise ValueError("Invalid FDT property")
            size, offset = struct.unpack_from(">2I", structure, cursor)
            cursor += 8
            end = strings.find(b"\0", offset)
            if end < offset or cursor + size > len(structure):
                raise ValueError("FDT property outside image")
            name = strings[offset:end].decode("ascii")
            if name in stack[-1].props:
                raise ValueError("Duplicate FDT property")
            stack[-1].props[name] = structure[cursor:cursor + size]
            cursor = align4(cursor + size)
        elif token == 4:
            continue
        elif token == 9:
            if stack or root is None:
                raise ValueError("Premature FDT end")
            ended = True
            break
        else:
            raise ValueError("Unknown FDT token")
    if not ended:
        raise ValueError("Missing FDT end")
    return root, {"reservations": data[off_reserve:reserved_end], "version": version, "compatible": compatible, "cpu": cpu}


def pack_fdt(root, metadata):
    strings = bytearray()
    offsets = {}
    structure = bytearray()
    def pad():
        structure.extend(b"\0" * (align4(len(structure)) - len(structure)))
    def node(item):
        structure.extend(struct.pack(">I", 1) + item.name.encode("ascii") + b"\0")
        pad()
        for name, value in item.props.items():
            if name not in offsets:
                offsets[name] = len(strings)
                strings.extend(name.encode("ascii") + b"\0")
            structure.extend(struct.pack(">3I", 3, len(value), offsets[name]) + value)
            pad()
        for child in item.children:
            node(child)
        structure.extend(struct.pack(">I", 2))
    node(root)
    structure.extend(struct.pack(">I", 9))
    reservations = metadata["reservations"]
    off_struct = 40 + len(reservations)
    off_strings = off_struct + len(structure)
    header = struct.pack(">10I", 0xD00DFEED, off_strings + len(strings), off_struct, off_strings, 40,
                         metadata["version"], metadata["compatible"], metadata["cpu"], len(strings), len(structure))
    return header + reservations + structure + strings


def cstring(value):
    if not value.endswith(b"\0") or b"\0" in value[:-1]:
        raise ValueError("Expected a single FDT string")
    return value[:-1].decode("ascii")


def fdt_properties(root):
    result = {}
    def visit(node, parent):
        path = parent + ("/" + node.name if node.name else "")
        for name, value in node.props.items():
            result[(path, name)] = value
        for child in node.children:
            visit(child, path)
    visit(root, "")
    return result


def image_hash(algorithm, data):
    if algorithm == "crc32":
        return struct.pack(">I", zlib.crc32(data) & 0xFFFFFFFF)
    if algorithm not in {"sha1", "sha256"}:
        raise ValueError("Unsupported FIT hash")
    return hashlib.new(algorithm, data).digest()


def inspect_fit(data):
    root, metadata = parse_fdt(data)
    images = root.child("images")
    configs = root.child("configurations")
    config = configs.child(cstring(configs.props["default"]))
    kernel = images.child(cstring(config.props["kernel"]))
    dtb = images.child(cstring(config.props["fdt"]))
    ramdisk = images.child(cstring(config.props["ramdisk"]))
    if len(images.children) != 3 or cstring(kernel.props["type"]) != "kernel" or cstring(kernel.props["arch"]) != "arm64" or cstring(kernel.props["compression"]) != "lzma" or cstring(ramdisk.props["type"]) != "ramdisk":
        raise ValueError("Unexpected initial FIT layout")
    for image in images.children:
        if "data" not in image.props or "data-position" in image.props or "data-offset" in image.props:
            raise ValueError("Only inline FIT payloads are supported")
        if not image.children:
            raise ValueError("FIT image has no hashes")
        for child in image.children:
            if not child.name.startswith("hash") or child.props.get("value") != image_hash(cstring(child.props["algo"]), image.props["data"]):
                raise ValueError("FIT hash mismatch or unsupported signature")
    board, _ = parse_fdt(dtb.props["data"])
    compatible = board.props.get("compatible", b"").split(b"\0")
    if DEVICE.encode() not in compatible or any(b"ubootmod" in value for value in compatible):
        raise ValueError("Initial DTB is not the stock AX3000T")
    return root, metadata, kernel, dtb, ramdisk


def extract_ubi(data):
    if not data or len(data) % PEB:
        raise ValueError("Unexpected UBI image length")
    blocks = {}
    layouts = []
    eof_markers = 0
    for offset in range(0, len(data), PEB):
        block = data[offset:offset + PEB]
        if block[:4] != b"UBI#" or block[4] != 1 or struct.unpack_from(">I", block, 60)[0] != (zlib.crc32(block[:60]) ^ 0xFFFFFFFF):
            raise ValueError("Invalid UBI erase-counter header")
        vid_offset, data_offset = struct.unpack_from(">2I", block, 16)
        if (vid_offset, data_offset) != (VID_OFFSET, DATA_OFFSET):
            raise ValueError("UBI NAND geometry differs from stock RD23")
        vid = block[vid_offset:vid_offset + 64]
        if vid == b"\xff" * 64 and block[64:] == b"\xff" * (PEB - 64):
            eof_markers += 1
            continue
        if vid[:4] != b"UBI!" or vid[4] != 1 or vid[5] != 1 or struct.unpack_from(">I", vid, 60)[0] != (zlib.crc32(vid[:60]) ^ 0xFFFFFFFF):
            raise ValueError("Invalid dynamic UBI VID header")
        volume, number = struct.unpack_from(">2I", vid, 8)
        if volume == LAYOUT_VOLUME:
            layouts.append(block[data_offset:])
        elif volume == 0 and number not in blocks:
            blocks[number] = block[data_offset:]
        else:
            raise ValueError("Unexpected or duplicate UBI volume/block")
    if eof_markers != 5 or len(layouts) != 2 or layouts[0] != layouts[1] or not blocks or sorted(blocks) != list(range(len(blocks))):
        raise ValueError("Incomplete UBI layout or logical erase blocks")
    for index in range(128):
        record = layouts[0][index * 172:(index + 1) * 172]
        if len(record) != 172 or struct.unpack_from(">I", record, 168)[0] != (zlib.crc32(record[:168]) ^ 0xFFFFFFFF):
            raise ValueError("UBI volume-table CRC mismatch")
        pebs, alignment, padding, kind, updating, name_size = struct.unpack_from(">IIIBBH", record)
        name = record[16:16 + name_size]
        if index == 0:
            if name != b"kernel" or kind != 1 or updating or alignment != 1 or padding or pebs != len(blocks):
                raise ValueError("Unexpected kernel UBI volume record")
        elif pebs or name_size:
            raise ValueError("Extra UBI volumes are not permitted")
    fit = b"".join(blocks[index] for index in sorted(blocks))
    if fit[:4] != b"\xd0\x0d\xfe\xed":
        raise ValueError("UBI kernel is not a FIT image")
    size = struct.unpack_from(">I", fit, 4)[0]
    if not 40 <= size <= len(fit) or any(byte != 0xFF for byte in fit[size:]):
        raise ValueError("Unexpected trailing UBI kernel data")
    return fit[:size]


@dataclass
class CpioEntry:
    name: str
    fields: list
    data: bytes


def parse_cpio(data):
    entries = []
    names = set()
    offset = 0
    while offset + 110 <= len(data):
        header = data[offset:offset + 110]
        if header[:6] != b"070701":
            raise ValueError("Only newc initramfs archives are supported")
        fields = [int(header[6 + index * 8:14 + index * 8], 16) for index in range(13)]
        size, name_size = fields[6], fields[11]
        start = offset + 110
        end = start + name_size
        if not 1 <= name_size <= 4096 or end > len(data) or data[end - 1] != 0:
            raise ValueError("Invalid CPIO name")
        name = data[start:end - 1].decode("utf-8")
        name = name[2:] if name.startswith("./") else name
        payload = align4(end)
        next_offset = align4(payload + size)
        if next_offset > len(data) or name.startswith("/") or ".." in Path(name).parts or name in names:
            raise ValueError("Unsafe or truncated CPIO entry")
        if name == "TRAILER!!!":
            if size or any(data[next_offset:]):
                raise ValueError("Unexpected data after CPIO trailer")
            return entries
        if fields[12] != 0:
            raise ValueError("Unexpected CPIO checksum")
        names.add(name)
        entries.append(CpioEntry(name, fields, data[payload:payload + size]))
        offset = next_offset
    raise ValueError("CPIO trailer is missing")


def pack_cpio(entries, epoch):
    output = bytearray()
    trailer = CpioEntry("TRAILER!!!", [0, 0, 0, 0, 1, epoch, 0, 0, 0, 0, 0, 11, 0], b"")
    for entry in list(entries) + [trailer]:
        name = entry.name.encode("utf-8") + b"\0"
        fields = list(entry.fields)
        fields[6], fields[11], fields[12] = len(entry.data), len(name), 0
        output.extend(b"070701" + b"".join(format(value, "08x").encode("ascii") for value in fields) + name)
        output.extend(b"\0" * (align4(len(output)) - len(output)))
        output.extend(entry.data)
        output.extend(b"\0" * (align4(len(output)) - len(output)))
    output.extend(b"\0" * ((len(output) + 511) // 512 * 512 - len(output)))
    return bytes(output)


def overlay_files(directory):
    directory = Path(directory)
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("Missing private bootstrap overlay")
    paths = []
    for path in directory.rglob("*"):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("Unsupported bootstrap file type")
        if path.is_file():
            relative = path.relative_to(directory).as_posix()
            if relative not in BOOTSTRAP_FILES or path.stat().st_size > 128 * 1024 or stat.S_IMODE(path.stat().st_mode) != BOOTSTRAP_FILES[relative]:
                raise ValueError("Unexpected bootstrap path, mode or size: " + relative)
            paths.append((relative, path.read_bytes(), BOOTSTRAP_FILES[relative]))
    if {item[0] for item in paths} != set(BOOTSTRAP_FILES):
        raise ValueError("Incomplete bootstrap overlay")
    config = json.loads(next(data for name, data, _ in paths if name == "etc/teavpn/bootstrap.json"))
    if config.get("lan_ip") != "192.168.32.1" or config.get("country") != "RU" or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", config.get("profile_id", "")):
        raise ValueError("Bootstrap LAN/country/profile identity differs from contract")
    if (not isinstance(config.get("ssid"), str) or not 1 <= len(config["ssid"].encode("utf-8")) <= 32
            or any(ord(c) < 32 or 127 <= ord(c) <= 159 or c in "\u2028\u2029" for c in config["ssid"])
            or not isinstance(config.get("psk"), str)
            or (config["psk"] != "" and (not re.fullmatch(r"[ -~]{8,63}", config["psk"])
                or config["psk"] != config["psk"].strip(" ")))
            or not re.fullmatch(r"\$6\$(?:rounds=[1-9][0-9]{3,8}\$)?[a-zA-Z0-9./]{1,16}\$[a-zA-Z0-9./]{86}", config.get("root_password_hash", ""))):
        raise ValueError("Bootstrap credentials do not meet the secure profile contract")
    return sorted(paths), config["profile_id"]


def add_overlay(entries, files, epoch):
    by_name = {entry.name: entry for entry in entries}
    next_inode = max(entry.fields[0] for entry in entries) + 1
    for name, data, mode in files:
        for parent in reversed(Path(name).parents):
            if str(parent) == ".":
                continue
            relative = parent.as_posix()
            if relative in by_name:
                if stat.S_IFMT(by_name[relative].fields[1]) != stat.S_IFDIR:
                    raise ValueError("Bootstrap parent is not a directory")
                continue
            item = CpioEntry(relative, [next_inode, stat.S_IFDIR | 0o755, 0, 0, 2, epoch, 0, 0, 0, 0, 0, 0, 0], b"")
            entries.append(item)
            by_name[relative] = item
            next_inode += 1
        if name in by_name:
            raise ValueError("Bootstrap would replace an upstream file")
        item = CpioEntry(name, [next_inode, stat.S_IFREG | mode, 0, 0, 1, epoch, len(data), 0, 0, 0, 0, 0, 0], data)
        entries.append(item)
        by_name[name] = item
        next_inode += 1
    return entries


def repack_fit(source, files, epoch):
    root, metadata, kernel, dtb, ramdisk = inspect_fit(source)
    original_properties = fdt_properties(root)
    old_kernel, old_dtb = kernel.props["data"], dtb.props["data"]
    compressed = ramdisk.props["data"]
    if not compressed.startswith(b"\xfd7zXZ\0"):
        raise ValueError("Expected the pinned XZ-compressed separate initrd")
    entries = parse_cpio(lzma.decompress(compressed))
    original = {entry.name: (list(entry.fields), entry.data) for entry in entries}
    entries = add_overlay(entries, files, epoch)
    archive = pack_cpio(entries, epoch)
    ramdisk.props["data"] = lzma.compress(archive, format=lzma.FORMAT_XZ, check=lzma.CHECK_CRC32,
                                         filters=[{"id": lzma.FILTER_LZMA2, "dict_size": 1024 * 1024, "preset": 6}])
    for child in ramdisk.children:
        child.props["value"] = image_hash(cstring(child.props["algo"]), ramdisk.props["data"])
    result = pack_fdt(root, metadata)
    new_root, new_metadata, new_kernel, new_dtb, new_ramdisk = inspect_fit(result)
    if new_kernel.props["data"] != old_kernel or new_dtb.props["data"] != old_dtb:
        raise ValueError("Kernel/DTB changed during repack")
    allowed_changes = {("/images/" + ramdisk.name, "data")} | {
        ("/images/" + ramdisk.name + "/" + child.name, "value") for child in ramdisk.children}
    new_properties = fdt_properties(new_root)
    changed = {key for key in set(original_properties) | set(new_properties) if original_properties.get(key) != new_properties.get(key)}
    if not changed.issubset(allowed_changes) or metadata != new_metadata:
        raise ValueError("A non-initrd FIT property or reservation changed")
    verified = {entry.name: entry for entry in parse_cpio(lzma.decompress(new_ramdisk.props["data"]))}
    for name, (fields, data) in original.items():
        entry = verified[name]
        if entry.fields != fields or entry.data != data:
            raise ValueError("Upstream initrd file changed: " + name)
    manifest = []
    for name, data, mode in files:
        entry = verified[name]
        if entry.data != data or stat.S_IMODE(entry.fields[1]) != mode or entry.fields[2:4] != [0, 0]:
            raise ValueError("Bootstrap bytes or permissions differ in initrd")
        manifest.append({"path": name, "sha256": digest(data), "size": len(data), "mode": format(mode, "04o")})
    names = set(verified)
    requirements = {"jsonfilter": "usr/bin/jsonfilter" in names or "bin/jsonfilter" in names,
                    "wifi_command": "sbin/wifi" in names,
                    "uci": "sbin/uci" in names,
                    "wpad_or_hostapd": any(name.startswith("usr/sbin/") and ("wpad" in name or name.endswith("hostapd")) for name in names),
                    "mt7915_driver": any("mt7915" in name and name.endswith(".ko") for name in names),
                    "mt7981_firmware": any("mt7981" in name and "firmware" in name for name in names),
                    "sysupgrade": "sbin/sysupgrade" in names,
                    "ubus": "bin/ubus" in names}
    if not all(requirements.values()):
        raise ValueError("Official initial image lacks bootstrap requirements: " + ", ".join(name for name, present in requirements.items() if not present))
    return result, {"kernel_sha256": digest(old_kernel), "dtb_sha256": digest(old_dtb),
                    "unchanged_fit_properties_verified": True,
                    "source_initrd_sha256": digest(compressed), "custom_initrd_sha256": digest(new_ramdisk.props["data"]),
                    "source_cpio_files": len(original), "custom_cpio_files": len(verified),
                    "bootstrap_manifest": manifest, "requirements": requirements}


def build_initial(official, overlay, output, work_volume="teavpn-openwrt-25.12.6-filogic", docker_image="teavpn-openwrt-builder:25.12.6"):
    official, output = Path(official).resolve(), Path(output).resolve()
    source = official.read_bytes()
    if digest(source) != EXPECTED_SOURCE_SHA256:
        raise ValueError("Official initial image checksum mismatch")
    if not re.fullmatch(r"teavpn-[a-zA-Z0-9_.-]+", work_volume) or docker_image != "teavpn-openwrt-builder:25.12.6":
        raise ValueError("Unexpected local builder identity")
    files, profile_id = overlay_files(overlay)
    epoch = json.loads((HERE / "release-lock.json").read_text())["source_date_epoch"]
    fit, proof = repack_fit(extract_ubi(source), files, epoch)
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    output.chmod(0o700)
    with tempfile.TemporaryDirectory(prefix="initial-wifi-", dir=output) as temporary:
        job = Path(temporary)
        (job / "kernel.itb").write_bytes(fit)
        (job / "ubinize.cfg").write_text("[kernel]\nmode=ubi\nvol_id=0\nvol_type=dynamic\nvol_name=kernel\nimage=/job/kernel.itb\n")
        builder = "/work/openwrt-imagebuilder-25.12.6-mediatek-filogic.Linux-x86_64/staging_dir/host/bin/ubinize"
        command = ["docker", "run", "--rm", "--platform", "linux/amd64", "--cap-drop=ALL", "--security-opt=no-new-privileges", "--network=none", "--user", str(os.getuid()) + ":" + str(os.getgid()), "--mount", "type=volume,source=" + work_volume + ",target=/work,readonly", "-v", str(job) + ":/job", docker_image,
                   builder, "-Q", str(epoch), "-E", "5", "-p", "128KiB", "-m", "2048", "-o", "/job/custom.ubi", "/job/ubinize.cfg"]
        completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if completed.returncode:
            raise RuntimeError("Pinned ubinize failed (diagnostic output withheld for private image safety)")
        rebuilt = (job / "custom.ubi").read_bytes()
    if len(rebuilt) >= 0x2200000 or extract_ubi(rebuilt) != fit:
        raise ValueError("Custom UBI failed size or full payload verification")
    destination = output / IMAGE_NAME
    destination.write_bytes(rebuilt)
    destination.chmod(0o600)
    result = {"role": "teavpn-secure-wifi-initial-install", "profile": PROFILE, "supported_device": DEVICE,
              "release": "25.12.6", "bootloader": "xiaomi-stock", "profile_id": profile_id,
              "lan_ip": "192.168.32.1", "name": IMAGE_NAME, "size": len(rebuilt), "sha256": digest(rebuilt),
              "source_official_sha256": digest(source), "geometry": {"peb_size": PEB, "min_io_size": VID_OFFSET, "data_offset": DATA_OFFSET, "erase_counter": 0, "eof_markers": 5},
              "hardware_tested": False, **proof}
    metadata = output / "initial-wifi-proof.json"
    metadata.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    metadata.chmod(0o600)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--official", type=Path, required=True)
    parser.add_argument("--overlay", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--work-volume", default="teavpn-openwrt-25.12.6-filogic")
    args = parser.parse_args()
    result = build_initial(args.official, args.overlay, args.output, args.work_volume)
    print(json.dumps({name: result[name] for name in ("name", "size", "sha256", "profile_id", "lan_ip", "hardware_tested")}, indent=2))


if __name__ == "__main__":
    main()
