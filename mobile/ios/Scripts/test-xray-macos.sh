#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CORE="$ROOT/Vendor/LibXray.xcframework/macos-arm64_x86_64"
OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT
swiftc -swift-version 5 -I "$CORE/Headers" \
  "$ROOT/VPNShared/PhoneVPNContract.swift" "$ROOT/VPNShared/GostTLS.swift" \
  "$ROOT/PacketTunnel/XrayEngine.swift" "$ROOT/Verification/XraySmoke.swift" \
  "$CORE/libXray.a" -Xlinker -lresolv -framework Security -framework SystemConfiguration -o "$OUT/smoke"
"$OUT/smoke"
