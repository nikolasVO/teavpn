> Актуальная проверка Build 9 (15.12.2026): [APP_PRIVACY_BUILD9_20261215.md](APP_PRIVACY_BUILD9_20261215.md). Ниже — материалы предыдущих проверок.

# TeaVPN 0.5.0: ответы App Privacy для кандидата Build 8

> Актуальная проверка **14.12.2026** и подтверждённая владельцем финальная сборка
> **0.5.0 (8)**: [окончательная таблица App Privacy](APP_PRIVACY_FINAL_20261214.md)
> и [privacy-аудит](PRIVACY_AUDIT_20261214.md). Публичная policy пока от 24.11;
> новая [редакция 14.12](PRIVACY_POLICY_APPROVAL_20261214.md) подготовлена для
> согласования, не опубликована. Сведения о доступности KG/API ниже исторические.

> 11.12.2026: Mongo/Standby API восстановлены; privacy guard активирован на LV2,
> Xray logging отключён на 8/10 VPN nodes. Primary API/KG1/KG2 недоступны,
> nginx/system/backup sinks и полный fleet acceptance остаются открытыми.
> Browsing History всё ещё SELECT. Текущие доказательства, IP для владельца и
> оставшиеся проверки: [RELEASE_RECOVERY_20261211.md](RELEASE_RECOVERY_20261211.md).
> Предыдущие статусы «не deployed» ниже относятся к 10.12 и являются историческими.


Проверка 10.12.2026. **Это ответы для текущего поведения сервиса, а не для ещё
не развёрнутых исправлений. Декларация не публиковалась.**

**Email Address → Tracking: NO. Browsing History: SELECT.** Наличие аккаунта,
anti-fraud и внутренних метрик не означает рекламное отслеживание.
Снять Browsing History сейчас нельзя: сбор посещённых доменов продолжается.

Ниже — 35 категорий: **14 SELECT, 21 DO NOT SELECT** для кандидата Build 8.
Владелец подтвердил: призы не запускались, выдачи нет. В Build 8 удалено
обещание текущего запроса телефона/адреса; форма ограничена контактом email или
Telegram и скрыта при выключенной лиге. Подготовленный backend guard запрещает
claims до включения лиги и утверждения правил. Phone Number/Physical Address
сейчас DO NOT SELECT по отсутствию действующего сбора, не по optional exception.
Name остаётся SELECT из-за аккаунта/Telegram.

**Статус production на 19:27 UTC:** primary недоступен, standby `/api/ready`
возвращает 503, Mongo ReplicaSetNoPrimary; KG1/KG2 недоступны. Privacy overlay
не активирован. Последние подтверждённые counts ниже относятся к 16:43 UTC;
новые значения не получены. Решение владельца отложить серверные работы не
доказывает работоспособность и не меняет Browsing History на NO.

**Build 7 в TestFlight неизменён.** Его manifests содержат прежние 16 типов.
Новые manifests кандидата: app 14, tunnel 6, все linked=true/tracking=false;
Analytics только у User ID приложения. Native FileTimestamp остаётся блокером.
Декларация не опубликована; новая сборка автоматически в Apple не отправляется.

## 1. Что именно проверено

Таблица инфраструктуры ниже — последний успешный audit 16:43 UTC; состояние
19:27 UTC описано выше. Подписанный кандидат Build 8 проверен отдельно:
`build/app-store/20261210-200824/export/TeaVPN.ipa`, receipt
`artifacts/privacy-remediation-20261210/build8-verification.json`.

| Объект | Подтверждённое состояние | Граница проверки |
| --- | --- | --- |
| IPA, подтверждённый владельцем как загруженный в TestFlight | `mobile/ios/build/app-store/20261210-035957/export/TeaVPN.ipa`; оба targets 0.5.0 (7) | Независимого доступа к App Store Connect нет; соответствие загруженному файлу подтверждено владельцем |
| SHA-256 IPA | `8d370cc8ffcf4e74b888a9937eb387b57d8312befde464657d84785b4c330856` | Хеш повторно вычислен в этом аудите |
| Исходники клиента после Build 7 | Между исходным commit `18fde81d14e0e4484840f87b67c4bd8e7a040cbd` и HEAD нет изменений в `TeaVPN`, `PacketTunnel`, `VPNShared`, `Vendor` | Backend и документы после сборки менялись |
| API и standby | Оба прочитаны по SSH в 16:43:34 UTC / 19:43:34 МСК. Live release `3.1.0-checked-api-20261209T204438Z-7802a31f` | Не считать рабочую ветку развёрнутой |
| VPN fleet | Повторно прочитаны RU3, RU4, DE3, DE4, LV2, GB, SG, FI: **8/10 VPN-узлов**, 9/11 хостов с отдельным API | KG1/KG2 — **UNVERIFIED сейчас**: SSH закрывается/истекает timeout напрямую и через доступные промежуточные хосты. Их утренний аудит не выдаётся за повторный |
| Xray на восьми доступных VPN-узлах | Основной access/error logging включён: `/var/log/xray/access.log`, `/var/log/xray/error.log` | Конфиги и ограниченные агрегаты хвостов журналов, не полная выгрузка пользовательской истории |
| Mongo, primary и replica | `client_domains=34546`, `xray_activity=15581`, `orders=7`, `router_devices=8`, `router_fleet_audit=137` | Это общая БД платформ; не утверждается, что все строки относятся к iOS |
| TEA BREW | 16 профилей, 495 событий, 100 batches, 34 tap sessions, 195 ledger entries, 7 leases; league/rules выключены, claims=0 | Наличие записей не заменяет физический QA iPhone |
| Публичные `/legal/privacy`, `/help` | HTTPS 200, страницы отрисованы в браузере; политика всё ещё редакции 24.11.2026, без нового раздела iOS/TEA BREW/Resend | Проверены действующие страницы, не только frontend source |
| Резервные копии | Сохраняются зашифрованные Mongo/config archives; ранее проверен реальный restore primary в 05:00 UTC, standby config в 05:02 UTC | В этой проверке не расшифровывались все старые копии и не доказывалось полное удаление из backup |
| Системные журналы | Прочитаны конфиги journald/logrotate и агрегаты до 1000 последних строк выбранных units | Все исторические journal entries и возможные внешние экспорты — UNVERIFIED |

Новые receipts, не содержащие выгрузки customer rows:
`artifacts/privacy-connect-20261210/audit-summary.json`, `*.private.json`,
`kg-retry-summary.json`, `ipa-manifests.json`, `public-pages.json`,
`legal-privacy.public.txt`, `help.public.txt`, `live-code-proof.json`,
`live-analytics.json`, `final-values-validation.json`. Private artifacts исключены из Git.

### Развёрнуто и не развёрнуто

