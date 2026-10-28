import SwiftUI

extension AppModel {
    func open(_ url: URL?, using action: OpenURLAction, feature: String) {
        guard let url, Validation.httpsURL(url.absoluteString) != nil else { missing(feature); return }
        let currentRevision = lifecycleRevision
        action(url) { [weak self] accepted in
            guard !accepted else { return }
            Task { @MainActor in
                guard let self, self.lifecycleRevision == currentRevision else { return }
                self.show(self.t("Не удалось открыть ссылку", "Could not open the link"),
                          self.t("Попробуйте ещё раз или проверьте доступность браузера.", "Try again or check that a browser is available."))
            }
        }
    }
    func openSupport(using action: OpenURLAction) {
        guard let url = configuration.supportURL else {
            show(t("Поддержка будет в Telegram", "Support will open in Telegram"),
                 t("Адрес чата пока не указан. После его добавления кнопка откроет ваш чат напрямую. Сейчас сообщения никуда не отправляются.",
                   "A support username has not been configured. Once supplied, this button will open your support chat. No messages are sent now."))
            return
        }
        open(url, using: action, feature: t("Техническая поддержка", "Technical support"))
    }
}
