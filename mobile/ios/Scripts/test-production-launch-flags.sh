#!/bin/bash
# Verify that developer launch arguments cannot disable live services in Release.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT
cat > "$OUT/main.swift" <<'SWIFT'
import Foundation
#if DEBUG
precondition(RuntimeFlags.uiTesting && RuntimeFlags.uiTestingGuest)
#else
precondition(!RuntimeFlags.uiTesting && !RuntimeFlags.uiTestingGuest)
#endif
SWIFT
swiftc -O "$ROOT/TeaVPN/Core/RuntimeFlags.swift" "$OUT/main.swift" -o "$OUT/release"
"$OUT/release" -ui-testing -ui-testing-guest
swiftc -D DEBUG "$ROOT/TeaVPN/Core/RuntimeFlags.swift" "$OUT/main.swift" -o "$OUT/development"
"$OUT/development" -ui-testing -ui-testing-guest
printf 'Release ignores test launch flags; development test mode remains available: PASS\n'
