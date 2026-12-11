# App Privacy: TeaVPN 0.5.0 — проверка 10 декабря 2026

> 11.12.2026: Mongo/Standby API восстановлены; privacy guard активирован на LV2,
> Xray logging отключён на 8/10 VPN nodes. Primary API/KG1/KG2 недоступны,
> nginx/system/backup sinks и полный fleet acceptance остаются открытыми.
> Browsing History всё ещё SELECT. Текущие доказательства, IP для владельца и
> оставшиеся проверки: [RELEASE_RECOVERY_20261211.md](RELEASE_RECOVERY_20261211.md).
> Предыдущие статусы «не deployed» ниже относятся к 10.12 и являются историческими.


> Обновление 10.12.2026, remediation: подготовлен отдельный privacy overlay без
> mobile/router прав; production не изменён. На 19:27 UTC primary недоступен,
> standby readiness=503 / Mongo ReplicaSetNoPrimary, KG1/KG2 недоступны.
> Призы не запускались (подтверждение владельца). Для кандидата Build 8:
> Phone Number/Physical Address DO NOT SELECT, остальные значения и основания —
> [APP_PRIVACY_CONNECT_FINAL.md](APP_PRIVACY_CONNECT_FINAL.md), 14 SELECT / 21 NO.
> Browsing History остаётся SELECT. Текущий результат и пути:
> [PRIVACY_REMEDIATION_RESULT.md](PRIVACY_REMEDIATION_RESULT.md).
> Прежние snapshots ниже исторические; не считать их новым production acceptance.


## Предыдущий успешный DB-аудит: 16:43 UTC / 19:43 МСК

**Для заполнения формы использовать [APP_PRIVACY_CONNECT_FINAL.md](APP_PRIVACY_CONNECT_FINAL.md).**
В нём все 35 категорий, purposes/linked/tracking, подробные источники/хранилища/
сроки и последовательность действий для каждой из 16 SELECT-категорий.
Ниже сохранены утренние проверки; приведённые в них counts/time не являются
текущим snapshot.

- Сейчас повторно доступны **9/11 хостов**: primary API и 8/10 VPN nodes
  (включая standby LV2). **KG1/KG2 UNVERIFIED:** прямой SSH и маршруты через
  LV/API не дали сессии. Утренний успех 11/11 не подменяет эту границу.
- На обоих API по-прежнему отсутствует `services/privacy.py`, в live
  `domain_monitor.py`/`xray_log_parser.py` нет `dns_history_enabled` guard.
  Main Xray access/error logs включены на всех восьми доступных VPN-узлах.
  Privacy rollout **НЕ АКТИВИРОВАН**.
- Mongo: **client_domains=34546**, **xray_activity=15581**. Рост относительно
  утренних 34258 подтверждён; collector state 16:39:42 UTC показывает успешное
  чтение семи узлов и ошибки FI/KG1/KG2. Это не остановка истории на этих узлах.
  **Browsing History SELECT, Linked YES, Tracking NO**.
- Email Address: **App Functionality; Linked YES; Tracking NO** по проверенному
  OTP/identity потоку. Resend сам по себе не доказательство рекламного tracking;
  account settings/DPA/retention поставщика и внешние действия оператора UNVERIFIED.
- Новый read-only live scan уточнил purposes: игровой
  `services/tea_brew/admin.py` **на primary/standby отсутствует**; его overview
  в ветке нельзя считать deployed Analytics. Gameplay Content / Device ID /
  Product Interaction / Other Usage Data: подтверждённый Purpose **F**.
  User ID: **F+A**, поскольку реальные `routes/admin.py:get_admin_stats` и
  `routes/stats.py:get_admin_vpn_stats` считают аудиторию общей users/VPN базы.
  Analytics Device ID/Product Interaction/Other Usage Data из утренней таблицы
  снята до подтверждения фактического использования; возможные внешние экспорты
  оператора не проверены. Не приписывать iOS старые OpenVPN connection_logs.
- Повторно проверен именно подтверждённый владельцем IPA 0.5.0 (7), SHA-256
  `8d370cc8ffcf4e74b888a9937eb387b57d8312befde464657d84785b4c330856`.
  Клиентские runtime sources после build commit не менялись. В обоих manifests
  16 типов, linked=true/tracking=false; однако три перечисленных выше типа
  ещё декларируют A, не подтверждённую действующим Brew backend. Для устранения
  этого расхождения в manifests нужна новая сборка; label меняется отдельно.
  Native FileTimestamp review также остаётся открыт.
