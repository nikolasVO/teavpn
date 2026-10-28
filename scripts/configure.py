#!/usr/bin/env python3
"""Synchronize public build values for both mobile projects. Never enables live APIs."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import plistlib
import re
import sys
import tempfile
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
# Android BuildConfig field / Info.plist field. OAuth IDs are reserved on iOS,
# not active providers: adding configuration does not implement authorization.
FIELD_MAP = {
    "website_url": ("WEBSITE_URL", "WebsiteURL"),
    "api_base_url": ("API_BASE_URL", "APIBaseURL"),
    "checkout_url": ("CHECKOUT_URL", "CheckoutURL"),
    "support_username": ("SUPPORT_USERNAME", "SupportUsername"),
    "privacy_url": ("PRIVACY_URL", "PrivacyURL"),
    "terms_url": ("TERMS_URL", "TermsURL"),
    "google_client_id": ("GOOGLE_CLIENT_ID", "GoogleClientID"),
    "telegram_client_id": ("TELEGRAM_CLIENT_ID", "TelegramClientID"),
}
BOOL_FIELD = "allow_development_website_link"


def validate(data: object) -> dict:
    if not isinstance(data, dict):
        raise ValueError("Public config must be a JSON object")
    required = set(FIELD_MAP) | {BOOL_FIELD}
    if set(data) != required:
        raise ValueError(f"Wrong keys; missing={sorted(required - set(data))}, unknown={sorted(set(data) - required)}")
    for key in FIELD_MAP:
        value = data[key]
        if not isinstance(value, str) or any(ord(c) < 32 for c in value):
            raise ValueError(f"{key}: expected a string without control characters")
        if value != value.strip():
            raise ValueError(f"{key}: leading/trailing whitespace is not allowed")
        # Build properties are ASCII, are never shell-evaluated, and never contain secrets.
        if not value.isascii() or any(c in value for c in '\\"'):
            raise ValueError(f"{key}: use ASCII values without backslashes or quotes")
        if key.endswith("_url") and value:
            try:
                parsed = urlsplit(value)
                port = parsed.port
            except ValueError as exc:
                raise ValueError(f"{key}: invalid URL") from exc
            if parsed.scheme != "https" or not parsed.hostname or parsed.username is not None or parsed.password is not None:
                raise ValueError(f"{key}: expected an HTTPS URL without credentials")
            if port is not None and not 1 <= port <= 65535:
                raise ValueError(f"{key}: port must be between 1 and 65535")
            if any(c.isspace() for c in value):
                raise ValueError(f"{key}: URL must not contain whitespace")
        if key == "support_username" and value and not re.fullmatch(r"@?[A-Za-z][A-Za-z0-9_]{4,31}", value):
            raise ValueError("support_username: use a Telegram @username, not a link")
    if not data["website_url"]:
        raise ValueError("website_url is required")
    if not isinstance(data[BOOL_FIELD], bool):
        raise ValueError(f"{BOOL_FIELD}: expected true or false")
    return data


def load_config(path: Path) -> dict:
    return validate(json.loads(path.read_text(encoding="utf-8")))


def render_android(original: str, config: dict) -> str:
    prefixes = tuple("TEA_" + names[0] + "=" for names in FIELD_MAP.values())
    header = "# Generated public values: edit config/public.json at the repository root."
    body = [line for line in original.splitlines() if not line.startswith(prefixes) and line != header]
    while body and not body[-1].strip():
        body.pop()
    values = [f"TEA_{names[0]}={config[key]}" for key, names in FIELD_MAP.items()]
    return "\n".join(body + ["", header] + values) + "\n"


def render_ios(original: bytes, config: dict) -> bytes:
    info = plistlib.loads(original)
    public = info.setdefault("TEAConfiguration", {})
    for key, names in FIELD_MAP.items():
        public[names[1]] = config[key]
    public["AllowDevelopmentWebsiteLink"] = config[BOOL_FIELD]
    return plistlib.dumps(info, sort_keys=False)


def outputs(root: Path, config: dict) -> dict[Path, bytes]:
    android = root / "mobile/android/gradle.properties"
    ios = root / "mobile/ios/TeaVPN/Configuration/Info.plist"
    return {
        android: render_android(android.read_text(encoding="utf-8"), config).encode("utf-8"),
        ios: render_ios(ios.read_bytes(), config),
    }


def atomic_write(path: Path, content: bytes) -> None:
    mode = path.stat().st_mode & 0o777
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(content)
        tmp.chmod(mode)
        os.replace(tmp, path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config/public.json")
    parser.add_argument("--check", action="store_true", help="Fail if generated mobile values differ; never write")
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        planned = outputs(ROOT, config)
    except (OSError, ValueError, plistlib.InvalidFileException) as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2
    changed = [path for path, content in planned.items() if path.read_bytes() != content]
    if args.check:
        if changed:
            for path in changed:
                print(f"OUT OF SYNC: {path.relative_to(ROOT)}", file=sys.stderr)
            print("Run: python3 scripts/configure.py", file=sys.stderr)
            return 1
        print("Public configuration is valid and synchronized for Android + iOS.")
    else:
        for path in changed:
            atomic_write(path, planned[path])
        print(f"Public configuration synchronized; changed files: {len(changed)}. Demo mode remains enabled.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
