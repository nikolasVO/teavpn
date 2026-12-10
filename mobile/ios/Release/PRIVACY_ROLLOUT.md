# Production privacy rollout — 10 декабря 2026

Статус: **подготовлено, активация не выполнена**. История продолжает собираться.
Общий пакет нельзя активировать до проверки пяти существующих прав mobile;
исправление логирования можно выпускать отдельным пакетом после его preflight.
Исторические записи, журналы и резервные копии этой работой не удалялись.

После первоначального preflight выполнено реальное восстановление primary
Mongo backup (05:00 UTC) и создан/расшифрован отдельный standby code/config
archive (05:02 UTC). Историческая таблица ниже описывает состояние **до** этих
проверок; новые подтверждения указаны сразу после таблицы.

**Выполненное staging:** 04:53:59–04:54:14 UTC на всех **10/10 VPN-узлах**
созданы root-only previous/candidate snapshots и hash receipts, каждый candidate
успешно прошёл `xray run -test`. Меняется исключительно `log`; **activate,
restart и переключение рабочей конфигурации не выполнялись**.
Точные STATE пути и before/after hashes: локальный ignored
`artifacts/release-blockers-20261210/node-staging.json`. На серверах копии находятся
в `/var/backups/teavpn/privacy-node/20261210T0453…` / `…T0454…`.
Receipt не продлевает пригодность baseline: если working config изменится,
activate откажется и потребуется новое prepare.

## Фактический preflight

Read-only SSH-аудит 04:41:13–04:41:23 UTC, 07:41 МСК: API, RU3, RU4, DE3,
DE4, LV2, GB, SG, FI, KG1, KG2 — **11/11 доступны**. Секреты и строки журналов
не включены в отчёт. Receipts: `artifacts/release-blockers-20261210/`.

| Условие | Факт | Решение |
| --- | --- | --- |
| Primary API baseline | `3.1.0-checked-api-20261209T204456Z-24d86761` | Перед staging повторно сверить symlink и tree hash |
| Standby API baseline | `3.1.0-checked-api-20261209T204438Z-7802a31f` | Отдельный baseline, не копировать primary `.env` |
| Primary backup | 03:28:10 UTC; 51 356 088 bytes; SHA-256 совпал с receipt; restore_verified/offsite_verified=true | Свежая копия доступна; это проверка receipt и файла, не новое расшифрование владельцем |
| Standby backup | `last-success.json` отсутствует | Отдельная копия standby code/config и проверка восстановления обязательны. Primary Mongo backup не доказывает сохранность standby-specific configs |
| Disk / nginx | Primary свободно 5 144 354 816 bytes; standby 7 677 308 928; `nginx -t` оба успешен | Повторить непосредственно перед активацией |
| Совместимость | 38 VPN profiles; candidate запрещает scope для 7; production сейчас допускает mobile для 6, из них **5 router_operator будут потеряны**; активных mobile sessions этих владельцев 0 | **STOP для scope-пакета.** Сверить договоры/платежи/выданные права и возможные независимые mobile покупки. Отсутствие сессии не доказывает отсутствие права |
| История | `client_domains` 34 258, `xray_activity` 15 581, privacy module отсутствует на обоих API | Env=false недостаточно для старого кода |
| Xray | Main access/error logs включены на всех 10 узлах | Отключение collector не останавливает запись на узлах |
| Backup retention | Primary local_days=7/max_bytes=2 GiB; LV receiver retention_days=30/max_bytes=4 GiB | Это пределы штатной ротации с сохранением новейшего архива, не гарантия каждого срока. Не запускать retention/backup job вручную: они могут удалить старые production архивы |

Новые backup receipts, owner-only ignored `artifacts/release-blockers-20261210/`:

- `backup-restore.json`: primary encrypted SHA-256
  `16671bedfeb7fd4220b0ab3db26661d76d8dd85ac816c148bd064468f9199dd2`,
  decryption и внутренние hashes подтверждены, реальный isolated Mongo restore
  с oplog, 7 collection counts совпали, users validation true. Приватный ключ
  не передавался на сервер; временный plaintext и test Mongo удалены.
- `standby-backup.json`: файл
  `standby-config-code-20261210T050219Z.tar.gz.age`, 12 892 799 bytes, SHA-256
  `9ac828d3f61250ae76096221a885d280603a72223419dd5550ea0fe42620a163`.
  Сохранены точный standby release, `/etc/teavpn`, nginx/systemd и runtime env;
  decryption и hashes 340 файлов подтверждены. Mongo не дублировалась: primary
  replica-set dump проверен отдельно. Полного boot/запуска standby сервисов из
  архива не тестировали. Новая копия локальная, не offsite; перед окнами
  развёртывания обеспечить её доступность оператору rollback.

