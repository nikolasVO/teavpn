#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
[[ $(uname -s) == Darwin ]] || { echo 'This check needs the macOS SDK with SwiftUI (Xcode or Command Line Tools).' >&2; exit 1; }
SWIFTC=${SWIFTC:-$(command -v swiftc || true)}
[[ -n "$SWIFTC" ]] || { echo 'Install Xcode Command Line Tools.' >&2; exit 1; }
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT
"$SWIFTC" -swift-version 5 "$ROOT"/TeaVPN/Core/*.swift \
    "$ROOT/TeaVPN/App/AppModel.swift" "$ROOT/TeaVPN/Configuration/AppConfiguration.swift" \
    "$ROOT/TeaVPN/PhoneVPN/PhoneVPNModel.swift" \
    "$ROOT/TeaVPN/Configuration/ExternalLinks.swift" \
    "$ROOT/Verification/ModelChecks.swift" -o "$OUT/checks"
"$OUT/checks"
