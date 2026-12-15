> Обновление 15.12: пункт A явно разрешён владельцем и выполнен в 22:09:54 МСК.
> Удалены только 34 580 client_domains + 15 581 xray_activity по указанному SHA.
> На всех 3 live replicas четыре target collections пусты; protected данные
> сохранены. Apply не повторять. Files/backup/retired nodes и решения B–E этим
> разрешением не охвачены. Policy texts согласованы с условием закрытия юрблокеров;
> после purge внесён фактический update. Текущие receipts — final-release-20261215,
> текущий report — FINAL_RELEASE_STATUS.md. Остальной текст ниже фиксирует scope
> и исторические условия согласования, а не утверждает, что A ещё не выполнен.

# Build 10: конкретные согласования production

15.12.2026. **Не применено. Ни одно согласование не подразумевается молчанием.**
Владелец прямо потребовал: «Не удалять production-данные без подтверждения
владельца» и «Не выполнять необратимые операции с production без согласования».
Ниже независимые решения, чтобы разрешение на одну операцию не означало другую.

## A. Удаление только исторических records из рабочей MongoDB

Приватный точный манифест:
`artifacts/build10-privacy-20261215/history-deletion-manifest.private.json`.
SHA-256:
`4af00ac2c95f36b5a595d0dc67a48005bd1501ce4db07db45d461e651ba1561f`.

| Коллекция | Точное число документов в манифесте | Состав |
| --- | ---: | --- |
| client_domains | 34 580 | Старые UID/domain/hits/first/last/node/registry comparison records |
| xray_activity | 15 581 | Старые profile/destination/domain/port/hit/time records |
| dns_logs | 0 | Нет documents |
| dns_queries | 0 | Нет documents |

Каждый `_id` и SHA полного документа перечислен в приватном manifest. Содержимое
посещений в публичные документы/чат не скопировано. Итого 50 161 document.
Текущая цель дальнейшего хранения именно истории не доказана. История не нужна
для учёта действующих подписок, квот и бесплатного времени. Применимая конкретная
обязанность хранить эти records или legal hold не установлены; это не равнозначно
юридическому заключению об их отсутствии.

Перед применением владелец подтверждает отсутствие конкретных holds/обязанностей
для этого набора либо предоставляет точные исключения. Исключения требуют нового
manifest/hash; универсальное «служебные данные» не основание хранения.

Инструмент `deploy/teavpn/privacy_history_purge.py` по умолчанию ничего не удаляет.
Apply требует точного SHA и `--legal-hold-reviewed`. Он в одной snapshot/majority
transaction сверяет все удаляемые документы, удаляет только перечисленные `_id`
из четырёх разрешённых collections и проверяет неизменность текущих защищённых
данных. Новая/изменённая история приводит к отказу и необходимости нового плана.
Обычные изменения живых балансов/traffic после планирования не блокируются:
инвариант защищает их текущее состояние внутри transaction.

Не затрагиваются `users`, `xray_clients`, `certificates`, `retail_entitlements`,
`wallet_ledger`, `brew_profiles`, `brew_lots`, `brew_ledger`,
`xhub_subscriptions`, `router_devices`; subscriptions/balances/profile UUIDs/
router settings не меняются. Запись распространяется штатной репликацией,
затем каждый из API/RU3/GB проверяется отдельно. Недоступная replica или откат
на старую копию не считаются подтверждённым окончательным удалением.

**Это разрешение не включает файлы, архивы, backups, retired disks, provider
snapshots, ключи или другие коллекции.** Восстановление старого backup может
вернуть историю; до обработки всех копий нельзя объявить global erasure.

Точная форма решения владельца: «Разрешаю A по указанному SHA; применимые holds
и обязанности для этого набора проверены, исключений нет». Если исключения есть,
сначала составляется новый манифест. Apply не запускался.

## B. Старые файлы, backup и выведенные серверы

