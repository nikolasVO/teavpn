# TeaVPN 0.5.0 — оставшиеся блокеры, 10.12.2026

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


**К отправке не готов.** Клиентский код и signed build 7 не изменялись.
Приложение не загружалось в Apple, не отправлялось на Review и не публиковалось.
Тарифы, StoreKit/IAP и юридические названия не менялись.

## Выполнено

- Повторный live privacy-аудит 11/11 хостов; проверка primary backup checksum
  и существующего restore/offsite receipt, nginx и свободного места. Затем
  выполнен новый decrypt/isolated Mongo restore: 7 collection counts и users
  validation совпали. Создана и расшифрована standby code/config copy, 340
  file hashes проверены. Production данные и старые архивы не удалялись.
- Read-only сравнение scope: выявлены **5 действующих mobile-разрешений**,
  которые новый scope запретит; общий rollout остановлен до проверки оснований.
- На 10/10 VPN-узлах подготовлены root-only rollback/candidate copies; все
  прошли `xray -test`. Рабочие конфиги после staging совпадают с before hashes,
  все Xray active. **Restart/activate не выполнялись.**
- Подготовлены log-only rollout tool, API preflight, поэтапный план API/site/
  Xray/nginx с откатом и отдельная процедура согласования старых данных.
- Исправлено удаление linked aliases и merged guest metadata, batches,
  leases/lots/scores/season nicknames; ledger получает корректирующую запись.
  Регрессионный Mongo test проверяет сохранность другого пользователя.
- Проверены pinned libXray/Go 1.27.3/OpenSSL/GOST и imports конечных app/extension;
  найден конкретный нерешённый FileTimestamp случай.
- Единый App Store Connect файл, полная таблица 35 privacy categories,
  field-by-field encryption рекомендации и owner physical QA protocol готовы.

## Проверки

Новый код: `1296da33fa3ecd07e119c74cc90321d6324c41a2`, canonical branch
`codex/ios-release-final-050`, repo `nikolasVO/teavpn`.

Локально: **1692 passed / 22 skipped / 0 failed / 5 warnings**,
`artifacts/release-blockers-20261210/backend-full.log` (125.62 s).
Отдельный release regression: **133 passed**, `backend-final.log`.
Mongo — disposable loopback replica set; production тестами не изменялась.
Skipped tests не выдаются за live/device PASS. Warnings относятся к deprecated
HTTP test/lifecycle API; details в логе. Test container остановлен.

