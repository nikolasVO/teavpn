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
            PageHeading(title: model.t("Настройки VPN", "VPN settings"), subtitle: model.t("Простое управление подключением", "Simple connection controls"))
            VStack(spacing: 12) {
                PreferenceToggle(title: model.t("Подключаться при запуске", "Connect on launch"), subtitle: model.t("Запускать демо при входе в приложение", "Start the demo when entering the app"), isOn: model.binding(\.connectOnLaunch))
                PreferenceToggle(title: model.t("Переподключаться", "Reconnect"), subtitle: model.t("Предпочтение для будущего VPN-движка", "Preference for the future VPN engine"), isOn: model.binding(\.reconnect))
                PreferenceToggle(title: model.t("Автовыбор сервера", "Automatic server"), subtitle: model.t("Сейчас выбирает первый демосервер", "Currently selects the first demo server"), isOn: Binding(get: { model.settings.automaticServer }, set: { value in
                    if value { model.chooseServer(nil, returnHome: false) } else { model.settings.automaticServer = false }
                }))
            }
            InfoCard(title: model.t("Остальное настроим за вас", "The rest will be automatic"), message: model.t("В рабочей версии приложение получит настройки доступа с сервера. Копировать ключи вручную не потребуется.", "The production app will receive access settings from the server. You will not need to copy keys manually."))
            InfoCard(title: model.t("Сейчас деморежим", "Currently in demo mode"), message: model.t("Настройки сохраняются локально. Фоновый VPN и восстановление настоящего соединения ещё не подключены.", "Preferences are saved locally. Background VPN and real connection recovery are not integrated yet."), warning: true)
        }
    }
}
struct NotificationsScreen: View {
    @EnvironmentObject private var model: AppModel
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Уведомления", "Notifications"), subtitle: model.t("Только то, что важно для вас", "Only what matters to you"))
            VStack(spacing: 12) {
                PreferenceToggle(title: model.t("Окончание подписки", "Subscription expiry"), subtitle: model.t("Напоминать об окончании доступа", "Remind me before access expires"), isOn: model.binding(\.notifyExpiry))
                PreferenceToggle(title: model.t("Проблемы с соединением", "Connection problems"), subtitle: model.t("Сообщать об обрывах и ошибках", "Notify me of interruptions and errors"), isOn: model.binding(\.notifyErrors))
                PreferenceToggle(title: model.t("Статус VPN", "VPN status"), subtitle: model.t("Подключение и отключение", "Connection and disconnection"), isOn: model.binding(\.notifyStatus))
            }
            InfoCard(title: model.t("Пока без отправки", "No notifications yet"), message: model.t("Сохраняется только ваш выбор. Разрешение iOS запросим при подключении реальных уведомлений.", "Only your preferences are saved. iOS permission will be requested when notifications are integrated."))
        }
    }
}
