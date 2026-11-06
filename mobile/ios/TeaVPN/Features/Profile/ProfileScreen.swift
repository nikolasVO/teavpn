import SwiftUI

struct ProfileScreen: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    @Environment(\.openURL) private var openURL
    @State private var confirmLogout = false
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Профиль", "Profile"), subtitle: model.t("Ваш аккаунт, настройки и помощь", "Your account, settings and help"))
            HStack(spacing: 14) {
                AssetIcon(name: "user", tint: c.accentText).frame(width: 42, height: 42).background(c.elevated, in: Circle())
                VStack(alignment: .leading, spacing: 4) {
                    TeaText("demo@teavpn.example", size: 17, weight: .semibold).foregroundStyle(c.text)
                    TeaText(model.t("Локальный демонстрационный профиль", "Local demo profile"), size: 12).foregroundStyle(c.muted)
                }
                Spacer(minLength: 0)
            }.padding(16).frame(maxWidth: .infinity, minHeight: 80, alignment: .leading)
                .background(c.surface, in: RoundedRectangle(cornerRadius: 18))
            VStack(spacing: 8) {
                MenuRow(title: model.t("Роутер", "Router"), subtitle: model.t("Домашний VPN и сайты без VPN", "Home VPN and site exclusions"), icon: "monitor") { model.selectTab(.router) }
                    .accessibilityIdentifier("profile.router")
                MenuRow(title: model.t("Настройки", "Settings"), subtitle: model.t("Тема, язык и подключение", "Theme, language and connection"), icon: "settings") { model.navigate(.settings) }
                    .accessibilityIdentifier("profile.settings")
                MenuRow(title: model.t("Мои устройства", "My devices"), subtitle: "\(model.devices.count) " + model.t("демонстрационных устройства", "sample devices"), icon: "phone") { model.navigate(.devices) }
                MenuRow(title: model.t("Техническая поддержка", "Technical support"), subtitle: model.t("Открыть чат в Telegram", "Open support in Telegram"), icon: "support_telegram", external: true) { model.openSupport(using: openURL) }
                    .accessibilityIdentifier("profile.support")
                MenuRow(title: model.t("Помощь и инструкции", "Help and guides"), subtitle: model.t("Ответы на частые вопросы", "Frequently asked questions"), icon: "help") { model.navigate(.help) }
                MenuRow(title: model.t("О приложении", "About"), subtitle: model.t("Версия, документы и обновления", "Version, documents and updates"), icon: "info") { model.navigate(.about) }
                    .accessibilityIdentifier("profile.about")
            }
            TeaButton(title: model.t("Выйти из демоверсии", "Leave the demo"), kind: .destructive) { confirmLogout = true }
                .accessibilityIdentifier("profile.logout")
        }
        .confirmationDialog(model.t("Завершить демо-сеанс?", "End the demo session?"), isPresented: $confirmLogout, titleVisibility: .visible) {
            Button(model.t("Выйти", "Leave"), role: .destructive) { model.logout() }
                .accessibilityIdentifier("profile.logout.confirm")
            Button(model.t("Отмена", "Cancel"), role: .cancel) {}
        }
    }
}
struct DevicesScreen: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    @State private var confirm = false
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Мои устройства", "My devices"), subtitle: model.t("Демонстрационный список · ", "Sample device list · ") + "\(model.devices.count) / 5")
            ForEach(model.devices) { device in
                HStack(spacing: 14) {
                    AssetIcon(name: device.isCurrent ? "phone" : "monitor", tint: c.accentText).frame(width: 44, height: 44).background(c.elevated, in: RoundedRectangle(cornerRadius: 13))
                    VStack(alignment: .leading, spacing: 5) {
                        TeaText(device.name, weight: .semibold).foregroundStyle(c.text)
                        TeaText(model.t(device.isCurrent ? "Это устройство · Демо" : "Пример другого устройства", device.isCurrent ? "This device · Demo" : "Example of another device"), size: 12).foregroundStyle(c.muted)
                    }
                    Spacer(minLength: 0)
                }.padding(14).frame(minHeight: 72).background(c.surface, in: RoundedRectangle(cornerRadius: 16))
            }
            InfoCard(title: model.t("Управление сеансами", "Session management"), message: model.t("Сейчас изменения касаются только локального списка. Серверное отключение устройств пока не подключено.", "Changes currently affect only this local list. Server-side session revocation is not integrated yet."))
            if model.devices.contains(where: { !$0.isCurrent }) {
                TeaButton(title: model.t("Убрать другие демоустройства", "Remove other demo devices"), kind: .secondary) { confirm = true }
            }
        }.confirmationDialog(model.t("Убрать другие устройства из демо?", "Remove other devices from the demo?"), isPresented: $confirm, titleVisibility: .visible) {
            Button(model.t("Убрать", "Remove"), role: .destructive) { model.removeOtherDevices() }
            Button(model.t("Отмена", "Cancel"), role: .cancel) {}
        }
    }
}
