# App Privacy — окончательный список для TeaVPN 0.5.0 (8)

14 декабря 2026 года. Владелец подтвердил Build 8 как финальный.
**14 SELECT / 21 DO NOT SELECT. Все выбранные категории Linked to User: YES,
Tracking: NO. App Functionality у всех; Analytics дополнительно только User ID.**
Это окончательная классификация проверенного поведения данной сборки и текущего
production, а не подтверждение готовности к App Review. Позднее 14.12.2026
владелец подтвердил загрузку Build 8 в ASC и настройку всех 14 категорий согласно
этой таблице. Это учтено как сообщение владельца; живое состояние формы ASC
независимо не проверено. Самостоятельная запись/публикация ответов не выполнялась.

Проверен конкретный IPA `mobile/ios/build/app-store/20261210-200824/export/TeaVPN.ipa`:
SHA-256 `198750a477e835325113e574543666d15621f531a2f361fca59848996df366fe`.
App и extension: 0.5.0 (8); встроенные manifests совпадают с текущими файлами
репозитория: app 14 типов, tunnel 6. В executable найдены версия раскрытия
`2026-12-10.3` и ключевые строки о сохранении сетевой истории и незапущенных призах.
Не подменять эти выводы данными ранее загруженного Build 7.

## Ответы для App Store Connect

| Категория | Выбор | Purpose | Linked to User | Tracking | Основание |
| --- | --- | --- | --- | --- | --- |
| Name | SELECT | App Functionality | YES | NO | Имя существующего аккаунта и сведения выбранного входа; призовая доставка не запущена. |
| Email Address | SELECT | App Functionality | YES | NO | Email/password, OTP и Apple relay email; доставка OTP через Resend. |
| Phone Number | DO NOT SELECT | — | — | — | Build 8 не запрашивает номер; призы выключены. Телефон веб-плательщика относится к отдельному checkout. |
| Physical Address | DO NOT SELECT | — | — | — | В iOS нет действующего запроса адреса/доставки. |
| Other User Contact Info | SELECT | App Functionality | YES | NO | Telegram username и предоставленный контакт поддержки. |
| Health | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Fitness | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Payment Info | DO NOT SELECT | — | — | — | В iOS нет checkout/StoreKit/ввода карты или способа оплаты; отдельная веб-оплата не выдаётся за сбор из iOS. |
| Credit Info | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Other Financial Info | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Precise Location | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Coarse Location | DO NOT SELECT | — | — | — | Выбранная страна выхода не является местоположением пользователя; IP назначения не равен IP пользователя. |
| Sensitive Info | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Contacts | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Emails or Text Messages | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Photos or Videos | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Audio Data | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Gameplay Content | SELECT | App Functionality | YES | NO | Прогресс TEA BREW, кружки, серии, задания и награды. |
| Customer Support | SELECT | App Functionality | YES | NO | Обращения через открываемую приложением Telegram-поддержку. |
| Other User Content | SELECT | App Functionality | YES | NO | Nickname и явно введённые доменные исключения роутера. |
| Browsing History | SELECT | App Functionality | YES | NO | Ранее собранная связанная с VPN UID история остаётся; DNS-поставщики обрабатывают запросы. Новый собственный сбор остановлен 14.12.2026. |
| Search History | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| User ID | SELECT | App Functionality, Analytics | YES | NO | Account/guest/Apple/Telegram/VPN IDs; действующая админка считает users/profiles. |
| Device ID | SELECT | App Functionality | YES | NO | Installation ID/hash, идентификатор роутера, привязка устройства к сеансу. IDFA не используется. |
| Purchase History | SELECT | App Functionality | YES | NO | Существующие план, срок, квота и права доступа из account API; новых покупок в приложении нет. |
| Product Interaction | SELECT | App Functionality | YES | NO | Подтверждённые нажатия, задания, выбранные настройки и команды. |
| Advertising Data | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Other Usage Data | SELECT | App Functionality | YES | NO | VPN time/bytes, lease/heartbeat, начисление и расход бесплатного времени. |
| Crash Data | DO NOT SELECT | — | — | — | Собственная передача crash reports/SDK не обнаружена; локальные системные crash logs не приравниваются к сбору разработчиком. |
| Performance Data | DO NOT SELECT | — | — | — | Передача клиентских launch/hang/energy/memory/latency метрик не обнаружена. |
| Other Diagnostic Data | SELECT | App Functionality | YES | NO | Служебные статусы/ошибки и исторические API/nginx/Xray/router журналы, связанные с IP/UID; новая raw-запись nginx/Xray отключена. |
| Environment Scanning | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Hands | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Head | DO NOT SELECT | — | — | — | Соответствующий сбор в финальной iOS-сборке не обнаружен. |
| Other Data Types | SELECT | App Functionality | YES | NO | Исходный IP и сетевые anti-abuse/HMAC признаки, не отнесённые к другой категории. |

