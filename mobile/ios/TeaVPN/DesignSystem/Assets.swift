import SwiftUI

/// Intrinsic point sizes match the source SVG metadata. Raster files are exact 1x/2x/3x renders.
struct AssetIcon: View {
    let name: String
    var tint: Color? = nil
    private var size: CGSize {
        if name.hasPrefix("flag_") { return CGSize(width: 36, height: 24) }
        if ["power", "check"].contains(name) { return CGSize(width: 64, height: 64) }
        if ["home", "globe", "card", "user", "back"].contains(name) { return CGSize(width: 22, height: 22) }
        if ["chevron", "external", "eye"].contains(name) { return CGSize(width: 20, height: 20) }
        return CGSize(width: 24, height: 24)
    }
    var body: some View {
        Image(name)
            .renderingMode(tint == nil ? .original : .template)
            .foregroundStyle(tint ?? .primary)
            .frame(width: size.width, height: size.height)
            .accessibilityHidden(true)
    }
}
