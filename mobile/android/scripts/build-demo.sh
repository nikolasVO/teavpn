#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
./gradlew :core:test :app:assembleWebsiteDebug :app:assembleGooglePlayDebug :app:assembleRustoreDebug :app:bundleGooglePlayDebug
printf '\nDemo APK/AAB outputs:\n'
find app/build/outputs -type f \( -name '*.apk' -o -name '*.aab' \)
