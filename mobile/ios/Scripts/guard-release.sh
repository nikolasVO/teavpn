#!/bin/sh
set -eu
if [ "${CONFIGURATION:-Debug}" = "Release" ]; then
  python3 "${SRCROOT:-$(cd "$(dirname "$0")/.." && pwd)}/Scripts/release-preflight.py" --build
fi
