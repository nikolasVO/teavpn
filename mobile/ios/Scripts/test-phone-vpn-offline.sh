#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT
sed '/^import XCTest$/d; /^@testable import PhoneVPNCore$/d' "$ROOT/Tests/PhoneVPNCoreTests/PhoneVPNTests.swift" > "$OUT/PhoneVPNTests.swift"
swiftc -swift-version 5 "$ROOT/VPNShared/PhoneVPNContract.swift" "$ROOT/VPNShared/GostTLS.swift" "$OUT/PhoneVPNTests.swift" "$ROOT/Verification/PhoneVPNChecks.swift" -o "$OUT/checks"
"$OUT/checks"
