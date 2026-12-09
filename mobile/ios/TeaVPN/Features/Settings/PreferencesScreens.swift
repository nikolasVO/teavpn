import SwiftUI

struct LanguageScreen: View {
    @EnvironmentObject private var model: AppModel
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Язык приложения", "App language"), subtitle: model.t("Изменение применяется сразу", "Changes apply immediately"))
            ForEach(AppLanguage.allCases, id: \.rawValue) { language in
                SelectionRow(title: languageName(language, model: model),
                    subtitle: language == .system ? model.t("Следовать языку устройства", "Follow your device language") : "",
                    selected: model.settings.language == language) { model.settings.language = language }
                    .accessibilityIdentifier("language." + language.rawValue)
            }
            InfoCard(title: model.t("Только для приложения", "App only"), message: model.t("Язык устройства и страна VPN не меняются.", "Your device language and VPN country are not changed."))
        }
    }
}
struct VPNSettingsScreen: View {
    @EnvironmentObject private var model: AppModel
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Подключение", "Connection"), subtitle: "")
            InfoCard(title: model.t("VPN телефона", "Phone VPN"), message: model.t("Выберите страну и нажмите «Подключить» во вкладке VPN. При первом подключении iOS запросит разрешение добавить VPN. Доступ проверяется сервером и обновляется расширением в фоне. Управление роутером находится в отдельной вкладке.", "Choose a country and tap Connect in VPN. On the first connection iOS asks permission to add a VPN configuration. The server verifies access and the extension renews it in the background. Router control is in a separate tab."))
            InfoCard(title: model.t("Блокировка трафика", "Traffic blocking"), message: model.t("При подключённом VPN включена системная маршрутизация всего трафика. При ручном отключении, отзыве доступа или завершении расширения VPN прекращает работу. Постоянная блокировка интернета после отключения VPN не обещается.", "While connected, VPN requests system routing for all traffic. Manual disconnection, revoked access or extension termination ends the VPN. Persistent internet blocking after VPN disconnection is not guaranteed."))
        }
    }
}
struct NotificationsScreen: View {
    @EnvironmentObject private var model: AppModel
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Уведомления", "Notifications"), subtitle: "")
            InfoCard(title: model.t("Уведомления пока недоступны", "Notifications unavailable"), message: model.t("В этой сборке не подключены напоминания о подписке и уведомления о VPN. Состояние аккаунта можно обновить в профиле.", "Subscription reminders and VPN notifications are not configured in this build. Refresh your account status in Profile."))
        }
    }
}
