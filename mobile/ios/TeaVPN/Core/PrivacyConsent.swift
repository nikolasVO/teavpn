import Foundation

/// Consent is local, versioned, and independent of the legacy VPN-only confirmation.
/// Changing the disclosure requires a fresh decision; old Boolean flags grant no access.
public final class PrivacyConsentStore {
    public static let currentVersion = "2026-12-16.1"
    private let defaults: UserDefaults
    private let version: String
    private let key = "privacy.serviceConsent"

    public init(defaults: UserDefaults = .standard, version: String = PrivacyConsentStore.currentVersion) {
        self.defaults = defaults; self.version = version
    }
    public var accepted: Bool {
        guard let record = defaults.dictionary(forKey: key), record["version"] as? String == version,
              let date = record["acceptedAt"] as? Date else { return false }
        return date <= Date()
    }
    public func accept(at date: Date = Date()) {
        defaults.set(["version": version, "acceptedAt": date], forKey: key)
    }
    public func decline() { defaults.removeObject(forKey: key) }
}

public struct PrivacyDisclosureSection: Identifiable {
    public let id: String
    public let titleRU, titleEN, bodyRU, bodyEN: String
    public func title(_ language: AppLanguage) -> String { language.text(titleRU, titleEN) }
    public func body(_ language: AppLanguage) -> String { language.text(bodyRU, bodyEN) }
}

/// The complete disclosure is bundled so it can be read before any service request.
public enum PrivacyDisclosure {
    public static let sections: [PrivacyDisclosureSection] = [
        .init(id: "vpn", titleRU: "Данные VPN", titleEN: "VPN data",
              bodyRU: "Узлы обрабатывают адреса и DNS-запросы для передачи трафика. Для управления доступом TeaVPN сохраняет страну, время подключений и объём трафика. Более ранние записи могут оставаться в системных журналах и резервных копиях.",
              bodyEN: "VPN nodes process network addresses and DNS queries to route traffic. TeaVPN stores location selection, connection times and usage totals to manage access. Older records may remain in system logs and backups."),
        .init(id: "account", titleRU: "Аккаунт и устройство", titleEN: "Account and device",
              bodyRU: "Для входа и защиты сервиса используются идентификаторы аккаунта или гостя, установки и устройства, сетевые и диагностические сведения. Для TEA BREW сохраняются прогресс и баланс времени. Управление роутером использует его идентификатор, настройки и добавленные вами исключения.",
              bodyEN: "TeaVPN uses account or guest identifiers, installation and device identifiers, network details and diagnostics to sign you in and protect the service. TEA BREW stores progress and your time balance. Router controls use the router ID, settings and exceptions you enter."),
        .init(id: "recipients", titleRU: "Кто обрабатывает данные", titleEN: "Who processes data",
              bodyRU: "Сервис использует арендованный хостинг. Cloudflare и Google обрабатывают DNS-запросы в действующих конфигурациях. При выбранном входе Resend доставляет код на email, а Apple или Telegram обрабатывают авторизацию. Данные не продаются и не используются для рекламы.",
              bodyEN: "The service uses hosting providers. Cloudflare and Google process DNS queries in current configurations. If you choose a sign-in method, Resend delivers email codes, or Apple or Telegram handles authorization. TeaVPN does not sell personal data or use it for advertising."),
        .init(id: "deletion", titleRU: "Удаление данных", titleEN: "Data deletion",
              bodyRU: "Удалить аккаунт или гостевой профиль можно в Настройках. Это отзывает доступ и запускает удаление. Часть записей может сохраняться в резервных копиях. Подробности и сроки доступны в политике конфиденциальности.",
              bodyEN: "You can delete your account or guest profile in Settings. This revokes access and starts deletion. Some records may remain in backups. See the privacy policy for details and retention periods.")
    ]
}