Файловый inventory действующих хостов:
`artifacts/build10-privacy-20261215/historical-files.private.json`, SHA-256
`8593f73044275e499f413f84e3983b67caa8b6b9e25987d9e99fd10fe46e056b`.
Для каждого найденного файла есть host/path/bytes/mtime/hash/проверка стабильности
при hashing. **Это inventory, не готовое разрешение удаления всего списка:**
часть archives нужна для rollback/recovery и может содержать действующие секреты.
`content_verified_for_erasure=false` оставлено честно.

Нужен отдельный reviewed manifest только файлов с историей, legal holds и
проверенный новый recoverable backup без удалённой истории. Сохранить ключи,
активный релиз и последнюю проверенную восстановимость. Затем утвердить конкретные
старые backup versions, разовые архивы, exports и provider snapshots. Не делать
blanket unlink, vacuum, forced logrotate или уничтожение recovery keys.

Доступен старый NL2 144.31.24.103 (продавец AlfaHost): Xray/Nginx/Mongo активны,
access.log около 188.6 MB и обновляется. Config VPN clients=0, последние 500 строк
не содержали accepted/profile markers; источником могут быть входящие обращения,
а не действующие VPN-пользователи. API inactive; существующая старая MongoDB и
все её contents/credentials ещё не аттестованы. Не удалять её по предположению.
Для logging-only исправления сначала подтвердить назначение inbounds/сессии;
LoggerService в API не включён, штатный `xray api log` отсутствует. Рестарт без
проверки текущих соединений не согласован. Подготовить конфиг с единственным
log-change, сравнением всех non-log settings и безопасным окном/откатом.

Старые SERVA DE2/PL/LV закрыли SSH-соединение; AlfaHost EE отверг ключ.
Их стирание/состав файлов не подтверждены. Нужен доступ или подтверждение
поставщика по конкретной VPS/снимкам; отсутствие SSH не доказательство удаления.

## C. Сокращение технических журналов и копий

Предложение, **не действующие сроки**:

| Категория | Предлагаемый предел | Обоснование и условие |
| --- | --- | --- |
| Обычная диагностика без identifiers | 7 дней | Ежедневная диагностика и одна неделя сравнения; сначала доказать отсутствие PII |
| UFW/kernel/SSH/system diagnostics | 14 дней | Два еженедельных цикла анализа инцидентов; named incident hold с датой пересмотра отдельно |
| Granular game events после явного удаления | Online сразу после подтверждённого запроса | Уже удаляются проверенные группы; остаточные ledger/leases и связи требуют отдельного решения после reconciliation |
| Support | Проект: 90 дней после закрытия обращения | Время обработки повторного обращения/спора; канал Telegram/provider copies отдельно |
| Regular local/offsite backup | Жёсткие 7/30 дней после замены verified backup | Отказ от newest exception требует контроля успешного backup, алерта и отдельного решения о потере старой восстановимости |
| Independent deletion registry | Пока существуют восстанавливаемые pre-deletion copies, с пересмотром через 90 дней | Минимальные pseudonymous HMAC нужны для suppression; не обещать анонимность или фиксированный срок при неизвестных provider copies |
| Финансовые/приобретённые права | Не назначено | Уполномоченный специалист должен назвать норму/документ, необходимый состав и срок; не выбирать произвольные 5 лет |

`deploy/teavpn/privacy/journald-retention.conf` — конкретный кандидат 14 дней/
256 MB/64 MB. Применение может удалить прежние journals и требует отдельного
одобрения после inventory/hold review. Rsyslog rotation необходимо согласовать
со всеми существующими stanzas, journal и backup: один logrotate не решает задачу.
UFW enforcement/SSH defence не ослабляются. UFW low и исходные защитные журналы
в production этой задачей не отключались. До согласования сроки не публикуются
как действующие, законность оставшегося хранения не выдумывается.

## D. Backend-кандидат и защита восстановления