| Изменение / функция | Production |
| --- | --- |
| Apple/email/Telegram account flows, TEA BREW, router API | Код и хранилища присутствуют; Resend выбран в live env. В рамках этого аудита письма/сообщения не отправлялись, новые аккаунты не создавались |
| Остановка истории через `services/privacy.py` | **НЕ РАЗВЁРНУТА** на обоих API; файл отсутствует. `legacy_history_enabled=false` в старом окружении не отключает код без guard |
| Отключение Xray access logs | **НЕ АКТИВИРОВАНО** на восьми повторно проверенных узлах; KG1/KG2 сейчас UNVERIFIED. Утром только подготовлены и проверены rollback candidates |
| Mobile/router scope и новые guards | Candidate в исходниках/пакете, live `mobile_account.py` и связанные файлы имеют другие хеши. Общий rollout ранее остановлен из-за пяти затрагиваемых router profiles |
| Дополнительная очистка при удалении аккаунта | Новая версия `services/tea_brew/auth.py` отличается от live. Не обещать production-удаление всех новых перечисленных коллекций |
| Новая политика с разделом iOS | В исходниках подготовлена; **на публичной странице не опубликована** |
| Удаление прежней истории и backup | Не выполнялось и в этой задаче не разрешалось |

## 2. Полная таблица для App Store Connect

**F = App Functionality; A = Analytics.** В форме выбирайте полные английские
названия. `—` означает, что для DO NOT SELECT дальнейших вопросов нет; это не
ответ NO на неизвестный вопрос.

Linked YES относится и к guest/installation/VPN UID: псевдоним или хеш не
делает эти записи анонимными. Tracking NO описывает проверенные потоки;
непроверенные договорные практики поставщиков перечислены в разделе 6 и
не замаскированы утверждением о полном аудите третьих лиц.

| Категория Apple | SELECT / DO NOT SELECT | Purpose | Linked to User | Tracking | Обоснование |
| --- | --- | --- | --- | --- | --- |
| Name | SELECT | F | YES | NO | Имя/отображаемое имя выбранного Telegram-входа и существующего аккаунта. Призовая выдача не запущена. D1 |
| Email Address | SELECT | F | YES | NO | Email/password, OTP и Apple relay email; доставка кода через Resend, не рекламная база. D2 |
| Phone Number | DO NOT SELECT | — | — | — | Призы не запускались; номер не запрашивается текущим потоком Build 8. D3 |
| Physical Address | DO NOT SELECT | — | — | — | Доставки нет; адрес не запрашивается текущим потоком Build 8. D4 |
| Other User Contact Info | SELECT | F | YES | NO | Telegram username/контакт поддержки, позволяющий связаться вне приложения. D5 |
| Health | DO NOT SELECT | — | — | — | Нет HealthKit, запроса медицинских сведений или соответствующего потока |
| Fitness | DO NOT SELECT | — | — | — | Нет сбора физической активности/фитнеса |
| Payment Info | DO NOT SELECT | — | — | — | iOS store channel не открывает checkout, не принимает карту/счёт/способ оплаты; web X-Hub не приравнивается к iOS-потоку |
| Credit Info | DO NOT SELECT | — | — | — | Кредитных рейтингов/кредитной истории в приложении нет |
| Other Financial Info | DO NOT SELECT | — | — | — | Доходы/активы/долги не запрашиваются; баланс VPN-секунд не является финансовыми активами |
| Precise Location | DO NOT SELECT | — | — | — | Нет location permission, координат пользователя или соответствующего API |
| Coarse Location | DO NOT SELECT | — | — | — | Выбранная страна VPN — настройка выхода; IP не преобразуется в местоположение пользователя. GeoIP rules маршрутизации и lookup организации назначения не равны геолокации клиента |
| Sensitive Info | DO NOT SELECT | — | — | — | Не обнаружен отдельный сбор/вывод чувствительных атрибутов пользователя; наличие потенциально чувствительного домена в истории само по себе не создаёт все эти категории |
| Contacts | DO NOT SELECT | — | — | — | Адресная книга/социальный граф не читаются. Telegram user ID — не доступ к контактам Telegram |
| Emails or Text Messages | DO NOT SELECT | — | — | — | Нет чтения почтового ящика/SMS/личных чатов. Собственный OTP — credential; обращения классифицированы как Customer Support |
| Photos or Videos | DO NOT SELECT | — | — | — | Нет загрузки/камеры/библиотеки фото. Не требуется декларировать все возможные вложения внешней переписки как отдельную функцию приложения |
| Audio Data | DO NOT SELECT | — | — | — | Нет записи/отправки аудио в проверенном iOS-потоке |
| Gameplay Content | SELECT | F | YES | NO | TEA BREW progress/cups/streak/tasks. Игровой admin overview пока только в рабочей ветке, не основание добавлять Analytics текущему production. D6 |
| Customer Support | SELECT | F | YES | NO | Обращения через открываемую приложением Telegram-поддержку; внешнее открытие не означает автоматическое исключение. D7 |
| Other User Content | SELECT | F | YES | NO | Явно введённые исключения роутера, nickname, свободный контакт, если призовая механика будет включена после утверждения правил. D8 |
| Browsing History | SELECT | F | YES | NO | Production сохраняет домены, назначения и VPN UID; исправления ещё не действуют. D9 |
| Search History | DO NOT SELECT | — | — | — | Поиск списков локальный; история поисковых запросов приложения на сервер не отправляется |
| User ID | SELECT | F, A | YES | NO | Account/guest/Apple/Telegram/VPN IDs; развёрнутая общая админка считает аудиторию users и VPN profiles. D10 |
| Device ID | SELECT | F | YES | NO | Installation UUID/hash, installation-derived guest owner, router ID для сессий/anti-fraud/привязки; самостоятельное аналитическое использование device-level IDs не подтверждено. IDFA нет. D11 |
| Purchase History | SELECT | F | YES | NO | Существующие plan/status/expiry/quota и основание доступа приходят в account API, backend соотносит с ранее купленными правами. IAP для этого не требуется. D12 |
| Product Interaction | SELECT | F | YES | NO | Подтверждённые тапы, задания и команды. Реализованные в ветке метрики игровой админки ещё не deployed. D13 |
| Advertising Data | DO NOT SELECT | — | — | — | Нет рекламных показов/рекламных SDK/IDFA |
| Other Usage Data | SELECT | F | YES | NO | VPN time/bytes, heartbeat/lease, баланс и расход времени для предоставления услуги; аналитическое использование именно mobile/Brew usage не подтверждено. D14 |
| Crash Data | DO NOT SELECT | — | — | — | Не обнаружен собственный сбор отчётов о падении клиента/extension или SDK отправки crash reports. Системный crash log на устройстве не равен передаче разработчику через приложение |
| Performance Data | DO NOT SELECT | — | — | — | Не обнаружена отправка клиентских launch/hang/energy/memory/latency метрик. Серверный health probe не является измерением производительности устройства пользователя |
| Other Diagnostic Data | SELECT | F | YES | NO | API/nginx/Xray errors/statuses и диагностика роутера/сервиса, потенциально связанная с IP/UID. D15 |
| Environment Scanning | DO NOT SELECT | — | — | — | Нет AR/mesh/сканирования окружения |
| Hands | DO NOT SELECT | — | — | — | Нет сбора структуры/движений рук |
| Head | DO NOT SELECT | — | — | — | Нет сбора движений/структуры головы |
| Other Data Types | SELECT | F | YES | NO | Raw source IP и сетевые anti-abuse/HMAC признаки, не классифицированные выше; не геопозиция по одному факту наличия IP. D16 |

