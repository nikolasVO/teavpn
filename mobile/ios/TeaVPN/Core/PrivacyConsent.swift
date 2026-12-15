import Foundation

/// Consent is local, versioned, and independent of the legacy VPN-only confirmation.
/// Changing the disclosure requires a fresh decision; old Boolean flags grant no access.
public final class PrivacyConsentStore {
    public static let currentVersion = "2026-12-15.2"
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
        .init(id: "temporary", titleRU: "Временная обработка", titleEN: "Temporary processing",
              bodyRU: "Сетевые пакеты, исходный IP, IP назначения, домены и DNS-запросы обрабатываются для передачи трафика. Маршрутизация может читать HTTP Host и TLS server name. Запись содержимого трафика в проверенных активных механизмах не обнаружена. VPN не заменяет HTTPS сайта. Счётчики времени и байтов сохраняются отдельно от истории посещений.",
              bodyEN: "Packets, source and destination IPs, domains and DNS requests are processed to forward traffic. Routing may read HTTP Host and TLS server names. Payload recording was not found in the reviewed active mechanisms. VPN does not replace a site's HTTPS. Time and byte counters are stored separately from browsing history."),
        .init(id: "recipients", titleRU: "Сторонние получатели", titleEN: "Third-party recipients",
              bodyRU: "Арендованная инфраструктура передаёт VPN-трафик и хранит аккаунты, профили, учёт и копии БД. Для аренды используются IQHost, Evoxt, xHost24 и Hetzner; кыргызские узлы управляются TeaVPN. Физические страны всех копий, полный состав участников размещения и их сроки подтверждены не полностью. БД копируется на API/RU3/GB, backup — на API и LV2 (в каталоге Польша). Страна выхода не определяет страну хранения аккаунта. Cloudflare и Google Public DNS получают DNS-запросы и метаданные. Apple/Telegram при выбранном входе, Telegram-поддержка/бот и Resend для email-кода — отдельные потоки связи. Resend указывает хранение в США. Экспорт VPN-истории через эти login/email API не обнаружен; сторонняя обработка существует.",
              bodyEN: "Rented infrastructure forwards VPN traffic and stores accounts, profiles, usage and database copies. Hosting sellers include IQHost, Evoxt, xHost24 and Hetzner; the Kyrgyzstan nodes are operated by TeaVPN. Physical countries for all copies, the full infrastructure participant list and retention are not fully verified. Database copies are on API/RU3/GB; backups on API and LV2 (listed as Poland). Exit country does not determine account storage country. Cloudflare and Google Public DNS receive DNS queries and metadata. Optional Apple/Telegram sign-in, Telegram bot/support and Resend email codes are separate communication flows. Resend states US storage. No VPN-history export through these login/email APIs was found; third-party processing does occur."),
        .init(id: "limits", titleRU: "Старая история и системные журналы", titleEN: "Old history and system logs",
              bodyRU: "На десяти узлах текущего VPN-каталога и обоих API сбор истории доменов/назначений отключён; сравнение посещений с реестром и внешнее обогащение назначений не выполняются. На проверенном выведенном узле NL2 новая raw-запись Xray и Nginx также отключена; состояние остальных старых серверов полностью не подтверждено. Ранее собранная связанная с VPN-профилями история, файлы и резервные копии остаются. Firewall сохраняет IP, порты и время заблокированных пакетов; служебные ошибки и журналы ОС продолжаются. Это не режим No Logs. В проверенной реализации нет экспорта рекламным сетям или брокерам данных.",
              bodyEN: "Domain/destination history collection is disabled on the ten current VPN-catalogue nodes and both APIs; browsing/registry comparison and external destination enrichment no longer run. New raw Xray and Nginx logging is also disabled on the inspected retired NL2 node; the state of all other old servers is not fully verified. Previously collected history linked to VPN profiles, files and backups remain. Firewall logs retain IPs, ports and times of blocked packets; service errors and OS logs continue. This is not a no-logs service. No advertiser or data-broker export was found in the reviewed implementation."),
        .init(id: "retention", titleRU: "Хранение и удаление", titleEN: "Retention and deletion",
              bodyRU: "Email/Apple-запросы действуют 10 минут, Telegram-запросы удаляются после 10 минут действия и дополнительного часа; мобильные сеансы — после 24 часов действия и 7 дней. Удаление БД по сроку асинхронно. Сетевой счётчик гостевых регистраций хранится 2 дня; связанные профили и риски могут храниться дольше. Для большинства записей аккаунта, игры, VPN-учёта и старой истории конечный срок пока не установлен. Лимиты регулярного backup — 7 дней локально и 30 дней вне хоста, но новейшая и отдельные копии могут оставаться дольше. Cloudflare публикует 25 часов для ограниченных DNS-журналов, Google — 24–48 часов для временных журналов; у обоих есть исключения и другие виды данных. Код Resend действует 10 минут, письма/журналы стандартных планов хранятся 30 дней; точный тариф не подтверждён.",
              bodyEN: "Email/Apple requests are valid for 10 minutes; Telegram requests are scheduled for deletion after 10 minutes plus one hour. Mobile sessions expire after 24 hours and are scheduled for deletion seven days later. Database expiry deletion is asynchronous. Guest signup-network counters expire after two days; associated profiles and risks may remain longer. Most account, game, VPN usage and old-history records have no established final deadline. Regular backup budgets are seven days locally and thirty days offsite, with newest-copy and other-copy exceptions. Cloudflare publishes 25 hours for limited DNS logs; Google publishes 24–48 hours for temporary logs; both have exceptions and other data categories. A Resend code is valid for 10 minutes; standard-plan emails/logs remain 30 days, and the exact plan is unverified."),
        .init(id: "deletion", titleRU: "Удаление аккаунта и гостя", titleEN: "Account and guest deletion",
              bodyRU: "В Настройках доступны Профиль → Удалить аккаунт либо Гостевой аккаунт и удаление → Удалить гостевой аккаунт. Нужно подтвердить действие; аккаунту может потребоваться свежий вход. Сервер отзывает доступ, удаляет основные данные входа и подробные игровые записи; отзыв Apple и синхронизация VPN-узлов выполняются в очереди. Старые сетевые записи, часть учётных данных и backup полностью этой операцией не стираются; конечный срок полного удаления ещё не установлен. Результат показывается после ответа сервера. Вопросы об удалении: teavpn.cc/help. Секреты хранятся в Связке ключей; согласие, дата и версия текста — только на устройстве. После удаления новый гость создаётся только по отдельному вашему действию.",
              bodyEN: "In Settings use Profile > Delete account, or Guest account and deletion > Delete guest account. Confirmation is required; registered accounts may require a recent sign-in. The server revokes access and erases primary login details and granular game records; Apple revocation and VPN-node reconciliation are queued. Old network records, some accounting data and backups are not comprehensively erased by this operation; no final deadline for complete deletion has been established. The result appears after the server replies. Deletion support: teavpn.cc/help. Secrets are stored in Keychain; your decision, date and this disclosure version stay only on this device. After deletion, creating a new guest requires a separate action from you.")
    ]
}