Скрипт preflight всё ещё видит отсутствие штатного standalone standby receipt;
новый локальный receipt рассматривать отдельно, не подделывать last-success
и не менять `ready=false` вручную. Scope STOP для пяти прав остаётся в силе.

Совместимость сравнивает существующий `allowed_profile` с candidate
`permits_mobile_export`, не меняет документы. Новый инструмент
`deploy/teavpn/privacy_preflight.py --candidate-scope PATH/access_scopes.py`
запускается `/opt/teavpn/venv-3.1.0/bin/python` на каждом API. Для preflight
старого API candidate module передаётся явно; нельзя выдавать отсутствие
модуля за отключённый сбор. Итоговый `ready=false` — обязательный запрет активации.

## Состав двух пакетов

**P — прекращение новых сетевых историй:** `services/privacy.py`, guarded
DNS/admin/xray/xray_domains routes, `dns_monitor.py`, `domain_monitor.py`,
`xray_log_parser.py`; node helper `node_control.py`; Xray log-only candidate;
проверенные nginx/backend logging changes. В P не включать scope/auth deletion
или изменение тарифов. Не добавлять history opt-in в production.

**S — права/удаление/политика:** `access_scopes.py`, mobile/subscription export
guards, router_provisioning/retail_fulfillment explicit scopes,
`tea_brew/auth.py`; публичная policy из `frontend/src/content/legal.ts`.
S допускается после разбирательства пяти затронутых прав. Не делать массовый
`access_scope=mobile` для router-only, не отменять оплаченные orders/grants.
Если подтверждена отдельная mobile покупка, восстановить её собственное
server-owned право по исходному основанию, отдельно от router credentials;
зафиксировать before/after и проверить native + portable formats.

## Порядок выполнения и проверки

1. Зафиксировать commit/manifest SHA, inventory, оба release pointers, service
   units/env **хешами**, nginx effective config и Xray config hashes. Выполнить
   read-only preflight; отсутствие свежего backup/rollback-state — STOP.
   Получить приватную восстановимую копию standby config/code. Новую backup
   копию создавать путём без pruning; штатный `backup.py` для этого не запускать
   без изменения/проверки retention-поведения и отдельного согласования удаления.
2. Собрать P overlay из **точной live tree**, применяя только reviewed guards.
   Не заменять весь API неизвестной локальной версией. Обязательные файлы
   checked deployer, не входящие в diff, копировать byte-for-byte из baseline.
   Подписать manifest SHA-256 и сравнить diff. Полный S candidate собран отдельно:
   `artifacts/release-blockers-20261210/server-candidate/`; **не активировать его**
   как P, в нём есть scope changes.
3. Использовать `deploy_checked_api_release.py prepare --payload PATH
   --expected-current BASELINE --commit FULL_SHA`. Это staging, не activation.
   Проверить isolated candidate health/ready/OpenAPI и отсутствие потери routes.
   Candidate startup может выполнять фоновые задачи и создавать индексы: до
   его запуска сверить lifecycle effects; prepare не считать read-only DB.
4. Сначала standby, затем primary: `activate TAG`. После каждого — health/ready,
   обычный reviewer login/config, существующая mobile подписка, router grant,
   Brew lease/StatsService/quota. Session tokens/passwords не выводить. Включение
   guard должно возвращать no-store/410 старым history endpoints, сохраняя
   корректную 401/403 авторизацию. Проверить фоновые задачи и cron/systemd units,
   не только HTTP. Прямые DNS/registry reverse lookups больше не выполняются.
5. На каждом VPN-узле подготовить **только log change**:
   `python3 privacy_node_logs.py prepare /usr/local/etc/xray/config.json`.
   Получить STATE; проверить diff: только `log`, byte counters/StatsService,
   users, inbounds, outbounds, маршруты и квоты сохранены. `harden_xray.py`
   меняет также routing, поэтому для этого релиза целиком его не запускать.
   До activate проверить User/Group unit: текущий tool пишет рабочий config
   root:root 0600. Если service не root и не может читать такой файл — STOP,
   сначала согласовать и проверить корректные permissions, не выполнять restart.
6. Canary — резервный узел DE4, убедиться, что он не единственный маршрут
   действующих пользователей. `python3 privacy_node_logs.py activate STATE`.
   Скрипт проверяет SHA/current config, `xray -test`, сохраняет root-only копию,
   атомарно заменяет файл и восстанавливает его при неудачном старте. Restart
   прерывает текущие туннели: требуется окно и последовательное переключение,
   нулевой downtime этим способом не обещается. Проверить реальный HTTPS через
   действующий credential, DNS, IPv6 и счётчики квот. Затем по одному остальные
   exit nodes, RU ingress последними, не перезапускать весь fleet одновременно.
