#!/usr/bin/env python3
"""Explicit, local Terminal-only SSH unlock entry point. Never flashes firmware.

Preparation must not run this with --connect-ssh. The reviewed preflight runs
before upstream imports. This wrapper does not expose the upstream flash menu.
"""
from __future__ import annotations

import argparse
import builtins
import getpass
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import zipfile

from preflight_router import ROUTER_IP, add_transport_argument, audit

COMMIT = "16a46e350e3de2cb3415ab2cb652df53783998dc"
ARCHIVE_SHA256 = "b33edcf1b5a6406d12428d681e0e117a86826a56fae7ed03ac99c1fc556bdc56"
DEFAULT_TOOL_ROOT = Path(__file__).resolve().parent.parent / "artifacts/tools" / ("xmir-patcher-" + COMMIT)


def verify_source(root):
    archive = root / "upstream.zip"
    if hashlib.sha256(archive.read_bytes()).hexdigest() != ARCHIVE_SHA256:
        raise ValueError("Pinned upstream archive checksum mismatch")
    source = root / "source"
    prefix = "xmir-patcher-" + COMMIT + "/"
    with zipfile.ZipFile(archive) as zipped:
        for entry in zipped.infolist():
            if entry.is_dir():
                continue
            if not entry.filename.startswith(prefix):
                raise ValueError("Unexpected source archive root")
            relative = Path(entry.filename[len(prefix):])
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError("Unsafe source archive path")
            installed = source / relative
            if installed.is_symlink() or not installed.is_file() or hashlib.sha256(installed.read_bytes()).digest() != hashlib.sha256(zipped.read(entry)).digest():
                raise ValueError("Pinned source file was modified: " + relative.as_posix())
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tool-root", type=Path, default=DEFAULT_TOOL_ROOT)
    parser.add_argument("--connect-ssh", action="store_true", help="Explicitly enable SSH on the verified factory RD23; changes its stock configuration")
    add_transport_argument(parser)
    args = parser.parse_args()
    if not args.connect_ssh:
        print("No action selected. Use preflight_router.py for read-only checks.")
        return 2
    if not sys.stdin.isatty() or not sys.stdout.isatty() or os.environ.get("TERM_PROGRAM") not in {"Apple_Terminal", "iTerm.app"}:
        print("Run the prepared .command file in local macOS Terminal. Credentials must not be entered in chat or a captured tool session.", file=sys.stderr)
        return 2
    os.umask(0o077)
    root = args.tool_root.resolve()
    if root.name != "xmir-patcher-" + COMMIT or root.is_symlink():
        print("Unexpected tool directory", file=sys.stderr)
        return 2
    root.chmod(0o700)
    try:
        source = verify_source(root)
        report = audit() if args.transport == "ethernet" else audit(transport=args.transport)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print("Local preparation check failed: " + str(error), file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["ready"]:
        print("SSH unlock was not started. Resolve the failed read-only gates first.", file=sys.stderr)
        return 2
    print("Enabling SSH on factory RD23 1.0.90. This changes the factory SSH/NVRAM configuration and its temporary root password. No firmware image or bootloader will be written by this entry point.")
    original_input = builtins.input
    def local_input(prompt=""):
        if "password" in prompt.lower() or "парол" in prompt.lower():
            return getpass.getpass(prompt)
        return original_input(prompt)
    builtins.input = local_input
    os.chdir(source)
    sys.path.insert(0, str(source))
    sys.argv = [str(source / "connect.py"), ROUTER_IP]
    try:
        runpy.run_path(str(source / "connect.py"), run_name="__main__")
    finally:
        builtins.input = original_input
    return 0


if __name__ == "__main__":
    sys.exit(main())
