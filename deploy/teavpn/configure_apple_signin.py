#!/usr/bin/env python3
"""Install Apple credentials as root. Receive secrets only as JSON on stdin over SSH.

No arguments, environment dumps, tokens or private-key bytes are written to stdout.
Run with the backend venv Python. Restart/checked deployment is a separate step.
"""
import base64
import grp
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from dotenv import dotenv_values
from dotenv import set_key


def atomic_write(path, data, mode, group=0):
    descriptor, temporary = tempfile.mkstemp(prefix=".apple-install-", dir=path.parent)
    try:
        os.fchmod(descriptor, mode)
        os.fchown(descriptor, 0, group)
        with os.fdopen(descriptor, "wb") as target:
            target.write(data)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def configure(payload):
    if os.geteuid() != 0:
        raise ValueError("Root required")
    team, identifier = payload["team_id"], payload["key_id"]
    if not all(isinstance(value, str) and re.fullmatch(r"[A-Z0-9]{10}", value) for value in (team, identifier)):
        raise ValueError("Invalid Apple identifiers")
    raw = base64.b64decode(payload["private_key_base64"], validate=True)
    if len(raw) > 16384 or not raw.startswith(b"-----BEGIN PRIVATE KEY-----"):
        raise ValueError("Invalid Apple key")
    key = serialization.load_pem_private_key(raw, password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
        raise ValueError("Expected P-256 key")
    encryption = payload["identity_encryption_key"]
    Fernet(encryption.encode())
    environment = Path("/var/www/vpntea/.env")
    if environment.is_symlink() or not environment.is_file():
        raise ValueError("Expected regular backend environment file")
    values = dotenv_values(environment)
    # Rotating this key would make existing refresh tokens impossible to revoke.
    if values.get("TEAVPN_IDENTITY_ENCRYPTION_KEY") not in (None, "", encryption):
        raise ValueError("Refusing to rotate identity encryption key")
    if values.get("TEAVPN_APPLE_KEY_ID") not in (None, "", identifier):
        raise ValueError("Existing Apple key requires a separate rotation procedure")
    group = grp.getgrnam("teavpn-api").gr_gid
    directory = Path("/etc/teavpn/apple-signin")
    for parent in (directory.parent, directory):
        if parent.is_symlink():
            raise ValueError("Refusing symlinked credential directory")
        existed = parent.exists()
        parent.mkdir(mode=0o750, exist_ok=True)
        if parent == directory or not existed:
            os.chown(parent, 0, group)
            parent.chmod(0o750)
    destination = directory / ("AuthKey_" + identifier + ".p8")
    if destination.is_symlink() or (destination.exists() and destination.read_bytes() != raw):
        raise ValueError("Refusing to replace a different Apple key")
    atomic_write(destination, raw, 0o640, group)
    backup_directory = Path("/var/backups/teavpn/apple-signin")
    backup_directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if backup_directory.is_symlink():
        raise ValueError("Refusing symlinked backup directory")
    backup_directory.chmod(0o700)
    descriptor, backup = tempfile.mkstemp(prefix="environment-", dir=backup_directory)
    with os.fdopen(descriptor, "wb") as output:
        output.write(environment.read_bytes())
    Path(backup).chmod(0o600)
    descriptor, temporary = tempfile.mkstemp(prefix=".apple-env-", dir=environment.parent)
    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(environment.read_bytes())
        for name, value in {"TEAVPN_APPLE_TEAM_ID": team, "TEAVPN_APPLE_KEY_ID": identifier,
                            "TEAVPN_APPLE_PRIVATE_KEY_FILE": str(destination),
                            "TEAVPN_IDENTITY_ENCRYPTION_KEY": encryption}.items():
            set_key(temporary, name, value, quote_mode="always")
        os.chown(temporary, 0, 0)
        os.chmod(temporary, 0o600)
        os.replace(temporary, environment)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return {"configured": True, "key_mode": oct(stat.S_IMODE(destination.stat().st_mode)),
            "environment_mode": oct(stat.S_IMODE(environment.stat().st_mode)), "restart_required": True}


if __name__ == "__main__":
    try:
        raw = sys.stdin.buffer.read(65537)
        if len(raw) > 65536:
            raise ValueError("Oversized credential payload")
        result = configure(json.loads(raw))
    except Exception:
        # Parsing/crypto exceptions must not echo any part of the credential.
        print("Apple credential installation failed; no secret values logged", file=sys.stderr)
        raise SystemExit(1) from None
    print(json.dumps(result))
