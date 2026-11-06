#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:-/tmp/teavpn-ios-router-live-checks}
"${SWIFTC:-swiftc}" -swift-version 5 "$ROOT/TeaVPN/Core/Models.swift" "$ROOT/TeaVPN/Core/Validation.swift" \
    "$ROOT/TeaVPN/Core/RouterClient.swift" "$ROOT/Verification/RouterLiveChecks.swift" -o "$OUT"
echo 'Built read-only shipping-client smoke tool. Supply a short-lived account token through stdin; never argv.'
