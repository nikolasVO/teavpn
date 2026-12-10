import Foundation

/// Consent is local, versioned, and independent of the legacy VPN-only confirmation.
/// Changing the disclosure requires a fresh decision; old Boolean flags grant no access.
public final class PrivacyConsentStore {
    public static let currentVersion = "2026-12-10.3"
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
        .init(id: "account", titleRU: "Аккаунт и вход", titleEN: "Account and sign-in",
              bodyRU: "Для входа и защиты аккаунта TeaVPN обрабатывает email или подтверждённый идентификатор Apple/Telegram, идентификатор установки, сведения об устройстве и сеансе. Вход необязателен для бесплатного VPN. При выборе почты адрес получает сервис доставки кода Resend; при выборе Apple или Telegram запрос авторизации обрабатывает выбранный сервис. Пароли и одноразовые коды на телефоне не сохраняются.",
              bodyEN: "To sign in and secure your account, TeaVPN processes your email or verified Apple/Telegram identifier, installation ID, device and session details. Sign-in is optional for free VPN. If you choose email, Resend receives the address to deliver a code; Apple or Telegram handles authorization when you choose that provider. Passwords and one-time codes are not saved on your phone."),
        .init(id: "vpn", titleRU: "VPN и сетевые данные", titleEN: "VPN and network data",
              bodyRU: "Для выдачи и контроля доступа обрабатываются аккаунт или гостевой идентификатор, подписка или баланс времени, выбранная страна, время подключения и объём трафика. Интернет-трафик проходит через серверы TeaVPN; сетевые адреса и DNS-запросы обрабатываются для маршрутизации и разрешения имён. IP-адрес обращения к API также используется для защиты от злоупотреблений. VPN телефона и роутера управляются отдельно.",
              bodyEN: "To authorize and manage access, TeaVPN processes your account or guest ID, subscription or time balance, selected country, connection times and traffic totals. Internet traffic passes through TeaVPN servers; network addresses and DNS requests are processed for routing and name resolution. The API request IP is also used to prevent abuse. Phone and router VPN are controlled separately."),
        .init(id: "brew", titleRU: "TEA BREW и роутер", titleEN: "TEA BREW and router",
              bodyRU: "Сервер сохраняет подтверждённые нажатия, задания, игровой прогресс, начисление и расход бесплатного времени и признаки злоупотреблений. Это нужно для сохранения прогресса, расчёта баланса и защиты от накрутки. При управлении роутером передаются идентификатор устройства, команды, выбранная страна и введённые вами доменные исключения; исключения не являются историей посещений. Число аккаунтов учитывается во внутренней статистике сервиса. Выдача призов ещё не запускалась; имя получателя, телефон и адрес доставки для призов сейчас не запрашиваются. Перед запуском выдачи необходимы отдельные правила и описание обработки данных. Покупки внутри приложения не предусмотрены.",
              bodyEN: "The server stores confirmed taps, tasks, game progress, earned and spent free time, and abuse signals to preserve progress, calculate balances and prevent cheating. Router control sends the router ID, commands, selected country and domain exceptions you enter; exceptions are not browsing history. Account counts are used for internal service statistics. Prize distribution has not launched; recipient names, phone numbers and shipping addresses are not currently requested for prizes. Separate rules and data disclosures are required before distribution starts. The app does not offer purchases."),
        .init(id: "limits", titleRU: "Ограничения использования данных", titleEN: "Limits on data use",
              bodyRU: "TeaVPN не продаёт пользовательские данные и не передаёт VPN-трафик рекламным сетям или брокерам данных. Сетевые журналы сохраняют исходный IP-адрес, адрес назначения, посещённый домен и идентификатор VPN-профиля; сервер сопоставляет домены с реестром ограниченных ресурсов. Эти записи связаны с VPN-профилем. Данные не разрешается использовать или раскрывать третьим лицам для иных, не заявленных здесь целей. Выбранные способы входа обрабатывают необходимые для авторизации данные по своим политикам.",
              bodyEN: "TeaVPN does not sell user data or share VPN traffic with advertising networks or data brokers. Network logs retain source IP, destination, visited domain and VPN profile ID; the server checks domains against a restricted-resources registry. These records are linked to the VPN profile. Data may not be used or disclosed to third parties for purposes other than those declared here. Your chosen sign-in providers process the data necessary for authorization under their own policies."),
        .init(id: "retention", titleRU: "Хранение и удаление", titleEN: "Retention and deletion",
              bodyRU: "Сеансовые секреты хранятся в Связке ключей этого устройства. Аккаунт, прогресс и учёт доступа хранятся на сервере для работы сервиса. В профиле доступно удаление аккаунта и отзыв сеансов; обязательные финансовые и служебные записи могут сохраняться при наличии законного основания. Вопросы о данных и их удалении: поддержка TeaVPN на teavpn.cc/help. Решение и версия этого текста сохраняются только на устройстве; изменение текста потребует нового согласия.",
              bodyEN: "Session secrets are stored in this device's Keychain. Account, progress and access records are held on the server to operate the service. Delete your account and revoke sessions in Profile; legally required financial and audit records may be retained where there is a lawful basis. Contact TeaVPN at teavpn.cc/help about your data or deletion. Your decision and this disclosure's version are stored only on this device; a revised disclosure requires a new decision.")
    ]
}
