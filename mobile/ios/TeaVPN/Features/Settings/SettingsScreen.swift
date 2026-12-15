import SwiftUI

struct SettingsScreen: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var account: NativeAccountModel
    @EnvironmentObject private var router: RouterAccountModel
    @Environment(\.tea) private var c
    @Environment(\.openURL) private var openURL
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Настройки", "Settings"), subtitle: "")
            section(model.t("АККАУНТ", "ACCOUNT")) {
                MenuRow(title: model.t(account.authenticated ? "Профиль" : "Войти в аккаунт", account.authenticated ? "Profile" : "Sign in"), subtitle: account.snapshot?.user.email ?? account.snapshot?.user.name ?? model.t("Ваш TeaVPN", "Your TeaVPN"), icon: "user") { model.navigate(account.authenticated ? .profile : .authentication) }
                    .accessibilityIdentifier("settings.account")
                if !account.authenticated {
                    MenuRow(title: model.t("Гостевой аккаунт и удаление", "Guest account and deletion"), subtitle: model.t("TEA BREW и ваши данные", "TEA BREW and your data"), icon: "user") { model.navigate(.profile) }
                        .accessibilityIdentifier("settings.guest")
                }
                MenuRow(title: model.t("Подписка", "Subscription"), subtitle: account.snapshot?.subscription.planName ?? model.t("Тариф и срок доступа", "Plan and access period"), icon: "shield") { model.navigate(.subscription) }
                    .accessibilityIdentifier("settings.subscription")
            }
            section(model.t("ПОДКЛЮЧЕНИЕ", "CONNECTION")) {
                MenuRow(title: model.t("VPN на телефоне", "Phone VPN"), subtitle: model.t("Системное подключение", "System VPN connection"), icon: "shield") { model.navigate(.vpnSettings) }
            }
            section(model.t("РОУТЕР", "ROUTER")) {
                MenuRow(title: model.t("Мой роутер", "My router"), subtitle: router.selected?.name ?? model.t("Устройства аккаунта", "Account devices"), icon: "monitor") { model.selectTab(.router) }
                    .accessibilityIdentifier("settings.router")
            }
            section(model.t("ПРИЛОЖЕНИЕ", "APPLICATION")) {
                MenuRow(title: model.t("Данные и VPN", "Data and VPN"), subtitle: model.t("Как используются ваши данные", "How your data is used"), icon: "shield") { model.navigate(.privacy) }
                    .accessibilityIdentifier("settings.privacy")
                MenuRow(title: model.t("Тема оформления", "Appearance"), subtitle: themeName(model.settings.theme, model: model), icon: "moon") { model.navigate(.appearance) }
                    .accessibilityIdentifier("settings.appearance")
                MenuRow(title: model.t("Язык приложения", "App language"), subtitle: languageName(model.settings.language, model: model), icon: "globe") { model.navigate(.language) }
                    .accessibilityIdentifier("settings.language")
                MenuRow(title: model.t("О приложении", "About"), subtitle: model.t("Версия ", "Version ") + appVersion, icon: "info") { model.navigate(.about) }
                    .accessibilityIdentifier("settings.about")
            }
            section(model.t("ПОДДЕРЖКА", "SUPPORT")) {
                MenuRow(title: "Telegram", subtitle: model.t("Связаться с TeaVPN", "Contact TeaVPN"), icon: "support_telegram", external: true) { model.openSupport(using: openURL) }
                    .accessibilityIdentifier("settings.support")
            }
        }
    }
    private func section<Content: View>(_ name: String, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            TeaText(name, size: 11).foregroundStyle(c.muted)
            content()
        }
    }
}

var appVersion: String { Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "0.1.0" }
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

func accountDate(_ raw: String) -> String {
    let parser = ISO8601DateFormatter()
    parser.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
    guard let date = parser.date(from: raw) ?? ISO8601DateFormatter().date(from: raw) else { return raw }
    return date.formatted(date: .abbreviated, time: .shortened)
}
