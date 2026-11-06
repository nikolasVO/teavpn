import SwiftUI

struct HelpScreen: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    @Environment(\.openURL) private var openURL
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Помощь и инструкции", "Help and guides"), subtitle: model.t("Ответы на частые вопросы", "Frequently asked questions"))
            FAQ(title: model.t("Почему IP не меняется?", "Why does my IP stay the same?"), answer: model.t("Это демонстрационная сборка. Она не создаёт VPN-туннель и не перенаправляет трафик. Надпись «Демо включено» не означает защищённое соединение.", "This build is a demo. It creates no VPN tunnel and does not route traffic. “Demo is active” does not mean the connection is protected."))
            FAQ(title: model.t("Как выбрать страну?", "How do I choose a country?"), answer: model.t("Откройте «Серверы» и нажмите на нужную страну с флагом. Выбор сохраняется на устройстве. Демо-сеанс при смене сервера завершается.", "Open Servers and tap a country with its flag. The selection is saved on your device. Changing servers ends the demo connection."))
            FAQ(title: model.t("Почему не работает вход?", "Why does sign-in not work?"), answer: model.t("В демонстрационных формах Email, Apple, Google и Telegram пока показывают заглушки. Настоящий вход для управления роутером доступен в разделе «Роутер».", "The demo Email, Apple, Google and Telegram forms are placeholders. Real sign-in for router management is available in Router."))
            FAQ(title: model.t("Как сменить тему?", "How do I change the theme?"), answer: model.t("Профиль → Настройки → Тема оформления. Доступны светлая, тёмная и системная темы.", "Profile → Settings → Appearance. Choose Light, Dark or System default."))
            FAQ(title: model.t("Как обновляется подписка?", "How is access refreshed?"), answer: model.t("В рабочей версии статус будет подтверждаться сервером. В этой сборке кнопка обновления не проверяет оплату и не активирует доступ.", "In production, access will be confirmed by the server. In this build, refresh does not verify payment or activate access."))
            MenuRow(title: model.t("Техническая поддержка", "Technical support"), subtitle: model.t("Открыть чат в Telegram", "Open support in Telegram"), icon: "support_telegram", external: true) { model.openSupport(using: openURL) }
        }
    }
}
struct FAQ: View {
    @Environment(\.tea) private var c
    let title: String
    let answer: String
    var body: some View {
        DisclosureGroup {
            TeaText(answer, size: 13).foregroundStyle(c.muted).padding(.top, 10)
        } label: { TeaText(title, weight: .semibold).foregroundStyle(c.text) }
            .tint(c.accentText).padding(16).background(c.surface, in: RoundedRectangle(cornerRadius: 16))
    }
}
struct AboutScreen: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    @Environment(\.openURL) private var openURL
    @State private var confirmErase = false
    private var version: String { Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "0.1.0" }
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("О приложении", "About"), subtitle: "TEA VPN · iOS · " + version)
            Text("T").font(.system(size: 70, weight: .bold)).foregroundStyle(c.onAccent)
                .frame(width: 132, height: 132).background(c.accent, in: RoundedRectangle(cornerRadius: 35))
                .frame(maxWidth: .infinity).padding(.vertical, 12).accessibilityHidden(true)
            VStack(spacing: 8) {
                MenuRow(title: model.t("Политика конфиденциальности", "Privacy policy"), subtitle: model.configuration.privacyURL.isEmpty ? model.t("Ссылка пока не указана", "URL not configured yet") : model.t("Открыть документ", "Open document"), icon: "external", external: true) { model.open(Validation.httpsURL(model.configuration.privacyURL), using: openURL, feature: model.t("Политика конфиденциальности", "Privacy policy")) }
                MenuRow(title: model.t("Условия использования", "Terms of use"), subtitle: model.configuration.termsURL.isEmpty ? model.t("Ссылка пока не указана", "URL not configured yet") : model.t("Открыть документ", "Open document"), icon: "external", external: true) { model.open(Validation.httpsURL(model.configuration.termsURL), using: openURL, feature: model.t("Условия использования", "Terms of use")) }
                MenuRow(title: model.t("Проверить обновления", "Check for updates"), subtitle: model.t("Версия ", "Version ") + version, icon: "info") { model.missing(model.t("Ссылка на App Store", "App Store link")) }
                MenuRow(title: model.t("Тестовые состояния", "Test scenarios"), subtitle: model.t("Ошибки, подписка и подключение", "Errors, access and connection"), icon: "settings") { model.navigate(.demoLab) }
                    .accessibilityIdentifier("about.scenarios")
            }
            InfoCard(title: model.t("Нативный интерфейс · Демо", "Native interface · Demo"), message: model.t("SwiftUI. Без аналитики и рекламы. Раздел «Роутер» использует API TeaVPN и хранит токен входа в Связке ключей. Пароли не сохраняются. VPN самого iPhone пока работает как демо.", "SwiftUI. No analytics or ads. Router uses the TeaVPN API and stores its session in Keychain. Passwords are never saved. The iPhone VPN remains a demo."))
            TeaButton(title: model.t("Удалить локальные демоданные", "Delete local demo data"), kind: .destructive) { confirmErase = true }
        }.confirmationDialog(model.t("Удалить данные этой демоверсии?", "Delete this demo’s local data?"), isPresented: $confirmErase, titleVisibility: .visible) {
            Button(model.t("Удалить демоданные", "Delete demo data"), role: .destructive) { model.resetLocalData() }
            Button(model.t("Отмена", "Cancel"), role: .cancel) {}
        } message: { Text(model.t("Будут удалены локальные настройки, тестовая подписка, список демоустройств и подтверждение деморежима. Аккаунт на сайте и отдельный вход в управление роутером сохранятся.", "Local preferences, sample access, demo devices and the demo acknowledgement will be erased. Your website account and separate router sign-in will remain.")) }
    }
}