Для выбранных категорий **не отмечать** Third-Party Advertising,
Developer’s Advertising or Marketing, Product Personalization, Other Purposes
в проверенной конфигурации. Это не запрет будущих функций: если начать
промо-рассылки/рекомендации или изменить способы использования данных,
декларацию пересматривают до изменения практики.

F для Browsing History отражает существующее служебное сопоставление с реестром
и контроль риска. Это **не подтверждение необходимости, законности или
соответствия 5.4**. Analytics для User ID подтверждается развёрнутыми
`routes/admin.py:get_admin_stats` и `routes/stats.py:get_admin_vpn_stats`
(total/active users, account/VPN audience). Наш подсчёт записей во время аудита
не является самостоятельной продуктовой Analytics. Gameplay/Device ID/
Product Interaction/Other Usage Data не получают A из планируемой игровой админки.

## 3. Данные и доказательства по каждой SELECT-категории

Общие положения: backend Mongo реплицируется на standby; данные основной БД
могут попадать в encrypted backup. Доступ оператора/хостинга не означает
разрешение на рекламное использование. «Общего TTL нет» — точного максимального
срока удаления доказать нельзя. Не заменять это придуманными 30/90 днями.

### D1. Name

- **Данные/источник:** имя/фамилия/display name выбранного Telegram-входа или существующего аккаунта; призовая выдача не запущена. iOS Apple flow не следует автоматически считать сбором Apple full name: проверен sub/email, не запрос scope fullName.
- **Хранение/срок:** `users` — пока аккаунт существует, общего TTL нет; условный prize contact — `brew_prize_claims.contact_encrypted`, TTL нет. Удаление и копии имеют отдельные ограничения ниже.
- **Цель/получатели:** F, представление и обслуживание аккаунта; выбранный Telegram, собственный backend/хостинг; при призе оператор выдачи, конкретный перевозчик UNVERIFIED.
- **Код:** `production/api/routes/auth.py:77`, `:138`; `services/mobile_account.py:128` (`user_public`); `mobile/ios/TeaVPN/Core/NativeAccountModel.swift:124`.
- **Production:** live account modules присутствуют; общие `users` содержат имена, но не все эти строки созданы iOS. Claims=0. Передача реальному перевозчику не подтверждена.

### D2. Email Address

- **Данные/источник:** введённый email, Apple relay/verified email, запрос одноразового кода и данные существующего входа. Хеш email всё равно относится к этой категории.
- **Хранение/срок:** `users` без общего TTL; `brew_auth_requests` TTL по `purge_at`, запрос действителен 10 минут; `mobile_auth_requests` TTL `purge_at` с дополнительным часом после expiry. У Resend срок содержания писем/доставки конкретного TeaVPN-аккаунта **UNVERIFIED**.
- **Цель/получатели:** F — вход/доставка кода/защита; Resend получает получателя и текст OTP, Apple — запрос выбранной авторизации. Не передаётся список email для рекламы в проверенном коде.
- **Код:** `production/api/services/tea_brew/auth.py:197`, `:218`, `:304`; `email_delivery.py:47`–`send_code`; `mobile_account.py:128`; Apple/email methods в `NativeAccountClient.swift`.
- **Production:** provider=resend на primary/standby; live hash `email_delivery.py` совпадает с исходником; Apple key/team configuration присутствует. Новое письмо этим аудитом не отправлялось.

### D3. Phone Number

**DO NOT SELECT для кандидата Build 8:** владелец подтвердил отсутствие запуска
и выдачи призов; последний доступный аудит: league/rules=false, claims/contact=0.
Нет phone login, чтения SIM или отдельного запроса номера. Build 8 просит только
email/Telegram контакт и не показывает форму при выключенной лиге. Подготовлен
server guard до encryption/записи; ещё не deployed. Наличие свободного текста не
доказывает сбор номера. Телефон web-заказа не приписывается приложению.

### D4. Physical Address

**DO NOT SELECT для кандидата Build 8:** доставка не запущена, адрес не
запрашивается и не определяется по геолокации. Нет доказанного получателя или
перевозчика. До будущего запуска доставки отдельно определить нужные поля,
получателей и retention и заново обновить декларацию/disclosure до начала сбора.

### D5. Other User Contact Info

- **Данные/источник:** Telegram username/handle, выбранный канал связи с пользователем.
- **Хранение/срок:** `users.username`/`telegram_username`, без общего TTL; переписка поддержки в Telegram, точный срок/экспорты UNVERIFIED.
- **Цель/получатели:** F — авторизация/обслуживание/ответ пользователю; Telegram, сотрудники поддержки, backend/хостинг.
- **Код:** `production/api/services/mobile_account.py:128`, `:253`; `routes/auth.py:77`; `mobile/ios/TeaVPN/Features/Settings/SettingsScreen.swift:36`; `Core/Validation.swift`.
- **Production:** Telegram и пользовательские поля настроены; Customer Support process подтверждается действующей политикой/ссылкой, переписка не выгружалась. Handle одновременно может быть User ID.

### D6. Gameplay Content

- **Данные/источник:** чашки, streak, профиль/никнейм, результаты заданий, достижения и игровой прогресс TEA BREW; пользователь играет добровольно, но сохранение постоянно.
- **Хранение/срок:** `brew_profiles`, `brew_days`, `brew_scores`, `brew_awards`, связанные ledger/events; общего TTL нет. `retention_days=30` — срок жизни начисленных секунд, не удаления игровой истории.
- **Цель/получатели:** F — восстановление/расчёт игры. Собственный backend/хостинг; без внешнего analytics SDK.
- **Код:** `production/api/services/tea_brew/service.py:74`, `:254`; `mobile/ios/TeaVPN/Core/BrewClient.swift`. `services/tea_brew/admin.py:9` содержит будущий overview с full_cups/active players, но это отдельный ещё не развёрнутый модуль.
- **Production:** 16 profiles, 14 days, 3 scores, 495 events. `service.py` совпадает с исходником; **`admin.py` отсутствует**. Read-only scan live sources не нашёл daily_players/monthly_players/average_taps overview. Поэтому Analytics по этому candidate-коду не добавляется.

### D7. Customer Support

