# TeaVPN 0.5.0 (11): проверенные доказательства

Актуализация18.12: владелец сообщил о выборе12 в версии0.5.0. Наличие
криптографических документов обозначено «Нет или неизвестно». Ошибочный None
не исправлялся этой работой. Повторно проверены SHA-256 локального IPA12 и174
pinned shipping source/resource hashes; совпали. Таблица ENCRYPTION_FORM теперь
описывает12 и текущий план стран (все кроме CHN, Франция включена), а не11/RUS.
Это не новый production audit/физический QA. Подробности ниже остаются датированными.

17.12.2026: цель изменена владельцем — публикация в App Store, все текущие страны кроме материкового Китая (CHN), без конкурсов. Исходники после Build 11 очищены от оставшихся конкурсных моделей/панели и содержат disclosure 2026-12-17.1. Кандидат12 загружен владельцем: на скриншоте TestFlight Complete с предупреждением90725; в заявке App Review пока9. TestFlight QA12 не выполнен. Проверки и SHA Build11 ниже относятся только к прежнему бинарю. Владелец сообщил о сохранении настроек ASC; независимое чтение значений не выполнено. См. [BUILD12_CANDIDATE.md](BUILD12_CANDIDATE.md). Актуальная инструкция: [APP_STORE_PUBLISH_GUIDE_RU.md](APP_STORE_PUBLISH_GUIDE_RU.md).

16.12.2026. Build 11 source, disclosure 2026-12-16.1. Коллекторы истории,
scheduler jobs и 32 history API paths удалены из source. Checked deployment v2
проверяет hashes восьми удаляемых source files и сохраняет rollback; отдельный
node helper retirement сохраняет все остальные функции/конфигурацию.
Новые TTL indexes disabled по умолчанию, требуют явных reviewed durations;
active sessions исключены, admin sync снимает marker. Blanket cleanup не
импортирован: совместимые CLI теперь только inventory и отвергают apply flags.

Production deployment 16.12: API/LV2 активированы, 8 collector files и 32 paths
absent; 269 остальных paths/auth/health PASS. Все 10 current node helpers
retired, config hashes/Xray PIDs сохранены. Новые TTL disabled/indexes=0,
registry disabled, history0. Live disposable deletion+retry и reviewer login
PASS; authenticated canary36/36, 09:22:17 UTC. Build11 signed source89f6419,
archive090743, IPA57a8ed0…; 173Swift/228backend PASS. Полный оптимизированный
iPad Store Preview23/8skips/0fail PASS; прежние timing failures сохранены ниже.
Свежий physical Build11 guest/registered VPN и guest deletion+relaunch PASS
в отдельном QA-хранилище; TestFlight/IPv6/network-switch ещё не проверены. Private receipts:
artifacts/build11-remediation-20261216. Rollout не означает очистку backup. C617.1 без основания,
анонимность guest, отсутствие provider access, договор AVISEN и расширение
территорий на все страны из внешнего предложения не принимались.

Предыдущие Build 10/9 evidence ниже остаются историческими. Текущий статус:
[FINAL_RELEASE_STATUS.md](FINAL_RELEASE_STATUS.md), пакет:
[BUILD11_SUBMISSION.md](BUILD11_SUBMISSION.md).


Повторный read-only check 16.12 всех трёх Mongo replicas: четыре target counts=0;
primary/RU3 direct и GB loopback. Никакого нового purge. Исторический Intel run
49768335416 выявил generated-project drift; исправление и текущий CI — ниже.

