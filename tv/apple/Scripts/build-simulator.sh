#!/usr/bin/env bash
set -euo pipefail
TV_ROOT=$(cd "$(dirname "$0")/.." && pwd)
if ! xcrun --sdk appletvsimulator --show-sdk-path >/dev/null 2>&1; then
  echo 'Apple TV simulator SDK is missing. Install full Xcode and select it using DEVELOPER_DIR or xcode-select.' >&2
  exit 1
fi
python3 "$TV_ROOT/Scripts/generate-project.py"
xcodebuild -project "$TV_ROOT/TeaTV.xcodeproj" -scheme 'TEA VPN TV Demo' \
  -configuration Debug -destination 'generic/platform=tvOS Simulator' \
  -derivedDataPath "$TV_ROOT/build/DerivedData" CODE_SIGNING_ALLOWED=NO build
