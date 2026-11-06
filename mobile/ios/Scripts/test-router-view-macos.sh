#!/usr/bin/env bash
# Supplementary SwiftUI typecheck, not an iOS build/rendering test.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT
cat > "$OUT/InputShims.swift" <<'SWIFT'
import SwiftUI
// macOS lacks these iOS keyboard modifiers; only those input APIs and the existing AuthField are substituted.
enum RouterCheckKeyboardType { case URL }
enum RouterCheckCapitalization { case never }
extension View {
    func keyboardType(_ type: RouterCheckKeyboardType) -> some View { self }
    func textInputAutocapitalization(_ value: RouterCheckCapitalization) -> some View { self }
}
struct AuthField: View {
    let title: String
    let placeholder: String
    @Binding var value: String
    var secure = false
    var body: some View { TextField(placeholder, text: $value) }
}
SWIFT
"${SWIFTC:-swiftc}" -typecheck -swift-version 5 "$ROOT"/TeaVPN/Core/*.swift \
  "$ROOT/TeaVPN/App/AppModel.swift" "$ROOT/TeaVPN/Configuration/AppConfiguration.swift" \
  "$ROOT/TeaVPN/Configuration/ExternalLinks.swift" "$ROOT"/TeaVPN/DesignSystem/*.swift \
  "$ROOT/TeaVPN/Features/Router/RouterScreen.swift" "$OUT/InputShims.swift"
echo 'PASS: RouterScreen SwiftUI typecheck with macOS SDK + explicit iOS input shims (not an iOS target build).'
