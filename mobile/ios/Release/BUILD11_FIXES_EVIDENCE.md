# Build 11: исправления внешнего patch и доказательства

17.12.2026: цель изменена владельцем — публикация в App Store, все текущие страны кроме материкового Китая (CHN), без конкурсов. Исходники после Build 11 очищены от оставшихся конкурсных моделей/панели и содержат disclosure 2026-12-17.1. Подписанный локальный кандидат12 подготовлен; проверки и SHA Build11 ниже относятся только к прежнему бинарю. Владелец сообщил о сохранении настроек ASC; независимое чтение значений не выполнено. Upload/TestFlight12 не выполнялись. См. [BUILD12_CANDIDATE.md](BUILD12_CANDIDATE.md). Актуальная инструкция: [APP_STORE_PUBLISH_GUIDE_RU.md](APP_STORE_PUBLISH_GUIDE_RU.md).

16.12.2026. Исходный внешний patch SHA-256
`6519e59fc542180a5dd6013a1828390cda65ea9bc3f83eb56fc1ec53ff10d14e`
проверен отдельно. Перенесены полезные изменения с исправлениями; небезопасные
cleanup/manifest/disclosure/legal statements не принимались.

| Замечание | Исправление / текущая граница |
| --- | --- |
| Dormant history collectors | Из source удалены восемь collector modules, scheduler jobs, node domains action и 32 history API paths. Учет доступа/байтов/времени сохраняется |
| Additive deployment оставлял файлы | Checked manifest v2: точные source SHA/absence pins, ограниченный remove allowlist, точные retired methods; удаление в новом release, предыдущий release и configs сохранены |
| Live source отличался от Git | На API/LV2 активированы payloads через live-preserving three-way merge. Auth/config/subscription baseline сохраняется. Raw source/provenance — только private artifacts; проверяются final hashes |
| Недостаточный TTL coverage | Active sessions не получают expiry marker; heartbeat/admin sync снимают старый marker. Terminal sessions получают BSON date, partial TTL filter исключает active. Tap-session expiry/events/counter writes маркируются серверным временем |
| Произвольные retention defaults | Новые indexes disabled по умолчанию. Явные durations обязательны при opt-in; существующий TTL drift останавливает запуск. Нет automatic collMod/backfill; изменения сроков требуют отдельного reviewed решения |
| Массовая очистка | Внешний destructive script заменён read-only census. Legacy apply/confirm/backfill flags отвергаются до Mongo connection. Разрешённый 50161-record purge завершён ранее и не повторяется |
| Новое No Logs / anonymous / no third parties | Не принимались. Disclosure сохраняет реальные recipients, identifiers, security logs, остаточные copies и ограничения удаления; уточняет выполненный live Mongo purge |
| Договор AVISEN | Не утверждается без подтверждения. В исходном письме Apple три VPN-вопроса; AVISEN выявлена в signing certificate |
| FileTimestamp | Произвольный C617.1 не добавлен. Native libraries/locks не менялись; reachable system-file paths остаются отдельно не закрыты. Нужен vendor/Apple-compatible purpose либо проверенный native rebuild |
| Покупки/незавершённый UI | Убраны purchase CTA, незавершённые settings/demo notifications, prize/league UI и неработающее game-reminders управление. Account access показывает существующие права; тарифы/балансы не меняются. Текст сам по себе не устанавливает 3.1 compliance |
| Территории | Сохранено задание первого storefront: Россия. Countries/prices в ASC не менялись; нужны соответствующие права проверки |

## Проверки source-кандидата

- 173 Swift Package tests PASS, project verification 572 checks PASS,
  config synchronization PASS, Release launch-flags guard PASS.
- Основной backend suite: 228 PASS. Дополнительно 12 retention tests (9 уже
  входят в основной прогон, 3 добавлены после его collection), 4 node-retirement
  safety tests и 88 commerce/native-transport tests PASS.
- iPhone Store Preview полный suite: 23 tests, 9 expected skips, 0 failures.
- iPad: полный Store Preview23 tests/8 expected skips/0fail PASS с Swift -O,
  как в shipping Release; DEBUG/APP_STORE_PREVIEW и все тесты сохранены.
  Первоначальные timing failures и адресные повторы раскрыты в verification.
