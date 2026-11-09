#!/usr/bin/env bash
# Supplemental SwiftUI typecheck with the macOS SDK; does not build or render an iOS app.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT
cat > "$OUT/InputShims.swift" <<'SWIFT'
import SwiftUI
// macOS has no iOS keyboard selection or automatic capitalization APIs.
enum TeaCheckKeyboardType { case URL, emailAddress, `default` }
enum TeaCheckCapitalization { case never }
extension View {
    func keyboardType(_ type: TeaCheckKeyboardType) -> some View { self }
    func textInputAutocapitalization(_ value: TeaCheckCapitalization) -> some View { self }
}
SWIFT
sources=()
while IFS= read -r source; do sources+=("$source"); done < <(rg --files "$ROOT/TeaVPN" -g '*.swift')
"${SWIFTC:-swiftc}" -typecheck -swift-version 5 "${sources[@]}" "$OUT/InputShims.swift"
echo 'PASS: all application SwiftUI sources typechecked with macOS SDK and explicit keyboard shims (not an iOS build).'
