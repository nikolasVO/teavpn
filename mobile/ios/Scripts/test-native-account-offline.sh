#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
[[ $(uname -s) == Darwin ]] || { echo 'This check needs the macOS SDK with Security, CryptoKit and Combine.' >&2; exit 1; }
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT
# Run identical XCTest bodies on Command Line Tools using the backend's synthetic contract fixture.
sed '/^import XCTest$/d; /^@testable import TeaCore$/d' "$ROOT/Tests/TeaCoreTests/NativeAccountTests.swift" > "$OUT/NativeAccountTests.swift"
"${SWIFTC:-swiftc}" -swift-version 5 "$ROOT"/TeaVPN/Core/*.swift \
    "$OUT/NativeAccountTests.swift" "$ROOT/Verification/NativeAccountChecks.swift" -o "$OUT/checks"
TEAVPN_NATIVE_FIXTURE="$ROOT/../android/app/src/test/resources/native-account-backend-fixture.json" "$OUT/checks"
