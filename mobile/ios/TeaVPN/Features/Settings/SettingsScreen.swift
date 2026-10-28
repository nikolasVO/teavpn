import SwiftUI

struct SettingsScreen: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    @State private var confirmReset = false
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Настройки", "Settings"), subtitle: model.t("Сделайте TEA VPN удобным для себя", "Make TEA VPN work for you"))
            VStack(alignment: .leading, spacing: 10) {
                TeaText(model.t("ПРИЛОЖЕНИЕ", "APPLICATION"), size: 11, weight: .semibold).foregroundStyle(c.muted)
                VStack(spacing: 8) {
                    MenuRow(title: model.t("Тема оформления", "Appearance"), subtitle: themeName(model.settings.theme, model: model), icon: "moon") { model.navigate(.appearance) }
                        .accessibilityIdentifier("settings.appearance")
                    MenuRow(title: model.t("Язык приложения", "App language"), subtitle: languageName(model.settings.language, model: model), icon: "globe") { model.navigate(.language) }
                        .accessibilityIdentifier("settings.language")
                    MenuRow(title: model.t("Уведомления", "Notifications"), subtitle: model.t("Подписка и состояние VPN", "Access and connection status"), icon: "bell") { model.navigate(.notifications) }
                }
            }
            VStack(alignment: .leading, spacing: 10) {
                TeaText(model.t("ПОДКЛЮЧЕНИЕ", "CONNECTION"), size: 11, weight: .semibold).foregroundStyle(c.muted)
                MenuRow(title: model.t("Настройки VPN", "VPN settings"), subtitle: model.t("Подключение и восстановление связи", "Connection and reconnection"), icon: "shield") { model.navigate(.vpnSettings) }
            }
            TeaButton(title: model.t("Обновить список серверов", "Refresh server list"), kind: .secondary, busy: model.refreshing) { Task { await model.refresh(false) } }
            TeaButton(title: model.t("Сбросить настройки", "Reset settings"), kind: .destructive) { confirmReset = true }
                .accessibilityIdentifier("settings.reset")
        }
        .confirmationDialog(model.t("Сбросить настройки приложения?", "Reset app settings?"), isPresented: $confirmReset, titleVisibility: .visible) {
            Button(model.t("Сбросить настройки", "Reset settings"), role: .destructive) { model.resetSettings() }
            Button(model.t("Отмена", "Cancel"), role: .cancel) {}
        } message: {
            Text(model.t("Тема, язык и параметры подключения вернутся к исходным. Демо-сеанс завершится; данные аккаунта и подписки не удаляются.", "Theme, language and connection preferences will reset. The demo connection will stop; account and subscription data are not deleted."))
        }
    }
}

@MainActor func themeName(_ theme: ThemeMode, model: AppModel) -> String {
    switch theme {
    case .system: return model.t("Как в системе", "System default")
    case .light: return model.t("Светлая", "Light")
    case .dark: return model.t("Тёмная", "Dark")
    }
}
@MainActor func languageName(_ language: AppLanguage, model: AppModel) -> String {
    switch language {
    case .system: return model.t("Язык устройства", "Device language")
    case .ru: return "Русский"
    case .en: return "English"
    }
}
