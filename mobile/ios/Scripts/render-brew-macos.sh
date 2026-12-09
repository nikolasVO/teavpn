#!/usr/bin/env bash
# Review the actual SwiftUI view using synthetic data; not an iOS device test.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
[[ $# == 2 ]] || { echo 'Usage: render-brew-macos.sh <synthetic-state.json> <output.png>'; exit 2; }
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT
cat > "$OUT/InputShims.swift" <<'SWIFT'
import SwiftUI
enum TeaCheckKeyboardType { case URL, emailAddress, `default` }
enum TeaCheckCapitalization { case never }
extension View {
    func keyboardType(_ type:TeaCheckKeyboardType)->some View { self }
    func textInputAutocapitalization(_ value:TeaCheckCapitalization)->some View { self }
}
SWIFT
sources=()
while IFS= read -r source; do sources+=("$source"); done < <(rg --files "$ROOT/TeaVPN" -g '*.swift' -g '!TeaVPNApp.swift')
"${SWIFTC:-swiftc}" -swift-version 5 "${sources[@]}" "$OUT/InputShims.swift" "$ROOT/Verification/BrewRenderPreview.swift" -o "$OUT/preview"
"$OUT/preview" "$1" "$2"