Рекламные цели, Product Personalization и Other Purposes не отмечаются по
проверенным потокам. Псевдоним, guest ID и хеш не делают данные анонимными.
Само наличие внешнего поставщика не означает Tracking; применён критерий Apple
о связывании с чужими данными для рекламы/измерения рекламы или data brokers.
Внешняя поддержка консервативно включена, без заявления optional exception.
Не переносить телефон/адрес/платёжные реквизиты отдельного веб-checkout в iOS
без фактического потока их сбора приложением. Prize claims=0, league/rules=false.

**Browsing History пока остаётся SELECT:** 14.12.2026 новый сбор через собственные
Xray/API collectors остановлен на обоих API и всех десяти VPN-узлах; ip-api.com и
внешний reverse DNS удалены из анализа. Но старые связанные записи сохраняются,
условия обработки DNS остаются, embedded manifests Build 8 не менялись. Текущее
наблюдение не является основанием самостоятельно снимать категорию в ASC.
Пересмотр возможен только после отдельной проверки полного потока и удаления
остаточных данных. Категория сама по себе не легализует избыточный сбор.

## Соответствие экрану и manifests

App manifest: все 14 SELECT, linked=true/tracking=false; User ID имеет F+A.
Tunnel manifest: User ID, Device ID, Other Usage Data, Browsing History,
Other Diagnostic Data, Other Data Types; только App Functionality.
Разница объясняется назначением extension, а не разными ответами ASC.

Экран «Данные и VPN» раскрывает сетевые журналы, связь с профилем, обработку
аккаунта/игры/роутера, Resend и отсутствие призовой доставки. После остановки
нового серверного сбора его утверждение о текущем сохранении/сопоставлении
доменов требует согласования: экран встроен в Build 8 и публикацией policy не
меняется. DNS-получатели не перечислены на самом экране явно. Legacy ip-api.com
раскрыт в policy как отключённый механизм. Полное согласование раскрытий до
использования остаётся открытым. Финальная сборка не изменялась.

Required Reason APIs — отдельная декларация от категорий App Privacy:
UserDefaults CA92.1 только app, SystemBootTime 35F9.1 app+tunnel.
FileTimestamp в native Go/OpenSSL остаётся OPEN; причина не выдумана.
Полноту соответствия требованиям Apple не подтверждать до закрытия этих и
блокеров, описанных в [актуальном перечне](APP_REVIEW_BLOCKERS_20261214.md).

## Основания и доказательства

- [Определения Apple и правила актуализации App Privacy](https://developer.apple.com/app-store/app-privacy-details/).
- [Required Reason APIs и собственные manifests SDK](https://developer.apple.com/documentation/bundleresources/describing-use-of-required-reason-api).
- [Фактическая политика для согласования](PRIVACY_POLICY_APPROVAL_20261214.md).
- Приватные receipts: `artifacts/privacy-policy-20261214/build8-privacy-verification.json`,
  `deletion-check.json`; свежий production audit в `artifacts/release-priority-20261214/`.

Актуальные production-доказательства: `artifacts/privacy-closure-20261214/`;
[серверный отчёт](PRIVACY_CLOSURE_20261214.md).
