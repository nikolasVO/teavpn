#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
[[ $(uname -s) == Darwin ]] || { echo 'This check needs the macOS SDK with Security and Combine.' >&2; exit 1; }
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT
# Keep all test bodies identical to the native XCTest target, without needing the optional XCTest SDK.
sed '/^import XCTest$/d; /^@testable import TeaCore$/d' "$ROOT/Tests/TeaCoreTests/RouterTests.swift" > "$OUT/RouterTests.swift"
"${SWIFTC:-swiftc}" -swift-version 5 "$ROOT"/TeaVPN/Core/*.swift \
    "$OUT/RouterTests.swift" "$ROOT/Verification/RouterChecks.swift" -o "$OUT/checks"
"$OUT/checks"