- Phone/Physical Address оставлены SELECT для условного заявленного prize
  flow. **Это не подтверждённый текущий сбор:** league/rules=false, claims=0,
  contact_encrypted records=0, UI имеет одно свободное поле, не отдельные
  typed phone/address fields. Optional Disclosure всех условий не доказан.
  Полный product/delivery process требуется подтвердить до финализации.
- Live TTL `brew_auth_requests.purge_at` теперь подтверждён. Остальные
  проверенные TTL/logrotate/backup bounds приведены в новом документе.
  Полное стирание старой истории/архивов не выполнялось и не доказано.
- Публичные `/legal/privacy` и `/help` отрисованы в браузере, HTTP 200.
  Privacy всё ещё редакции **24.11.2026**, без нового iOS/TEA BREW/Resend section;
  website policy не соответствует полноте bundled disclosure/production.
  Для необязательного Privacy Choices можно оставить поле пустым или использовать
  действующий `https://teavpn.cc/legal/privacy` (§6 о запросах/удалении).
- Дополнительно подтверждён legacy source path `ip-api.com` reverse lookup
  назначения, **live parser line 90**, без privacy guard. Реальные вызовы/
  retention UNVERIFIED. Запрашиваемые поля org/isp/reverse не геолокация клиента;
  Coarse Location по одному этому основанию не выбирается. Это возможный
  дополнительный получатель при оценке 5.4, не рекламный Tracking.

Receipts: `artifacts/privacy-connect-20261210/audit-summary.json`,
`*.private.json`, `kg-retry-summary.json`, `live-code-proof.json`,
`live-analytics.json`, `ipa-manifests.json`, `public-pages.json`.
Снимки metadata/config/исходников не включают выгрузку customer rows/log lines.
Публичные policy/help text snapshots сохранены отдельно. На production не было
изменений, restart, отправок OTP/messages, команд роутерам или удаления данных.

**Декларация не публиковалась. Готовность окончательной декларации/подачи не
подтверждена:** policy mismatch, неполная повторная fleet-проверка, providers/
retention/prize process, manifests/native review и 5.4 остаются открытыми.
Юридическая идентификация издателя, Россия и paid access без IAP — отдельные
вопросы, которые галочки не решают.

## Утренний аудит и последующие уточнения

**Это таблица фактической работающей инфраструктуры и функций кандидата, а не
подтверждение готовности подачи.** Проверены исходники iOS/PacketTunnel/API,
конфигурации и метаданные БД двух API-хостов и десяти VPN-узлов. Приватные
снимки: `artifacts/release-final-20261210/*.audit.private.json` и
`*.retention.private.json`. Пользовательские записи и строки журналов в отчёт
не копировались. Данные разных платформ в общей БД не выдаются за данные только iOS.

В production отсутствует новый `services/privacy.py`: выключенный/отсутствующий
флаг `TEAVPN_LEGACY_DNS_HISTORY_ENABLED` в старом коде **не останавливает** сбор.
На 03:36 UTC в `client_domains` 34 258 записей, в `xray_activity` 15 581.
Работающий сборщик сообщает успешное чтение всех десяти узлов. Поэтому сейчас
**Browsing History = YES**. Переключать на NO можно после развёртывания,
проверки всех путей сбора и решения о старых записях и резервных копиях.

