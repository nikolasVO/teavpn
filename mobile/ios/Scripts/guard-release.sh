#!/bin/sh
set -eu
if [ "${CONFIGURATION:-Debug}" = "Release" ] && [ "${ALLOW_DEMO_ARCHIVE:-NO}" != "YES" ]; then
  echo "error: TEA VPN is a demo with placeholder authentication and no VPN tunnel."
  echo "error: Release/Archive is blocked to prevent an accidental production submission."
  echo "error: For PRIVATE QA ONLY, set ALLOW_DEMO_ARCHIVE=YES. This does not make the app production-ready."
  exit 1
fi
