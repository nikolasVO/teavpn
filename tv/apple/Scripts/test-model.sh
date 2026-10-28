#!/usr/bin/env bash
set -euo pipefail
TV_ROOT=$(cd "$(dirname "$0")/.." && pwd)
CORE_ROOT="$TV_ROOT/../../mobile/ios/TeaVPN/Core"
[[ $(uname -s) == Darwin ]] || { echo 'Model checks require the macOS SDK and Swift/Combine.' >&2; exit 1; }
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT
xcrun swiftc -swift-version 5 \
  "$CORE_ROOT/Models.swift" "$CORE_ROOT/ConnectionMachine.swift" "$CORE_ROOT/SettingsRepository.swift" \
  "$TV_ROOT/Sources/TVModel.swift" "$TV_ROOT/Verification/TVModelChecks.swift" -o "$OUT/tv-model-checks"
"$OUT/tv-model-checks"
