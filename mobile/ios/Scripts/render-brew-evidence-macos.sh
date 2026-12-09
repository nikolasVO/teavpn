#!/usr/bin/env bash
# Real BrewScreen with a synthetic in-memory API; no customer account or backend.
# macOS output is visual evidence, not an iOS device or frame-rate benchmark.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
[[ $# == 1 || ( $# == 2 && ( $2 == --tap-rate-only || $2 == --animation-only || $2 == --stills-only ) ) ]] || { echo 'Usage: render-brew-evidence-macos.sh <output-directory> [--tap-rate-only|--animation-only|--stills-only]' >&2; exit 2; }
mkdir -p "$1"
DEST=$(cd "$1" && pwd)
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT
cat > "$OUT/InputShims.swift" <<'SWIFT'
import SwiftUI
enum TeaCheckKeyboardType { case URL, emailAddress, `default` }
enum TeaCheckCapitalization { case never }
extension View {
    func keyboardType(_ type: TeaCheckKeyboardType) -> some View { self }
    func textInputAutocapitalization(_ value: TeaCheckCapitalization) -> some View { self }
}
SWIFT
sources=()
while IFS= read -r source; do sources+=("$source"); done < <(rg --files "$ROOT/TeaVPN" -g '*.swift' -g '!TeaVPNApp.swift')
"$ROOT/Verification/make-brew-preview-fixtures.py" "$OUT/fixtures"
if [[ $# == 1 || ( $# == 2 && $2 == --stills-only ) ]]; then
    "${SWIFTC:-swiftc}" -swift-version 5 "${sources[@]}" "$OUT/InputShims.swift" "$ROOT/Verification/BrewRenderPreview.swift" -o "$OUT/still"
    for stage in 000 025 050 075 090 100; do
        "$OUT/still" "$OUT/fixtures/state-$stage.json" "$DEST/brew-$stage-synthetic.png"
    done
fi
if [[ $# == 2 && $2 == --stills-only ]]; then
    echo "Synthetic visual evidence saved to $DEST"
    exit 0
fi
"${SWIFTC:-swiftc}" -swift-version 5 "${sources[@]}" "$OUT/InputShims.swift" "$ROOT/Verification/BrewAnimationEvidence.swift" -o "$OUT/animation"
if [[ $# == 2 && $2 == --tap-rate-only ]]; then
    "$OUT/animation" "$OUT/fixtures/state-025.json" "$DEST" --tap-rate
else
    "$OUT/animation" "$OUT/fixtures/state-025.json" "$DEST"
fi
echo "Synthetic visual evidence saved to $DEST"