Свежие physical Build11 reports (не старые файлы): consent16.1, guestKG2
4/4HTTPS/state/exit, registeredGB2/2/password/account/exit/revoked-session PASS.
Owner cancel/delete нового QA-гостя + marker после relaunch PASS. Seven game
collections0, active leases0;22 ledger/1lease/8lots/1score retained. Screen
реально проверен. Device TestFlight/IPv6/network-switch/interactive-auth не PASS.
Current remote: Последний завершённый [CI run 49898033849](https://github.com/nikolasVO/teavpn/actions/runs/49898033849), source `303000d`, итог FAIL: verify/Release build PASS; Store iPhone 23 tests/9 expected skips/0 failures; Development iPhone 23/9/1 (промах acknowledgement tap); iPad 23/8/1 (ожидание landscape layout). Backend: первая попытка остановилась на Docker Hub Mongo image pull до тестов; неизменённый повтор дал 220 PASS. В `182d312` тесты используют явную координату видимого переключателя и ждут landscape до нажатия. Оба исправленных сценария локально прошли по 3 последовательных повтора без ошибок; ни один case не исключён, согласие не предвыбирается, проверки off→on и центрирования сохранены. Полный пяти-job [повтор 49911920668](https://github.com/nikolasVO/teavpn/actions/runs/49911920668) запущен на `182d312`; на момент упаковки in_progress, итог PASS не заявлен.

## Расширенный read-only census 16.12, 17:53 UTC

Проверены11 legacy names. `client_domains`, `xray_activity`, `dns_logs`,
`dns_queries`, `domain_stats`, `rkn_cache`, `blocked_attempts` —0.
`rkn_blocked_domains` —1 918 343, `rkn_import_logs` —39,
`rkn_import_log` —16, `domain_monitor_state` —1. Они не удалялись.

Код импорта из864dfac определяет registry-domain metadata. Выборка100 записей
кеша: domain/reason/source/added_at/imported_at и ObjectId; без sampled user-ID
полей. Проверены ключи/типы всех55 import logs: источники, сроки, counts/status,
errors; admin_id у16 записей None. State writer сохраняет node ok/error,
line/pair counts и время. Это выборочная schema/code классификация, не обещание
отсутствия чувствительной информации в любых старых error strings.
Действующих import/comparison jobs нет; конечный срок остатков не установлен.

Retention census: новых TTL indexes0; source markers не означают cleanup.
Полное удаление files/backups/provider copies не объявляется. Private receipts:
`legacy-census.json`, `legacy-schema.json`; анализ старого source read-only,
действующий release не изменялся. Reply/Notes раскрывают оставшиеся DB data.

Final fleet recheck16.12:10/10 root reads PASS; installed domains function
absent10/10, Xray active10/10, access/error/loglevel=none10/10; known tcpdump/
DNS-sniffer/domain-monitor/Xray-log-parser process matches0. Это не отсутствие
UFW/OS/security logs и не аудит всех недоступных retired hosts. Private receipt:
`active-fleet-final.json`. Конфигурация/процессы этим read-only recheck не менялись.

Публичные условия повторно прочитаны16.12: [Apple5.4](https://developer.apple.com/app-store/review/guidelines/#vpn-apps)
сохраняет organization/pre-use disclosure и ограничения использования/раскрытия
данных; hosting/consent не дают автоматического исключения.
[Export overview](https://developer.apple.com/help/app-store-connect/manage-app-information/overview-of-export-compliance/)
требует определить статус bundled encryption, а не перенести exemption старой сборки.
Условия [Cloudflare](https://developers.cloudflare.com/1.1.1.1/privacy/public-dns-resolver/),
[Google DNS](https://developers.google.com/speed/public-dns/privacy) и
[Resend](https://resend.com/security/gdpr)/[subprocessors](https://resend.com/legal/subprocessors)
подтверждают описанные в EN response пределы/исключения. Они не подтверждают
план TeaVPN, физическую страну каждой DNS-копии или фактическое удаление.

Telegram не ограничен login: `telegram_bot.py:handle_xray_new` отправляет по
запросу subscription URL с `sub_token`; `handle_xray_status` — expiry/traffic.
Пути подтверждены также в API/LV2 deployed-source snapshots, не исполнением
команд бота из личного Telegram. Это потенциальная передача VPN access credentials
и account metadata; EN/RU reply/Notes уточнены. VPN packets/history через эти
bot paths не отправляются. Такой flow требует отдельного5.4 анализа.

Current Resend subprocessor register16.12 датирован09.12.2026: Turbopuffer есть,
Elastic не перечислен. Старый список в историческом приложении ниже не является
актуальным register. Новая проверка не устанавливает enabled features аккаунта.

## Матрица VPN-данных текущего Build 11 / production

| Тип | Временная обработка и сервер | Сохраняется сейчас / остатки | Срок и цель |
| --- | --- | --- | --- |
| Исходный IP | Да, API/VPN получают сетевой источник | Security/UFW BLOCK IP, anti-abuse hashes, старые файлы/copies; current raw Nginx off | Защита/сеть; агрегат guest signup 2 дня, прочие сроки не подтверждены как общий предел |
| Выходной IP | Узел использует свой адрес при forwarding | Инфраструктурная конфигурация, выбранный узел/страна могут связываться с usage | Маршрутизация/учёт; общего срока нет |
| История сайтов | Ресурсы нужны для передачи пакетов | Live domain/Xray history collections теперь 0; связанные старые файлы/backup/retired scope остаются | Current collector source retired; общая конечная дата copies не установлена |
| Домены/DNS | Да, tunnel/resolvers; Cloudflare/Google получают queries/metadata | Две DNS-коллекции 0; собственный per-query сбор current nodes off; старые files/provider scope отдельно | Forwarding/resolution; provider terms/исключения в response, свои конечные copy deadlines не подтверждены |
| IP назначения | Да, VPN routing | UFW blocked-packet destinations и старые сетевые copies могут сохраняться | Безопасность/маршрутизация; общего предела нет |
| Содержимое трафика | Да, для forwarding; HTTPS сохраняет собственную защиту сайта | Payload recording в reviewed active paths не обнаружен; все старые архивы не просмотрены | Не утверждать отсутствие любой инспекции/всех логов |
| Время подключений | Да, lease/start/activity/expiry | Account/Brew/VPN usage и leases, а не полная per-flow история | Доступ/расчёт времени/диагностика; нет общего final TTL |
| Объём трафика | Да, counters/stats | Usage/accounting totals; очистка истории их не затронула | Квоты/учёт/защита; общего срока нет |
| Профили и их ID | Да, авторизация на backend/узлах | Активные profiles/config и ссылки в usage/остаточных копиях | Выдача/отзыв доступа; целевой purge не удалял profiles |
| Аккаунт/устройство | Да, app/backend/выбранный login provider | Account/guest/install/device/session IDs; pseudonymous не anonymous | Login/access/anti-abuse; session 24h + 7d post-expiry cleanup, прочие записи дольше |
| Диагностика | Да, служебные errors/OS/SSH/firewall | System/security и старые logs; retired NL2 raw Xray/Nginx выключены 15.12, прежние файлы сохранены | Защита/support; новые log-retention limits не deployed |
| TEA BREW guest | Да, guest secret/token и подтверждённые server events | Game/progress/taps/time/lease/ledger/risk records; ordinary deletion частичный | Расчёт времени/прогресс/anti-cheat; granular deletion есть, полный deadline не установлен |


## Граница исторических материалов

Ниже сохранены предыдущие этапы Build 10/9. Их слова «текущий», номера архивов,
старые FAIL/PASS и CI Billing относятся к указанным историческим этапам.
Для Build 11 имеют приоритет эта сводка, FINAL_RELEASE_STATUS и artifact manifest.

---

# Историческое дополнение: предыдущий кандидат Build 10

Текущая Build 11 сводка выше имеет приоритет. Старые failures и
артефакты сохранены для аудита; они не описывают новый signed candidate.

- Source подписанного кандидата: `7cef200670cdc729eff595780b59eba051f4f52a` (чистое дерево при archive).
  Archive `mobile/ios/build/app-store/20261216-042234/TeaVPN.xcarchive`;
  IPA `mobile/ios/build/app-store/20261216-042234/export/TeaVPN.ipa`;
  SHA-256 `01e3d1a6e4576d15b2de856ce8a0e148c9b9f457bf845184c6101cfe60d7c592`. Disclosure `2026-12-15.2`.
- System-verified Apple TLS + loopback VLESS/Mux исправили наблюдавшийся guest
  data plane. На iPhone: 4/4 HTTPS HTTP 200 (literal IP, Cloudflare, ipify,
  TeaVPN providers), authenticated guest state через VPN PASS, KG2 exit/country
  PASS. После Mux: 5 carriers, 0 rejects. До Mux: 32 cap/217 rejects; ранние
  TLS/timeouts не удалены. Registered GB/REALITY, password/account, HTTPS/exit
  PASS; тестовая session отозвана. Это development device checks, не TestFlight.
- Владелец вручную удалил QA-гостя и подтвердил кнопку нового гостя. После
  relaunch: guest_deleted=true, token=false, active identity=false, registered
  account=false; фактический экран показывает результат и CREATE A NEW GUEST.
  XCTest automation mode не включился до test body; automated PASS не заявлен.
- 173 Swift tests PASS; self-signed TLS rejected before VLESS app bytes.
  iPhone Store Preview полный suite: 23 tests/9 expected skips/0 failures.
  Полный iPad Store Preview: 23 tests/8 expected skips/0 failures.
- Все четыре подписи/profile/entitlements PASS; app/tunnel manifest 14/6 types,
  no tracking. Фактические Release bytes не содержат developer QA markers.
  Native library locks/payloads проверены, но whole extension изменился:
  старое сравнение 43 секций с Build 9 относится только к старому archive.
- Production recheck 16.12: API/LV2 health/ready/providers 200, четыре target
  history collections 0, independent registry disabled. Проверка всех трёх
  Mongo replicas после разрешённого purge выполнена ранее 15.12.
- Run 49715719365 failed на generated project; исправлен в 7cef200 и локально
  проверен. Run 49716988933 нового source не стартовал из-за GitHub account
  payments/spending limit (check annotations сохранены). Последний remote green
  49635570963 относится к dd65755. Не переносить его PASS на новый source.
- IPv6 baseline отсутствует; leak freedom не доказана. Wi-Fi/LTE, lock/reconnect,
  interactive Apple/email OTP/Telegram остаются непроверенными. Юридические,
  FileTimestamp/export, providers/retention/backup/restore gates не закрыты.
  Policy не опубликована; Build 10 upload/reply/resubmit не выполнялись.

Private receipts: `artifacts/investor-handoff-20261215/`:
`physical-mux-qa-check.private.json`, `guest-marker-check.json/.png`,
`candidate-system-tls-verification.json`, `native-tls-archive-source.json`,
`native-tls-mux-unit-tests.log`, `store-phone-final.xcresult`,
`store-pad-final.xcresult`, `ci-7cef200-annotations.json`,
`production-alternate-acceptance.json`. Sanitized investor summary:
[VERIFICATION_SUMMARY.json](../../../docs/investor/VERIFICATION_SUMMARY.json).
Transport design and limits: [NATIVE_TLS_GUEST_FIX_20261216.md](NATIVE_TLS_GUEST_FIX_20261216.md).

---

# Продолжение исправлений для передачи исходников в main

15.12.2026. NL2 raw Xray и Nginx logging отключены; до Xray restart 0 клиентов
и 0 установленных TCP sessions, non-log config SHA сохранён; nginx -t/reload PASS.
Старые файлы не удалены. API/LV2 deletion receipt/idempotent retry overlay
активирован после 301 routes/auth/health checks; isolated live guest/registered
DELETE+retry 200, revoked tokens/guest secret 401, granular game records 0.
Опциональный independent registry не включён, complete-erasure deadline не придуман.
Физический TLS PASS после отключения других VPN; guest accrual UI выполнен,
при connect потерян Xcode remote channel. Автономный on-device probe отдельно
получил connected=true, но HTTPS/domain и HTTPS literal IP timeout; VPN success
не заявлен. Post-rollout canary: первый прогон 35/36 (RU3→SG DNS timeout),
повтор 36/36 up=true (2026-12-15T20:17:07.732971+00:00).
Новые receipts: artifacts/investor-handoff-20261215 (приватные), публичная
техническая передача: docs/investor. Артефакты предшествующего финального этапа
ниже исторические; текущий signed candidate 20261215-194829, disclosure .2.

---

# Исторический срез TeaVPN 0.5.0 (10)

15.12.2026. **Приоритет у этого обновления.** Следующие ниже прежние Build 10/9
отчёты сохранены как исторический baseline, а не текущие статусы. Release-ready
не подтверждён; upload/resubmit/public release не выполнялись.

## Выполненное удаление production-истории

Владелец явно подтвердил отсутствие обязательного хранения/holds и разрешил
только manifest SHA `4af00ac2c95f36b5a595d0dc67a48005bd1501ce4db07db45d461e651ba1561f`.
В 19:09:54 UTC (22:09:54 МСК) выполнен majority/journaled commit:
34 580 `client_domains` + 15 581 `xray_activity`; `dns_logs`/`dns_queries` — 0.
Каждый ID и документный hash совпал с согласованным manifest. Protected current
account/profile/balance коллекции не менялись внутри транзакции. Файлы, backup,
старые узлы, provider copies не входили в разрешение и не удалялись.

Первый replica-check после commit завершился ошибкой direct connection; это
не rollback. Apply не повторялся. Затем отдельно проверены API и RU3 direct,
а GB — loopback mongosh на самом GB: **все три member принадлежат teavpn-rs,
четыре целевые коллекции пусты**, primary RU3/secondary API/GB. Последующий
API/LV2 acceptance вновь показывает 0/0/0/0, health/ready/providers 200.
Основание legal-hold review — подтверждение владельца, не независимое заключение.

Receipts в `artifacts/final-release-20261215/`:
`owner-approval.json`, `approved-history-erasure.json`, `history-after-commit.json`,
`gb-replica-check.json`, `production-alternate-acceptance.json`.
Ошибка первого replica-check сохранена отдельно. Напрямую с Mac TLS/SSH probes
failed; через GB альтернативный маршрут успешно проверил сервис. Первые failures
не объявляются outage production и не удалены из evidence.

## Матрица этого исторического этапа

Текущая 13-типовая матрица перенесена в начало этого файла.

## Подписанный кандидат исторического этапа 15.12

Archive: `/Users/nik/Documents/01_project/02.teavpn/mobile/ios/build/app-store/20261215-185531/TeaVPN.xcarchive`.
IPA: `/Users/nik/Documents/01_project/02.teavpn/mobile/ios/build/app-store/20261215-185531/export/TeaVPN.ipa`.
SHA-256: `873f336361be8d978b9ed41590070aa1453d5ccbcce2a972ddac490429f76611`.
Предыдущие `20261215-161401` и `20261215-163415` **superseded**.
Номер 10 подтверждён свободным прямым чтением ASC: загружены только 9/8/7.

Новая необходимая доработка: `RuntimeFlags` в Release всегда false; UI fake
stores/API и live QA launch branch компилируются только DEBUG. Проверены реальные
shipped app bytes: нет -ui-testing/-ui-testing-guest/-live-privacy-qa, fake guest
token, QA Keychain suite или reviewer password. Приватных key/.env ресурсов не
найдено целевым scan. Это ограниченный scan, не математическая гарантия всех секретов.
Release app arm64. Четыре archive/IPA подписи и profile/entitlement/cert checks PASS;
archive Development, IPA Distribution. App manifest 14, tunnel 6, linked/no tracking.
Все 43 PacketTunnel sections совпали с точным Build 9; FileTimestamp/ГОСТ export
classification остаются open. Изменение Swift test flags не устраняет native APIs.

`candidate-verification.json`, `release-content-check.json`,
`production-launch-flags.log`; исходники `RuntimeFlags.swift`, TeaVPNApp и callers.
Xcode открыт с этим архивом; Distribute/Upload/Submit не нажимались.

## CI / тесты / скриншоты

Swift package 170 PASS; AppModel 39 assertions PASS; production-launch-flags
Release + DEBUG PASS; public config/project checks PASS; frontend TypeScript PASS.
Backend 65 и отдельная CI selection 89 PASS из предыдущего прогона применимы:
backend candidate modules с тех пор не менялись, hashes checked-deployer пакета
проверяются отдельно. Remote GitHub Actions не запускался; грязное дерево целиком
не отправлялось в GitHub.

Свежий Store Preview: 23 tests, 9 expected skips, 0 failures. iPad13 privacy: 5/5.
Debug full suite: 23 tests/9 skips/2 failures. Cup timing не воспроизвёлся в
адресном повторе; language failure воспроизведён и установлен по AX frames:
строка y=823..893 была под tab bar y=777..836 на меньшем iPhone. Тест теперь
прокручивает row полностью выше tabs перед tap и проверяет language screen.
Результат адресного повторного прогона — `demo-scroll-fixed.log`/xcresult;
не выдавать его за новый полный Debug run. Product layout/состояние VPN не
подменялись. Полная Store Preview suite проходит на актуальных client sources.

34 новых simulator PNG: iPhone17ProMax 1320x2868 и iPad13 2064x2752, RU/EN,
guest entry/confirm/result. Successful guest UI использует isolated mock API;
это не physical VPN и не production erasure. Старые iPad evidence 1640x2360
superseded. `screenshots-receipt.json`, ZIP в текущем artifact dir.

Physical iPhone новый PASS не получен: прежний bootstrap/TLS -9816 и utun5[lte]
сохранены. Ожидается подтверждение отключения других VPN/фильтров/готовности
телефона; личный аккаунт не использовался. Wi-Fi/LTE, lock/reconnect, external
Apple/email OTP/Telegram, DNS/IPv6/leaks на physical не отмечены PASS.
Reviewer credentials из актуального ASC проверены по real HTTPS API vhost:
login/account 200, active до 2027-06-08, созданный QA session отозван=200.
Это не интерактивный iPhone login и не все внешние identity providers.

Post-erasure штатный data-plane canary: **36/36, up=true**,
checked_at 2026-12-15T19:27:41.137009+00:00;
`post-erasure-canary.json`. Это сервисная identity, не physical iPhone QA.

## Фактический ASC / политика / юридические условия

ASC 0.5.0 REJECTED, review submission UNRESOLVED_ISSUES, Build 9 attached,
release MANUAL. Existing group TeaVPN Internal найдена, новая не создана.
Build 10 не загружен, в TestFlight его нет. Primary locale фактически en-US,
Utilities сохранена; content rights declaration прочитана. Age rating 4+;
questionnaire advertising=true и contests=INFREQUENT_OR_MILD требуют проверки
под нужной ролью с фактическим поведением (ads SDK нет, prizes не запущены).

Saved App Privacy прочитана: 14 unique categories, 15 purpose associations,
linked, tracking отсутствует, Analytics только User ID. Browsing History не
снята после live purge, поскольку linked copies/external scope не закрыт.
Ничего заново не опубликовано без нужного согласования.

Текущая сессия: DEVELOPER + CLOUD_MANAGED_APP_DISTRIBUTION. Availability/price
возвращают 403, routing pricing ведёт обратно на версию. RUS-only/free заданы
владельцем, но эти live fields независимо не подтверждены. Owner login window
подготовлено в отдельном Chrome profile через task SOCKS; системный proxy не
менялся. Credentials/2FA не запрашиваются в чате.

Русская/английская policies подготовлены и владелец согласился с текстами;
после разрешённого purge обновлён факт удаления, pre-erasure тексты сохранены.
Публикация удержана до подтверждения operator/publisher/legal conditions.
Source `frontend/src/content/legal.ts` теперь согласован с обоими документами;
terms/refund сохранены побайтно относительно pre-task source snapshot.
Policy-only web overlay меняет только privacy literal и добавляет English nav
entry; прочие compiled bytes сохранены, новая website сборка целиком не deployed.

Policy JS SHA `99e7ed720b82988e489fc986d39000a9d09be45b0e030036522f16130e636f77`;
index SHA `06a5d69943ad74ece23897000b01ac2abb129fc814ca934e97d3e22c9fbde0fa`. RU `/legal/privacy`, EN candidate
`/legal/privacy-en`; все 4 local-intercept browser checks PASS без auth/overflow,
все paragraphs отрендерены. Это не live publication receipt. Предыдущий public
index/JS сохранён для аудита/rollback.

У Build 9/8/7 saved usesNonExemptEncryption=false; основание exemption не доказано.
AVISEN certificate не устанавливает отношения с ТОО Skill Genius или территории.
Необходимые решения: `RUSSIA_EXPORT_PUBLISHER_DECISIONS.md` и
`FINAL_OWNER_APPROVALS.md`. No-logs/полный erasure/готовность не объявлены.

---

# Исторический baseline до текущего завершения подготовки

# TeaVPN 0.5.0 (10): исправления, доказательства и остаточные требования

15.12.2026. **Подписанный кандидат подготовлен; к публикации не объявлен готовым.**
Build 10 свободен по подтверждению владельца. iOS-код изменён, а не только
перепроверен. Ни приложение, ни сообщения Apple не отправлялись. Global erasure,
новые сроки, DNS-миграция, policy и registry в production не применялись.
Физические тесты затрагивали изолированное QA-хранилище, не личный аккаунт.

## Итоговая таблица

| Проблема | Исправление / подготовленный результат | Проверка | Подтверждение | Остаточный риск |
| --- | --- | --- | --- | --- |
| Устаревший bundled disclosure | Версия 2026-12-15.1, RU/EN: временная обработка, сохранение, recipients, сроки/исключения, история/retired logging, deletion paths, policy URL | Consent gate/decline/persistence/languages и screenshots в симуляторе проходят | `PrivacyConsent.swift`, UI xcresults, exact IPA strings | Публичная policy пока прежняя; неизвестные сроки/получатели честно раскрыты, но не устранены |
| Нет guest deletion UI | Settings → Guest account and deletion → delete; явный alert confirm/cancel; server result; persistent local marker без token/secret; новая guest identity только по отдельному действию | Unit success/failure/relaunch; simulator cancellation/completion/new-action pass | `BrewClient.swift`, `BrewModel.swift`, `ProfileScreen.swift`, `SettingsScreen.swift`; `simulator-guest-deletion-fixed.xcresult` | Реальный полный физический цикл пока blocked API TLS; server deletion всё ещё частичный |
| Profile не наблюдал загрузку гостя | Profile теперь подписан на BrewModel напрямую | Исправление внесено после первого device run; simulator path повторно проверен | `@EnvironmentObject brew` в Profile | Не выдавать исправление наблюдения UI за исправление TLS/сети телефона |
| В confirmationDialog не было явной Cancel на некоторых presentations | Guest delete переведён на alert с explicit cancel/confirm | Simulator explicit cancellation и completion проходят | Screenshot entry/confirmation/result | AX представляет часть кнопок дважды; тест использует firstMatch, не обход пользовательского подтверждения |
| История в Mongo без конечного срока | Read-only exact manifest 50 161 records; allowlist purge tool, majority transaction, stale-manifest rejection, current protected-data invariant | Реальная isolated Mongo replica set: stale approval отказ, exact scope удалён, активный профиль/баланс не изменены | `privacy_history_purge.py`, `test_privacy_erasure.py` | Production удаления нет; legal holds/остаточные копии требуют отдельного согласования A/B |
| Восстановление удалённого аккаунта из backup | Опциональный независимый signed HMAC ledger с fsync/lock; restore apply/check, latest hash, fail-closed при stale/corrupt ledger и pending external revocations | Guest+registered restore replay, unrelated balance, Apple revoke mock и pending-node gate | `erasure_registry.py`, `privacy_restore_gate.py`; финальная erasure/restore/retry suite 8 tests pass | Не развёрнуто; независимая durability/freshness authority и обязательное включение gate в restore/failover остаются условиями rollout |
| Server deletion не сообщал границы результата | Candidate reply: access_revoked_partial_erasure, request ID при registry, residual categories, null completion deadline | 57 Brew regression tests и 8 erasure/restore/retry tests | Backend payload/hash в approval D | Это не завершённое erasure ledger/leases/финансов/backup; конечный срок нельзя придумать |
| Потерянный DELETE response оставлял устройство с отозванным token | Scoped idempotent retry только для собственной уже удалённой identity с deletion request; первый DELETE сохраняет auth/fresh-login policy | HTTP guest/registered repeated DELETE; state/guest renewal остаются 401; VPN-scoped token не может удалить аккаунт | Дополнительные tests в `test_privacy_erasure.py` | Новый backend route пока не развёрнут; current production не выдаётся за поддерживающее этот retry |
| Неполный retired-server scope | Проверены 5 старых адресов: NL2 доступен, Xray/Nginx/Mongo active, access log растёт; 4 других недоступны | Config clients=0, tail 500: accepted/profile markers=0 | `retired-inspection.json`, `retired-deep.json` | Не доказано отсутствие данных/всех сборщиков на прежних серверах. Ничего там не удалено/не остановлено |
| UFW/system logs | Кандидат journald 14 дней/256 MB/64 MB; отдельный retention/holds approval | Текущие IP/port/time sinks установлены прошлым и свежим snapshots | `deploy/teavpn/privacy/journald-retention.conf`, approval C | Не применено: применение может удалять journals, требует согласования; UFW enforcement не ослаблялся |
| Внешний DNS | Loopback recursive Unbound candidate, DNSSEC/qname-minimisation, query/reply/SERVFAIL logging off, без forward-zone | unbound-checkconf pass; localhost DNS pass; внешняя рекурсия из Docker lab не доказана | `unbound.conf`, `dns-lab-final.log` | Не мигрировано; Cloudflare/Google активны. Own DNS не исключает authoritative/hosting processing и не закрывает 5.4 |
| Продавцы ранее определялись только по ASN | Владелец подтвердил IQHost/Evoxt/xHost24/Hetzner, SERVA/AlfaHost для старых; public legal entities проверены | Supplier URLs/terms прочитаны | Раздел поставщиков ниже | Orders/DPA/staff/snapshots/physical storage не подтверждены полностью |
| VPN-сеть | Повторный штатный canary через сервисную identity | 36/36, up=true, checked_at 2026-12-15T16:35:50.711754+00:00 | `live-canary.json` | Не доказательство iPhone tunnel, IPv6/leak или всех carrier networks |
| Физический iPhone | Подписан dev QA build, отдельные preferences/guest Keychain, owner credential store не загружается | Device run выполнен; bootstrap/TLS проверки failed до гостевого VPN/deletion. TLS −9816 к API, маршрут utun5[lte] | `physical-privacy-brew-entry.xcresult` | Подтвердить состояние другого VPN/фильтра и повторить. Не отмечать VPN/Brew/deletion/IPv6 физически PASS |
| Финальная поставка | XCArchive + exported IPA 0.5.0 (10), app/extension signatures/entitlements/profiles/certificates checked | 4 valid signatures, signer в profile, certificate dates valid; 43 tunnel sections identical to Build 9 | `candidate-verification.json` | Подпись не доказывает privacy compliance; FileTimestamp/ГОСТ classification остаются open |
| AVISEN / Skill Genius | Оператор и реквизиты не менялись; отдельное согласование полномочий | Владелец ответит позднее | Ответ владельца в этой задаче | Organization/publisher rights/territories/licensing не закрыты технической подписью |

## Финальный подписанный кандидат

- XCArchive: `mobile/ios/build/app-store/20261215-163415/TeaVPN.xcarchive`.
- IPA: `mobile/ios/build/app-store/20261215-163415/export/TeaVPN.ipa`.
- IPA SHA-256: `1364385e26aaa4f44b525d597637d757a4d99533e4b2e7a5774cd35eeeb69155`.
- Archive — Apple Development/get-task-allow=true; exported IPA — Apple
  Distribution/get-task-allow=false. Не называть archive distribution-signed.
- Из exported IPA извлечён signer certificate: CN `Apple Distribution: AVISEN -
  Alta Vista Innovation Society European Network (GYKLS69DQ3)`, O `AVISEN - Alta
  Vista Innovation Society European Network`, OU/UID GYKLS69DQ3, C=US. Это
  независимое подтверждение signing identity, не основание объявить её тем же
  юрлицом, что ТОО Skill Genius, и не country-of-storage evidence.
- Все target versions/builds 0.5.0 (10), Team GYKLS69DQ3, VPN entitlement и
  app/shared Keychain groups разрешены соответствующими profiles.
- Manifest app 14 collected types, tunnel 6, linked=true/tracking=false;
  User ID Analytics только в app. Полная 35-category таблица — APP_PRIVACY_FINAL.md.
- Core/ГОСТ locks и native libraries проходят release preflight. Все 43 секции
  PacketTunnel совпали с точным exported Build 9; криптография не удалялась и не
  заменялась. Это не заключение об export exemption или approved FileTimestamp
  purpose. Прежнее `NATIVE_EXPORT_BUILD9_20261215.md` остаётся применимым к этим
  native bytes; произвольный reason/exemption не добавлялся.

Ранний archive `20261215-161401` создан до исправления Profile observation/alert
и уточнения retired scope; **superseded, не финальный кандидат**. Единственный
итоговый кандидат — путь `20261215-163415` выше.

## Тесты и реальные границы

- Swift package: 170 passed, `swift-final-test.log`.
- Brew backend: 57 passed; erasure/restore/retry: финальные 8 passed, combined с Brew 65 passed; CI backend selection дополнительно 89 passed.
- Offline checks: Core 145 assertions; AppModel 39; Router 249/39 tests;
  Native Account 226/32; Phone VPN 31/9; pinned Apple core macOS load/start/stop pass.
- UI: consent/language/persistence/decline/screenshots проходят. После исправления
  alert selector guest cancellation/deletion/result — 1/1 pass в отдельном run.
  Первые runtime bootstrapping/AX failures и ранние failed runs не скрываются.
- Full StorePreview iPhone simulator CI: 23 tests, 9 expected skips, 0 failures;
  физический failed run считается отдельно. Итог также в BUILD10_FINAL_REPORT.md. Локальные проверки не объявляются
  выполненным remote GitHub Actions run. Push/PR/CI dispatch не выполнялись.
- Реальная внешняя Apple/email/Telegram авторизация тестовыми аккаунтами этой
  задачей не подтверждена. Синтетические transport/auth tests и наличие live
  provider config не равны успешному интерактивному входу. Личные Apple/Telegram
  credentials владельца не использовались.
- Физический прогон failed до загрузки настоящей guest state; обычный/бесплатный
  VPN, расход времени, registered/guest deletion и IPv6/leaks на iPhone не PASS.
  Ни macOS core, ни canary не заменяют эти пункты.

Скриншоты: `artifacts/build10-privacy-20261215/screenshots/`, архив
`TeaVPN-Build10-privacy-screenshots.zip`, receipt `screenshots-receipt.json`.
34 PNG: RU/EN disclosure и guest entry/confirmation/result сняты в iPhone/iPad
симуляторах; iPad privacy suite 5/5 PASS. Успешный
guest UI run использует отдельный mock API; это UI evidence, не production erasure.
Физические failure attachments/diagnostics приватны и не входят в пакет screenshots.

## Новые подтверждения поставщиков

| Продавец / публичное юридическое лицо | Подтверждённые владельцем адреса / роль | Физические страны и processor terms |
| --- | --- | --- |
| IQHost / ООО «Ай-Кью Хостинг», ИНН 7722378860 | 193.106.175.36/.39/.37: main API, RU3/RU4; DB на API/RU3, local backup API | RU service labels; применимые orders/DPA/staff/snapshots отдельно. Public website policy не аттестует все VPN user data |
| Evoxt Sdn Bhd, 1512671-D | 23.27.25.109, 166.0.23.162, 166.88.4.145: DE3/LV2/GB; standby/offsite LV2, replica GB | DE/PL/GB по каталогу, не все physical copies. Public 3-year account/18-month other provider records не сроки VPN Mongo/backup |
| xHost24 s.r.o., Czech Republic | 168.222.183.204: DE4; underlying OVH network | DE по catalog/geo; заказ и все snapshots/storage не аттестованы. Не подменять seller на OVH |
| Hetzner Online GmbH | 2.29.223.215, 5.223.78.246: FI/SG | Service FI/SG и infrastructure metadata; конкретные order/DPA/copy guarantees не получены |
| SERVA ONE LTD, Company No. 14703681, England | Старые 45.129.242.244, 191.101.184.78, 62.192.174.21 | Старые DE/PL/LV labels, диски/копии не проверены из-за SSH close; company country не storage country |
| AlfaHost LLC, Georgia ID 400433090 | Старые 144.31.178.194, 144.31.24.103 | EE/NL labels; NL2 доступен, EE key denied. Public technical logs обычно до 90 дней, security до 1 года, support до 2 лет с исключениями; не переносить эти сроки на guest VM contents |
| KG nodes under TeaVPN operation | 195.38.165.81/.108 | Владелец указал NDA; не заявлена доказанная собственность/no third parties. Public ASN attribution не раскрывает закрытого контрагента и не заменяет проверку processor chain |

Источники проверены 15.12: [IQHost](https://iqhost.ru/docs),
[Evoxt](https://evoxt.com/privacy-policy/), [xHost24 offer](https://xhost24.com/offer.php),
[privacy](https://xhost24.com/privacy.php),
[Hetzner](https://docs.hetzner.com/general/company-and-policy/data-protection-at-hetzner/),
[SERVA](https://serva.one/legal/), [AlfaHost](https://alfahost.io/privacy).
Договор конкретного аккаунта, положение заказа/дата-центр, DPA, provider backup
retention, персональный access roster и его исключения полностью не получены.
Письма поставщикам/юристам/Apple не отправлялись.

## Действующее production и подготовленные изменения

Свежий fleet receipt `current-fleet.json` подтвердил доступность 11 текущих
хостов и отключённые current history guards/logging; история count/max такая же,
как в предыдущем ответе. Canary 36/36 не изменяет quotas/customer profiles.
Это были read-only inspections и штатные service probes. Деструктивный purge и
новые retention config не применены. Источник backend-пакета и production не
подменяются: active auth SHA 86cacf…; candidate auth SHA 14f2801f1fa0….

`production-payload.tar.gz` содержит три изменённых Python-модуля, пять
обязательных неизменённых baseline-модулей из совпадающих live API/LV2 и
штатный `schema_version=1` manifest; `validate_payload()` checked-deployer PASS. SHA
`742a5b8c1db4f0df6be6142d41988b5d3d3132d644c55c9b7e52d8ae4c46dcf8`.
Без настроенного независимого registry изменения уточняют deletion receipt
и добавляют scoped DELETE retry;
полный erasure или restore guarantee в текущем production не объявлены.

Точный history manifest SHA:
`4af00ac2c95f36b5a595d0dc67a48005bd1501ce4db07db45d461e651ba1561f`.
Файловый inventory SHA:
`8593f73044275e499f413f84e3983b67caa8b6b9e25987d9e99fd10fe46e056b`;
419 файлов на 11 текущих хостах, contents каждого архива не проверены для удаления.
Точный scope/порядок/основания/holds — PRIVACY_PRODUCTION_APPROVAL_BUILD10.md.

Обновлённая policy подготовлена, не опубликована; `frontend/src/content/legal.ts`
не переписывался этой задачей. Старые коммерческие положения и реквизиты
сохранены в новом тексте. Издатель AVISEN не заменён автоматически на оператора.
Реальные ASC labels/Notes/upload state не прочитаны; owner confirmed Build 10 free.
App Privacy table/manifest согласованы локально; это не receipt сохранения ASC.


### Подготовленный пакет публикации policy (не применён)

`artifacts/build10-privacy-20261215/policy-publication-candidate/` содержит
`index.html` и `/static/js/main.privacy-286831ed6cb5df9f.js`.
JS SHA-256: `286831ed6cb5df9f12438298df7f01f1fa871e6b5d2eeac5d53f121e34a2387e`.
Index SHA-256: `5cdf40d4d20ed8920927cc82f9a1d687303fc9d39925432d1ca2a69723ef5578`.
Исходный JS SHA `a0a4a9632408ef1417527494bf8edc3920e6ccc048cf3c605cd5f680b3f6d33f`,
index SHA `7935bdc735f25e21519ebc67e14bb9bb251d23fb2ee046c4150ec0445eaa9fe4`.
Перед применением на каждом live root повторно проверить эти baseline hashes;
при расхождении остановиться. Новый asset устанавливается до atomic index switch,
старый сохраняется для rollback. Оба live roots и публичный URL проверяются после
публикации; prepared receipt не заменяет эти проверки.

Acorn AST заменяет только literal `LEGAL_DOCS.privacy`; остальной JS побайтно
сохранён, коммерческие условия не меняются. Точный текст — PRIVACY_POLICY_FINAL.md,
без owner-facing preamble. Browser local-intercept проверка: страница 200 без
авторизации, все подготовленные абзацы видны, mobile overflow отсутствует.
Это **локальная проверка подготовленного текста**, не receipt публикации.
Публичная страница продолжает возвращать прежнюю редакцию.
Подтверждения: `policy-publication-receipt.json`, `policy-browser.json`,
`policy-rendered-prepared.txt`, `policy-prepared-mobile.png` в том же artifact dir.

Внешние DNS/Apple/Telegram/Resend/X-Hub и их ограничения остаются такими, как
подробно описано в английском ответе и в историческом baseline ниже. Новый
Unbound — проверяемый кандидат, не production обещание. [Unbound manual](https://unbound.docs.nlnetlabs.nl/en/latest/manpages/unbound.conf.html).
[Apple 5.4](https://developer.apple.com/app-store/review/guidelines/#vpn-apps)
не содержит автоматического разрешения любой third-party processing по названию
«hosting» или по пользовательскому согласию. Это отдельный открытый вопрос.

Далее сохранён исходный технический baseline Build 9 для всей 12-category data
matrix, первоначальных logging/TTL/role/backup receipts и критериев Apple.
**Это исторические сведения проверки Build 9, не утверждение, что Build 10
не менялся. При расхождениях приоритет у обновления Build 10 выше**, включая
retired NL2, owner-confirmed sellers, новый UI и новые tests/artifacts.

---

# Исторический baseline: TeaVPN 0.5.0 (9)

Проверка 15.12.2026, МСК. Основные свежие снимки: 13:09–13:12 UTC
(16:09–16:12 МСК), затем адресная проверка transports/syslog. Ответ Apple не
отправлен; ASC, production, тарифы, policy и IPA этой задачей не изменялись.
Факт отправки Build 9 и текст отказа приняты из сообщения владельца.

**Вывод:** ответить на информационный запрос 2.1 можно для существующего Build 9.
Подтверждать готовность к одобрению и полное соответствие 5.4 нельзя. Исправление
встроенного disclosure и доступного гостю удаления требует следующей сборки при
текущей архитектуре приложения. Публикация policy, Notes и серверные изменения
не меняют встроенные bytes. Ни один из этих пунктов не является утверждением,
что Apple уже потребовала конкретную новую сборку: получен запрос информации.

## Границы доказательств

Непосредственно проверены SSH-конфигурации/процессы/метаданные журналов всех
11 текущих хостов; runtime Xray на 10 VPN-узлах; оба развёрнутых API и источники;
43 коллекции MongoDB на обоих API; состав replica set; backup source/receiver;
публичные HTTPS bytes; финальный IPA. Упоминание `all` ниже ограничено именно
этим текущим реестром, а не всеми когда-либо арендованными машинами.

Два снимка подтвердили отсутствие роста истории и проверенных `.log` файлов за
около 174 секунд. Это ограниченное наблюдение при текущей нагрузке. Не проводились
полный анализ каждого исторического journal/archive, извлечение contents всех
backup, проверка кабинетов хостеров, внешних DNS-логов, физического дата-центра
или новый тест на телефоне. Не запускались принудительное удаление/ротация,
restore в production, рассылка, пользовательский login или создание fixtures.

Сохранённые receipts прошлой задачи используются только как прежние испытания;
ниже они отделены от текущих read-only подтверждений. Нельзя считать старый
отчёт доказательством неизменного production без свежей проверки.

## Реестр действующей инфраструктуры

| Хост | Проверенная роль | Адрес | Размещение по текущему сервисному реестру | Идентификация инфраструктуры |
| --- | --- | --- | --- | --- |
| API | Backend, Mongo replica, local backup | 193.106.175.36 | RU, не физическая аттестация | IQHost, AS50465 |
| RU3 | VPN ingress, текущий Mongo PRIMARY | 193.106.175.39 | RU | IQHost, AS50465 |
| RU4 | VPN ingress | 193.106.175.37 | RU | IQHost, AS50465 |
| DE3 | VPN exit | 23.27.25.109 | DE | Evoxt, AS149440 |
| DE4 | VPN exit | 168.222.183.204 | DE по IP-геолокации | OVH, AS16276; имя в каталоге `Germany · xHost24` — возможный продавец, договор не установлен |
| LV2 | Standby API, VPN exit, offsite backup | 166.0.23.162 | PL / Warsaw; прежнее LV-имя не страна | Evoxt, AS149440 |
| GB | VPN exit, Mongo replica | 166.88.4.145 | GB / London | Evoxt, AS149440 |
| FI | VPN exit | 2.29.223.215 | FI / Helsinki | Hetzner, AS24940, прежнее DMI/cloud подтверждение |
| SG | VPN exit | 5.223.78.246 | SG | Hetzner, AS215859, прежнее DMI/cloud подтверждение |
| KG1 | VPN exit | 195.38.165.81 | KG / Bishkek | ASIAINFO, AS8511 |
| KG2 | VPN exit и активный TEA BREW node | 195.38.165.108 | KG / Bishkek | ASIAINFO, AS8511 |

Сетевые владельцы — из `artifacts/privacy-policy-20261214/network-owners.json`;
текущие адреса/статусы/назначения перепроверены. ASN не доказывает договорную
entity, наличие DPA, страну дисков, срок snapshots или предел доступа сотрудников.
`xHost24` не исключён из списка потенциальных получателей только потому, что
ASN относится к OVH. Аналогично возможны другие неподтверждённые реселлеры.

В `nodes.json` остаются старые NL2/DE2/PL. Свежие `public-nodes.json` и Mongo
`servers` помечают старые адреса retired; `retired-drain.json` содержит done для
этих трёх адресов. Они не включены в десять текущих VPN-узлов. Прежний отчёт
`docs/VPN_NODE_REPLACEMENT_2026-11-17.md` прямо говорит о сохранённых дисках/файлах
и неотменённой аренде. Стирание/доступ/остатки старых хостов в этой задаче не
подтверждены. Их нельзя исключить из исторического retention scope.

Replica set проверен на обоих API: `mongo-ru` SECONDARY, `mongo-ru-ingress`
PRIMARY, `mongo-gb` SECONDARY, health=1 у всех. `/etc/hosts` связывает их с
основным API, RU3 и GB соответственно. Это три копии БД, включая старую историю,
а не отдельная изолированная база каждого API. Standby использует тот же набор.

## Матрица фактических VPN-данных

«Нет конечного срока» означает отсутствие подтверждённого исполняемого предела,
а не утверждение об обязательном вечном хранении. «Не найдено» не является
абсолютной гарантией отсутствия неизвестного внешнего/старого механизма.

| Данные | Временная обработка / передача | Фактическое сохранение | Реальный срок | Цель и граница утверждения |
| --- | --- | --- | --- | --- |
| Исходный IP пользователя | Сетевое соединение с API/VPN; IP доступен принимающей стороне. API использует IP в anti-abuse | `router_rate_limits` сохраняет digest(actor) с включённым IP, не raw actor; signup-network в Brew — HMAC. Действующие firewall BLOCK logs содержат raw source/destination IP/port/time; старые сетевые файлы и диагностика тоже могут содержать адреса | Rate-limit до Date `purge_at` по окну конкретного запроса; signup aggregate 2 дня. Профильный HMAC, история, journals/копии не покрываются общим сроком | Установление соединения и защита от накрутки/частых запросов. Неверно говорить «IP никогда не хранится» |
| Выходной IP | Узел использует свой адрес; получатель трафика видит адрес выхода | Конфиги, каталог, canary/health; профильные usage/last-node записи позволяют связать узел с использованием | Конечного общего срока конфигов/usage/health не подтверждено | Маршрутизация, выбор выхода, диагностика. Это не доказательство отдельной полной таблицы source↔exit для каждого потока |
| История сайтов | Новый собственный сбор Xray/API выключен; сопоставление реестру также выключено | `client_domains` 34 580, `xray_activity` 15 581, старые файлы/backup. Domain/UID/hits/dates и destination/profile в отдельных категориях | Ни у одной из двух history collections нет TTL. Старый 90-day cleanup недействителен после early return collector | Историческая диагностика/сопоставление реестру; для текущего расчёта времени/байтов не нужно. Конкретное основание дальнейшего хранения и дата erasure не установлены |
| Домены и DNS-запросы | Разрешение/кеш в памяти, DNS к Cloudflare/Google; часть Xray inbounds использует HTTP/TLS sniffing `routeOnly` | `dns_logs`=0, `dns_queries`=0; старые domains/возможные dns mappings остаются. Внешние resolver logs отдельно | Live cache — до expiry/освобождения, единый измеренный TTL не установлен; исторические данные без конечного срока; сроки DNS см. ниже | DNS и маршрутизация. Наличие нулевой DNS collection не доказывает отсутствия доменов в другом хранилище |
| IP назначения | Реальное forwarding и маршрутизация, могут передаваться между VPN-входом/выходом | Старый `xray_activity`, raw files; новый destination-history путь выключен | У старых records нет TTL; файлы/архивы отдельно | Доставка пакетов; прежний enrichment больше не используется |
| Содержимое сетевого трафика | Пакеты проходят через клиентский tunnel и VPN-серверы. TLS/HTTP host sniffing может читать доменные заголовки | Запись packet payload/pcap в изученных активных путях не найдена; процессов tcpdump/tshark/dumpcap/ngrep в момент проверки не было | Нет обнаруженного payload store; кратковременные буферы не дают общей гарантии срока | Передача по запросу пользователя. Нет оснований обещать отсутствие любой inspection; HTTPS сохраняет собственную защиту, HTTP payload не становится end-to-end за счёт VPN |
| Начало/окончание подключения | App/extension lease, heartbeat, disconnect, node receipts | Brew lease created/expires/status/active_ms; профиль last_seen и traffic timestamps. Полного per-flow start/end журнала не доказано | Lease expiry ограничивает доступ, но `brew_leases` не имеет TTL | Контроль авторизации, расход бесплатного времени, отзыв доступа |
| Объём трафика | Xray StatsService и Brew node counters передают агрегаты backend | `xray_clients`, `xray_traffic_daily`, `node_traffic_daily`, `traffic_snapshots`, Brew leases/days/ledger | В проверенных этих коллекциях TTL нет | Квоты/учёт и диагностика. Отключение access logs не отключает traffic accounting |
| VPN-профили и их IDs | Credentials выдаются клиенту и VPN-узлам | Keychain устройства, `xray_clients`, узловые config, jobs и backup; гостевые UUID/lease IDs | До отзыва/смены credentials в работе; срок удаления записей/копий не установлен | Авторизация, provisioning/reconciliation. Profile ID может связать старую историю с аккаунтом |
| Account/device IDs | API получает account/guest IDs, installation ID/hash, device/app/OS metadata; выбранный login provider отдельно | users, mobile_sessions, brew_profiles, leases, counters; router ID отдельно | Sessions: 24 часа + 7 дней до purge. Account/profile и большинство производных записей без общего TTL | Вход, права/устройства, anti-abuse. Нет IDFA; псевдоним/хеш не равен анонимности |
| Диагностические журналы | App показывает ограниченные ошибки; серверные health/status/errors/system logs продолжаются | Journald/system logs, health/check collections, старые Nginx/Xray files, router audit и backup. Сторонний iOS crash SDK/upload не обнаружен | Xray rotate 7/nginx rotate 14 + текущий, но это не жёсткий предел; journald MaxRetentionSec не задан в проверенных overrides; остальное без подтверждённого общего срока | Диагностика, работа инфраструктуры. Syslog/kernel/auth logs активны; UFW BLOCK содержит source/destination IP/ports/time. Не обещать, что все ошибки обезличены, или что журналы ОС не содержат IP |
| TEA BREW guest | installation+secret → pseudonymous owner, device hash, IP rate limit и daily HMAC network; taps/timing/game/lease requests к API и KG2 | profile/events/batches/tap_sessions/days/risks/awards/notifications, time lots/ledger, leases и баланс | Aggregate network 2 дня; игровые records/ledger/profile/leases без конечного TTL. `retention_days=30` — срок бесплатных секунд, не срок удаления данных | Прогресс, расчёт времени/usage и антинакрутка. Регистрация необязательна, сбор всё равно есть; claims=0 по текущему inventory |

Источники матрицы — свежие source snapshots обоих API: `services/tea_brew/auth.py`
(guest/rate limits/deletion), `services/tea_brew/service.py` (events/risks/ledger),
`services/tea_brew/vpn.py` (leases/receipts), `services/mobile_account.py`,
`services/router_devices.py`, `traffic_collector.py`, `services/domain_monitor.py`,
`services/xray_log_parser.py`, `dns_monitor.py`, `routes/dns.py`, `routes/xray*.py`.
Клиент: `VPNShared/PhoneVPNContract.swift` и
`PacketTunnel/PacketTunnelProvider.swift`; runtime app loglevel/access/error=none,
NEDNSSettings содержит 1.1.1.1/IPv6 Cloudflare. Подготовленный API config DNS не
следует механически считать фактическим client runtime: projector собирает свой
runtime. Google resolver подтверждён на узлах, а не как отдельный SDK Google в iOS.

## Остановка новой истории и границы журналов

На обоих API `TEAVPN_LEGACY_DNS_HISTORY_ENABLED` в работающем процессе не true;
`dns_history_enabled()` default-off. В активных исходниках collection/parser,
recheck, ingestion/history views защищены guard; обычные history/profiling views
закрываются 410. `reverse_dns()` возвращает исходный адрес, не вызывает внешний
reverse lookup; `ip-api.com` и `socket.gethostbyaddr` в активном parser отсутствуют.
Функции старого парсера остаются на диске за guard — это не физическое удаление
всего старого кода. Оператор с root может изменить guard; запрета на уровне
невозможности изменения конфигурации не заявляется.

На десяти текущих узлах все найденные файлы runtime Xray, включая transient
probe configs при снимке, имеют loglevel/access/error none и не включают dnsLog.
KG helpers/hardener проверены; Brew KG2 генерирует тот же logging none.
На основном API обнаружены старые `node_control.py`/`harden_xray.py`, которые
не проходят проверку раннего disabled-return/принудительного logging none.
На этом хосте нет активного Xray/runtime config; оба работающих API collectors
закрыты guard, а десять действующих VPN-узлов имеют исправленные helpers.
Поэтому это остаточный неактивный механизм и риск восстановления старой
конфигурации, а не доказанный текущий новый сбор. Его наличие не скрыто;
cleanup/защиту от повторного включения следует включить в постоянную remediation.
В `/etc/dnsmasq*` не найдено активного `log-queries`. Это не анализ каждой
возможной библиотеки/system resolver или журналов DNS-провайдеров.

Nginx `-T` на всех 11 хостах: `access_log off`, `error_log /dev/null emerg`,
включая основной guard main/stream. Uvicorn обоих API — `--no-access-log`.
Сравнение первого/последнего снимков: размеры и mtime всех проверенных активных
Nginx/Xray `.log` файлов не изменились; history count/latest также не изменились.
Различается дата устранения: Xray/API — 14.12, оставшийся Nginx main/stream —
15.12. Старое утверждение «все nginx errors выключены 14.12» использовать нельзя.

Journald остаётся активным. На API 1.8G, LV2 1.9G journal storage на первом снимке;
активного явного MaxRetentionSec в прочитанных конфигурациях не найдено. Проверены
последние до 2000 строк по backend, Xray, Nginx, Brew, backup, HAProxy, ingress,
GOST и pinned gateway без экспорта самих строк. В backend API найдено 6 строк
с IPv4, в backup 28; это могут быть инфраструктурные адреса, и подсчёт сам по
себе не идентифицирует их как пользовательские IP. Он не позволяет обещать
обезличивание всех журналов. В tail samples не было Xray `accepted` destinations.
HAProxy имеет syslog directives `log /dev/log`, `log global`; отсутствие
адресов в его journal sample не означает отключение любых HAProxy/syslog logs.
Отдельный receipt `syslog.json` содержит file-log metadata/tail counts и найденные
rsyslog forwarding directives. В найденных rsyslog configs отдельная внешняя
пересылка не обнаружена; локальная HAProxy file directive в receipt не внешний
получатель. Старые записи/другие файлы могут содержать данные.

**Действующее хранение сетевых IP не прекращено полностью:** дополнительная
проверка `firewall.json` показала UFW active/logging low на API и 9 VPN-узлах
(все текущие хосты, кроме LV2). В последних 2000 kernel строках на этих хостах
есть UFW BLOCK с SRC/DST, портами и timestamp; на SG часть tail составляют
другие строки. В выборках UFW ALLOW/AUDIT=0 и profile/email marker=0; это не
доказательство отсутствия пользовательских IP или logging других типов вне
выборки. Входящий DST часто серверный адрес, а не сайт назначения пользователя;
нельзя представлять эти records как подтверждённую новую историю посещений.
Syslog/kernel/auth logrotate настроен weekly/rotate 4/notifempty: это число
архивов, не жёсткий общий срок, и не предел journald/provider copies. Firewall
logging не отключали для ревью. EN/RU reply и Notes явно раскрывают этот факт.

Последние history timestamps на обоих API:

| Коллекция | Count | Последний updated_at | Последний last_seen |
| --- | --- | --- | --- |
| client_domains | 34 580 | 2026-12-14T20:19:28.072572+00:00 | 2026-12-14 20:19:27 |
| xray_activity | 15 581 | 2026-03-17T08:45:03.439361+00:00 | 2026/03/17 08:45:02.022456 |
| dns_logs / dns_queries | 0 / 0 | Нет | Нет |

## Сроки и резервные копии

Свежий inventory 43 выбранных коллекций: 8 имеют TTL, 35 не имеют. Это расширенный
список, не прежние 38 коллекций/30 без TTL и не весь DB inventory. TTL=0 означает
удаление после Date `purge_at` Mongo TTL monitor, асинхронно, не немедленно.

| Категория | Подтверждённый механизм |
| --- | --- |
| Email OTP / Apple requests | 10 минут validity; Date purge, TTL |
| Mobile Telegram requests | 10 минут validity + 1 час до purge |
| Mobile sessions | 24 часа validity + 7 дней до purge, при logout/deletion отзыв раньше |
| Brew signup aggregate | 2 дня; профильный network HMAC этим сроком не покрывается |
| Router support sessions/commands | 7 дней до purge |
| Pairing/rate limits | Индивидуальный Date purge, зависит от операции/окна |
| client_domains | Нет независимого TTL; прежний cleanup 90 дней расположен после отключающего early return |
| xray_activity/traffic/Brew | Нет общего конечного TTL, expiry доступа не erasure |
| Старые logrotate archives | Daily rotate 7 Xray/14 Nginx + current, notifempty; не обещать максимум дней |
| Journald | Фиксированный конечный предел не доказан, есть размерная ротация/defaults |
| Local regular backup | Source API: local_days=7, local_max_bytes=2147483648; 8 файлов включая сопроводительные, oldest≈6.41 дня при снимке |
| Offsite regular backup | Target 10.79.0.12 / LV2 166.0.23.162; retention_days=30, max_bytes=4294967296; 60 файлов ≈30 архивов+hash, oldest≈30.41 дня |
| Newest / ad hoc / retired disks / provider snapshots | Новейший backup сохраняется; разовые/старые/provider copies без общего подтверждённого максимума |

Backup timer активен на source, source и receiver config прочитаны, last-success
receipt сохранён приватно. Реализация `deploy/teavpn/backup.py` включает Mongo dump
и конфигурацию/релиз, шифрует age, передаёт SFTP и проверяет hash. Секрет
расшифрования по существующему runbook принадлежит владельцу и не передаётся
backup receiver; наличие/всех копий самого ключа в этой задаче не инвентаризировали.
Старый `docs/BACKUPS.md` указывает прежний LV; текущий адрес доказан живым config.
Восстановление не выполнялось. Restore suppression удалённых identities не доказан.

## Доступ к истории и удаление

Свежий `usersInfo` Mongo: backend credential имеет readWrite к рабочей БД,
operator credential — root. Это проверка ролей без вывода логинов/секретов.
Доступ к API-хосту позволяет получить backend credential, поэтому запрет UI
history views не равен отсутствию технической возможности чтения истории.
Root/уполномоченные серверные операторы могут читать файлы. База реплицируется
на API/RU3/GB; backups доступны как ciphertext соответствующим операторам.
Точный список людей, доступ реселлеров, гипервизора, snapshots и support у
провайдеров не установлен. Нельзя написать «доступ есть только у владельца».

Развёрнутый `services/tea_brew/auth.py` на обоих API имеет SHA-256
`86cacf1a1ae3af658e18feba8555cde3e218d007893b364a962c9640f5c9c132`.
Свежие source snapshots подтверждают:

- Для registered deletion нужен свежий вход; guest authenticated endpoint
  разрешён (`confirmation=DELETE` на route). Build 9 не показывает полный
  guest deletion flow; в гостевом Profile есть предложение входа.
- Стираются основные email/phone/password/Apple/Telegram/Google login-поля;
  sessions отзываются, profile удалён/обезличен частично, VPN clients disabled,
  Apple revoke/node sync ставятся в очереди; renewals `cancel_requested`.
- Удаляются `brew_events`, `brew_batches`, `brew_tap_sessions`, `brew_days`,
  `brew_risks`, `brew_notifications`, `brew_awards`; очищаются profile device/
  signup/risk fields и encrypted prize contacts; merged guest aliases включены.
- Остаются tombstones/IDs, ledger/lots/leases/score/settlement и часть прочих
  записей; historical network files/DB/backup полностью не стираются.
  В `brew_deletions` по-прежнему 1 запись status=requested. Полный erasure worker
  для этой очереди в snapshot не найден; это не receipt завершённого удаления.

Предыдущее испытание 15.12 на disposable production fixtures:
`artifacts/build9-handoff-20261215/deletion-production-final.json` — guest и
registered DELETE=200, старые tokens=401, семь game groups=0. В текущей задаче
это не повторяли и личные аккаунты/ревьюера не удаляли. Совпадающий активный
snapshot подтверждает наличие исправления, а не универсальный erasure всех
реальных аккаунтов или завершение каждой внешней очереди.

## Получатели и потенциальные обработчики

Страна регистрации компании, IP-геолокация, сервисная страна выхода и страна
физического хранения — разные сведения. Неустановленное ниже не заменено
названием страны юрлица. Передача для авторизации отделена от VPN forwarding;
при использовании авторизации внутри туннеля её сетевые пакеты также идут по VPN.

| Организация/потенциальный получатель | Данные и цель | Физические страны хранения | Срок / степень подтверждения |
| --- | --- | --- | --- |
| IQHost / возможный реселлер | Hosting API/RU3/RU4: VPN network metadata/packets, profile configs; API/RU3 — DB/history, local backup на API | RU по конфигурации, физические диски/копии не подтверждены договором | TeaVPN сроки выше; hypervisor/provider logs/snapshots и договорная entity неизвестны. IQHost public website policy не DPA TeaVPN VPN-пользователей |
| Evoxt Sdn. Bhd. / возможный реселлер | DE3/GB/LV2 VPN; GB DB replica; LV2 standby API + encrypted backup | DE/GB/PL по сервисным меткам; физическое хранение не аттестовано | TeaVPN backup 30-day budget не срок Evoxt. Сроки аккаунта клиента хостера не сроки размещённых данных |
| OVH / потенциальный xHost24 | DE4 packets/addresses/profile config; инфраструктурный доступ | DE только по geo/catalog, не договорная гарантия | Продавец/OVH regional entity/DPA/provider snapshots не установлены; нельзя использовать срок данных клиента хостера как срок VPN history |
| Hetzner Online GmbH / возможный продавец | FI/SG VPN packets, metadata и profile configuration | FI/SG по сервису и прежнему infrastructure attribution; конкретные диски/копии не аттестованы | Public DPA info есть; принятый экземпляр/аккаунт/сроки snapshots не получены |
| ASIAINFO LLC / продавец KG | KG1/KG2 packets/profile configs; KG2 guest UUID/lease/time/bytes | KG по сервису, физические storage гарантии не получены | Применимый договор/DPA/удаление provider copies не установлены |
| Cloudflare, Inc. Public Resolver | Query name/type/answer/timing/network metadata; разрешение DNS | Anycast, точные страны обработки/хранения TeaVPN queries неизвестны | Public limited resolver logs до 25 часов; отдельные sampled-packet исключения, не абсолютное отсутствие исходных IP |
| APNIC Labs | Ограниченный research-доступ к anonymized query names/types/resolver metadata Cloudflare; не client IP | Точная география research storage не установлена | Условия доступа описывает Cloudflare; отдельный полный retention APNIC в этой проверке не установлен |
| Google Public DNS / Google | DNS queries и source network metadata; резолвинг/защита/работа DNS | География конкретных TeaVPN queries не установлена | Temporary logs 24–48 часов с abuse/security исключением; permanent anonymized logs отдельно. Не выбирать срок 48 часов для всех данных |
| Apple, Sign in with Apple | Authorization exchange/code/token/revoke, app/device request metadata; TeaVPN получает verified sub/email при наличии | Исчерпывающий список для этих аккаунтов неизвестен | По сервису Apple, единого подтверждённого срока для потока нет; удаления TeaVPN недостаточно для Apple Account erasure |
| Telegram Messenger Inc. | Optional login, bot/service messages/access/subscription links по командам, support, chat/user IDs/profile. Не автоматический export VPN history | Для UK/EEA signup Telegram указывает Netherlands; для остальных исчерпывающий набор в этом аудите не установлен | Service necessity/cloud history, отдельные security metadata до 12 месяцев; TeaVPN deletion не удаляет автоматически Telegram chats |
| Resend / Plus Five Five, Inc. | Recipient email, sender, subject/body OTP, delivery metadata; доставка кода | США по опубликованным условиям, sending region не переносит storage | Standard plans email/logs 30 дней; Enterprise иначе; backup 7 дней по public terms. Точный тариф не подтверждён; OTP 10 минут не срок письма |
| Recipient mail provider / Apple private relay при выборе | Доставка OTP/поддержки, email headers/body | Зависит от адреса/провайдера; полный список неизвестен | Inbox/message retention пользователя/поставщика; TeaVPN не управляет чужой почтой |
| XHUB PAYMENT SERVICE - FZCO / X-Hub | Отдельный web checkout/renewals: account/registration/contact/order/payment metadata, IP/UA если доступны. В iOS нет checkout; существующие права поступают в account API | ОАЭ — данные юрлица/публичной policy, не подтверждение физического storage | Физические страны/processor retention не установлены, прежний публичный privacy URL недоступен для независимого получения; инструкции не меняют коммерческие тарифы |
| Google identity endpoints | В production есть Google auth/cert code для других поверхностей; Google login не найден как Build 9 option | Для конкретного стороннего аккаунта не установлены | Static presence не доказывает новый iOS auth flow. Live проверенные GOOGLE_CLIENT_ID/TEAVPN_GOOGLE_CLIENT_ID отсутствуют; это не полная проверка всех альтернативных env names/прочих клиентов |
| ip-api.com / reverse-DNS infrastructure | Исторически мог передаваться destination IP для enrichment | Не установлены | Активный parser обоих API больше не обращается; прежние обращения/полученные копии/сроки не аттестованы |
| Public registry endpoints antifilter.download / reestr.rublacklist.net | Download публичного списка; прежнее сопоставление локально; серверный IP и request metadata у endpoint | Не установлены | Presence download code не означает отправку списка посещений. История/recheck закрыты guard; общие provider logs неизвестны |
| Google gstatic / Cloudflare probe endpoints | Инфраструктурные connectivity tests, server/probe IP и запрос фиксированного ресурса | Не установлены | Не доказательство экспорта customer browsing history; собственные endpoint logs у получателей отдельно |
| НБ Казахстана / Банк России, legacy bank APIs | Код курсов nationalbank.kz/www.cbr.ru; legacy Oxypay/Jysan payment modules | Не установлены в этой проверке | Код присутствует, выполнение каждого legacy payment path и новые передачи из Build 9 не доказаны; не выдавать список imports за список активных iOS processors |
| User-selected destination services / authoritative DNS / transit networks | Доставка user traffic, exit IP и передаваемый контент по протоколу; DNS recursion к authoritative servers | Зависит от домена/маршрута; общего перечня нет | Не отдельный рекламный export TeaVPN, но нельзя обещать отсутствие всех третьих сторон в сетевом пути |
| Внешняя диагностика | Рекламный/analytics/crash-upload SDK в проверенных iOS paths не найден | Нет установленного отдельного TeaVPN diagnostic SaaS | Resend infrastructure monitoring subprocessors относятся к Resend; не объявлять их прямыми TeaVPN SDK |

Resend public subprocessor register (проверен 15.12; страница датирована
05.11.2026) перечисляет: Amazon Web Services, Anthropic, Attio, Cloudflare,
Datadog, Elastic, Estuary Technologies, Google, Inngest, Liveblocks, Metabase,
Not Just Tickets (Plain), PlanetScale, Retool, Salesforce (Slack), Snowflake,
Stripe, Supabase, Svix, Tinybird, TypeSafe AI, Vercel. Страница указывает USA для
каждой позиции; это опубликованный register, не независимое доказательство
физического хранения всех данных у каждого. Она не доказывает отправку OTP
каждому поставщику. По опубликованным условиям обычный Emails API не равен
передаче всех писем Anthropic; anti-spam/TypeSafe — отдельная потенциальная
обработка с заявленным TypeSafe zero retention/no training. Уточнить реальные enabled features и применимые subcontractors.
Не называть эту цепочку «данные остаются только у TeaVPN».

## Согласованность disclosure и App Store материалов

| Документ/поверхность | Что проверено | Несоответствие / вывод |
| --- | --- | --- |
| Финальный Build 9 IPA | SHA-256 `f792acef67345d00f1a0ece003b67571d824a34e289e3da62d53170eef1abe9b`; app и extension 0.5.0 (9) | IPA не менялся; наличие bytes не подтверждает текущий статус обработки в ASC |
| Экран Data and VPN | В app executable найдены `2026-12-10.3`, `Network logs retain source IP`, `the server checks domains against a restricted-resources registry`; исходник содержит те же тексты | Противоречит отключению нового history/checks; DNS suppliers/остаточные сроки раскрыты неполно. Нужен bundled text/version update и новое согласие |
| Предварительное согласие | `PrivacyDisclosureScreen.swift`, `PrivacyConsent.swift`: unchecked acknowledgement, decline, блокировка сервисов, локальный version/date | Наличие gate не делает устаревшие сведения актуальными и не разрешает запрещённые 5.4 передачи |
| Published Privacy Policy | HTTPS 200 без auth с обоих серверных vantage; index/main SHA совпали с ранее прочитанным текстом редакции 24.11.2026 | Общие technical/services terms не раскрывают новую полную фактическую VPN-картину, legacy history, DNS/Resend и сроки. Новый текст не опубликован |
| Draft policy | `PRIVACY_POLICY_BUILD9_20261215.md`, `frontend/src/content/legal.ts` | Честно описывает ограничения, но не закрывает сами retention/5.4 проблемы. Нельзя писать Apple, что URL уже обновлён |
| App Privacy, ASC | Локальный `APP_PRIVACY_BUILD9_20261215.md`: 14 select/21 no, linked YES/tracking NO, Functionality, Analytics только User ID | Реальные текущие ASC fields не извлечены. Прежнее подтверждение владельца относится к прошлому набору; требуется сверка владельцем. Категорию Browsing History не снимать в этой задаче |
| Privacy Manifest app | В IPA 14 types, linked true/tracking false; User ID с Analytics; UserDefaults CA92.1, SystemBootTime 35F9.1 | Категории согласованы с локальной App Privacy таблицей, но не доказывают полноту current ASC или 5.4 compliance |
| Privacy Manifest tunnel | В IPA 6 types, linked true/tracking false, Functionality; SystemBootTime 35F9.1 | FileTimestamp не объявлен; прежний native investigation остаётся open, причина не назначалась наугад |
| Прежние Notes | `REVIEW_NOTES.md` содержит инструкции и перечисленные ограничения; его block длиннее компактного итогового поля | Новый `APP_REVIEW_NOTES_FINAL.md` сохраняет основной reviewer path и три VPN-ответа; ровно один готовый текст ≤4000 chars без пароля |

Сам факт временного DNS forwarding не равен Apple `collection`: критерий
off-device retention надо применять ко всей цепочке. Консервативное сохранение
Browsing History основано на старых связанных данных и неоконченной проверке
получателей; это не выдуманное решение Apple о labels для исторических записей.
Manifest не содержит retention/country/processor guarantees и не заменяет policy.

App manifest SHA-256:
`3d08e6569fedd29f4283f7926595237e83acfbf626f70440a0a205b0e6725deb`.
Остальные manifest values/hashes и parsed plists — приватный `ipa.json`.
Публичный index SHA-256:
`7935bdc735f25e21519ebc67e14bb9bb251d23fb2ee046c4150ec0445eaa9fe4`;
JS `/static/js/main.f0e95882.js` SHA-256:
`a0a4a9632408ef1417527494bf8edc3920e6ccc048cf3c605cd5f680b3f6d33f`.
Поиск неэкранированной русской даты в minified JS не нашёл строку из-за encoding;
дата установлена по предыдущему rendered text при точно совпавшем JS hash,
а не по этой неуспешной строковой проверке. Новый browser/device run не заявлен.

## Guideline 5.4 и необходимые действия

[Apple 5.4](https://developer.apple.com/app-store/review/guidelines/#vpn-apps)
требует NEVPNManager, Organization enrollment, ясного in-app раскрытия до
использования, ограничивает продажу/использование/раскрытие данных третьим лицам
и требует обязательства в policy. Формулировка существенно шире запрета рекламы.
Публичное правило не содержит автоматического исключения для любого VPS или
DNS-поставщика. Нельзя выводить допустимость из слова «processor», аренды,
согласия пользователя или наличия ссылки на чужую policy. Копии БД, внешние DNS
и исторический enrichment подлежат отдельному анализу. Текущее отсутствие
доказательств допустимости означает OPEN/BLOCKED, а не установленный Apple
юридический запрет на любой конкретный хостинг.

| Препятствие | Необходимый результат | Нужна ли новая сборка |
| --- | --- | --- |
| Запрос 2.1 о VPN | Скопировать проверенный EN reply и Notes в ASC вручную владельцем | Сам ответ — нет; можно отправить честный ответ с открытыми пунктами |
| Disclosure 5.4 устарел | Новый актуальный bundled текст с точным collection/use/recipient disclosure, версия согласия, проверка до service use | Да при текущем bundled UI; не восстанавливать сбор ради совпадения со старым текстом |
| Guest deletion 5.1.1(v) | Доступный гостю in-app путь удаления auto/guest account и проверка его результата | Да для UI; серверный endpoint уже есть, полного backend erasure ещё нет |
| Старые history/прочие сроки/backup | Утверждённые основания/минимизация, конечный исполняемый retention/erasure с DB/log/replicas/backup/retired/provider scope и restore suppression, receipts | В основном backend/operations; не удалять production по неутверждённым предположениям |
| Поставщики/5.4 | Фактические sellers/resellers, физические страны, DPA/access/subprocessors/snapshots/retention, анализ допустимости потока | Обычно документы/infra; при изменении client DNS/потоков — зависит от реализации |
| Published policy | Проверка конкретной редакции, публикация на обоих live web roots, HTTPS/render verification | Нет, но обновление сайта не обновит embedded disclosure |
| ASC labels и Notes | Сверить реальные saved App Privacy и Notes с фактическим flow; не заявлять автоматически, что они уже обновлены | Метаданные — нет |
| FileTimestamp / встроенный ГОСТ / экспорт | Закрыть отдельное `NATIVE_EXPORT_BUILD9_20261215.md`; не придумывать reason/exemption | Только если требуется изменение shipped bytes; запрос 2.1 сам по себе этого не устанавливает |
| Работоспособность на телефоне | Проверить текущий TestFlight Build 9 после reconnect, HTTPS/DNS/Brew и адресный network QA | Не обязательно; текущие серверные/macOS core-пробы не physical post-fix QA |
| Organization / территории / лицензии | Проверить actual publisher enrollment/права/территории и необходимые разрешения | Досье/ASC; этой задачей не подтверждены |

Письмо честно описывает незакрытые сведения. Оно готово для отправки как
фактический ответ, но не является заявлением об устранении отказа или гарантией
продолжения/одобрения Review. Ответ не утверждает, что Notes/policy уже сохранены
в ASC. Будущие продуктовые планы, не заданные владельцем и не отражённые в
проверенном коде, не выдумывались; запуск призов/новых целей требует отдельного
раскрытия. Никакого изменения VPN только для времени ревью не предлагалось.

## Проверяемые receipts и источники

Свежие подробности только в ignored/private `artifacts/app-review-vpn-20261215/`:

- `fleet-first.json`, `final.json`, `comparison.json` — хосты, runtime logging,
  history, replica status, public HTTPS и неизменность выбранных logs/history.
- `API-baseline/`, `LV2-baseline/` — по 127 файлов реально развёрнутого API,
  manifest с SHA каждого файла; secret env не копировался в эти source snapshots.
- `API-retention.json`, `LV2-retention.json` — 43 коллекции, TTL и даты без
  пользовательских contents; `details.json` — backup/config/provider-host inventory,
  logrotate, journal counts; `transports.json`, `syslog.json`, `firewall.json` — дополнительные sinks.
- `ipa.json` — version/build/hash, parsed manifests, embedded-string checks.
- `validation.json` — итоговые размеры Notes, сверка manifests/категорий,
  хеши документов, проверки отсутствия секретов и точности ключевых утверждений.

Прежние receipts, не новые тесты этой задачи:
`artifacts/build9-handoff-20261215/deletion-production-final.json`,
`fixed-api-native-projection-probes.json`, `production-acceptance-final.json`,
`build9-verification.json`, `policy-public.txt`;
`artifacts/privacy-policy-20261214/network-owners.json` и metadata receipts.
HTTP deletion tests — только прежние disposable fixtures. Sign-in/password
ревьюера из приватного файла не читались/не публиковались этой задачей; основной
login path/expiry перенесены из действующих Review Notes и прежнего receipt.

Официальные источники прочитаны через web 15.12.2026:

- [Apple Review Guidelines, 5.1.1/5.4](https://developer.apple.com/app-store/review/guidelines/),
  [account/guest deletion](https://developer.apple.com/help/app-review/guideline-reference/5-1-1-account-deletion),
  [App Privacy definitions](https://developer.apple.com/app-store/app-privacy-details/).
- [Cloudflare resolver](https://developers.cloudflare.com/1.1.1.1/privacy/public-dns-resolver/),
  [Google DNS](https://developers.google.com/speed/public-dns/privacy).
- [Sign in with Apple](https://www.apple.com/legal/privacy/data/en/sign-in-with-apple/),
  [Apple general policy](https://www.apple.com/legal/privacy/en-ww/),
  [Telegram](https://telegram.org/privacy).
- [Resend retention/storage](https://resend.com/security/gdpr),
  [DPA](https://resend.com/legal/dpa), [subprocessors](https://resend.com/legal/subprocessors).
  Current public GDPR page указывает DPA auto-executed при signup; наличие
  действующего аккаунта не заменяет проверку конкретных terms/plan/features.
- [Hetzner data protection](https://docs.hetzner.com/general/company-and-policy/data-protection-at-hetzner/),
  [Evoxt policy](https://evoxt.com/privacy-policy/), [IQHost policy](https://iqhost.ru/policy),
  [OVH processor roles](https://www.ovhcloud.com/en-gb/personal-data-protection/gdpr/).
  Сайт [ASIAINFO](https://www.asiainfo.kg/) не вернул читаемый применимый DPA.

Прямое получение policy через web-tool не сработало; использованы реальные
публичные HTTPS-запросы с обоих серверных vantage и проверка bytes. Подключённых
document sessions не найдено, ASC read tool/session в этой среде не получен.
Владельцу задан вопрос о договорах хостинга и фактически сохранённых ASC labels;
неполученный ответ не заменяется допущением о подтверждении.
