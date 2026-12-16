# TeaVPN: безопасное завершение privacy-работ

16.12.2026. Сборка 11 и код deployment не являются подтверждением полной очистки
production. Текущий статус и receipts: `mobile/ios/Release/FINAL_RELEASE_STATUS.md`.

## Что уже разрешено и выполнено

Из live Mongo удалены только 34 580 client_domains и 15 581 xray_activity по
manifest SHA-256 `4af00ac2c95f36b5a595d0dc67a48005bd1501ce4db07db45d461e651ba1561f`.
Все три реплики проверены. Этот apply не повторять. Разрешение не включает
файлы, журналы, backup, retired disks, другие коллекции или произвольный TTL.
Подписки, балансы, VPN-профили и настройки не являются целью очистки.

## 1. Удаление старых сборщиков из активного кода

В текущем исходном коде удалены history/DNS collectors, registry comparison,
соответствующие scheduler jobs и 32 history API paths. Учёт времени/байтов,
авторизация, выдача/отзыв доступа и security checks сохраняются.

Использовать `deploy/teavpn/deploy_checked_api_release.py` с manifest schema 2:

- `files` — hashes каждого публикуемого файла;
- `remove` — ровно восемь разрешённых collector source paths, со старым SHA-256
  либо `null`, если отсутствие также проверено;
- `retire_routes` — точные существующие history paths и методы из allowlist.

Перед подготовкой сверяются текущий release, старые source hashes и методы.
Удаление происходит только в новом клонированном release. Соседние файлы,
конфигурация, user data и прежний rollback release сохраняются. Candidate проходит
compile/health/readiness/auth и проверку сохранения всех остальных API paths;
затем standby и primary активируются последовательно с возможностью rollback.
Исходники, реально отличающиеся от Git, сначала объединяются с privacy-delta
без замены working authentication/unknown live features; merge hashes сохраняются.

Старый workspace deployer отказывается мигрировать release с legacy collectors;
сначала требуется checked schema-2 retirement. Обычный additive overlay не
доказывает физического удаления исходников. Предыдущие releases могут содержать
старый отключённый код для rollback; это не удаление пользовательской истории.

## 2. Только чтение: inventory

Внешняя инструкция с массовым удалением заменена. Совместимое имя
`privacy_cleanup_production.sh` теперь **только читает** состояние. Пример
для уполномоченного серверного оператора:

```sh
umask 077
sudo deploy/teavpn/privacy_cleanup_production.sh --role node --check > node-inventory.private.txt
sudo deploy/teavpn/privacy_cleanup_production.sh --role primary --check > api-inventory.private.txt
```

Скрипт не вызывает `ufw logging off`, vacuum, truncate, rm, DB drop или TTL
backfill. `migrations/drop_history_collections.py` теперь read-only census;
`--apply`, `--confirm`, `--backfill-retention` отвергаются до подключения к БД.
Результаты могут содержать пути внутренних файлов: не публиковать raw inventory.

Для новых Mongo records применяется только отдельный exact-ID/content-hash plan
через `privacy_history_purge.py plan`, проверка holds и явное разрешение владельца.
Наличие старого одобрения или CLI-флага само по себе не разрешает новый набор.

## 3. Сроки хранения: явная политика, не скрытая миграция

Новая `services/retention.py` по умолчанию не создаёт TTL indexes.
`TEAVPN_RETENTION_POLICY_ENABLED=false` — обычный исходный режим. Если индекс
раньше включили, выключение env flag не останавливает Mongo TTL monitor: код
выявляет это и прекращает запуск с ошибкой, а не объявляет удаление выключенным.

Активация требует согласования каждого срока, применимых holds и coverage:

| Коллекции | Начало отсчёта | Конфигурация после согласования |
| --- | --- | --- |
| vpn_sessions | Окончание/принудительное/устаревшее закрытие; active исключены partial filter | TEAVPN_TTL_SESSION_DAYS |
| brew_tap_sessions | Server expiry пятиминутного tap session | TEAVPN_TTL_SESSION_DAYS |
| brew_events | Время серверного подтверждения события | TEAVPN_TTL_EVENT_DAYS |
| xray_traffic_daily, node_traffic_daily | Последняя серверная запись дневного счётчика | TEAVPN_TTL_COUNTER_DAYS |

Значения 30/180/365 из внешнего предложения не стали production policy.
При `TEAVPN_RETENTION_POLICY_ENABLED=true` все три срока должны быть явно заданы;
код не выбирает их молча. Он не сокращает существующие indexes через collMod,
не backfill-ит старые строки и проверяет drift до создания первого индекса.
Active session connect/heartbeat/admin sync не получают expiry marker; повторный
admin sync удаляет устаревший marker. Терминальные статусы получают BSON date.
Старые документы без даты не обещаются автоматически очищенными.

Mongo TTL асинхронен и не является строгим сроком удаления всех copies.
Событийные/дневные таблицы отделены от действующих profiles, wallets, rights,
progress/ledger. Перед новым включением нужен census и отдельное согласование;
backups/providers/прочие collections этими индексами не покрываются.

## 4. Журналы, backups и retired hosts

Сохранённые security/UFW/SSH журналы не отключаются ради формального no-logs.
Кандидат journald 14 дней остаётся предложением, а не применённым пределом.
Перед вакуумированием нужен content-aware inventory и проверка incident/legal holds.

Для backups сначала определить точные копии/содержание, их владельцев, сроки,
обязанности и цепочку восстановления. Обычный полный backup до очистки может
содержать историю; его свежая дата не доказывает её отсутствия. Replacement
нужно снять с проверенного состояния, протестировать restore и independent
suppression gate, после чего согласовать точный список заменяемых старых copies.
Не удалять каталог, все файлы «до даты» или все archives без этого scope.

По четырём недоступным retired hosts требуется фактический доступ/подтверждение
поставщика. Недоступность SSH не доказывает стирание дисков/snapshots. Отдельно
проверяются ad hoc dumps, локальные и provider copies. На 419 ранее найденных
inventory files blanket approval отсутствует; массовая очистка не выполнялась.

## 5. Критерии для правдивого ответа Apple

Проверить активные source paths, scheduler/routes, отсутствие нового history
роста, все live replicas, logs/copies и реальные provider flows. Не писать,
что хостер не имеет доступа, данных нет у третьих лиц, все backups очищены или
гости анонимны, если это не доказано. Договор AVISEN не выдумывать. Browsing History
не снимается только удалением plist. FileTimestamp не закрывается произвольным
C617.1. Первый storefront — Россия, фактическое ASC availability проверяется
уполномоченной ролью; расширение на все страны не согласовано.

Upload/Reply/Notes/Resubmit и публикация политики выполняются только после
ранее заданных release/юридических условий. Этот документ не подтверждает их
выполнение и не разрешает отправку Apple.
