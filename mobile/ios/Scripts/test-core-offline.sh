#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
SWIFTC=${SWIFTC:-$(command -v swiftc || true)}
[[ -n "$SWIFTC" ]] || { echo 'Install the Swift toolchain or Xcode Command Line Tools.' >&2; exit 1; }
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT
"$SWIFTC" -swift-version 5 "$ROOT"/TeaVPN/Core/*.swift "$ROOT/Verification/CoreChecks.swift" -o "$OUT/checks"
"$OUT/checks"
