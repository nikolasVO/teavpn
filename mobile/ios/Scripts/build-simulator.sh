#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
if ! command -v xcodebuild >/dev/null; then
  echo 'A Mac with the full Xcode installation is required for this command.' >&2
  exit 1
fi
SCHEME="${1:-TeaVPN Demo}"
case "$SCHEME" in 'TeaVPN Demo'|'TeaVPN Store Preview') ;; *) echo 'Unknown scheme.' >&2; exit 2;; esac
xcodebuild -project TeaVPN.xcodeproj -scheme "$SCHEME" \
  -destination 'generic/platform=iOS Simulator' \
  -derivedDataPath build/DerivedData \
  CODE_SIGNING_ALLOWED=NO build
