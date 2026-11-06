#!/usr/bin/env python3
"""Build a deterministic, credential-free macOS/Windows station download."""
import argparse
import hashlib
import json
from pathlib import Path
import stat
import zipfile

ROOT = Path(__file__).resolve().parent
REQUIRED = ("station.py", "README.md", "Start-Station.command", "Start-Station.cmd", "Start-Station.ps1")
OPTIONAL = ("requirements-factory.txt", "Install-New-Router.command")
VERIFIERS = ("build.py", "initial_wifi.py", "wifi_profile.py", "bootstrap.sh", "release-lock.json")
VERIFIER_SOURCE = ROOT.parent / "firmware" / "build"


def package(destination, source=ROOT, verifier_source=VERIFIER_SOURCE):
    source, destination = Path(source), Path(destination)
    files = [source / name for name in REQUIRED]
    module = source / "teavpn_station"
    if module.is_symlink() or not module.is_dir():
        raise ValueError("Expected the real station package directory")
    files += list(module.glob("*.py"))
    files += [source / name for name in OPTIONAL if (source / name).exists()]
    verification = [Path(verifier_source) / name for name in VERIFIERS]
    if not (module / "__init__.py").is_file():
        raise ValueError("Incomplete station package")
    for path in [*files, *verification]:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024 * 1024:
            raise ValueError("Station download contains an unexpected source entry")
    destination.mkdir(parents=True, exist_ok=True)
    temporary = destination / ".station-package.tmp"
    manifest = {}
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            entries = [(path.relative_to(source).as_posix(), path) for path in files]
            entries += [("verifiers/" + path.name, path) for path in verification]
            for relative, path in sorted(entries):
                value = path.read_bytes()
                entry = zipfile.ZipInfo("TeaVPN-Station/" + relative, date_time=(2026, 1, 1, 0, 0, 0))
                entry.create_system = 3
                entry.external_attr = (stat.S_IFREG | (0o755 if path.suffix == ".command" else 0o644)) << 16
                entry.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(entry, value)
                manifest[relative] = {"size": len(value), "sha256": hashlib.sha256(value).hexdigest()}
        digest = hashlib.sha256(temporary.read_bytes()).hexdigest()
        filename = "teavpn-station-" + digest[:16] + ".zip"
        output = destination / filename
        temporary.replace(output)
        result = {"version": 1, "filename": filename, "url": "/router-tools/" + filename,
                  "sha256": digest, "size": output.stat().st_size,
                  "platforms": ["macos", "windows"], "python": ">=3.10", "files": manifest}
        (destination / "station-package.json").write_text(json.dumps(result, indent=2) + "\n")
        return result
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    result = package(args.output)
    print(json.dumps({key: value for key, value in result.items() if key != "files"}))


if __name__ == "__main__":
    main()