Определения категорий, collection, linked и tracking:
[Apple App Privacy Details](https://developer.apple.com/app-store/app-privacy-details/).
Отправка данных техническому обработчику сама по себе не означает Tracking.
Гостевой идентификатор и хеш/HMAC также могут связывать записи с пользователем.

## Повторная production-проверка 10.12.2026, 04:41 UTC

Проверены **11/11 хостов** (API + RU3/RU4/DE3/DE4/LV2/GB/SG/FI/KG1/KG2).
Развёртывание не выполнялось: на обоих API отсутствует privacy module;
main Xray access/error logs включены на всех десяти VPN-узлах. В Mongo
`client_domains=34258`, `xray_activity=15581`. Системные DNS query log directives
не найдены, но Xray destination logs уже достаточны для Browsing History YES.
Raw source IP остаются в nginx/Xray; IP не превращён в Coarse Location без
факта определения геопозиции.

Дополнительно на RU3 найдены временные Xray probe configs без explicit `log`;
их writers/вывод требуют отдельной проверки. Выборка последних 1000 записей
primary backend journal содержит 2 строки с IPv4; строки не выгружались в
отчёт. Это не полный аудит всех исторических journal сообщений и не основание
объявить клиентский crash/performance collection.

Backup: primary receipt 03:28:10 UTC, archive 51 356 088 bytes, SHA-256 совпал,
restore_verified/offsite_verified=true. Primary local retention 7 дней/2 GiB,
offsite receiver LV 30 дней/4 GiB; обе реализации сохраняют новейший архив,
поэтому это не безусловный срок удаления всех записей. У standby своего
last-success receipt нет. Старые копии не удалялись.

**Дополнительная проверка в 05:00 UTC:** свежий primary архив
`teavpn-20261210T032810Z.tar.age` действительно расшифрован локальным ключом
владельца, проверены внутренние SHA-256, восстановлен с oplog в изолированную
MongoDB без сети; counts семи контрольных коллекций совпали с manifest,
`validate(users)=true`. Plaintext временные копии удалены, ключ оставался на Mac.
В 05:02 UTC отдельно сохранён encrypted standby code/config backup: 340 regular
files, проверены decryption/inner hashes; полного запуска сервисов из копии не
выполнялось. Receipts `backup-restore.json` и `standby-backup.json` в новом
artifacts-каталоге. Это не удаление исходных production данных/архивов.

Scope preflight нашёл 5 сейчас разрешённых mobile router_operator profiles,
которые candidate запретит; активных mobile sessions этих владельцев 0.
Общий rollout остановлен до проверки договорных оснований. Сбор истории не
объявляется устранённым на основании готового исходного кода.

Новые receipts: `artifacts/release-blockers-20261210/*.private.json`,
`audit-summary.json`. План, проверка совместимости, откат и порядок обращения
со старой историей: [PRIVACY_ROLLOUT.md](PRIVACY_ROLLOUT.md).
Post-deployment audit **NOT RUN**, поскольку activation не было.
Повторный **post-staging** read-only аудит 05:04 UTC: снова 11/11 доступны,
privacy module по-прежнему отсутствует, main access logging включён 10/10;
counts history неизменны. Это не доказательство отсутствия updates и не
post-deployment acceptance. Receipts: `post-staging-audit/` в том же artifacts.

## Таблица для App Store Connect

F = App Functionality; A = Analytics. Для всех YES ниже **Linked = YES,
Tracking = NO** по проверенным потокам: рекламных SDK, IDFA, брокеров данных
и объединения с чужими данными для рекламы не обнаружено. Контракты и практики
внешних поставщиков владелец должен подтвердить отдельно; код этого не доказывает.
Призовые поля включены, поскольку реализация доступна в этой версии при серверном
включении утверждённой лиги; сейчас лига выключена и призовых заявок в БД нет.

| Категория Apple | YES/NO | Данные, место и срок хранения | Цель | Получатели / доказательство |
| --- | --- | --- | --- | --- |
| Name | YES | Имя существующего аккаунта в `users`; при призе имя получателя в зашифрованном `brew_prize_claims`. До удаления; общего TTL нет | F | Данные выбранного входа/существующего аккаунта; оператор выдачи приза. E1/E3 |
| Email Address | YES | Обычный/Apple relay email в `users`, запрос кода; аккаунт до удаления, запросы с TTL | F | Resend для OTP, Apple для выбранного входа. E1/E2 |
| Phone Number | YES | Не требуется для VPN/входа; предусмотрен в зашифрованной призовой заявке. TTL не установлен | F | Оператор и согласованный перевозчик при реальной выдаче; фактический перевозчик не подтверждён. E3 |
| Physical Address | YES | Только адрес доставки утверждённого приза, `brew_prize_claims`, шифрование; TTL не установлен | F | Как для Phone Number. E3 |
| Other User Contact Info | YES | Telegram handle/идентификатор выбранного контакта и обращения в поддержку; `users`, переписка оператора. Фиксированный срок переписки не подтверждён | F | Telegram/поддержка; E1/E4. Handle также относится к User ID |
| Health | NO | HealthKit и медицинского сбора нет | — | E0 |
| Fitness | NO | Датчиков активности/фитнес-сбора нет | — | E0 |
| Payment Info | NO | iOS не принимает способ оплаты, карту/банковские реквизиты, не вызывает checkout. Платёжные данные сайта рассматриваются отдельно | — | E5; не путать с покупками/подпиской ниже |
| Credit Info | NO | Кредитных данных в потоках приложения нет | — | E0/E5 |
| Other Financial Info | NO | Доходы, активы, долги не собираются приложением | — | E0/E5 |
| Precise Location | NO | Нет разрешения/запросов геопозиции и координат | — | E0 |
| Coarse Location | NO | IP обрабатывается для сети/защиты; извлечения местоположения пользователя не обнаружено. Выбранная страна VPN — настройка выхода | — | E0/E7; если добавить GeoIP, пересмотреть |
| Sensitive Info | NO | Биометрические/политические/медицинские данные не запрашиваются | — | E0 |
| Contacts | NO | Адресная книга/социальный граф не читаются | — | E0 |
| Emails or Text Messages | NO | Нет чтения почтового ящика/SMS или мессенджера; OTP для входа — credential. Обращения учтены в Customer Support | — | E0/E2/E4 |
| Photos or Videos | NO | Нет камеры, библиотеки фото и отправки медиа | — | E0 |
| Audio Data | NO | Нет микрофона/записи звука | — | E0 |
| Gameplay Content | YES | Чашки, достижения, прогресс, баллы, профиль TEA BREW в Mongo `brew_*`; общего TTL нет | F | Собственный API/хостинг, E6 |
| Customer Support | YES | Пользовательские обращения по открываемому из приложения каналу поддержки, переписка Telegram/оператора. Срок и отдельные экспорты оператором не подтверждены | F | Telegram и сотрудники поддержки. E4. Отдельная ссылка вне приложения не доказывает NO |
| Other User Content | YES | Введённые доменные исключения маршрутизации и nickname; Mongo/настройки роутера, до изменения/удаления, без общего TTL | F | API/привязанный роутер. E6/E8; это не автоматическая история сайтов |
| Browsing History | YES | Посещённые домены + VPN UID, обращения/назначения в Xray; `client_domains`, `xray_activity`, файлы узлов | F | Собственный сборщик, хостинг; DNS-резолверы получают запросы. E9. Очистка `client_domains` по `last_seen > 90 дней` выполняется сборщиком; у `xray_activity` TTL нет |
| Search History | NO | Поиск в интерфейсе локальный, отправки/истории запросов поиска нет | — | E0/E8 |
| User ID | YES | Account/guest ID, Apple sub, Telegram ID/handle, VPN UUID, referral ID; Mongo/Keychain; общий TTL аккаунта отсутствует | F, A | Выбранный вход Apple/Telegram, собственный API/узлы. E1/E2/E6 |
| Device ID | YES | Installation UUID, его HMAC/хеш, ID сеанса, router ID. Keychain/UserDefaults/Mongo | F | Собственный API/привязанный роутер; E1/E6/E8. Нет IDFA; planned game analytics ещё не deployed |
| Purchases / Purchase History | YES | Существующий план, срок, квота, оплаченный/grant доступ и история оснований прав в общей БД; срок финансового хранения документально не установлен | F | API/Mongo; новые платежи из iOS не инициируются. E5 |
| Product Interaction | YES | Подтверждённые тапы, задания, команды роутера; Mongo `brew_*`/router audit; общего TTL нет. Privacy consent хранится локально | F | Собственный API/хостинг; E6/E8; planned game analytics ещё не deployed |
| Advertising Data | NO | Рекламных показов/SDK/IDFA нет | — | E0 |
| Other Usage Data | YES | Время VPN, heartbeat/lease, баланс секунд, счётчики байт/квот, времена входа/подключения | F | API/узлы/Mongo; общего TTL нет, кроме временных сессий; E1/E6/E7. Mobile/Brew usage Analytics не подтверждена |
| Crash Data | NO | Crashlytics/Sentry/MetricKit или отправки отчётов о падении приложения/extension нет | — | E0; пользовательские диагностические обращения учитываются отдельно |
| Performance Data | NO | Нет сбора клиентских launch/hang/energy/memory/latency метрик. Серверные health probes не являются измерениями устройства пользователя | — | E0/E7 |
| Other Diagnostic Data | YES | API/nginx/Xray ошибки, статусы и журналы обслуживания, router diagnostics; могут связываться с IP/профилем | F | Собственный хостинг/API/узлы; E7/E8/E9. Файловые/журнальные сроки см. ниже |
| Environment Scanning | NO | AR/сканирования окружения нет | — | E0 |
| Hands | NO | Данные структуры/движений рук не собираются | — | E0 |
| Head | NO | Данные головы/движений не собираются | — | E0 |
| Other Data Types | YES | Исходный IP в сетевых/nginx журналах; хеш ключа IP rate limit, суточный HMAC signup-network и antifraud risk | F | Собственный API/хостинг/узлы; E7/E9. Это не автоматически Coarse Location |

Для Browsing History F описывает реализованный служебный контроль зон риска и
сопоставление с реестром; необходимости и законного основания для него аудит
не устанавливает. Использования этой истории для оценки функций/аудитории
продукта не подтверждено, поэтому A только из наличия агрегатов не добавляется.
Это **не оправдывает** сбор по VPN guideline 5.4. Для Other Data не следует
повторно относить к ней все уже классифицированные данные.
Персонализация рекомендаций и маркетинг в проверенных активных iOS-потоках не
обнаружены; серверное включение маркетинговых уведомлений потребует повторного аудита.

## Сроки и фактические границы удаления

- `mobile_sessions`: `purge_at = expires_at + 7 дней`; Mongo TTL подтверждён.
  Отзыв прекращает доступ немедленно, TTL отвечает за позднюю очистку записи.
- `mobile_auth_requests`: TTL `purge_at`, код задаёт expiry + 1 час.
  `brew_auth_requests`: `purge_at = expires_at`, срок самого запроса 10 минут;
  наличие отдельного live TTL нужно сверить
  при итоговом развёртывании, не подменять им TTL другой коллекции.
- `brew_signup_networks`: TTL 2 дня от первого создания суточного ключа.
  В профиле `signup_network` без TTL; новая реализация удаления его стирает.
- `router_rate_limits`: TTL `purge_at`, два окна rate limit.
- `retention_days=30` в TEA BREW — **срок действия начисленных секунд**, не срок
  удаления событий/профилей/ledger. У этих коллекций общего TTL не найдено.
- `client_domains`: очистка сборщиком через 90 дней неактивности; без TTL.
  После отключения сборщика такая очистка сама не продолжится.
- `xray_activity`, orders, router audit, ledger: общего срока удаления не
  подтверждено. Backup config bounds установлены повторным аудитом выше,
  они не заменяют утверждённую политику хранения/удаления и legal holds.
  На проверенных хостах nginx: daily/rotate 14, Xray на VPN-узлах:
  daily/rotate 7. Явный MaxRetentionSec journald не обнаружен; это не доказывает
  бессрочность или конкретный срок. Актуальные backup bounds подтверждены
  повторной проверкой и приведены в дополнении/APP_PRIVACY_CONNECT_FINAL.md;
  они не доказывают полного удаления всех копий к фиксированной дате.
  Снимки реальных logrotate/journald находятся в `*.retention.private.json`.
  Ротация файлов и TTL основной БД не гарантируют удаления из backup/экспортов.
- Удаление в текущей ветке стирает login PII, отзывает mobile tokens, отключает
  профили и сертификаты, ставит node reconciliation/Apple revoke в очередь,
  останавливает автопродление X-Hub, закрывает Brew lease. Дополнительно удаляет
  подробные игровые события/сеансы/риски/уведомления, очищает device/network поля
  и зашифрованные контакт/трек доставки. Другие пользователи не затрагиваются.
- Старые сетевые журналы и `client_domains`/`xray_activity` не удаляются этой
  операцией; исторический UID остаётся потенциально связываемым. Также остаются
  ledger/служебные tombstones/финансовый аудит. Законное основание, минимизацию,
  срок и процедуру backup deletion должен определить оператор. **Полностью
  закрытым аудит удаления считать нельзя.** Изменения ветки ещё не deployed.

## Доказательства в репозитории

Все пути от корня репозитория; номера относятся к этой версии исходников.

| Код | Файлы и участок |
| --- | --- |
| E0 | `mobile/ios/TeaVPN/Configuration/Info.plist`, `PacketTunnel/Info.plist`, `Scripts/generate-project.py`: capabilities/dependencies; поиск по всем Swift исходникам на SDK/геопозицию/камеру/telemetry; manifests и зависимости проекта |
| E1 | `production/api/services/mobile_account.py:128` user_public, `:152` new_session, `:253` Telegram auth; `services/tea_brew/auth.py:102` guest, `:304` Apple complete, `:354` deletion |
| E2 | `production/api/services/tea_brew/auth.py:197` email_start, `:218` email_complete, `:243` Apple start, `:421` Apple revoke; `services/tea_brew/email_delivery.py` провайдер Resend |
| E3 | `production/api/services/tea_brew/models.py:133` Claim; `league.py:147` claim, `:162` contact_encrypted; `mobile/ios/TeaVPN/Features/Brew` prize UI; live league/rules выключены |
| E4 | `mobile/ios/TeaVPN/Features/Settings` support action; `Core/Validation.swift` Telegram URL; `config/public.json` support username; публичная `/help`, канал поддержки оператора. Переписка не выгружалась, её внутренние экспорты/срок не проверены |
| E5 | `production/api/services/mobile_account.py:684` account и summary существующих прав; `access_scopes.py` серверное ограничение; `retail_fulfillment.py` отдельная web fulfillment; `mobile/ios/TeaVPN/Core/IntegrationContracts.swift` и `Configuration/AppConfiguration.swift` store policy |
| E6 | `production/api/services/tea_brew/service.py:97` signup network, `:139` expiry лотов, `:280` tap_session, `:309` taps, `:441` merge; `mobile/ios/TeaVPN/Core/BrewClient.swift` |
| E7 | `production/api/services/mobile_account.py:740` vpn_config, `:809` heartbeat; `services/tea_brew/auth.py:108` HMAC IP; `services/tea_brew/vpn.py`; `mobile/ios/PacketTunnel/PacketTunnelProvider.swift` |
| E8 | `production/api/services/router_devices.py`, `router_control.py`, `router_fleet.py`, `router_support.py`; `mobile/ios/TeaVPN/Core/RouterClient.swift`; router exceptions — явно заданные настройки |
| E9 | `production/api/services/domain_monitor.py:14` RETENTION_DAYS, `:114` collect_domains; `xray_log_parser.py:211` xray_activity; `deploy/teavpn/node_control.py` чтение access.log; live Xray/nginx config и Mongo counts/indexes из private inventory |

Наличие нового default-off guard в исходниках не является доказательством его
работы в старом production. Исходные live-конфигурации отдельно подтверждены
через SSH с проверкой host key; секреты и customer log lines не выводились.

## Третьи лица и исправления перед подачей

Подтверждены: Apple (выбранный вход), Telegram (выбранный вход/поддержка), Resend
(email OTP), DNS upstream 1.1.1.1 и 8.8.8.8, инфраструктурные хосты. Точные
юридические наименования всех hosting/DNS processors и договорные сроки/цели
не установлены — публичного обещания «никому никогда ничего не передаётся» быть
не должно. X-Hub используется сайтом, не новым платёжным потоком iOS.
Призовая доставка потенциальна, действующий перевозчик не подтверждён.
Повторная проверка также обнаружила в live legacy parser возможный сторонний
reverse lookup назначения через `ip-api.com`; фактические вызовы UNVERIFIED.

1. Развернуть default-off API и настройки **всех** обслуживающих узлов;
   остановить чтение access/DNS logs, reverse lookup и анализ посещений.
   Проверить автоматическое создание новых/Brew узлов, старые cron/services.
2. Отдельно согласовать очистку/обезличивание накопленных историй и backup;
   исторические записи не удалять молча при установке исправления.
3. Определить минимальные nginx/ошибочные журналы, маскирование IP и конкретные
   сроки; документировать processor contracts и retention. Утвердить удаление.
4. Опубликовать актуальную политику, согласовать её с реальным backend и экраном
   до использования. В кандидате 7 disclosure 2026-12-10.2 честно описывает
   обнаруженные сетевые журналы. После отключения сбора обновить текст/версию
   согласия и manifest по новой проверке; не просто снять галочку в Connect.
5. Закрыть отдельный [required-reason API review](PRIVACY_REVIEW.md) native Go
   библиотеки. Таблица App Privacy и required-reason manifest — разные проверки.

Публичная политика открывается, но новый раздел iOS в production пока не
опубликован. Проверенная текущая декларация выше не снимает блокеры 5.4.