7. Отдельно проверить probe/временные Xray configs (на RU3 найдены configs без
   explicit log). Их генераторы также должны выставлять `access=none,error=none,
   loglevel=none,dnsLog=false`. Не менять production probe во время его работы
   неподтверждённым удалением временных файлов.
8. Nginx: в каждом обслуживающем location/server убрать запись raw IP, URI,
   query, Authorization/cookies/referrer; безопасный вариант — `access_log off`.
   Проверить дочерние overrides через `nginx -T`; root-only config backup,
   `nginx -t`, graceful reload. Error log тоже может содержать клиентский IP/URI:
   либо проверенный sanitiser до постоянного хранения, либо отключение именно
   данного sink. Не считать `error_log ... crit` гарантией отсутствия IP.
   Uvicorn access log отключить; проверить middleware/exception handlers и
   systemd stdout/stderr. Полный blanket journald vacuum/удаление запрещены.
   Operational health/exit codes сохранять без customer destinations.
9. Только после S acceptance собрать и опубликовать новый frontend checked
   static deployer; проверить отрендеренный policy текст без авторизации на
   обоих обслуживающих хостах. Policy не должна обещать прекращение сбора раньше
   фактической проверки. Название оператора не изменять.
10. Повторить fleet-аудит сразу, через **не менее двух циклов collector
    (20–30 минут)** и через 24 часа. Canary делает запросы только к контрольному
    домену; не собирать чужие посещения для доказательства. Сравнить размеры/
    timestamps старых файлов, отсутствие новых rotated destinations, counts
    **и max(last_seen)/update timestamps** Mongo (counts сами по себе не доказывают
    отсутствие updates). Проверить journal, DNS service, backups и sidecars.
    Сохранить sanitized receipt и только тогда обновить App Privacy/disclosure.

## Откат и условия остановки

Остановить rollout при HTTP error regression, изменении доступности страны,
потере легитимного mobile/router права, прекращении quota/lease enforcement,
невозможности проверить backup либо несоответствии hash/current pointer.
API: `deploy_checked_api_release.py rollback TAG`, затем health/ready и права.
Site: штатный rollback checked static deployment к сохранённому release.
Xray: `privacy_node_logs.py rollback STATE`, затем `xray -test`, active и canary.
Nginx: восстановить конкретную копию config, validate/reload.

Откат приложения **не включает Mongo restore**: он перезапишет новые покупки и
прогресс. Не восстанавливать удалённые по запросу пользователя персональные
данные из старой БД. Схема additive, scope не мигрируется массово.
Если старый API вновь собирает историю, сохранять независимо отключённые
node/nginx sinks и заблокировать history ingest/collector до исправления.
Иначе rollback сам возобновит privacy issue; это зафиксировать в incident.

## Ранее накопленные данные

1. Ограничить доступ и использование старых историй, исключить их из аналитики,
   reverse lookup/реестров и exports. Составить inventory Mongo/raw/rotated logs,
   journald, offsite, support exports и копий у processors без выгрузки содержимого.
2. Юрист оператора определяет применимое право Казахстана, стран пользователей/
   обработки и возможные территориальные обязанности, основания хранения,
   legal holds и конкретные сроки отдельно для платежей и VPN истории. Наличие
   юрлица не доказывает необходимости хранения посещений. Универсальный срок
   или обязанность российского VPN-оператора здесь не утверждаются.
3. Подготовить deletion manifest с категориями, временными границами, объёмами,
   исключениями/основанием и перечнем всех копий. Согласовать **отдельно** с
   владельцем. До согласования не запускать deleteMany, truncate, logrotate -f,
   vacuum, backup_retention и не удалять encryption keys.
4. После согласования — dry-run counts, ограниченная проверка, контролируемое
   удаление/обезличивание, аудит receipt без восстановимых customer identifiers.
   Backup expiry/доступ фиксируются отдельно; при restore применить deletion
   journal перед открытием сервиса, чтобы не воскресить удалённые аккаунты.
5. Запрос удаления аккаунта после S действует на собственные identities,
   merged guests, sessions/leases, granular play/contact, VPN/node queues,
   Apple revoke и provider cancellation. Ledger/финансовые основания, history
   и старые backups требуют утверждённой retention/erasure процедуры; не писать
   пользователю «всё удалено», пока её результат не подтверждён.
