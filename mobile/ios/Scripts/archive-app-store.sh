#!/bin/bash
# Produce a signed candidate. Does not upload, submit or publish anything.
set -euo pipefail
umask 077
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TEAM="${TEAVPN_APPLE_TEAM_ID:-}"
[[ "$TEAM" =~ ^[A-Z0-9]{10}$ ]] || { echo 'Set TEAVPN_APPLE_TEAM_ID to the Apple Developer team identifier.' >&2; exit 2; }
xcrun --sdk iphoneos --show-sdk-path >/dev/null
python3 "$ROOT/Scripts/fetch-vpn-core.py"
python3 "$ROOT/Scripts/release-preflight.py" --build
OUT="$ROOT/build/app-store/$(date -u +%Y%m%d-%H%M%S)"
mkdir -p "$OUT"
xcodebuild -project "$ROOT/TeaVPN.xcodeproj" -scheme TeaVPN -configuration Release \
  -destination 'generic/platform=iOS' -archivePath "$OUT/TeaVPN.xcarchive" \
  DEVELOPMENT_TEAM="$TEAM" -allowProvisioningUpdates archive > "$OUT/archive.log" 2>&1
python3 - "$TEAM" "$OUT/ExportOptions.plist" <<'PY'
import pathlib, plistlib, sys
pathlib.Path(sys.argv[2]).write_bytes(plistlib.dumps({
    'method': 'app-store-connect', 'teamID': sys.argv[1], 'signingStyle': 'automatic',
    'destination': 'export', 'manageAppVersionAndBuildNumber': False,
    'uploadSymbols': True,
}))
PY
xcodebuild -exportArchive -archivePath "$OUT/TeaVPN.xcarchive" -exportPath "$OUT/export" \
  -exportOptionsPlist "$OUT/ExportOptions.plist" -allowProvisioningUpdates > "$OUT/export.log" 2>&1
codesign --verify --deep --strict "$OUT/TeaVPN.xcarchive/Products/Applications/TeaVPN.app"
echo "Signed candidate and logs: $OUT"
echo 'No upload or submission performed. Device QA and App Store declarations are separate requirements.'