Повторный [CI run 48475294709](https://github.com/nikolasVO/teavpn/actions/runs/48475294709):
**SUCCESS, оба job.** Backend-access: 133 passed / 2 warnings.
iOS: 168 Swift tests; Release app/extension и offline checks прошли.
UI: development iPhone 11 passed + 6 skipped, store iPhone 11 + 6 skipped,
store iPad 12 + 5 skipped; всего **34 выполненных UI case, 17 skips, 0 failures**.
Skips физических сценариев не являются PASS; владелец принял риск NOT RUN.
Run проверен 05:16 UTC; summary `artifacts/release-blockers-20261210/ci-summary.log`.

Прежний IPA повторно проверен: подписи app/extension, Team, profiles,
entitlements, manifests, versions и отсутствие private-key files/PEM блоков;
экспортный ключ по-прежнему отсутствует. Native pinned checks прошли.
Нового signed archive не создавали: клиент/native code не менялись.
Последующее исправление native manifest/library потребует нового build.

## Что не закрыто

| Блокер | Установленный факт / следующий шаг |
| --- | --- |
| Новый сбор VPN history | На production по-прежнему включён. Подготовленные node configs не активированы; API guards не deployed. Нужен rollout P и post-deployment audit через 2 цикла/24 h |
| Совместимость scope | 5 router_operator rights будут запрещены для mobile; 0 active mobile sessions не доказывают отсутствие покупки. Проверить основания и выдать отдельное mobile entitlement только при подтверждённом праве |
| Backups: граница проверки | Primary реально расшифрован/восстановлен в isolated Mongo; standby code/config copy расшифрована, 340 hashes совпали. Полный boot сервисов из standby copy и её offsite размещение не выполнялись |
| Исторические данные | client_domains/xray_activity/raw/rotated logs/journal/backups остаются. Нужны правовое основание/сроки/legal holds и отдельное согласование deletion manifest. Удалений production данных не выполнялось |
| Account deletion end-to-end | Candidate integration зелёный, production deployment и worker/provider/backup erasure receipts не подтверждены |
| Required Reason APIs | stat-family imports в обоих targets, системные resolver/config paths не покрыты подтверждённым FileTimestamp reason. SDK-purpose/Apple clarification или воспроизводимое устранение paths |
| Export/GOST | Uses encryption YES; OS-only NO. Proprietary/standard-only, exemption, ECCN/CCATS/France и документы требуют решения. ITSAppUsesNonExemptEncryption=NO не выставлен |
| Реальный iPhone/iPad QA | Все current build 7 physical cases NOT RUN. Владелец явно решил принять риск выпуска без них; это не PASS. Доступного iPad нет |
| Скриншоты | Собран ZIP 12 guest captures; connected/active entitlement/earned Brew/paid country selector отсутствуют. Владелец решил оставить эти состояния непроверенными, замены макетами нет |
| Издатель / территория / оплата | Случайные данные AVISEN membership, правовая оценка России, существующий paid access без IAP остаются отдельными блокерами. Ничего не подменялось |

## Файлы и артефакты

| Назначение | Путь от корня репозитория |
| --- | --- |
| Единый ввод в Connect | `mobile/ios/Release/APP_STORE_CONNECT_FINAL.md` |
| Production privacy facts | `mobile/ios/Release/APP_PRIVACY_AUDIT.md` |
| Rollout / preflight / rollback / old data | `mobile/ios/Release/PRIVACY_ROLLOUT.md` |
| Поля шифрования / нужные документы | `mobile/ios/Release/ENCRYPTION_FORM.md` |
| Native API findings | `mobile/ios/Release/NATIVE_PRIVACY_AUDIT.md` |
| Протокол владельца | `mobile/ios/Release/DEVICE_QA.md` |
| Full API candidate, **не активировать как P** | `artifacts/release-blockers-20261210/TeaVPN-server-candidate-1296da3.tar.gz` |
| API manifest / validation receipt | `artifacts/release-blockers-20261210/server-candidate.json` |
| Node STATE paths / before/after hashes | `artifacts/release-blockers-20261210/node-staging.json` |
| Проверка active/unchanged после staging | `artifacts/release-blockers-20261210/node-post-staging.json` |
| Native hashes/imports/source receipts | `artifacts/release-blockers-20261210/native-audit.json` |
| Повторная проверка signed IPA | `artifacts/release-blockers-20261210/signed-archive.json` |
| Новое реальное Mongo restore | `artifacts/release-blockers-20261210/backup-restore.json` |
| Зашифрованный standby rollback archive / receipt | `artifacts/release-blockers-20261210/standby-config-code-20261210T050219Z.tar.gz.age`, `standby-backup.json` |
| Актуальный ZIP: medium iPhone / large iPhone / iPad | `artifacts/release-blockers-20261210/TeaVPN-0.5.0-build7-screenshots-fixed.zip` |
| Проверка размеров / SHA-256 нового ZIP | `artifacts/release-blockers-20261210/screenshots-fixed-validation.json` |
| Предыдущий ZIP доступных скриншотов с owner decision | `artifacts/release-blockers-20261210/TeaVPN-0.5.0-build7-RU-screenshots.zip` |
| Пока неполный screenshots ZIP | `artifacts/release-final-20261210/release-screenshots/TeaVPN-0.5.0-build7-RU-candidate-screenshots.zip` |
| Signed IPA, прежний | `mobile/ios/build/app-store/20261210-035957/export/TeaVPN.ipa` |

Full API payload: 140 source files, manifest SHA-256
`83d60f96eee01bae8f09baab8b3d7605a5940b2a65123d6e8cd88f387dc23772`;
TAR SHA-256 `ec36675794ceb976e6ffa70c7564d4bd1034fe1186c023fb0085b9106936b53b`.
Payload прошёл checked deployer validation; live-tree diff и runtime staging
не выполнены. Это не готовность к безусловной активации.

Screenshots candidate SHA-256
`13bef046f82b3403d592c8dbdddaa713f0e6de93021bb83b68635cd72a365cda`:
6 PNG 1320×2868 + 6 PNG 2064×2752, размеры/целостность повторно проверены.
Не называть этот ZIP законченным набором активных состояний.

Новый ZIP для передачи содержит те же 12 настоящих guest PNG + пояснение
owner decision; SHA-256
`7fef95904370f3966c4e95dffabcc5898db1c0c8cae103aa757994cad1805599`.
Решение владельца отложить QA не устраняет membership/privacy/export вопросы.

Исправление формата для секции владельца в App Store Connect: добавлены
6 новых нативных captures iPhone 17 Pro **1206×2622**, Release UI test PASS.
В актуальном ZIP 18 PNG: medium iPhone 1206×2622, large iPhone 1320×2868,
iPad 2064×2752, по 6 на секцию; приложена инструкция с точным соответствием.
Ошибка `File dimensions are invalid` возникла при загрузке large PNG в medium.
Все PNG проверены полным декодированием: RGB без alpha, точные размеры;
для medium пиксели совпадают с исходными captures, large/iPad побайтово сохранены.
58 Swift-файлов клиента capture workspace совпали с текущими исходниками.
CRC ZIP PASS; SHA-256 актуального ZIP
`56c7cfd6a1b456eb4537df8f809f4fbaea3b9ab35391747fcf51ff04ab754b93`.
Просмотрен контактный лист medium: 6 ожидаемых гостевых экранов.
Это исправление размеров; активные состояния и physical QA остаются непроверенными.
Клиентский код и загруженный Build 7 не менялись; App Store Connect не изменялся.

Новый отдельный handoff по App Privacy:
[APP_PRIVACY_CONNECT_FINAL.md](APP_PRIVACY_CONNECT_FINAL.md), обновлён
[APP_PRIVACY_AUDIT.md](APP_PRIVACY_AUDIT.md). Повторная проверка в 16:43 UTC:
9/11 хостов доступны, KG1/KG2 UNVERIFIED; client_domains=34546, история и
access logging продолжаются. Email Tracking NO; Browsing History SELECT.
Purposes сверены с live sources: игровая админская Analytics пока отсутствует
на production, её нельзя переносить из candidate в декларацию. В обоих manifests
остаётся более широкий Analytics purpose у Device ID / Product Interaction /
Other Usage Data. Public policy всё ещё редакции 24.11 без нового iOS-раздела.
Декларация не публиковалась; backend/клиент/production не изменялись.
