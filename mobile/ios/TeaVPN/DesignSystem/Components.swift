import SwiftUI

struct PageHeading: View {
    @Environment(\.tea) private var c
    let title: String
    let subtitle: String
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            TeaText(title, size: 28, weight: .bold).foregroundStyle(c.text).accessibilityAddTraits(.isHeader)
            TeaText(subtitle, size: 13).foregroundStyle(c.muted)
        }.frame(maxWidth: .infinity, alignment: .leading)
    }
}
struct TeaButton: View {
    @Environment(\.tea) private var c
    let title: String
    var kind: Kind = .primary
    var busy = false
    var action: () -> Void
    enum Kind { case primary, secondary, destructive }
    var body: some View {
        Button(action: action) {
            HStack(spacing: 10) {
                if busy { ProgressView().tint(kind == .primary ? c.onAccent : c.text) }
                TeaText(title, size: 15, weight: .semibold).multilineTextAlignment(.center)
            }
            .frame(maxWidth: .infinity, minHeight: 56)
            .padding(.horizontal, 16)
            .foregroundStyle(kind == .primary ? c.onAccent : (kind == .destructive ? c.danger : c.text))
            .background(kind == .primary ? c.accent : (kind == .destructive ? Color.clear : c.elevated), in: RoundedRectangle(cornerRadius: 16))
            .contentShape(RoundedRectangle(cornerRadius: 16))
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
            HStack(spacing: 12) {
                AssetIcon(name: icon, tint: icon == "support_telegram" ? nil : c.accentText)
                    .frame(width: 44, height: 44)
                    .background(c.elevated, in: RoundedRectangle(cornerRadius: 13))
                VStack(alignment: .leading, spacing: 4) {
                    TeaText(title, weight: .semibold).foregroundStyle(c.text)
                    TeaText(subtitle, size: 12).foregroundStyle(c.muted)
                }.frame(maxWidth: .infinity, alignment: .leading)
                AssetIcon(name: external ? "external" : "chevron", tint: c.muted)
            }
            .padding(.horizontal, 12).padding(.vertical, 12)
            .frame(maxWidth: .infinity, minHeight: 72, alignment: .leading)
            .background(c.surface, in: RoundedRectangle(cornerRadius: 16))
            .contentShape(RoundedRectangle(cornerRadius: 16))
        }.buttonStyle(.plain)
    }
}
struct InfoCard: View {
    @Environment(\.tea) private var c
    let title: String
    let message: String
    var warning = false
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            TeaText(title, size: 14, weight: .semibold).foregroundStyle(warning ? c.warning : c.text)
            TeaText(message, size: 13).foregroundStyle(c.muted)
        }.frame(maxWidth: .infinity, alignment: .leading).padding(16)
            .background(c.surface, in: RoundedRectangle(cornerRadius: 16))
    }
}
struct PreferenceToggle: View {
    @Environment(\.tea) private var c
    let title: String
    let subtitle: String
    @Binding var isOn: Bool
    var body: some View {
        Toggle(isOn: $isOn) {
            VStack(alignment: .leading, spacing: 6) {
                TeaText(title, weight: .semibold).foregroundStyle(c.text)
                TeaText(subtitle, size: 12).foregroundStyle(c.muted)
            }.padding(.trailing, 8)
        }.tint(c.accent).padding(16).frame(minHeight: 82)
            .background(c.surface, in: RoundedRectangle(cornerRadius: 16))
    }
}
struct RadioMark: View {
    @Environment(\.tea) private var c
    let selected: Bool
    var body: some View {
        ZStack {
            Circle().fill(selected ? c.accent : Color.clear)
            if selected {
                Image(systemName: "checkmark").font(.system(size: 11, weight: .bold)).foregroundStyle(c.onAccent)
            } else { Circle().strokeBorder(c.border, lineWidth: 1.5) }
        }.frame(width: 22, height: 22).accessibilityHidden(true)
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
                if let icon { AssetIcon(name: icon, tint: c.accentText).frame(width: 44, height: 44).background(c.elevated, in: RoundedRectangle(cornerRadius: 13)) }
                VStack(alignment: .leading, spacing: 4) {
                    TeaText(title, weight: .semibold).foregroundStyle(c.text)
                    if !subtitle.isEmpty { TeaText(subtitle, size: 12).foregroundStyle(c.muted) }
                }.frame(maxWidth: .infinity, alignment: .leading)
                RadioMark(selected: selected)
            }.padding(14).frame(minHeight: 72)
                .background(c.surface, in: RoundedRectangle(cornerRadius: 16))
                .overlay(RoundedRectangle(cornerRadius: 16).strokeBorder(selected ? c.accentText : Color.clear, lineWidth: 1))
        }.buttonStyle(.plain).accessibilityAddTraits(selected ? .isSelected : [])
    }
}
struct ScreenBody<Content: View>: View {
    private let content: Content
    init(@ViewBuilder content: () -> Content) { self.content = content() }
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) { content }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 26).padding(.top, 4).padding(.bottom, 24)
        }.scrollIndicators(.hidden).scrollDismissesKeyboard(.interactively)
    }
}
