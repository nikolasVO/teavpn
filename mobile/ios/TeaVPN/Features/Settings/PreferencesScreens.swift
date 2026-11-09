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
            InfoCard(title: model.t("VPN на iPhone пока недоступен", "Phone VPN unavailable"), message: model.t("В этой сборке нет подключённого VPN-провайдера. Автоподключение и восстановление станут доступны вместе с ним. VPN домашней сети управляется отдельно во вкладке «Роутер».", "This build has no configured phone VPN provider. Auto-connect and recovery require that provider. Manage your home network VPN separately in Router."))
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
