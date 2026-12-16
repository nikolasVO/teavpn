# Build 11: исправления внешнего patch и доказательства

16.12.2026. Исходный внешний patch SHA-256
`6519e59fc542180a5dd6013a1828390cda65ea9bc3f83eb56fc1ec53ff10d14e`
проверен отдельно. Перенесены полезные изменения с исправлениями; небезопасные
cleanup/manifest/disclosure/legal statements не принимались.

| Замечание | Исправление / текущая граница |
| --- | --- |
| Dormant history collectors | Из source удалены восемь collector modules, scheduler jobs, node domains action и 32 history API paths. Учет доступа/байтов/времени сохраняется |
| Additive deployment оставлял файлы | Checked manifest v2: точные source SHA/absence pins, ограниченный remove allowlist, точные retired methods; удаление в новом release, предыдущий release и configs сохранены |
| Live source отличался от Git | Подготовлены payloads через live-preserving three-way merge. Auth/config/subscription baseline сохраняется. Raw source/provenance — только private artifacts; проверяются final hashes |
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
- iPad Store Preview и новый signed archive в работе; итог указывается в
  FINAL_RELEASE_STATUS.md и artifact manifest по фактическим receipts.
- Точные планы source retirement получены на всех десяти действующих узлах.
  Они ещё не означают применение. Backend/node production activation оформляется
  отдельно после подготовки проверенного immutable payload.
- iPhone в текущем прогоне недоступен Xcode; разрешённый физический QA
  нового кандидата не объявляется пройденным. Прежний Build 10 physical PASS
  сохранён отдельно; это не автоматическое доказательство нового UI/бинарника.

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
upload/resubmit/public release не выполняются до ранее заданных условий.

Primary private receipts: `artifacts/build11-remediation-20261216/`:
`safety-tests.log`, `backend-suite.log`, `retention-extra-tests.log`,
`node-retirement-tests.log`, `commerce-transport-tests.log`, `swift-tests.log`,
`store-phone.xcresult`, `store-pad.xcresult`, `node-retirement-plans.json`,
`API/LV2-merge-provenance.private.json`, `payload-validation.log`.