Точный пакет: `artifacts/build10-privacy-20261215/production-payload.tar.gz`.
SHA-256: `742a5b8c1db4f0df6be6142d41988b5d3d3132d644c55c9b7e52d8ae4c46dcf8`.
В нём три изменённых модуля: `api/services/tea_brew/auth.py`,
`api/services/erasure_registry.py`, `api/routes/tea_brew.py`; пять обязательных
baseline-модулей без изменений: `server.py`, `routes/__init__.py`,
`core/config.py`, `core/dependencies.py`, `services/subscriptions.py`;
все под `api/`, плюс штатный manifest `schema_version=1`. Базовые файлы
прочитаны с API/LV2 и побайтно совпали. Локальный `validate_payload()`
штатного checked-deployer — PASS. Никакого deployment не выполнено. Ожидаемый старый auth SHA:
`86cacf1a1ae3af658e18feba8555cde3e218d007893b364a962c9640f5c9c132`.

Кандидат добавляет точный статус частичного удаления и опциональный независимый
authenticated HMAC ledger с fsync/lock, записываемый до DB transaction.
Ошибка ledger при включённой настройке прекращает transaction, а не выдаёт успех.
Публичный deadline остаётся null, потому что финальный общий срок ещё не утверждён.
Не называть эту доработку полным erasure всех категорий.

Дополнительно DELETE становится идемпотентным после потерянного ответа: валидный
подписанный guest/customer token может повторить только удаление собственного
уже удалённого профиля с существующим deletion request. Такой token по-прежнему
отвергается gameplay/account/VPN routes; scoped VPN/admin tokens не получают
права удаления. Первый registered DELETE по-прежнему требует свежего входа.
Это не восстановление сессии и не новый auth bypass; есть отдельные HTTP-тесты.

Без `TEAVPN_ERASURE_REGISTRY` новый механизм не включается. До его включения
нужно отдельно разместить key/ledger вне области восстановления app backup,
обеспечить независимую долговечность/актуальность и согласованность Primary/
Standby. Backup самого старого ledger не является независимым источником истины.
Ключи production не создавались и не включались в пакет.

`privacy_restore_gate.py apply/check` работает только с loopback isolated
`teavpn_restore_*` DB. Требует latest SHA из независимой authority; повторяет
отзыв/удаление для restored IDs, проверяет целостность/свежесть ledger, не открывает
gate при ожидающем Apple revoke или VPN-node job. Никакой инструмент не защитит
от оператора, который одновременно восстановит старые DB, ledger и его authority:
это отдельная обязательная организационная/инфраструктурная граница.

Это подготовленный проверенный restore procedure, а не уже установленная защита
каждой production restore/failover операции. Rollout должен включить gate в
обязательный pre-promotion порядок, контролировать backup/version freshness и
создать отдельные receipts. На текущем production механизм не развёрнут.

## E. DNS, policy и организационные вопросы

Loopback Unbound-кандидат в `deploy/teavpn/privacy/unbound.conf`: DNSSEC,
qname minimisation, без forward-zone/query/reply/SERVFAIL logs. Локальный parser
и localhost ответ проверены; полная внешняя рекурсия из лабораторной сети пока
не доказана. Не переключать текущих пользователей. Сначала все VPN hops/free
pool, TCP/UDP DNS, NAT64/IPv6, fail-closed и отсутствие fallback/leaks. Authoritative
DNS/hosting/network processing останутся; это не автоматическое разрешение 5.4.

Отдельно согласовать:

- Публикацию точной `PRIVACY_POLICY_FINAL.md` после проверки оператора/издателя,
  затем live URL/render/hash на обоих web roots. Коммерческие положения не менять.
- Юридическое основание публикации AVISEN от имени/совместно с Skill Genius,
  Organization/лицензии/территории и экспорт встроенной криптографии.
- Договоры конкретных hosting orders, физические страны copies, staff access,
  DPA/subprocessors и provider backup deletion. NDA не разрешает недостоверный
  ответ Apple; KG описаны как управляемые TeaVPN, не как доказанно собственные.
- Допустимость конкретных VPN/DNS-потоков по 5.4 с Apple/уполномоченным юристом.
  Письма никому не отправлялись, обращения к Apple не выполнялись.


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

Сам Build 10, его подпись и UI-исправления не означают одобрения любого пункта A–E.