- **Данные/источник:** текст обращения, сведения об аккаунте/сбое, которые пользователь сообщает в открываемую из приложения поддержку.
- **Хранение/срок:** Telegram-диалог/учёт оператора; произвольные экспорты и сроки **UNVERIFIED**. В Mongo `router_support_sessions`/`router_support_commands` есть TTL `purge_at`, но сейчас обе коллекции пусты; ими не подменять срок внешней переписки.
- **Цель/получатели:** F — помощь пользователю; Telegram и сотрудники оператора; инфраструктура при support session.
- **Код:** `SettingsScreen.swift:36`, `AppModel.openSupport`, `Validation.telegramURL`; `production/api/services/router_support.py`; публичная privacy §2, §6.
- **Production:** `/help` 200, ссылка `@vpn_tea_support_bot` существует в настройках/политике. Сообщения не читались и не отправлялись; состав реальных обращений UNVERIFIED. Optional Disclosure всех условий не доказан, поэтому SELECT.

### D8. Other User Content

- **Данные/источник:** введённые доменные исключения маршрутизации роутера, nickname, свободный prize contact. Явно заданный домен-исключение сам по себе не является историей посещений.
- **Хранение/срок:** backend/router configuration, `brew_profiles`, условно encrypted `brew_prize_claims`; до изменения/удаления, общего TTL нет.
- **Цель/получатели:** F — сохранение пользовательских правил/профиля; API, привязанный домашний роутер; оператор выдачи при призе.
- **Код:** `mobile/ios/TeaVPN/Features/Router/RouterExceptionsScreen.swift`, `Core/RouterClient.swift`; `production/api/services/router_control.py`; `BrewDetailsScreen.swift:168`, `:188`.
- **Production:** router API/config stores присутствуют, 8 router devices/137 fleet audit entries. Не выполнялись команды на пользовательском роутере и призовые отправки. Все случайно возможные персональные сведения в свободном поле автоматически отдельными категориями не объявляются.

### D9. Browsing History

- **Данные/источник:** Xray destination domains/IP, VPN UID, частота/времена обращений, сверка доменов с реестром; backend читает сетевые журналы обслуживающих узлов. Это автоматическая история, а не ручные исключения D8.
- **Хранение/срок:** `client_domains` (uid+domain; код очищает после 90 дней неактивности), `xray_activity` (TTL не найден), Xray access logs; архивы Mongo/логов могут содержать прежние данные. Сроки logrotate/backup ниже, они не гарантируют полный срок удаления истории.
- **Цель/получатели:** F — реализованный служебный контроль; собственные API/хосты. DNS upstream получает запросы для резолвинга; legacy reverse-lookup path предусматривает `ip-api.com` для IP назначения — фактические вызовы/его retention **UNVERIFIED**, подробнее раздел 6.
- **Код:** `production/api/services/domain_monitor.py:114`/collect_domains; `xray_log_parser.py:79`/reverse_dns и parser; `deploy/teavpn/node_control.py` чтение access.log. Guards в локальном коде ещё не deployed.
- **Production:** 34546 client-domain records, 15581 activity records; primary/standby без privacy module; access logs включены 8/8 повторно доступных VPN nodes. Collector state 16:39:42 UTC: успешное чтение семи узлов, ошибки FI/KG1/KG2. Неуспех чтения узла не означает отключение его logging.

### D10. User ID

- **Данные/источник:** account ID, guest owner, Apple sub, Telegram ID/handle, VPN UUID, referral/participant identifiers.
- **Хранение/срок:** `users`, mobile sessions, `brew_*`, Xray/client history; аккаунты/история без общего TTL, отдельные sessions имеют TTL. Keychain — локальные секреты, сам по себе локальный Keychain не collection.
- **Цель/получатели:** F + A — вход, доступ, связывание прогресса; подсчёт общей пользовательской аудитории в действующей админке. Выбранный Apple/Telegram, собственный backend/хостинг/узлы. Не все перечисленные идентификаторы используются в Analytics, но категория включает account/VPN IDs, которые используются.
- **Код:** `mobile_account.py:128`, `:152`; `tea_brew/auth.py:102`, `:304`; live `routes/admin.py:get_admin_stats`, `routes/stats.py:get_admin_vpn_stats`; `NativeAccountClient.swift`, `BrewClient.swift`. Live AST-функции сохранены в `live-analytics.json`.
- **Production:** users=36, sessions=10, соответствующие игровые/исторические записи существуют. Нельзя считать guest ID обезличенным, поскольку он сохраняется и может объединяться с аккаунтом.

### D11. Device ID

- **Данные/источник:** installation UUID, installation_hash/key, guest owner из installation ID+secret, device/session ID, router ID. Имя устройства/платформа передаются при создании сессии, IDFA не используется.
- **Хранение/срок:** installation локально в Keychain/UserDefaults; переданные производные в `mobile_sessions`/`brew_profiles`/событиях и router data. Mobile session TTL = expires_at + 7 дней; у гостевого профиля/роутера общего TTL нет.
- **Цель/получатели:** F — сеансы/anti-fraud/привязка устройств. Само наличие hash или гостевого ID не доказывает аналитическую цель. Свой API/хостинг, привязанный роутер; рекламных получателей не обнаружено.
- **Код:** `mobile_account.py:152`; `tea_brew/auth.py:102`; `tea_brew/service.py:280`; `BrewClient.swift:244`; `RouterClient.swift`.
- **Production:** индекс `mobile_sessions.installation_hash`, TTL sessions и гостевые профили подтверждены. Hash/guest не устраняет linkage.

### D12. Purchase History

- **Данные/источник:** account API получает существующий plan/status/expiry/device limit/quota и профиль прав; backend определяет доступ по orders/grants. Бесплатный grant не объявляется самостоятельной покупкой, но платные права сосуществуют с ним.
- **Хранение/срок:** `orders`, retail entitlements/grants, `xray_clients`, данные учёта подписок; общего TTL нет. Юридический финансовый срок и сроки удаления связок — **UNVERIFIED**, не назначать автоматически «5 лет».
- **Цель/получатели:** F — восстановление и предоставление купленного доступа; свой backend/хостинг. X-Hub/банк в отдельном веб-потоке; новых платёжных запросов от store-iOS не обнаружено.
- **Код:** `production/api/services/mobile_account.py:684` (account), `router_devices.router_access`, `retail_fulfillment.py`; `mobile/ios/TeaVPN/Core/NativeAccountClient.swift`; `IntegrationContracts.swift` store policy.
- **Production:** orders=7, xray_clients=38; live account endpoint и хранилища есть. Отсутствие StoreKit/checkout не отменяет SELECT Purchase History; Payment Info остаётся DO NOT SELECT для данного iOS-потока.

### D13. Product Interaction

