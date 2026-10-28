import SwiftUI

struct AppearanceScreen: View {
    @EnvironmentObject private var model: AppModel
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Тема оформления", "Appearance"), subtitle: model.t("Выберите удобный вид приложения", "Choose your preferred appearance"))
            SelectionRow(title: model.t("Как в системе", "System default"), subtitle: model.t("Следовать настройкам устройства", "Follow your device settings"), selected: model.settings.theme == .system, icon: "monitor") { model.settings.theme = .system }
                .accessibilityIdentifier("theme.system")
            HStack(alignment: .top, spacing: 13) {
                ThemeOption(theme: .light)
                ThemeOption(theme: .dark)
            }
            InfoCard(title: model.t("Без перезапуска", "No restart needed"), message: model.t("Тема меняется сразу и сохраняется на устройстве. Демо-сеанс продолжает работать.", "The theme changes instantly and is saved on this device. The demo session continues."))
            TeaButton(title: model.t("Готово", "Done")) { model.goBack() }
                .accessibilityIdentifier("theme.done")
        }
    }
}
struct ThemeOption: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    let theme: ThemeMode
    var body: some View {
        let selected = model.settings.theme == theme
        Button { model.settings.theme = theme } label: {
            VStack(spacing: 12) {
                ThemeThumbnail(dark: theme == .dark)
                HStack(spacing: 8) {
                    TeaText(themeName(theme, model: model), size: 14, weight: .semibold).foregroundStyle(c.text)
                    Spacer(minLength: 0)
                    RadioMark(selected: selected)
                }.frame(minHeight: 30)
            }.padding(12).frame(maxWidth: .infinity)
                .background(c.surface, in: RoundedRectangle(cornerRadius: 18))
                .overlay(RoundedRectangle(cornerRadius: 18).strokeBorder(selected ? c.accentText : c.border, lineWidth: selected ? 1.5 : 1))
        }.buttonStyle(.plain).accessibilityIdentifier("theme." + theme.rawValue)
            .accessibilityLabel(themeName(theme, model: model)).accessibilityAddTraits(selected ? .isSelected : [])
    }
}
struct ThemeThumbnail: View {
    @EnvironmentObject private var model: AppModel
    let dark: Bool
    var body: some View {
        let palette = dark ? TeaPalette.dark : TeaPalette.light
        VStack(alignment: .leading, spacing: 8) {
            Text("TEA VPN").font(.system(size: 10, weight: .bold)).foregroundStyle(palette.text)
            Text(model.t("Демо включено", "Demo is active")).font(.system(size: 10, weight: .semibold)).foregroundStyle(palette.accentText)
            ZStack {
                Circle().fill(palette.elevated).frame(width: 70, height: 70)
                Circle().fill(palette.accent).frame(width: 56, height: 56)
                Image(systemName: "checkmark").font(.system(size: 20)).foregroundStyle(palette.onAccent)
            }.frame(maxWidth: .infinity).padding(.vertical, 8)
            RoundedRectangle(cornerRadius: 5).fill(palette.surface).frame(height: 14)
        }.padding(12).frame(maxWidth: .infinity, minHeight: 174).background(palette.background, in: RoundedRectangle(cornerRadius: 12))
            .accessibilityHidden(true)
    }
}
