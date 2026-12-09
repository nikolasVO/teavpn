import SwiftUI

struct PageHeading: View {
    @Environment(\.tea) private var c
    let title: String
    let subtitle: String
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            TeaText(title, size: 27, weight: .semibold).foregroundStyle(c.text).accessibilityAddTraits(.isHeader)
            if !subtitle.isEmpty { TeaText(subtitle.hasPrefix("//") ? subtitle : "// " + subtitle, size: 13).foregroundStyle(c.muted) }
        }.frame(maxWidth: .infinity, alignment: .leading)
    }
}
struct TerminalBorder: ViewModifier {
    @Environment(\.tea) private var c
    var selected = false
    var dashed = true
    func body(content: Content) -> some View {
        content.background(c.surface.opacity(0.55), in: RoundedRectangle(cornerRadius: 16))
            .overlay(RoundedRectangle(cornerRadius: 16).strokeBorder(selected ? c.accentText : c.border,
                style: StrokeStyle(lineWidth: selected ? 1.2 : 1, dash: dashed && !selected ? [2, 3] : [])))
    }
}
extension View {
    func terminalBorder(selected: Bool = false, dashed: Bool = true) -> some View { modifier(TerminalBorder(selected: selected, dashed: dashed)) }
}
struct TerminalRule: Shape {
    func path(in rect: CGRect) -> Path {
        var p = Path(); p.move(to: CGPoint(x: 0, y: 7)); p.addLine(to: CGPoint(x: 7, y: 0))
        p.addLine(to: CGPoint(x: rect.width - 7, y: 0)); p.addLine(to: CGPoint(x: rect.width, y: 7)); return p
    }
}
struct TeaButton: View {
    @Environment(\.tea) private var c
    @Environment(\.isEnabled) private var enabled
    let title: String
    var kind: Kind = .primary
    var busy = false
    var action: () -> Void
    enum Kind { case primary, secondary, destructive }
    var body: some View {
        Button(action: action) {
            HStack(spacing: 10) {
                if busy { ProgressView().tint(kind == .primary ? c.onAccent : c.text) }
                TeaText("[ " + title + " ]", size: 15, weight: .semibold).multilineTextAlignment(.center)
            }
            .frame(maxWidth: .infinity, minHeight: 56).padding(.horizontal, 14)
            .foregroundStyle(kind == .primary ? c.onAccent : (kind == .destructive ? c.danger : c.text))
            .background(kind == .primary ? c.accent : Color.clear, in: RoundedRectangle(cornerRadius: 16))
            .overlay(RoundedRectangle(cornerRadius: 16).strokeBorder(kind == .primary ? Color.clear : c.border, lineWidth: 1))
            .contentShape(RoundedRectangle(cornerRadius: 16)).opacity(enabled ? 1 : 0.46)
        }.buttonStyle(.plain).disabled(busy)
    }
}
struct MenuRow: View {
    @Environment(\.tea) private var c
    let title: String
    let subtitle: String
    let icon: String
    var external = false
    var action: () -> Void
    var body: some View {
        Button(action: action) {
            HStack(spacing: 14) {
                AssetIcon(name: icon, tint: c.accentText).frame(width: 27, height: 27)
                VStack(alignment: .leading, spacing: 5) {
                    TeaText(title, size: 15).foregroundStyle(c.text)
                    if !subtitle.isEmpty { TeaText(subtitle, size: 12).foregroundStyle(c.muted) }
                }.frame(maxWidth: .infinity, alignment: .leading)
                TeaText(external ? "↗" : "›", size: 26).foregroundStyle(c.accentText)
            }.padding(.horizontal, 16).padding(.vertical, 13).frame(maxWidth: .infinity, minHeight: 70, alignment: .leading)
                .terminalBorder().contentShape(RoundedRectangle(cornerRadius: 16))
        }.buttonStyle(.plain)
    }
}
struct InfoCard: View {
    @Environment(\.tea) private var c
    let title: String
    let message: String
    var warning = false
    var body: some View {
        VStack(alignment: .leading, spacing: 7) {
            TeaText(title, size: 13, weight: .medium).foregroundStyle(warning ? c.warning : c.text)
            TeaText(message, size: 12).foregroundStyle(c.muted)
        }.frame(maxWidth: .infinity, alignment: .leading).padding(15).terminalBorder()
    }
}
struct TerminalToggleStyle: ToggleStyle {
    @Environment(\.tea) private var c
    @Environment(\.isEnabled) private var enabled
    func makeBody(configuration: Configuration) -> some View {
        Button { configuration.isOn.toggle() } label: {
            HStack(spacing: 12) {
                configuration.label.frame(maxWidth: .infinity, alignment: .leading)
                ZStack(alignment: configuration.isOn ? .trailing : .leading) {
                    Capsule().strokeBorder(c.accentText.opacity(enabled ? 0.8 : 0.3), lineWidth: 1).frame(width: 50, height: 28)
                    Circle().fill(configuration.isOn ? c.accent : c.muted).frame(width: 24, height: 24).padding(2)
                }.opacity(enabled ? 1 : 0.42)
            }.contentShape(Rectangle())
        }.buttonStyle(.plain)
            .accessibilityAddTraits(.isButton).accessibilityValue(configuration.isOn ? "ON" : "OFF")
    }
}
struct PreferenceToggle: View {
    @Environment(\.tea) private var c
    let title: String
    let subtitle: String
    @Binding var isOn: Bool
    var body: some View {
        Toggle(isOn: $isOn) {
            VStack(alignment: .leading, spacing: 5) {
                TeaText(title, size: 15).foregroundStyle(c.text)
                TeaText(subtitle, size: 12).foregroundStyle(c.muted)
            }
        }.toggleStyle(TerminalToggleStyle()).padding(16).frame(minHeight: 76).terminalBorder(dashed: false)
    }
}
struct RadioMark: View {
    @Environment(\.tea) private var c
    let selected: Bool
    var body: some View {
        TeaText(selected ? "[×]" : "[ ]", size: 16).foregroundStyle(selected ? c.accentText : c.muted).accessibilityHidden(true)
    }
}
struct SelectionRow: View {
    @Environment(\.tea) private var c
    let title: String
    let subtitle: String
    let selected: Bool
    var icon: String? = nil
    var action: () -> Void
    var body: some View {
        Button(action: action) {
            HStack(spacing: 12) {
                if let icon { AssetIcon(name: icon, tint: c.accentText).frame(width: 26, height: 26) }
                VStack(alignment: .leading, spacing: 4) {
                    TeaText(title, size: 15).foregroundStyle(c.text)
                    if !subtitle.isEmpty { TeaText(subtitle, size: 12).foregroundStyle(c.muted) }
                }.frame(maxWidth: .infinity, alignment: .leading)
                RadioMark(selected: selected)
            }.padding(14).frame(minHeight: 68).terminalBorder(selected: selected)
        }.buttonStyle(.plain).accessibilityAddTraits(selected ? .isSelected : [])
    }
}
struct ScreenBody<Content: View>: View {
    private let content: Content
    private let spacing:CGFloat
    init(spacing:CGFloat=18,@ViewBuilder content: () -> Content) { self.content = content();self.spacing=spacing }
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: spacing) { content }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 26).padding(.top, 8).padding(.bottom, 24)
        }.scrollIndicators(.hidden).scrollDismissesKeyboard(.interactively)
    }
}