- **Данные/источник:** тапы/пакеты тапов/задания TEA BREW, изменение профиля, команды управления роутером и связанные действия API. Privacy consent version/time сохраняется локально: этот локальный выбор сам по себе не серверный сбор.
- **Хранение/срок:** `brew_events`, `brew_batches`, `brew_tap_sessions`, `brew_days`, router audit; общего TTL не найдено, даже если у записи есть expires_at. Индекс expires_at без expireAfterSeconds не является TTL.
- **Цель/получатели:** F — начисление времени/anti-cheat/выполнение команд; API/хостинг, роутер для его команд. Daily_taps/average_taps overview из candidate не объявляется действующим сбором для Analytics.
- **Код:** `tea_brew/service.py:280`, `:309`; `router_control.py`, `router_fleet.py`; `mobile/ios/TeaVPN/Core/PrivacyConsent.swift`.
- **Production:** 495 events, 100 batches, 34 tap sessions, 137 router fleet audit entries. Игрового `admin.py` на primary/standby нет; метрики этого модуля не deployed. Нет стороннего clickstream SDK; не утверждается сбор каждого scroll/tap всего интерфейса.

### D14. Other Usage Data

- **Данные/источник:** время/байты VPN, heartbeat/lease, выдача/расход секунд, баланс, времена входа/подключения, выбранная страна выхода.
- **Хранение/срок:** mobile sessions/clients, `brew_leases`, `brew_lots`, `brew_ledger`, `brew_days`; общего TTL для ledger/leases нет, session purge как D11. Срок действия lot=30 дней не доказывает удаление записи.
- **Цель/получатели:** F — квоты/доступ/баланс; API/хостинг/VPN nodes. Не приписывать mobile usage Analytics по старым OpenVPN connection_logs в общей админке: их принадлежность iOS не доказана. Будущие used_seconds/traffic_bytes/concurrent_connections Brew overview пока не deployed.
- **Код:** `mobile_account.py:740`/vpn_config, `heartbeat`; `tea_brew/vpn.py`; `PacketTunnelProvider.swift`, `VPNShared/BrewSentinel.swift`.
- **Production:** ledger=195, leases=7, quota/session collections существуют. Не декларировать это как Performance Data устройства: это учёт потребления услуги. Внешнее аналитическое использование оператором — UNVERIFIED, обнаружения такого использования потребуют добавить A.

### D15. Other Diagnostic Data

- **Данные/источник:** ошибки/HTTP status сетевого запроса в nginx/API, ошибки Xray, служебные router diagnostics/support outputs, когда этот сценарий используется. Они могут содержать IP/UID; не доказано обезличивание до записи.
- **Хранение/срок:** nginx/Xray files, systemd journal, router fleet/support stores. Nginx daily/rotate14; Xray daily/rotate7 на доступных узлах. Явного MaxRetentionSec journald не найдено, фиксированный предел **UNVERIFIED**. Support command/session TTL purge_at подтверждён, но сейчас count=0.
- **Цель/получатели:** F — диагностика и поддержание сервиса; собственный API/хостинг/VPN nodes, сотрудники поддержки по необходимости.
- **Код/конфигурация:** `router_support.py`, `router_fleet.py`; live `nginx -T`, Xray log config, `/etc/logrotate.d/*`, journald config; `*.private.json`.
- **Production:** error/access logging действует на восьми доступных узлах; последние 1000 строк backend journal primary/standby в этой выборке не содержали IPv4 — это не доказательство отсутствия IP во всех остальных логах. Самостоятельной crash/performance upload реализации в клиенте не обнаружено.

### D16. Other Data Types

- **Данные/источник:** raw source IP запросов к API/узлам, сетевой HMAC signup-network и rate-limit/security признаки; пароль/OTP/token не следует публиковать как содержимое отчёта.
- **Хранение/срок:** nginx/Xray files; rate-limit keys, `brew_signup_networks` TTL 2 дня; signup_network в профиле без общего TTL. У journals/backup предел отдельно не доказан.
- **Цель/получатели:** F — сеть и anti-abuse; backend/узлы/хостинг. Raw IP для технической диагностики также отражён в D15; прочие поля, уже отнесённые к конкретным категориям, сюда заново не добавляются.
- **Код:** `tea_brew/auth.py:102`, `:108`; `tea_brew/service.py:97`; `router_devices.rate_limit`; live nginx log_format/access settings и Xray logs.
- **Production:** исходный IP сохраняется в логах, profile/network признаки и TTL signup networks подтверждены. Не обнаружен GeoIP по IP пользователя для вывода его местоположения; поэтому Coarse Location не выбираем.

## 4. Browsing History: точный ответ по каждому пункту

| Вопрос | Ответ |
| --- | --- |
| Прекращён ли сбор истории посещений? | **NO**. Работающий collector/state и рост client_domains это опровергают |
| Прекращено ли сохранение DNS-запросов? | **Не подтверждено.** На восьми доступных узлах не найден explicit dnsmasq query logging; Mongo dns_logs/dns_queries=0. Но Xray сохраняет назначения/домены независимо от этих двух коллекций. KG1/KG2 и внешние DNS retention сейчас UNVERIFIED |
| Сохраняются ли домены назначения? | **YES**, Xray и client_domains |
| Сохраняются ли исходные IP? | **YES**, nginx/Xray files; не все журналы и копии обезличены |
| Есть ли связь с VPN-профилем? | **YES**, uid/domain и Xray identifiers; профиль связан с аккаунтом/доступом |
| Есть ли старые записи? | **YES**, client_domains=34546 и xray_activity=15581; отсутствие изменения activity count не означает удаление |
| Есть ли история в резервных копиях? | Mongo backups сохранялись при наличии этих коллекций, удаления не было; отсутствие истории во всех старых архивах не подтверждено. Не обещать «backup уже очищен» |
| Исправления развернуты на всех узлах? | **NO**, восемь live configs продолжают access logging; новый API privacy module отсутствует. Два узла дополнительно UNVERIFIED |
| Можно снять Browsing History? | **NO. SELECT; F; Linked YES; Tracking NO** |

Последний успешный полный fleet audit был утром (11/11 хостов). Это не заменяет
текущую неполную повторную проверку. После rollout требуются новый аудит всех
узлов, новых/автосоздаваемых конфигов, collectors/cron, backup/retention и
правомерное решение о прежних данных. Ни одно production-удаление не выполнялось.

## 5. TEA BREW, призы и Optional Disclosure

TEA BREW является основной доступной функцией версии; сохранение тапов,
прогресса и времени постоянно. Поэтому Gameplay Content, Product Interaction,
Other Usage Data, User ID и Device ID не исключаем из декларации из-за того,
что игрок может не играть.

League/rules сейчас выключены, prize claims=0. Build 7 содержит одну свободную
форму «Контакт и данные доставки» и consent официальных правил. Bundled
disclosure отдельно упоминает имя/телефон/адрес при призе. **Это не три
обязательных отдельных поля в текущем UI**. Нельзя выводить подтверждённый сбор
всех трёх из одной лишь возможности написать что угодно в свободном поле.

