import SwiftUI

struct TeaPalette {
    let background, surface, elevated, text, muted, border, accent, accentText, onAccent, warning, danger: Color
    static let dark = TeaPalette(background: Color(hex: 0x050807), surface: Color(hex: 0x0B100D),
        elevated: Color(hex: 0x111A14), text: Color(hex: 0xE8ECE8), muted: Color(hex: 0x919B94),
        border: Color(hex: 0x35453B), accent: Color(hex: 0x9FB98B), accentText: Color(hex: 0xB0C99D),
        onAccent: Color(hex: 0x10170E), warning: Color(hex: 0xC3B28B), danger: Color(hex: 0xD3A3A0))
    static let light = TeaPalette(background: Color(hex: 0xF3F5EF), surface: Color(hex: 0xFAFCF6),
        elevated: Color(hex: 0xE6ECDF), text: Color(hex: 0x19271D), muted: Color(hex: 0x5D6D61),
        border: Color(hex: 0xB5C2AF), accent: Color(hex: 0x9FB98B), accentText: Color(hex: 0x46643A),
        onAccent: Color(hex: 0x162211), warning: Color(hex: 0x7D6233), danger: Color(hex: 0x9B4844))
}
private struct TeaPaletteKey: EnvironmentKey { static let defaultValue = TeaPalette.dark }
extension EnvironmentValues {
    var tea: TeaPalette { get { self[TeaPaletteKey.self] } set { self[TeaPaletteKey.self] = newValue } }
}
extension Color {
    init(hex: UInt32) {
        self.init(.sRGB, red: Double((hex >> 16) & 255) / 255,
                  green: Double((hex >> 8) & 255) / 255, blue: Double(hex & 255) / 255, opacity: 1)
    }
}

/// System monospaced type supports Dynamic Type and the full Russian alphabet.
struct TeaText: View {
    let value: String
    var weight: Font.Weight = .regular
    @ScaledMetric private var size: CGFloat
    init(_ value: String, size: CGFloat = 15, weight: Font.Weight = .regular) {
        self.value = value; self.weight = weight
        _size = ScaledMetric(wrappedValue: size, relativeTo: .body)
    }
    var body: some View {
        Text(value).font(.system(size: size, weight: weight, design: .monospaced)).fixedSize(horizontal: false, vertical: true)
    }
}
