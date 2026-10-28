import SwiftUI

struct TeaPalette {
    let background, surface, elevated, text, muted, border, accent, accentText, onAccent, warning, danger: Color
    static let dark = TeaPalette(background: Color(hex: 0x0A111B), surface: Color(hex: 0x131F2C),
        elevated: Color(hex: 0x1A2A39), text: Color(hex: 0xF1F6F7), muted: Color(hex: 0x91A4AE),
        border: Color(hex: 0x294050), accent: Color(hex: 0xBAF57B), accentText: Color(hex: 0xBAF57B),
        onAccent: Color(hex: 0x0A111B), warning: Color(hex: 0xF5C985), danger: Color(hex: 0xF3A6A6))
    static let light = TeaPalette(background: Color(hex: 0xF4F7F2), surface: .white,
        elevated: Color(hex: 0xE9EFE5), text: Color(hex: 0x1B2A20), muted: Color(hex: 0x617168),
        border: Color(hex: 0xD4DECF), accent: Color(hex: 0xBAF57B), accentText: Color(hex: 0x386C24),
        onAccent: Color(hex: 0x172512), warning: Color(hex: 0x8A5D10), danger: Color(hex: 0xB43C3C))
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

/// Native system typography: no font binaries are embedded or redistributed.
struct TeaText: View {
    let value: String
    var weight: Font.Weight = .regular
    @ScaledMetric private var size: CGFloat
    init(_ value: String, size: CGFloat = 15, weight: Font.Weight = .regular) {
        self.value = value; self.weight = weight
        _size = ScaledMetric(wrappedValue: size, relativeTo: .body)
    }
    var body: some View {
        Text(value).font(.system(size: size, weight: weight)).fixedSize(horizontal: false, vertical: true)
    }
}
