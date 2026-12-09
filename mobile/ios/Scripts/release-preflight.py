#!/usr/bin/env python3
"""Validate candidate inputs; report device/signing/review evidence separately from buildability."""
import argparse
import hashlib
import json
import pathlib
import plistlib
import sys
import importlib.util

ROOT = pathlib.Path(__file__).resolve().parents[1]


def inspect():
    info = plistlib.loads((ROOT / "TeaVPN/Configuration/Info.plist").read_bytes())
    public = info["TEAConfiguration"]
    core_lock = json.loads((ROOT / "Release/core-lock.json").read_text())
    core = ROOT / "Vendor/LibXray.xcframework"
    checks = {
        "production_display_name": info["CFBundleDisplayName"] == "TeaVPN",
        "privacy_url": public["PrivacyURL"] == "https://teavpn.cc/legal/privacy",
        "terms_url": public["TermsURL"] == "https://teavpn.cc/legal/terms",
        "support": public["SupportUsername"] == "vpn_tea_support_bot",
        "vpn_core_present": (ROOT / "Vendor/LibXray.xcframework/Info.plist").is_file(),
        "vpn_core_checksums": all((core / path).is_file() and hashlib.sha256((core / path).read_bytes()).hexdigest() == digest for path, digest in core_lock["files_sha256"].items()),
        "extension_present": (ROOT / "PacketTunnel/PacketTunnelProvider.swift").is_file(),
        "licenses": all((ROOT / ("TeaVPN/Resources/Licenses/" + name + "-LICENSE.txt")).is_file() for name in ["libXray", "Xray-core"]),
    }
    spec = importlib.util.spec_from_file_location('gost_build', ROOT / 'Scripts/build-gost-core.py')
    gost_build = importlib.util.module_from_spec(spec); spec.loader.exec_module(gost_build)
    checks['gost_core_checksums'] = gost_build.current(ROOT / 'Vendor/TeaGOST.xcframework')
    for path in ["TeaVPN/Configuration/TeaVPN.entitlements", "PacketTunnel/PacketTunnel.entitlements"]:
        entitlements = plistlib.loads((ROOT / path).read_bytes())
        groups=["$(AppIdentifierPrefix)app.teavpn.ios.shared"]
        if path.startswith("TeaVPN/"):groups.insert(0,"$(AppIdentifierPrefix)app.teavpn.ios")
        checks[path] = entitlements.get("com.apple.developer.networking.networkextension") == ["packet-tunnel-provider"] and entitlements.get("keychain-access-groups") == groups
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true", help="Check only prerequisites to compile a candidate")
    args = parser.parse_args()
    checks = inspect()
    result = {"candidate_inputs_passed": all(checks.values()), "checks": checks}
    if not args.build:
        result["submission_ready"] = False
        result["external_evidence_required"] = ["current iOS CI build and UI test results", "physical iPhone VPN/DNS/IPv6/network-switch/expiry verification", "Apple team signing and signed archive validation", "App Store Connect metadata, privacy declarations, review credentials and storefront/payment review"]
    print(json.dumps(result, indent=2))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
