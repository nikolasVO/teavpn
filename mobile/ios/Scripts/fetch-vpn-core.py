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
import urllib.error
import http.client
import ssl
import time
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]


def fetch_archive(url, archive, expected_sha256, attempts=4):
    """Retry only transient transport failures; every attempt starts a fresh file.

    The pinned URL/hash and system TLS verification are unchanged. Invalid
    certificates, non-transient HTTP errors and checksum mismatch fail closed.
    """
    for attempt in range(attempts):
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=archive.parent, delete=False) as tmp:
                temporary = pathlib.Path(tmp.name)
                with urllib.request.urlopen(url, timeout=30) as response:
                    shutil.copyfileobj(response, tmp)
            if hashlib.sha256(temporary.read_bytes()).hexdigest() != expected_sha256:
                raise ValueError("VPN core checksum mismatch")
            temporary.replace(archive)
            return
        except urllib.error.HTTPError as error:
            if error.code not in (408, 429, 500, 502, 503, 504) or attempt + 1 == attempts:
                raise
        except urllib.error.URLError as error:
            if isinstance(error.reason, ssl.SSLCertVerificationError) or attempt + 1 == attempts:
                raise
        except (TimeoutError, ConnectionError, http.client.IncompleteRead):
            if attempt + 1 == attempts:
                raise
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        print(f"Transient VPN core download failure; retry {attempt + 2}/{attempts}", file=sys.stderr)
        time.sleep(2 ** attempt)


def main():
    lock = json.loads((ROOT / "Release/core-lock.json").read_text())
    vendor = ROOT / "Vendor"
    vendor.mkdir(exist_ok=True)
    archive = vendor / "libxray-apple-cgo.zip"
    if not archive.exists() or hashlib.sha256(archive.read_bytes()).hexdigest() != lock["sha256"]:
        fetch_archive(lock["url"], archive, lock["sha256"])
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