Владелец подтвердил отсутствие запуска и выдачи. Кандидат Build 8 устраняет
прежнее упоминание телефона/адреса как текущего сбора и скрывает форму при
выключенной лиге. Поэтому Phone Number/Physical Address здесь DO NOT SELECT.
Это не исключение для редкой формы. Backend guard подготовлен отдельно;
активация/retention прежних данных требуют своих проверок.
Optional Disclosure не применяется как основание снятия галочек. Для призовой
формы не доказано выполнение всех условий: имя/аккаунт отправителя не показан
явно рядом с содержимым формы; фактический процесс/получатели/повторное
использование контакта не проверены. Для поддержки во внешнем Telegram также
не проверено выполнение всего набора условий формы и дальнейшего использования.
Для постоянного игрового сохранения нет условия редкости/второстепенности.
Эта оценка следует [разделу Apple Optional Disclosure](https://developer.apple.com/app-store/app-privacy-details/#optional-disclosure).

Настройка `marketing_notifications` в iOS названа «Игровые напоминания».
Проверенный worker создаёт внутренние напоминания о чашке/серии/результатах;
это не обнаруженная рассылка рекламы VPN-тарифов, и имя поля само по себе не
основание отмечать Developer’s Advertising or Marketing. Opt-in profiles сейчас
0. Если оператор использует этот флаг/Telegram/email для промо, надо дополнить
Purpose соответствующих реально используемых данных; это использование
оператором вне проверенного кода **UNVERIFIED**, не разрешение на него.

## 6. Сторонние сервисы, SDK и границы Tracking NO

| Получатель / библиотека | Проверенный поток | Что остаётся неподтверждённым |
| --- | --- | --- |
| Apple Sign In / AuthenticationServices | Запрос выбранной пользователем авторизации, nonce, Apple sub/email, token exchange/revocation на API | Текущие договорные полномочия бизнес-аккаунта Apple Developer не подтверждены; это отдельный publisher blocker |
| Telegram | Выбранный вход через bot/webapp, Telegram ID/name/handle; открытие поддержки | Хранение support exports, действия сотрудников, дальнейшие кампании и договорные условия конкретного оператора UNVERIFIED |
| Resend / Plus Five Five, Inc. | Backend отправляет recipient email + служебный OTP text через `/emails`; рекламных списков/HTML pixel в payload нет | Dashboard domain tracking settings, применимость DPA/точный retention и subprocessors конкретного аккаунта UNVERIFIED. Публичный DPA описывает processor role, но не доказывает настройки TeaVPN |
| DNS upstream | В конфигурациях встречаются 1.1.1.1/8.8.8.8; необходимое разрешение имён. DNS resolver может видеть имя запроса и IP выходного сервера | Полный перечень resolver paths и их договорной retention, особенно на KG1/KG2, UNVERIFIED. Нельзя обещать «никаких третьих получателей» |
| `ip-api.com` в legacy `xray_log_parser.py` | В исходниках reverse lookup неизвестного IP назначения, поля status/org/isp/reverse; не вычисление местоположения пользователя | Фактические вызовы и их частота/retention UNVERIFIED; это дополнительный возможный сторонний получатель назначения, не рекламный tracking. До подтверждения отключения учесть в 5.4/remediation |
| Hosting/backup | API, VPN hosts, Mongo replica, encrypted archives | Полный реестр юридических лиц/договоров/субобработчиков и точные сроки UNVERIFIED; страны VPN-выходов не определяют все страны хранения |
| X-Hub / банк / Telegram Stars | Отдельный web/bot commerce backend, существующие права используются iOS | Нового checkout/передачи платёжных реквизитов из store-iOS нет. Не относить к iOS все данные общей orders collection |
| Перевозчик приза/роутера | Подтверждённый приз предполагает отдельную выдачу; web-доставка роутера отдельна | Призов сейчас нет; конкретный перевозчик и передачa ему сведений UNVERIFIED |
| LibXray / Go / TeaGOST / OpenSSL/GOST | Встроенное VPN/crypto исполнение в extension, без найденного analytics/crash SDK; runtime Xray config клиента задаёт loglevel/access/error=none | Полная динамическая трассировка всех native путей на физическом iPhone НЕ ВЫПОЛНЕНА; server logging остаётся отдельным источником истории |

В Swift imports/проекте нет Sentry, Firebase/Crashlytics, стороннего analytics/
ad SDK, AdSupport или AppTrackingTransparency. Библиотеки криптографии не
объявляются отдельными получателями только потому, что их код включён в бинарь.

Сведения, которые Apple собирает самостоятельно, не переносятся автоматически
в label разработчика. Если оператор отдельно импортирует crash/performance
данные Apple в свою телеметрию, это нужно пересмотреть; наличие такого импорта
и текущие TestFlight feedback/диагностика в Connect **UNVERIFIED** из-за отсутствия
доступа. DO NOT SELECT Crash/Performance основано на проверенной реализации
приложения/сервиса, а не на утверждении, что Apple вообще не получает диагностику.

**Email Tracking NO:** в проверенном пути email служит авторизации/доставке OTP;
не обнаружены linking с чужими данными для рекламы/измерения рекламы или data
broker. Нельзя ставить Tracking YES только из-за хранения email или Resend.
Тот же принцип для всех SELECT. Если выяснится, что login/email provider
переиспользует app data для таких целей, это меняет ответ даже без рекламного
SDK TeaVPN. Это граница проверки, требующая подтверждения оператором до публикации.

Официальные источники поставщика: [Resend DPA](https://resend.com/legal/dpa),
[Resend Privacy Policy](https://resend.com/legal/privacy-policy),
[Telegram Privacy Policy](https://telegram.org/privacy).

## 7. Сроки, удаление и резервные копии

| Хранилище | Подтверждённый технический срок | Чего он не гарантирует |
| --- | --- | --- |
| mobile_sessions | TTL purge_at, код = expires_at + 7 дней | Не удаляет аккаунт/журналы/backup; фактическая очистка Mongo TTL асинхронна |
| mobile_auth_requests | TTL purge_at, код expiry + 1 час | Не retention основного email/аккаунта |
| brew_auth_requests | **Live TTL purge_at подтверждён сейчас**; auth request действует 10 минут | Не retention provider email/backup |
| brew_signup_networks | Live TTL purge_at, создание суточного ключа с purge через 2 дня | signup_network в профиле общего TTL не имеет |
| router_rate_limits | TTL purge_at | Не сроки router audit/команд/данных устройства |
| router_support_sessions / commands | TTL purge_at, обе collections сейчас пусты | Не сроки внешних Telegram-диалогов |
| brew profiles/events/batches/tap_sessions/days/scores/ledger/leases/lots | Общего TTL нет; seconds expire отдельно | Нельзя назвать все игровые данные удаляемыми через 30 дней |
| client_domains | Collector удаляет записи с last_seen старше 90 дней | Не Mongo TTL; после остановки collector эта задача сама не выполнится; не удаляет копии |
| xray_activity / orders / router audit | Общего TTL не найдено | Законный срок и процедура удаления UNVERIFIED |
| nginx files | daily, rotate14 | Не жёсткий общий срок всех старых файлов/экспортов/backup |
| Xray files доступных узлов | daily, rotate7 | Не полный срок истории в БД/архивах; KG1/KG2 сейчас UNVERIFIED |
| journald | Явного MaxRetentionSec в прочитанной конфигурации нет | Нельзя назначить фиксированный срок или доказать бессрочность |
| Primary local backup | local_days=7, local_max_bytes=2 GiB | Новейший архив сохраняется как минимум один; это не гарантированный срок полного стирания данных |
| LV offsite receiver | retention_days=30, max_bytes=4 GiB | То же исключение новейшего архива; дополнительные внешние копии UNVERIFIED |

Live deletion и новая candidate deletion различаются. Нельзя обещать, что уже
развёрнута очистка всех игровых aliases/network/prize contacts из новой версии
`auth.py`. Даже candidate не доказывает полного удаления `client_domains`,
`xray_activity`, логов и копий. Законные основания/точные сроки финансового
учёта, legal holds и ранее накопленных данных определяет оператор со специалистом.
Данные production не удалялись; эта задача не является таким согласованием.

## 8. Согласованность политики, disclosure, manifest и 5.4

| Компонент | Результат |
| --- | --- |
| App Privacy таблица этого документа | Честно включает текущую историю, IDs, использование ; незапущенный сбор телефона/адреса исключён в кандидате; не выдаёт prepared fixes за deployed |
| Публичная policy `https://teavpn.cc/legal/privacy` | Действует редакция 24.11, преимущественно web/commerce. Нет достаточного отдельного описания iOS/TEA BREW/Resend и сохраняемых visited domains/profile IDs. **Нужно актуализировать до подачи**, не заменяя юридическое лицо самостоятельно |
| Build 7 «Данные и VPN» | Версия consent 2026-12-10.2. До согласия startup app/туннеля закрыт по проверенному коду; disclosed source IP/domains/VPN UID/registry matching, account/providers/Brew/router. Реальный первый запуск на iPhone после новой установки в этом аудите NOT RUN |
| Manifest Build 7 | Оба из исходного IPA: один SHA-256 `403c429ffb4044f68dbef0e94d712d1746cfe32ce2587c6512f6ede2c428034b`; 16 declared categories. Загруженный Build 7 неизменён |
| Manifest экспортированного Build 8 | App: 14 типов, SHA `3d08e6569fedd29f4283f7926595237e83acfbf626f70440a0a205b0e6725deb`; tunnel: 6 типов, SHA `7dec60e114ebbe352881ba4b26408ce92db376a127a8d38b96dfec57a1413e7a`. Linked=true, Tracking=false, tracking domains пусты; подписи IPA проверены |
| Purposes и ещё не развёрнутая Analytics | Gameplay Content F совпадает. В обоих manifests Device ID / Product Interaction / Other Usage Data содержат F+A; текущий production подтверждает F, игровая Analytics только в candidate. В Connect у этих трёх оставляем F. В исходниках Build 8 это исправлено: F у этих трёх, User ID F+A; отдельный tunnel manifest содержит только свои 6 типов. Build 7 остаётся неизменённым |
| Required Reason APIs | UserDefaults CA92.1 и SystemBootTime 35F9.1 задекларированы; native stat/lstat/fstat/FileTimestamp review остаётся открытым. Нельзя автоматически выбрать разрешённую причину для чтения системных файлов Go/OpenSSL. См. NATIVE_PRIVACY_AUDIT.md |
| Production | История и raw IP действительно сохраняются; изменение только label не исправляет это поведение |

### VPN guideline 5.4

[Apple 5.4 VPN Apps](https://developer.apple.com/app-store/review/guidelines/#vpn-apps)
требует NetworkExtension VPN API, организационного членства, disclosure до
использования и соблюдения территориальных требований. Кроме того, текст
содержит строгие ограничения использования/раскрытия VPN app data и обязательство
в privacy policy. Формулировки «не передаём рекламным сетям» недостаточно,
чтобы автоматически подтвердить выполнение всего пункта.

- Техническая база: `NETunnelProviderManager`/packet tunnel присутствуют; показ предварительного disclosure подтверждён кодом/UI captures.
- Издатель: членство AVISEN и полномочия оператора ТОО «Skill Genius» документально не согласованы; случайные данные купленного аккаунта не исправляются вымышленными реквизитами.
- Сбор посещений и registry/risk profiling остаётся существенным риском 5.4. Выбор Browsing History YES не легализует его и не гарантирует одобрение.
- Внешние providers/DNS/reverse lookup требуют проверки объёма/оснований и условий. Нельзя заключить из Tracking NO, что любые сторонние передачи допустимы по 5.4.
- Россия: наличие необходимых разрешений, если применимы, и территориальная допустимость не подтверждены. Само наличие казахстанского юрлица этого не доказывает; не придумывать номер лицензии в Review Notes.

**Соответствие 5.4 на основании текущих фактов не подтверждено.**

### Какие URL ввести

- **Privacy Policy URL:** `https://teavpn.cc/legal/privacy` — реальный HTTPS 200, но текст нужно привести в соответствие с сервисом.
- **User Privacy Choices URL:** поле необязательное. Можно оставить пустым. Если заполнять сейчас, существующий `https://teavpn.cc/legal/privacy` содержит §6 с инструкциями доступа/исправления/удаления/отзыва и действующими каналами — подходит как страница информации о выборах. Не придумывать `/privacy-choices` или несуществующий anchor.
- `https://teavpn.cc/help` — действующая поддержка, но сама по себе страница FAQ не заменяет конкретную инструкцию по управлению данными. Для Choices предпочтительнее существующий §6 политики.
- Контакт App Review `admin@teavpn.cc` не заменяет самостоятельно опубликованный privacy contact `info@life-global.kz`; изменение контактов/юрлица не выполнялось.

[Apple о Privacy Choices](https://developer.apple.com/help/app-store-connect/manage-app-information/manage-app-privacy/): optional URL может вести к общедоступной информации об управлении данными.

## 9. Инструкция владельцу: все выбранные категории

В App Store Connect → приложение → **App Privacy** → **Data Collection**:
на вопрос о сборе выбрать **Yes, we collect data from this app**.
В списке отметить 14 SELECT из таблицы, остальные 21 снять; это значения кандидата Build 8.
Если тип уже настроен, нажать его название/Edit вместо Set Up.

В таблице ниже последовательность для каждой категории одинаково полная:
кнопка типа → **выбрать только указанные purposes** → Next → YES linked → Next
→ NO tracking → Save. Если текущая форма объединяет вопросы на одном экране,
задать те же значения. Кнопку **Publish не нажимать в рамках этой проверки**.

| Категория | Действия по порядку |
| --- | --- |
| Name | Set Up Name → App Functionality → Next → Linked YES → Next → Tracking NO → Save |
| Email Address | Set Up Email Address (или Edit) → только App Functionality → Next → Linked YES → Next → **Tracking NO, снять прежний Used for tracking purposes** → Save |


| Other User Contact Info | Set Up Other User Contact Info → App Functionality → Next → Linked YES → Next → Tracking NO → Save |
| Gameplay Content | Set Up Gameplay Content → App Functionality → Next → Linked YES → Next → Tracking NO → Save |
| Customer Support | Set Up Customer Support → App Functionality → Next → Linked YES → Next → Tracking NO → Save |
| Other User Content | Set Up Other User Content → App Functionality → Next → Linked YES → Next → Tracking NO → Save |
| Browsing History | Set Up Browsing History → App Functionality → Next → Linked YES → Next → Tracking NO → Save |
| User ID | Set Up User ID → App Functionality и Analytics → Next → Linked YES → Next → Tracking NO → Save |
| Device ID | Set Up Device ID → App Functionality → Next → Linked YES → Next → Tracking NO → Save |
| Purchase History | Set Up Purchase History → App Functionality → Next → Linked YES → Next → Tracking NO → Save |
| Product Interaction | Set Up Product Interaction → App Functionality → Next → Linked YES → Next → Tracking NO → Save |
| Other Usage Data | Set Up Other Usage Data → App Functionality → Next → Linked YES → Next → Tracking NO → Save |
| Other Diagnostic Data | Set Up Other Diagnostic Data → App Functionality → Next → Linked YES → Next → Tracking NO → Save |
| Other Data Types | Set Up Other Data Types → App Functionality → Next → Linked YES → Next → Tracking NO → Save |

Предпросмотр должен показывать выбранные сведения как **Data Linked to You**,
без **Data Used to Track You** по проверенным потокам. Не выбирать Data Not
Collected: сервис хранит данные даже у бесплатного гостя.

## 10. Итоговые галочки и решение о публикации

**Поставить (14):** Name; Email Address;
Other User Contact Info; Gameplay Content; Customer Support; Other User Content;
Browsing History; User ID; Device ID; Purchase History; Product Interaction;
Other Usage Data; Other Diagnostic Data; Other Data Types.

**Снять/не ставить (21):** Phone Number; Physical Address; Health; Fitness; Payment Info; Credit Info;
Other Financial Info; Precise Location; Coarse Location; Sensitive Info; Contacts;
Emails or Text Messages; Photos or Videos; Audio Data; Search History;
Advertising Data; Crash Data; Performance Data; Environment Scanning; Hands; Head.

**Purpose:** App Functionality для всех 14; дополнительно Analytics только для
User ID. Не переносить неразвёрнутую игровую Analytics из исходников в этот ответ.
**Linked:** YES для всех 14. **Tracking:** NO для всех 14 по проверенным потокам.

**Можно ли публиковать декларацию сейчас?** Эти значения можно внести как
подготовленные ответы; автоматически она не опубликована. Текущая проверка
**не даёт подтверждения готовности к публикации окончательной декларации и
подаче приложения**: публичная policy отстаёт, полная повторная fleet-проверка
не завершена, практики/retention поставщиков и условный prize process не
полностью подтверждены. Prize issuance подтверждён как незапущенный. Честная публикация labels с Browsing History YES сама
по себе не требует предварительно превратить его в NO, но не снимает этих
расхождений и 5.4. Не ждать новой сборки, чтобы исправить заведомо ошибочное
Email Tracking YES в подготовленных ответах.

**Нужна ли новая сборка?** Для изменения ответов App Privacy в Connect — нет.
Однако для полного согласования подтверждённых purposes с обоими
встроенными manifests нужна новая сборка; закрытие native FileTimestamp review
также может потребовать её. Build 7 нельзя исправить задним числом в Connect.
В этой задаче изменены клиент/disclosure/обе manifest и назначен локальный Build 8.
Подписанная сборка и проверки описаны в PRIVACY_REMEDIATION_RESULT.md. Свободность
номера в App Store Connect не проверена. Ничего в Apple не загружалось.

### Оставшиеся вопросы и блокеры

1. Действующий сбор истории: безопасный rollout API/node logging, включая оба KG, затем полный post-deployment audit. Не допустить потери приобретённых прав; scope rollout исключён из отдельного privacy-пакета, пять cases остаются отдельной задачей.
2. Отдельно согласовать обращение со старыми history/logs/backups; определить реальные сроки и основания. Не выполнять несогласованное production-удаление.
3. Опубликовать актуальную privacy policy и согласовать её с disclosure/фактическими получателями и сроками. Подготовленный текст не равен опубликованному.
4. Закрыть UNVERIFIED: KG live configs; внешняя поддержка/экспорты; Resend account settings/retention/DPA; hosting/DNS/reverse lookup recipients; будущие правила выдачи/перевозчик/поля до запуска; финансовый retention; возможные внешние crash/metrics imports.
5. Согласовать Analytics purposes Device ID / Product Interaction / Other Usage Data в обоих manifests с действующим, а не candidate backend; завершить required-reason/FileTimestamp native audit с доказуемой допустимой причиной, а не произвольным кодом причины.
6. Документально решить издателя/членство AVISEN, территориальные вопросы России и модель платного доступа без IAP. Это отдельные блокеры подачи, а не дополнительные категории App Privacy. Шифрование ведётся отдельно в ENCRYPTION_FORM/REVIEW, в этой задаче не пересматривается.
7. Physical QA остаётся NOT RUN по ранее принятому владельцем решению; оно не является доказательством работоспособности/прохождения 5.4.

## 11. Официальные основания и воспроизводимость

- [Apple App Privacy Details](https://developer.apple.com/app-store/app-privacy-details/) — определения data types/purposes/linked/tracking, optional disclosure, данные Apple и данные только на устройстве.
- [Apple Manage App Privacy](https://developer.apple.com/help/app-store-connect/manage-app-information/manage-app-privacy/) — заполнение, обновление label и privacy URLs отдельно от загрузки новой сборки.
- [Apple App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/) — 5.1 privacy, 5.3 contests и 5.4 VPN.
- [Writing a privacy manifest](https://developer.apple.com/documentation/bundleresources/privacy-manifest-files) — label и встроенный manifest не подменяют друг друга.

Локальная проверка: повторный SHA/Info.plist/manifests фактического IPA;
сравнение client source после build commit; read-only SSH code hashes,
Mongo counts/TTL indexes, Xray/nginx/DNS/journal/logrotate configuration;
рендер двух публичных страниц. Проект не менялся, поэтому функциональные тесты
и подписанная сборка не повторялись без причины. Receipt scan и проверка полноты
таблицы выполнены отдельно; доступа к App Store Connect не было.