- Signed Build 11 archive/IPA PASS, exact clean source 89f6419, четыре bundle
  signatures/profiles/entitlements проверены, Release QA markers absent.
  IPA SHA-256: `57a8ed077086761495a40c99c06c082c6d0581129bed84b8ed0edd8d096de581`.
- API/LV2 activation PASS: 8 collector modules и 32 paths absent, 269 остальных
  paths/auth/health сохранены; old immutable rollback releases сохранены.
- На 10/10 current VPN nodes установленный domains helper удалён. Все 10 config
  SHA и Xray PID неизменны, active; никакого restart/config/profile/tariff change.
- После deployment: retention disabled/indexes=0, registry disabled, history0;
  live disposable guest/registered DELETE+retry PASS, старые tokens 401;
  reviewer HTTPS login/account 200 + session revoke200. Canary36/36 up=true.
- 6 download retry tests PASS. Прежний arm64 runner не был назначен; текущие
  Intel runners запускаются. Итог актуального пяти-job CI — ниже.
- Свежий physical Build11 QA: guest4/4HTTPS, registered2/2/exit/session-revoke,
  owner cancel/delete + durable relaunch marker PASS. Consent16.1 в QA store
  подтверждён; старые device reports исключены. Backend7collections0, accounting
  records остаются. См. current verification для тестовых границ.

## Согласованность материалов

Disclosure: `2026-12-16.1`. App/tunnel manifests сохраняют 14/6 типов без tracking.
Browsing History не удаляется только из-за удаления source modules. App Privacy
по прежнему чтению ASC включает Email Address; новое сохранение не выполнялось.
Review Notes укладываются в 4000 символов. EN/RU responses и BUILD11_SUBMISSION
не выдумывают издателя, export exemption или отсутствие provider data flows.

## Внешние условия, которые кодом не подтверждаются

Полномочия AVISEN/Skill Genius, provider contracts/страны/access/retention,
FileTimestamp/export/условия РФ, старые logs/backups/retired copies и independent
restore authority остаются проверяемыми условиями. Операторские ключи/договоры
не публикуются в Git. Blanket deletion не выполнялась. Policy, Apple reply,
App Store upload/resubmit/public release не выполняются до ранее заданных условий.

Primary private receipts: `artifacts/build11-remediation-20261216/`:
`safety-tests.log`, `backend-suite.log`, `retention-extra-tests.log`,
`node-retirement-tests.log`, `commerce-transport-tests.log`, `swift-tests.log`,
`store-phone.xcresult`, `store-pad.xcresult`, `node-retirement-plans.json`,
`API/LV2-merge-provenance.private.json`, `payload-validation.log`.

Дополнительные receipts: `API-activate.json`, `LV2-activate.json`,
`node-retirement-applied.json`, `production-acceptance.json`,
`live-deletion-verification.json`, `review-account.json`, `post-erasure-canary.json`,
`archive-result.json`, `candidate-system-tls-verification.json`,
`store-pad-cup-retry.xcresult`. Не публиковать private raw receipts.

16.12 повторно проверены все три Mongo replicas: четыре target collections=0,
read-only. Исторический run49768335416 на macos-15-intel выявил generated-project
drift; Python test перенесён в Verification, discovery path исправлен.
Прежний arm64 capacity failure сохранён как исторический результат, не ошибка push.

Текущий remote итог: Последний завершённый [CI run 49898033849](https://github.com/nikolasVO/teavpn/actions/runs/49898033849), source `303000d`, итог FAIL: verify/Release build PASS; Store iPhone 23 tests/9 expected skips/0 failures; Development iPhone 23/9/1 (промах acknowledgement tap); iPad 23/8/1 (ожидание landscape layout). Backend: первая попытка остановилась на Docker Hub Mongo image pull до тестов; неизменённый повтор дал 220 PASS. В `182d312` тесты используют явную координату видимого переключателя и ждут landscape до нажатия. Оба исправленных сценария локально прошли по 3 последовательных повтора без ошибок; ни один case не исключён, согласие не предвыбирается, проверки off→on и центрирования сохранены. Полный пяти-job [повтор 49911920668](https://github.com/nikolasVO/teavpn/actions/runs/49911920668) запущен на `182d312`; на момент упаковки in_progress, итог PASS не заявлен.
Policy16.12 RU/EN exact source sync/typecheck PASS, не опубликована.
