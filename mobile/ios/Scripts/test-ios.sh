#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
command -v xcodebuild >/dev/null || { echo 'Run this script on macOS with Xcode.' >&2; exit 1; }
SCHEME="${1:-TeaVPN Demo}"
case "$SCHEME" in 'TeaVPN Demo'|'TeaVPN Store Preview'|'TeaVPN') ;; *) echo 'Unknown scheme.' >&2; exit 2;; esac
mkdir -p build
xcrun simctl list devices available --json > build/available-simulators.json
DEVICE_ID="${SIMULATOR_UDID:-$(python3 - <<'PY'
import json, os, re
from pathlib import Path
x=json.loads(Path('build/available-simulators.json').read_text())['devices']
prefix=os.environ.get('SIMULATOR_DEVICE_NAME_PREFIX', 'iPhone')
if prefix not in ('iPhone', 'iPad'): raise SystemExit('Expected iPhone or iPad simulator family.')
def version(s): return tuple(int(n) for n in re.findall(r'\d+',s))
for runtime in sorted(x,key=version,reverse=True):
 if 'iOS' not in runtime: continue
 for d in x[runtime]:
  if d.get('isAvailable') and d['name'].startswith(prefix):
   print(d['udid']);raise SystemExit(0)
raise SystemExit('No available iPhone simulator. Install an iOS runtime in Xcode Settings > Platforms.')
PY
)}"
RESULT="build/TestResults-$(date +%Y%m%d-%H%M%S).xcresult"
# Match shipping Swift optimization while keeping the scheme's DEBUG QA stores
# and App Store policy conditions. XCTest assertions and animated UI stay enabled.
# Bound individual automation stalls to five minutes and retain their failure evidence.
xcodebuild -project TeaVPN.xcodeproj -scheme "$SCHEME" \
  -destination "platform=iOS Simulator,id=$DEVICE_ID" \
  -derivedDataPath build/DerivedData -resultBundlePath "$RESULT" \
  -test-timeouts-enabled YES -default-test-execution-time-allowance 300 \
  -maximum-test-execution-time-allowance 300 \
  CODE_SIGNING_ALLOWED=NO SWIFT_OPTIMIZATION_LEVEL=-O test
printf '\nResults and screenshots: %s\n' "$RESULT"
