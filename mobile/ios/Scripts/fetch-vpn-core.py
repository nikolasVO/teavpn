#!/usr/bin/env python3
"""Fetch the reviewed, checksum-locked Apple library into ignored Vendor/."""
import hashlib
import json
import pathlib
import shutil
import tempfile
import subprocess
import sys
import urllib.request
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]


def main():
    lock = json.loads((ROOT / "Release/core-lock.json").read_text())
    vendor = ROOT / "Vendor"
    vendor.mkdir(exist_ok=True)
    archive = vendor / "libxray-apple-cgo.zip"
    if not archive.exists() or hashlib.sha256(archive.read_bytes()).hexdigest() != lock["sha256"]:
        with tempfile.NamedTemporaryFile(dir=vendor, delete=False) as tmp:
            temporary = pathlib.Path(tmp.name)
            try:
                with urllib.request.urlopen(lock["url"], timeout=120) as response:
                    shutil.copyfileobj(response, tmp)
                tmp.close()
                if hashlib.sha256(temporary.read_bytes()).hexdigest() != lock["sha256"]:
                    raise ValueError("VPN core checksum mismatch")
                temporary.replace(archive)
            finally:
                temporary.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=vendor) as work:
        with zipfile.ZipFile(archive) as contents:
            for entry in contents.infolist():
                path = pathlib.PurePosixPath(entry.filename)
                if path.is_absolute() or ".." in path.parts or (entry.external_attr >> 16) & 0o170000 == 0o120000:
                    raise ValueError("Unsafe archive member")
            contents.extractall(work)
        frameworks = list(pathlib.Path(work).rglob("LibXray.xcframework"))
        if len(frameworks) != 1:
            raise ValueError("Expected exactly one LibXray.xcframework")
        expected = vendor / "LibXray.xcframework"
        if expected.exists():
            shutil.rmtree(expected)
        shutil.move(str(frameworks[0]), expected)
    print("Verified Apple VPN core", lock["version"], lock["sha256"])
    subprocess.run([sys.executable, str(ROOT / 'Scripts/build-gost-core.py')], check=True)


if __name__ == "__main__":
    main()
