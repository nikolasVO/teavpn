#!/usr/bin/env python3
"""Create an immutable, signed application release offline. Never flashes a router.

The input is a public staged overlay, not a personalized factory image. The
private signing key is provided explicitly and is never copied into a release.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import tempfile
import time

ID = r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}"
MAX_FILE = 2 * 1024 * 1024
MAX_TOTAL = 8 * 1024 * 1024
LIB_FILES = {"pinned_ru.py", "pinned_ru_domains.txt", "pinned_ru_contract.json", "resilience.py", "api.py", "cgi.py", "controller.uc", "core.py", "devices.py", "engine.py",
             "firewall-hook", "fleet_agent.py", "fleet-controller.uc", "service_console.py", "luci_bridge.py", "networking.py", "portal.py",
             "portal-api.uc", "read-api.uc", "state.uc", "worker.py", "xray-gate.uc", "xray-launch"}
FORBIDDEN = {"etc/teavpn/bootstrap.json", "etc/teavpn/device.json", "etc/teavpn/fleet.json",
             "etc/teavpn/settings.json", "etc/teavpn/devices.json", "etc/config/network",
             "etc/config/wireless", "etc/shadow", "etc/passwd"}


def allowed_path(value):
    path = PurePosixPath(value)
    if (str(path) != value or path.is_absolute() or any(part in (".", "..") for part in path.parts)
            or not re.fullmatch(r"[A-Za-z0-9_./-]+", value)
            or len(value) > 160 or any(part.startswith(".") for part in path.parts)):
        return False
    if value in {"usr/sbin/teavpnd", "usr/share/teavpn/native.json", "www/teavpn-portal/index.html"}:
        return True
    if path.parent == PurePosixPath("usr/lib/teavpn"):
        return path.name in LIB_FILES
    return (len(path.parts) >= 3 and path.parts[:2] == ("www", "teavpn")
            and path.suffix in (".html", ".css", ".js", ".json", ".svg", ".png", ".jpg", ".webp", ".woff", ".woff2", ".ico"))


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            value.update(chunk)
    return value.hexdigest()


def prepare(overlay, output, release_id, sequence, version, key_id, secret, public, usign,
            created_at=None, expires_at=None):
    overlay, output, secret, public = map(Path, (overlay, output, secret, public))
    if not re.fullmatch(ID, release_id) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", key_id):
        raise ValueError("Invalid release/key identifier")
    if type(sequence) is not int or not 1 <= sequence <= 2147483647:
        raise ValueError("Invalid monotonic release sequence")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}", version):
        raise ValueError("Invalid version")
    if overlay.is_symlink() or not overlay.is_dir() or output.exists():
        raise ValueError("Use a real overlay and a new release directory")
    if secret.is_symlink() or not secret.is_file() or secret.stat().st_mode & 0o077:
        raise ValueError("Signing key must be a private regular file (0600)")
    if public.is_symlink() or not public.is_file():
        raise ValueError("Verification key must be a regular file")
    if overlay.resolve() in secret.resolve().parents or output.resolve() in secret.resolve().parents:
        raise ValueError("Signing key must stay outside overlay and release")
    created_at = int(time.time()) if created_at is None else created_at
    expires_at = created_at + 90 * 86400 if expires_at is None else expires_at
    if type(created_at) is not int or type(expires_at) is not int or not 0 < created_at < expires_at:
        raise ValueError("Invalid release validity")
    selected = []
    for path in sorted(overlay.rglob("*")):
        relative = path.relative_to(overlay).as_posix()
        if path.is_symlink():
            raise ValueError("Symlink in overlay")
        if relative in FORBIDDEN or relative.startswith("etc/dropbear/"):
            raise ValueError("Personalized factory overlay cannot be published")
        if not path.is_file() or not allowed_path(relative):
            continue
        size = path.stat().st_size
        if not 0 < size <= MAX_FILE:
            raise ValueError("Runtime file exceeds size budget")
        with path.open("rb") as stream:
            content = stream.read(MAX_FILE + 1)
        if b"PRIVATE KEY" in content or b"untrusted comment: secret key" in content:
            raise ValueError("Private key in runtime release")
        selected.append({"path": relative, "size": size, "sha256": digest(path),
                         "mode": 0o755 if path.stat().st_mode & stat.S_IXUSR else 0o644})
    names = {item["path"] for item in selected}
    if not 1 <= len(selected) <= 64 or sum(item["size"] for item in selected) > MAX_TOTAL:
        raise ValueError("Runtime release exceeds its bounded file/space budget")
    if ("usr/sbin/teavpnd" in names) != ("usr/share/teavpn/native.json" in names):
        raise ValueError("Native binary and metadata must be paired")
    manifest = {"format": 1, "kind": "teavpn-runtime", "release_id": release_id,
                "sequence": sequence, "version": version, "key_id": key_id,
                "board": "xiaomi,mi-router-ax3000t", "openwrt": "25.12.6",
                "created_at": created_at, "expires_at": expires_at, "min_updater": 1,
                "files": selected, "total_bytes": sum(item["size"] for item in selected)}
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".ota-release-", dir=output.parent))
    try:
        for item in selected:
            target = temporary / "payload" / item["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(overlay / item["path"], target)
            target.chmod(item["mode"])
            if digest(target) != item["sha256"]:
                raise ValueError("Source changed during release preparation")
        message = temporary / "manifest.json"
        message.write_text(json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n")
        signature = temporary / "manifest.sig"
        subprocess.run([str(usign), "-S", "-m", str(message), "-s", str(secret), "-x", str(signature)],
                       check=True, capture_output=True, timeout=15)
        subprocess.run([str(usign), "-V", "-q", "-m", str(message), "-p", str(public), "-x", str(signature)],
                       check=True, capture_output=True, timeout=15)
        os.rename(temporary, output)
        output.chmod(0o755)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("overlay", "output", "release-id", "version", "key-id", "secret", "public", "usign"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--sequence", type=int, required=True)
    parser.add_argument("--expires-at", type=int)
    args = vars(parser.parse_args())
    manifest = prepare(**args)
    print(json.dumps({"release_id": manifest["release_id"], "files": len(manifest["files"]),
                      "total_bytes": manifest["total_bytes"], "signed": True}))


if __name__ == "__main__":
    main()
