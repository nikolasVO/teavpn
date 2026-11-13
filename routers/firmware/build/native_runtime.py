#!/usr/bin/env python3
"""Offline build/verification of the optional ARM64 TeaVPN native runtime.

The host never executes the target binary. A caller supplies a cross compiler;
this helper does not download tools, start Docker, or connect to a router.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import stat
import struct
import subprocess
import tempfile

FIRMWARE = Path(__file__).resolve().parent.parent
SOURCE = FIRMWARE / "native" / "teavpnd"
DEFAULT_OUTPUT = FIRMWARE / "artifacts" / "native-teavpnd"
INTERPRETER = "/lib/ld-musl-aarch64.so.1"
PLATFORM = {"openwrt": "25.12.6", "target": "mediatek/filogic", "architecture": "aarch64_cortex-a53"}
DEPS = ("libubus20251202", "libubox20260213", "libblobmsg-json20260213", "libjson-c5")
MAX_BINARY = 4 * 1024 * 1024
FLAGS = ("-Os", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-fstack-protector-strong",
         "-D_FORTIFY_SOURCE=2", "-fPIE", "-pie", "-Wl,-z,relro,-z,now", "-Wl,--build-id=sha1")
LIBRARIES = ("-lubus", "-lubox", "-lblobmsg_json", "-ljson-c")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def regular(path, limit):
    path = Path(path)
    try:
        fd = os.open(str(path), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
                raise ValueError("Expected a bounded regular file: " + path.name)
            data = stream.read(limit + 1)
            if len(data) > limit:
                raise ValueError("File exceeds size limit: " + path.name)
            return data
    except OSError as exc:
        raise ValueError("Missing file or forbidden symlink: " + path.name) from exc


def directory(path):
    path = Path(path)
    if path.is_symlink() or not path.is_dir():
        raise ValueError("Expected a real directory: " + path.name)
    return path


def source_inventory(source=None):
    root = directory(SOURCE if source is None else source)
    src = directory(root / "src")
    files = [root / "CMakeLists.txt", root / "Makefile"]
    for path in sorted(src.rglob("*")):
        if path.is_symlink():
            raise ValueError("Native sources cannot contain symlinks")
        if path.is_file() and path.suffix in (".c", ".h"):
            files.append(path)
    if not any(path.suffix == ".c" for path in files):
        raise ValueError("Native C sources are missing")
    return {str(path.relative_to(root)): digest(regular(path, 1024 * 1024)) for path in sorted(files)}


def source_digest(inventory):
    return digest(json.dumps(inventory, sort_keys=True, separators=(",", ":")).encode())


def elf_metadata(data):
    """Validate executable ABI from bounded ELF headers without target execution."""
    if len(data) < 64 or data[:7] != b"\x7fELF\x02\x01\x01":
        raise ValueError("Native binary must be ELF64 little-endian")
    fields = struct.unpack_from("<16sHHIQQQIHHHHHH", data)
    _, kind, machine, version, entry, phoff, _, _, ehsize, phsize, phnum, _, _, _ = fields
    if kind != 3 or machine != 183 or version != 1 or not entry or ehsize != 64:
        raise ValueError("Native binary must be ARM64 ET_DYN PIE")
    if phsize != 56 or not 1 <= phnum <= 128 or phoff < 64 or phoff + phsize * phnum > len(data):
        raise ValueError("Invalid ELF program headers")
    interpreters = []
    loadable = False
    dynamic = False
    for index in range(phnum):
        kind, _, offset, _, _, size, memory, _ = struct.unpack_from("<IIQQQQQQ", data, phoff + index * phsize)
        if offset > len(data) or size > len(data) - offset or (kind == 1 and memory < size):
            raise ValueError("ELF segment extends outside the binary")
        loadable |= kind == 1
        dynamic |= kind == 2
        if kind == 3:
            raw = data[offset:offset + size]
            if not raw.endswith(b"\0") or b"\0" in raw[:-1] or len(raw) > 128:
                raise ValueError("Invalid ELF interpreter")
            try:
                interpreters.append(raw[:-1].decode("ascii"))
            except UnicodeDecodeError as exc:
                raise ValueError("Invalid ELF interpreter") from exc
    if interpreters != [INTERPRETER] or not loadable or not dynamic:
        raise ValueError("Native binary must use the OpenWrt ARM64 musl interpreter")
    return {"class": 64, "endian": "little", "machine": 183, "type": 3, "interpreter": INTERPRETER}


def manifest_for(payload, inventory):
    return {"version": 1, "protocol": 1, "binary": "teavpnd", "binarySha256": digest(payload),
            "sourceSha256": source_digest(inventory), "sourceFiles": inventory,
            "platform": dict(PLATFORM), "dependencies": list(DEPS), "elf": elf_metadata(payload)}


def verified(bundle, source=None):
    bundle = directory(bundle)
    try:
        manifest = json.loads(regular(bundle / "manifest.json", 65536))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid native manifest") from exc
    payload = regular(bundle / "teavpnd", MAX_BINARY)
    expected = manifest_for(payload, source_inventory(source))
    if not isinstance(manifest, dict) or manifest != expected:
        raise ValueError("Native manifest, binary checksum, source checksum or ABI does not match")
    return manifest, payload


def verify(bundle, source=None):
    return verified(bundle, source)[0]


def atomic_file(path, payload, mode, epoch=None):
    path = Path(path)
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("Unsafe native output file: " + path.name)
    fd, temporary = tempfile.mkstemp(prefix="." + path.name + "-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fchmod(stream.fileno(), mode)
        if epoch is not None:
            os.utime(temporary, (epoch, epoch))
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def build(cc, output=DEFAULT_OUTPUT, source=None):
    root = directory(SOURCE if source is None else source)
    inventory = source_inventory(root)
    compiler = shlex.split(cc) if isinstance(cc, str) else list(cc)
    if not compiler:
        raise ValueError("An explicit native cross compiler is required")
    output = Path(output)
    if output.is_symlink():
        raise ValueError("Native output cannot be a symlink")
    output.mkdir(parents=True, exist_ok=True)
    directory(output)
    for name in ("teavpnd", "manifest.json"):
        if (output / name).is_symlink():
            raise ValueError("Native output cannot contain symlinks")
    fd, temporary = tempfile.mkstemp(prefix=".teavpnd-", dir=str(output))
    os.close(fd)
    try:
        sources = [str(root / name) for name in inventory if name.endswith(".c")]
        subprocess.run(compiler + list(FLAGS) + sources + ["-o", temporary] + list(LIBRARIES), check=True)
        payload = regular(temporary, MAX_BINARY)
        if source_inventory(root) != inventory:
            raise ValueError("Native source changed during compilation")
        manifest = manifest_for(payload, inventory)
        atomic_file(output / "teavpnd", payload, 0o755)
        atomic_file(output / "manifest.json", (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode(), 0o644)
        return manifest
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def safe_child_directory(destination, parts):
    current = directory(destination)
    for part in parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("Native overlay destination cannot contain symlinks")
        current.mkdir(exist_ok=True)
        directory(current)
    return current


def stage(bundle, destination, epoch, source=None):
    if not isinstance(epoch, int) or isinstance(epoch, bool) or epoch < 0:
        raise ValueError("A non-negative source epoch is required")
    manifest, payload = verified(bundle, source)
    destination = Path(destination)
    if destination.is_symlink():
        raise ValueError("Native overlay destination cannot be a symlink")
    destination.mkdir(parents=True, exist_ok=True)
    binary_dir = safe_child_directory(destination, ("usr", "sbin"))
    metadata_dir = safe_child_directory(destination, ("usr", "share", "teavpn"))
    atomic_file(binary_dir / "teavpnd", payload, 0o755, epoch)
    atomic_file(metadata_dir / "native.json", (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode(), 0o644, epoch)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc", help="Explicit cross compiler command, shell-style argument quoting")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--verify", type=Path, help="Verify an existing bundle without compiling")
    args = parser.parse_args(argv)
    if args.verify is not None:
        manifest = verify(args.verify)
    else:
        if not args.cc:
            parser.error("--cc is required for an offline native build")
        manifest = build(args.cc, args.output)
    print(json.dumps({"protocol": manifest["protocol"], "binarySha256": manifest["binarySha256"],
                      "sourceSha256": manifest["sourceSha256"], "verified": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
