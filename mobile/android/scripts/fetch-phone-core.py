#!/usr/bin/env python3
"""Install only a checksum-locked core; custom TeaVPN builds require an explicit local artifact."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import urllib.request
import zipfile

VERSION = "26.10.31"
URL = f"https://github.com/XTLS/libXray/releases/download/v{VERSION}/libxray-android.zip"
ZIP_SHA256 = "fb99f04acf379cc2957c1e1d0ce2b3c0005d3f49974a44c09a11242a0562c1ca"
DESTINATION = Path(__file__).resolve().parents[1] / "app" / "libs" / f"libXray-{VERSION}.aar"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-build", type=Path, help="Reviewed locally built AAR, matching docs/native/libXray-artifact-lock.json")
    args = parser.parse_args()
    lock = json.loads((Path(__file__).resolve().parents[1] / "docs/native/libXray-artifact-lock.json").read_text())
    destination = DESTINATION.with_name(lock.get("aar_file", DESTINATION.name))
    expected = lock["aar_sha256"]
    if destination.is_file() and hashlib.sha256(destination.read_bytes()).hexdigest() == expected:
        print(f"Verified existing {destination.name}: {expected}")
        return
    if args.from_build is not None:
        aar = args.from_build.read_bytes()
    elif lock.get("distribution") == "teavpn-local-build":
        raise SystemExit("The strict core is a reviewed TeaVPN build. Build shared/network/persistent-fakedns and pass --from-build; upstream binaries cannot satisfy this lock.")
    else:
        with urllib.request.urlopen(URL, timeout=90) as response:
            archive = response.read(60 * 1024 * 1024 + 1)
        if hashlib.sha256(archive).hexdigest() != ZIP_SHA256:
            raise SystemExit("Official core archive checksum mismatch")
        with zipfile.ZipFile(io.BytesIO(archive)) as archive_file:
            aar = archive_file.read("libxray-android/libXray.aar")
    if hashlib.sha256(aar).hexdigest() != expected:
        raise SystemExit("Core AAR checksum mismatch")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".aar.partial")
    temporary.write_bytes(aar)
    temporary.replace(destination)
    print(f"Verified {destination.name}: {expected}")


if __name__ == "__main__":
    main()
