#!/usr/bin/env python3
"""Fetch only the pinned official XTLS artifact; verify before it reaches Gradle."""
import hashlib
import io
from pathlib import Path
import urllib.request
import zipfile

VERSION = "26.10.31"
URL = f"https://github.com/XTLS/libXray/releases/download/v{VERSION}/libxray-android.zip"
ZIP_SHA256 = "fb99f04acf379cc2957c1e1d0ce2b3c0005d3f49974a44c09a11242a0562c1ca"
AAR_SHA256 = "4c90532f61ff8363e7fcf52e064ff1aa66d065e06afbadc0ea4c6acf384c452f"
DESTINATION = Path(__file__).resolve().parents[1] / "app" / "libs" / f"libXray-{VERSION}.aar"


def main():
    if DESTINATION.is_file() and hashlib.sha256(DESTINATION.read_bytes()).hexdigest() == AAR_SHA256:
        print(f"Verified existing libXray {VERSION}")
        return
    with urllib.request.urlopen(URL, timeout=90) as response:
        archive = response.read(60 * 1024 * 1024 + 1)
    if hashlib.sha256(archive).hexdigest() != ZIP_SHA256:
        raise SystemExit("Official core archive checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(archive)) as archive_file:
        aar = archive_file.read("libxray-android/libXray.aar")
    if hashlib.sha256(aar).hexdigest() != AAR_SHA256:
        raise SystemExit("Official core AAR checksum mismatch")
    DESTINATION.parent.mkdir(parents=True, exist_ok=True)
    temporary = DESTINATION.with_suffix(".aar.partial")
    temporary.write_bytes(aar)
    temporary.replace(DESTINATION)
    print(f"Verified official libXray {VERSION}: {AAR_SHA256}")


if __name__ == "__main__":
    main()
