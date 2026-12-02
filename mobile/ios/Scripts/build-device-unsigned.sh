#!/bin/bash
# Private device build for local re-signing; never installs or publishes an app.
set -euo pipefail
umask 077
IOS_DIR="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$IOS_DIR/build/device-unsigned"
mkdir -p "$OUT"
rm -f "$OUT/TeaVPN-unsigned.ipa" "$OUT/SHA256SUMS" "$OUT/BUILD.txt"

fail() { echo "error: $*" >&2; exit 1; }
command -v xcrun >/dev/null || fail 'A full Xcode installation is required on the build Mac.'
XCODEBUILD="$(xcrun --find xcodebuild 2>/dev/null)" || fail 'Select full Xcode with DEVELOPER_DIR; Command Line Tools are insufficient.'
[ -x "$XCODEBUILD" ] || fail 'xcodebuild is unavailable in the selected Xcode.'
xcrun --sdk iphoneos --show-sdk-path >/dev/null 2>&1 || fail 'The selected Xcode has no iPhoneOS SDK.'
command -v python3 >/dev/null || fail 'python3 is required to validate the device product.'
[ -d "$IOS_DIR/TeaVPN.xcodeproj" ] || fail 'TeaVPN.xcodeproj is missing.'
WORK="$(mktemp -d "$OUT/.work.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

python3 "$IOS_DIR/Scripts/fetch-vpn-core.py"
echo 'Building Release TeaVPN and PacketTunnel for arm64 iPhone, without signing…'
if ! "$XCODEBUILD" -project "$IOS_DIR/TeaVPN.xcodeproj" -scheme 'TeaVPN' \
  -configuration Release -sdk iphoneos -destination 'generic/platform=iOS' \
  -derivedDataPath "$WORK/DerivedData" ARCHS=arm64 ONLY_ACTIVE_ARCH=NO \
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO CODE_SIGN_IDENTITY= DEVELOPMENT_TEAM= \
  build >"$OUT/build.log" 2>&1; then
  fail "Device build failed. Private log: $OUT/build.log"
fi
APP="$WORK/DerivedData/Build/Products/Release-iphoneos/TeaVPN.app"
python3 - "$APP" <<'PY'
import pathlib, plistlib, sys
app = pathlib.Path(sys.argv[1])
with (app / 'Info.plist').open('rb') as handle:
    info = plistlib.load(handle)
if (info.get('DTPlatformName') != 'iphoneos'
        or info.get('CFBundleSupportedPlatforms') != ['iPhoneOS']
        or info.get('CFBundleIdentifier') != 'app.teavpn.ios'
        or info.get('CFBundleExecutable') != 'TeaVPN'
        or not (app / 'TeaVPN').is_file()
        or (app / '_CodeSignature').exists()
        or (app / 'embedded.mobileprovision').exists()):
    raise SystemExit('Device product is missing, signed, or is not the expected iPhone app.')
extension = app / 'PlugIns/PacketTunnel.appex'
with (extension / 'Info.plist').open('rb') as handle:
    provider = plistlib.load(handle)
if provider.get('CFBundleIdentifier') != 'app.teavpn.ios.PacketTunnel' or not (extension / 'PacketTunnel').is_file():
    raise SystemExit('Missing or invalid embedded VPN extension.')
PY
[ "$(xcrun lipo -archs "$APP/TeaVPN")" = arm64 ] || fail 'The device executable must contain only arm64.'
if /usr/bin/codesign -dv "$APP" >/dev/null 2>&1; then
  fail 'The build unexpectedly contains a code signature.'
fi
mkdir "$WORK/Payload"
ditto "$APP" "$WORK/Payload/TeaVPN.app"
(cd "$WORK" && ditto -c -k --keepParent Payload "$OUT/TeaVPN-unsigned.ipa")
(cd "$OUT" && shasum -a 256 TeaVPN-unsigned.ipa > SHA256SUMS)
{
  echo 'product=TeaVPN'
  echo 'configuration=Release'
  echo 'sdk=iphoneos'
  echo 'architecture=arm64'
  echo 'signed=no; local re-signing is required before installation'
  printf 'source_commit=%s\n' "${GITHUB_SHA:-$(git -C "$IOS_DIR" rev-parse HEAD 2>/dev/null || echo unknown)}"
  "$XCODEBUILD" -version
} > "$OUT/BUILD.txt"
echo "Unsigned IPA ready: $OUT/TeaVPN-unsigned.ipa"
echo 'This file has not been signed or installed on an iPhone.'
