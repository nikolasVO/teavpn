#!/usr/bin/env bash
# Supplementary SwiftUI typecheck with macOS SDK; this does not build a tvOS binary.
set -euo pipefail
TV_ROOT=$(cd "$(dirname "$0")/.." && pwd)
CORE_ROOT="$TV_ROOT/../../mobile/ios/TeaVPN/Core"
xcrun swiftc -typecheck -swift-version 5 \
  "$CORE_ROOT/Models.swift" "$CORE_ROOT/ConnectionMachine.swift" "$CORE_ROOT/SettingsRepository.swift" \
  "$TV_ROOT"/Sources/*.swift
echo 'PASS: Apple TV SwiftUI typecheck with macOS SDK. tvOS SDK/device validation still required.'
