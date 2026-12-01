import SwiftUI

struct HelpScreen: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    @Environment(\.openURL) private var openURL
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Помощь и инструкции", "Help and guides"), subtitle: model.t("Ответы на частые вопросы", "Frequently asked questions"))
            FAQ(title: model.t("Почему IP не меняется?", "Why does my IP stay the same?"), answer: model.t("Убедитесь, что системный VPN подключён во вкладке VPN. Управление домашним роутером не меняет IP телефона при использовании мобильной сети.", "Check that system VPN is connected in the VPN tab. Managing your home router does not change your phone IP while using cellular data."))
            FAQ(title: model.t("Как выбрать страну?", "How do I choose a country?"), answer: model.t("Нажмите карточку страны во вкладке VPN. Для домашнего устройства откройте «Роутер → Страна (роутер)». Эти настройки независимы.", "Tap the country card in VPN. For your home device, open Router → Country (router). The two selections are independent."))
            FAQ(title: model.t("Как войти?", "How do I sign in?"), answer: model.t("Откройте «Настройки → Войти в аккаунт». Используйте email и пароль существующего аккаунта. Пароль не сохраняется.", "Open Settings → Sign in. Use your existing email and password. Your password is never saved."))
            FAQ(title: model.t("Как сменить тему?", "How do I change the theme?"), answer: model.t("Настройки → Тема оформления. Доступны светлая, тёмная и системная темы.", "Settings → Appearance. Choose Light, Dark or System default."))
            FAQ(title: model.t("Как обновляется подписка?", "How is access refreshed?"), answer: model.t("Профиль и подписка загружаются из TeaVPN. Нажмите «Обновить статус» в подписке; возвращение с сайта само по себе не активирует доступ.", "Your account and subscription come from TeaVPN. Use Refresh Status in Subscription; returning from a website does not itself activate access."))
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
            TeaCup().frame(width: 70, height: 80).frame(maxWidth: .infinity).padding(.vertical, 12)
            VStack(spacing: 8) {
                MenuRow(title: model.t("Политика конфиденциальности", "Privacy policy"), subtitle: model.configuration.privacyURL.isEmpty ? model.t("Ссылка пока не указана", "URL not configured yet") : model.t("Открыть документ", "Open document"), icon: "external", external: true) { model.open(Validation.httpsURL(model.configuration.privacyURL), using: openURL, feature: model.t("Политика конфиденциальности", "Privacy policy")) }
                MenuRow(title: model.t("Условия использования", "Terms of use"), subtitle: model.configuration.termsURL.isEmpty ? model.t("Ссылка пока не указана", "URL not configured yet") : model.t("Открыть документ", "Open document"), icon: "external", external: true) { model.open(Validation.httpsURL(model.configuration.termsURL), using: openURL, feature: model.t("Условия использования", "Terms of use")) }
                if model.inDemo { MenuRow(title: model.t("Тестовые состояния", "Test scenarios"), subtitle: model.t("Ошибки, подписка и подключение", "Errors, access and connection"), icon: "settings") { model.navigate(.demoLab) }
                    .accessibilityIdentifier("about.scenarios") }
            }
            InfoCard(title: model.t("TeaVPN ASCII Terminal", "TeaVPN ASCII Terminal"), message: model.t("Аккаунт, подписка и роутеры используют API TeaVPN. Сеанс хранится в Связке ключей. Пароли не сохраняются. VPN телефона использует системное расширение iOS.", "Account, subscription and routers use the TeaVPN API. Your session stays in Keychain; passwords are never saved. Phone VPN uses an iOS system extension."))
            TeaButton(title: model.t("Сбросить локальные настройки", "Reset local preferences"), kind: .destructive) { confirmErase = true }
        }.confirmationDialog(model.t("Сбросить настройки приложения?", "Reset app preferences?"), isPresented: $confirmErase, titleVisibility: .visible) {
            Button(model.t("Сбросить настройки", "Reset preferences"), role: .destructive) { model.resetSettings() }
            Button(model.t("Отмена", "Cancel"), role: .cancel) {}
        } message: { Text(model.t("Будут сброшены тема, язык и локальные настройки. Аккаунт и подписка сохранятся.", "Theme, language and local preferences will be reset. Your account and subscription will remain.")) }
    }
}
