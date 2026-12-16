import SwiftUI

/// Every router screen observes the shared session and actual device receipts.
struct RouterMonitoring: ViewModifier {
    @EnvironmentObject private var account: RouterAccountModel
    @Environment(\.scenePhase) private var phase
    func body(content: Content) -> some View {
        content.task(id: account.sessionID.uuidString + (phase == .active ? ":active" : ":paused")) {
            if phase == .active { await account.monitor() }
        }
    }
}

struct RouterFeedback: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var account: RouterAccountModel
    var body: some View {
        if let issue = account.issue {
            InfoCard(title: model.t("Проверьте подключение", "Check the connection"), message: message(issue), warning: true)
                .accessibilityIdentifier("router.issue")
        }
        if let command = account.lastCommand {
            let state = account.commandUnconfirmed ? RouterCommandState.unknown : command.state
            InfoCard(title: title(state), message: commandMessage(state), warning: state == .failed || state == .unknown)
                .accessibilityIdentifier("router.command")
        }
        if account.hasPendingCommand && !account.busy {
            TeaButton(title: model.t("ПРОВЕРИТЬ КОМАНДУ", "CHECK COMMAND"), kind: .secondary) { account.resumePending() }
                .accessibilityIdentifier("router.command.resume")
            if account.lastCommand?.state == .unknown {
                TeaButton(title: model.t("СВЕРИТЬ СОСТОЯНИЕ", "RECONCILE STATUS"), kind: .secondary) { Task { await account.reconcileUnknown() } }
                    .accessibilityIdentifier("router.command.reconcile")
            }
        }
    }
    private func title(_ state: RouterCommandState) -> String {
        switch state {
        case .pending: return model.t("Команда отправлена", "Command sent")
        case .succeeded: return model.t("Роутер подтвердил команду", "Router acknowledged the command")
        case .failed: return model.t("Команда не выполнена", "Command failed")
        case .unknown: return model.t("Результат не подтверждён", "Outcome unconfirmed")
        }
    }
    private func commandMessage(_ state: RouterCommandState) -> String {
        switch state {
        case .pending: return model.t("Ждём выполнения. Новые изменения временно недоступны.", "Waiting for execution. New changes are temporarily locked.")
        case .succeeded: return model.t("Показаны данные от устройства. Подтверждение списка исключений не проверяет маршрут трафика.", "The displayed state comes from the device. An exclusion-list acknowledgement does not verify traffic routing.")
        case .failed: return model.t("Обновите состояние и повторите попытку.", "Refresh the status and try again.")
        case .unknown: return model.t("Команда могла дойти до устройства. Сначала проверьте её результат и свежее состояние.", "The device may have received the command. Check its result and the current state first.")
        }
    }
    private func message(_ issue: RouterIssue) -> String {
        switch issue {
        case .invalidDomain: return model.t("Нужен домен: example.com, без ссылки, IP-адреса или пути.", "Use a domain: example.com, without a URL, IP address or path.")
        case .invalidCountry: return model.t("Выберите страну из списка роутера. Обновите состояние, если список изменился.", "Choose a country from the router list. Refresh if it has changed.")
        case .invalidCredentials: return model.t("Проверьте email и пароль.", "Check email and password.")
        case .unauthenticated: return model.t("Сеанс завершён. Войдите снова.", "Session expired. Sign in again.")
        case .forbidden: return model.t("Нет доступа к действию. Проверьте доступ аккаунта или обратитесь в поддержку.", "Action unavailable. Check your account access or contact support.")
        case .offline: return model.t("Роутер не в сети. Проверьте питание и интернет.", "Router offline. Check its power and internet.")
        case .conflict: return model.t("Команда недоступна. Обновите состояние роутера.", "Command unavailable. Refresh the router status.")
        case .storage: return model.t("Связка ключей недоступна. Разблокируйте iPhone и попробуйте снова.", "Keychain unavailable. Unlock your iPhone and retry.")
        case .uncertain: return model.t("Результат не подтверждён. Проверьте уже отправленную команду.", "Outcome unconfirmed. Check the command already sent.")
        case .network: return model.t("Нет связи с TeaVPN. Проверьте интернет и обновите состояние.", "Cannot reach TeaVPN. Check your internet and refresh.")
        case .rateLimited: return model.t("Слишком много запросов. Подождите и проверьте команду.", "Too many requests. Wait, then check the command.")
        case .notFound, .unavailable, .invalidResponse: return model.t("Сервис временно недоступен. Попробуйте позже.", "Service temporarily unavailable. Try again later.")
        }
    }
}
