#!/usr/bin/env python3
"""Fast offline monorepo checks. Does NOT compile Android/iOS or start Docker."""
from __future__ import annotations
import ast
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def run(label: str, command: list[str]) -> int:
    print(f"\n=== {label} ===", flush=True)
    result = subprocess.run(command, cwd=ROOT, check=False)
    if result.returncode:
        print(f"FAILED: {label}", file=sys.stderr)
    return result.returncode


def main() -> int:
    required = ["backend/server.py", "frontend/package.json", "mobile/android/settings.gradle.kts", "mobile/ios/TeaVPN.xcodeproj/project.pbxproj", "compose.yaml", "config/public.json", "desktop/package.json", "desktop/electron/main.cjs", "desktop/src/core/model.ts", "desktop/src/ui/App.tsx"]
    required += ["mobile/android/tv/build.gradle.kts", "tv/web/package.json", "tv/web/src/main.ts",
                 "tv/platforms/tizen/config.xml", "tv/platforms/webos/appinfo.json",
                 "tv/apple/TeaTV.xcodeproj/project.pbxproj", "routers/console/package.json",
                 "routers/console/src/core/model.ts", "routers/console/src/ui/App.tsx"]
    for path in required:
        if not (ROOT / path).is_file():
            print(f"Missing required file: {path}", file=sys.stderr); return 1
    # Inspect distributable sources, without traversing private artifacts,
    # downloaded SDKs or build directories that may change during a build.
    sources = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT
    ).decode().split("\0")
    paths = [ROOT / name for name in sorted(set(sources)) if name and (ROOT / name).is_file()]
    forbidden = {".ttf", ".otf", ".woff", ".woff2", ".p12", ".p8", ".pem", ".key", ".jks", ".mobileprovision"}
    for path in paths:
        if path.name == ".DS_Store" or path.name.startswith("._"):
            continue  # Finder metadata is ignored by Git, not part of the source project.
        public_policy_key = (
            path.relative_to(ROOT).as_posix() == "routers/firmware/package/files/etc/teavpn/policy-keys/teavpn-policy-20261113.pem"
            and path.read_text().startswith("-----BEGIN PUBLIC KEY-----\n")
            and "PRIVATE KEY" not in path.read_text()
        )
        licensed_font = (
            path.relative_to(ROOT).as_posix() == "tv/web/public/fonts/IBMPlexMono-Regular.ttf"
            and (path.parent / "OFL.txt").is_file()
        )
        if path.suffix.lower() in forbidden and not (public_policy_key or licensed_font):
            print(f"Remove private/font/desktop artifact before distribution: {path.relative_to(ROOT)}", file=sys.stderr); return 1
        if path.suffix == ".py": ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    print(f"Repository paths / Python syntax / excluded artifact checks: PASS ({len(paths)} source files)", flush=True)
    for label, command in [
        ("Shared config", [sys.executable, "scripts/configure.py", "--check"]),
        ("Repository unit tests", [sys.executable, "-m", "unittest", "discover", "-s", "tests/repository", "-v"]),
        ("Android static audit", [sys.executable, "mobile/android/verification/static_checks.py"]),
        ("iOS static audit", [sys.executable, "mobile/ios/Scripts/verify-project.py"]),
    ]:
        if run(label, command): return 1
    print("\nPASS. Native compilation, Docker and live backend integration are separate checks.")
    return 0


if __name__ == "__main__": raise SystemExit(main())
