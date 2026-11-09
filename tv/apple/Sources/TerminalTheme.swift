import SwiftUI

/// Terminal palette shared by every Apple TV screen, including light appearance.
enum TeaTV {
    static let lime = Color(hex: 0x9FB98B)
    static let selected = Color(hex: 0xB0C99D)
    static let ink = Color(hex: 0x19271D)
    static func background(_ scheme: ColorScheme) -> Color { Color(hex: scheme == .dark ? 0x050807 : 0xF3F5EF) }
    static func surface(_ scheme: ColorScheme) -> Color { Color(hex: scheme == .dark ? 0x0B100D : 0xFAFCF6) }
    static func text(_ scheme: ColorScheme) -> Color { Color(hex: scheme == .dark ? 0xE8ECE8 : 0x19271D) }
    static func secondary(_ scheme: ColorScheme) -> Color { Color(hex: scheme == .dark ? 0x919B94 : 0x5D6D61) }
    static func border(_ scheme: ColorScheme) -> Color { Color(hex: scheme == .dark ? 0x35453B : 0xB5C2AF) }
    static func accent(_ scheme: ColorScheme) -> Color { scheme == .dark ? selected : Color(hex: 0x46643A) }
}
private extension Color {
    init(hex: UInt32) {
        self.init(red: Double((hex >> 16) & 255)/255, green: Double((hex >> 8) & 255)/255, blue: Double(hex & 255)/255)
    }
}

struct TVActionStyle: ButtonStyle {
    var accent = false
    func makeBody(configuration: Configuration) -> some View { FocusedLabel(configuration: configuration, accent: accent) }
    private struct FocusedLabel: View {
        @Environment(\.isFocused) private var focused
        @Environment(\.colorScheme) private var scheme
        @Environment(\.accessibilityReduceMotion) private var reduceMotion
        let configuration: ButtonStyle.Configuration
        let accent: Bool
        var body: some View {
            configuration.label
                .foregroundStyle(accent ? TeaTV.ink : focused ? TeaTV.accent(scheme) : TeaTV.text(scheme))
                .padding(.horizontal, 24).padding(.vertical, 18)
                .frame(minHeight: 68)
                .background(accent ? TeaTV.lime : TeaTV.surface(scheme), in: RoundedRectangle(cornerRadius: 8))
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(
                    focused ? TeaTV.accent(scheme) : TeaTV.border(scheme),
                    style: StrokeStyle(lineWidth: focused ? 3 : 1, dash: focused || accent ? [] : [3, 5])))
                .overlay(RoundedRectangle(cornerRadius: 12).stroke(focused ? TeaTV.accent(scheme) : .clear, lineWidth: 2).padding(-6))
                .scaleEffect(reduceMotion ? 1 : configuration.isPressed ? 0.99 : focused ? 1.015 : 1)
                .animation(reduceMotion ? nil : .easeOut(duration: 0.12), value: focused)
        }
    }
}
