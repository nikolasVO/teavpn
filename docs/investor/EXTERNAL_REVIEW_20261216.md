> Продолжение: замечания внешнего patch исправляются в Build 11. Текущий
> implementation/status: [BUILD11_FIXES_EVIDENCE.md](../../mobile/ios/Release/BUILD11_FIXES_EVIDENCE.md).
> Ниже сохранён review исходного внешнего patch, а не утверждение, что все
> перечисленные проблемы остаются в доработанном коде. Production и archive
> проверяются по отдельным receipts.

# Проверка внешнего apple-review-fixes

16 декабря 2026 года, МСК. Внешний пакет содержит полезные изменения, но **не
готов к переносу целиком или отправке его ответа Apple**. Этот документ — review
предложенного patch, а не утверждение о его deployment или новом App Store build.

## Источник и границы

- Страница передачи: https://teavpn-ios--8bgr3yva.preview.emergentagent.com/.
- Получены `teavpn-apple-fixes.patch` и `CHANGED_FILES.txt`. Полный ZIP с чужой
  историей Git для этой проверки не импортировался.
- Patch: 250311 bytes, SHA-256
  `6519e59fc542180a5dd6013a1828390cda65ea9bc3f83eb56fc1ec53ff10d14e`.
- По списку автора: `dea0bd6..0a2a45f`, 64 файла, 899 additions/2409 deletions.
  Внешний commit `0a2a45f` отдельно не получен и не удостоверен.
- Проверка применения прошла относительно нашего точного
  `dea0bd6471c815c37ed691a7c64727fd938e1f28`. Patch применён только в отдельном
  detached worktree внутри gitignored `artifacts/external-apple-review-20261216/`.
- Номера строк ниже относятся к этой **патченной копии**, если не указано иное.
  Изменения 64 файлов не внесены в основной checkout/main и не развёрнуты.
  Production cleanup/migration, отправка Apple, изменение территорий/тарифов и
  публикация политики в рамках этой проверки не выполнялись.

## Видимость репозитория

При повторной проверке 16.12 GitHub API вернул `private=false`, visibility public.
Это отличается от прежнего среза передачи. Видимость репозитория в рамках нашей
работы не менялась. Ссылки на код и release assets сейчас доступны публично;
прежние слова «приватный prerelease/repository» описывают предыдущий срез.
Само это изменение не является публикацией приложения в App Store.

## Существенные замечания

### P1. В ответе Apple утверждается неподтверждённый договор

`mobile/ios/Release/BUILD11_SUBMISSION.md:27` заявляет publishing agreement
между AVISEN и оператором. Такой документ/полномочия нам не предоставлены.
Сертификат подтверждает signing organization/team, но не содержание договора
и не связь с Skill Genius. Нельзя отправлять эту фразу как установленный факт.

Название AVISEN действительно извлечено из Apple Distribution certificate
Build 9; это не имя из исходного запроса Apple. Различие signing/operator names
требует фактического объяснения. Оно само по себе не доказывает ни запрет, ни
разрешение выбранной схемы публикации. Условия organization enrollment указаны
в [Guideline 5.4](https://developer.apple.com/app-store/review/guidelines/#vpn-apps).

### P1. Новый disclosure и ответ скрывают непроверенные потоки/остатки

`TeaVPN/Core/PrivacyConsent.swift:35–46` и `BUILD11_SUBMISSION.md:29–47`:

- Заявляют отсутствие передачи данных и доступа хостеров. Это не установлено
  договорами/изоляцией/проверкой полномочий поставщиков. Resend, Apple и Telegram
  получают данные соответствующей коммуникации; действующие DNS-провайдеры
  получают запросы/метаданные. Их нельзя исключить простой формулировкой.
- Исчезли DNS recipients, device/install IDs, диагностика, известные ограничения
  хранения и удаления. «Anonymous guest ID» некорректно для связанного с
  установкой/учётом псевдонимного идентификатора.
- Утверждают удаление старой истории из logs/backups. Из live Mongo разрешённые
  50161 records действительно удалены; все старые копии этим не уничтожены.
  Сам автор пакета прямо пишет, что production не менял.
- Удаление Browsing History из manifests/ASC предложено до проверки copy scope.
  Решение о категории требует анализа фактических потоков/сохранённых данных,
  а не только удаления строки plist.

Упрощение disclosure допустимо только при сохранении проверенных существенных
сведений. Отсутствие рекламного экспорта не равно отсутствию всех получателей.
Честное раскрытие само по себе также не устанавливает соответствие строгому
тексту [5.4](https://developer.apple.com/app-store/review/guidelines/#vpn-apps).

### P1. C617.1 добавлен без устранения известного native-вопроса

В обоих `PrivacyInfo.xcprivacy` добавлен FileTimestamp reason `C617.1`, например
`PacketTunnel/PrivacyInfo.xcprivacy:82–89`. Native payloads/locks не изменены;
нового разбора reachable Go/OpenSSL callers и их путей нет.

По [Apple](https://developer.apple.com/documentation/bundleresources/app-privacy-configuration/nsprivacyaccessedapitypes/nsprivacyaccessedapitypereasons?language=objc),
C617.1 относится к metadata файлов внутри app/app-group/CloudKit containers.
Его наличие в plist не доказывает применимость к resolver/config/certificate
или другим runtime paths. Для текущих библиотек остаётся запрос из
[FILE_TIMESTAMP_REVIEW_REQUEST.md](../../mobile/ios/Release/FILE_TIMESTAMP_REVIEW_REQUEST.md).
Apple требует, чтобы declared reason отражал фактическое использование:
[required reason APIs](https://developer.apple.com/documentation/bundleresources/describing-use-of-required-reason-api).

### P1. Предлагаемое удаление шире согласованного production scope

`privacy_cleanup_production.sh:57–80` отключает UFW logging, vacuum-ит journald,
удаляет/обнуляет log-файлы и запускает новую Mongo migration.
`migrations/drop_history_collections.py:21–26,45–60` удаляет целые коллекции,
включая дополнительные registry/cache/state/blocked-attempts, и backfill-ит TTL.

Это не наш уже исполненный точный manifest из 50161 records. Нет точных
reviewed IDs/document hashes и fail-closed проверки protected invariants перед
commit; protected counts только записываются в отчёт. Повторный запуск охватывает
текущее содержимое коллекций, а не фиксированный согласованный набор.
Наличие CLI confirm string не является разрешением владельца на этот scope.

`docs/PRIVACY_CLEANUP_RU.md:104–119` предлагает удалять backups по дате/каталогу.
Предварительное исключение legal holds указано, но нет проверенного content
manifest/replacement restore coverage/independent restore suppression.
Шаг 0 предлагает обычный backup до migration; сам этот порядок не гарантирует,
что новый backup уже не содержит истории. Штатный `backup.py` делает полный
mongodump, а не экспорт только аккаунтов с исключением history collections.

`ufw logging off` не выключает firewall, но меняет security observability.
Такое изменение и необратимая очистка требуют обоснованного отдельного scope;
их нельзя выполнять только ради формулировки no-logs. Production не затрагивался.

### P1. Штатный overlay deployment сохраняет удалённые исходники

`deploy_checked_api_release.py:366–380` копирует прежний release, затем
перезаписывает перечисленные payload files. Более того, проверка требует
сохранить прежние файлы вне payload неизменными. Tombstone/delete manifest нет.

Поэтому удалённые из Git `domain_monitor.py`, `dns_monitor.py` и остальные
модули останутся в target при указанном deployment. Scheduler/router removal
уменьшает active paths, но это не физическое удаление файлов. Инструкция
`PRIVACY_CLEANUP_RU.md:33–38` с ожидаемым `No such file` не выполнится этим путём.
Нужен проверенный fresh-release либо bounded deletion manifest с rollback и
проверкой отсутствия файлов; произвольное удаление на live host не выполнялось.

### P2. TTL полезен, но заявленный охват неполон

`services/retention.py:33–54` создаёт TTL indexes; новые tap events/session
и traffic counters получают BSON date. Это полезная основа retention.
Но admin OpenVPN sync в `routes/admin.py:1144–1148` upsert-ит `vpn_sessions`
без `retention_at`. Новые документы этого пути не попадут под TTL. Legacy
backfill не исправляет последующие upserts.

Индекс использует `retention_at`, который в active VPN paths обновляется при
heartbeat, а не исключительно после окончания. Нельзя без уточнения обещать
единый срок «30 дней после окончания всех сессий». Значения 30/180/365 дней —
предложенная политика, не доказанное production-состояние. Остальные коллекции,
backup/provider copies не получают этих сроков автоматически.

### P1. Территории противоречат заданию; переименование не решает IAP

`BUILD11_SUBMISSION.md:158–159` предлагает все страны кроме mainland China и
добавление России позднее. Владелец задал первый релиз только в России. Такая
замена не согласована и сама добавляет территориальные вопросы.

Замена «Subscription» на «Account access» и удаление purchase CTA могут
улучшить понятность интерфейса, но не меняют фактическую модель доступа и
сами по себе не устанавливают соответствие 3.1. Применимость purchase rules
зависит от реальной услуги/потоков, а не названия строки:
[Apple 3.1](https://developer.apple.com/app-store/review/guidelines/#business).
Тарифы/действующие права не менялись.

## Что из внешнего аудита стоит использовать

- Физическое удаление неиспользуемых history collectors, scheduler jobs и
  history routes уменьшает риск повторного включения. Нужны tests, явный список
  удаляемых API paths и deployment, действительно удаляющий эти файлы.
- Централизованный retention и BSON dates полезны после проверки всех writers,
  выбора обоснованных сроков и отдельного решения по legacy/backups.
- Удаление незавершённых элементов UI и purchase CTA стоит рассматривать по
  реально доступной Release-конфигурации. Store policy уже блокирует website
  purchase link; prize league уже gated серверными `league_enabled` и
  `rules_approved`. Наличие DEBUG/demo исходников не доказывает доступность
  этих экранов в App Store binary. После любых принятых изменений нужен новый
  signed artifact и соответствующий QA, а не только новый build number.
- Ясный короткий ответ Apple полезен, если не обещает неподтверждённого.

## Что уже подтверждено и не следует объявлять отсутствующим

- Разрешённый live Mongo purge выполнен; current collectors/raw Xray/Nginx
  минимизированы по предыдущим receipts. Файлы/backups/retired scope остаются
  самостоятельной задачей. Их очистка не объявлена завершённой.
- В сохранённом чтении ASC от 15.12 Email Address **уже присутствует как
  appDataUsage**, App Functionality / linked to user. Это не просто элемент
  справочника категорий: `asc-privacy-api-22.private.json`, relationship category
  EMAIL_ADDRESS, purpose APP_FUNCTIONALITY, protection DATA_LINKED_TO_YOU.
  Совет «его в ASC нет» не соответствует этому проверенному состоянию.
- Подписанный кандидат Build 10 и его physical guest/registered transport QA
  сохранены. Новый patch не становится signed/accepted Build 11 автоматически.
- В исходном письме Apple были три VPN-вопроса по 2.1. Остальные темы — результаты
  аудита и потенциальные review issues, а не дополнительные полученные отказы.
- Само отсутствие обещания no-logs не является отдельным требованием Apple.
  Оценивать нужно реальную обработку/передачу и требования 5.4; удаление честного
  текста при сохранении проблемы не исправляет обработку.

## Выполненные проверки внешней копии

- `git apply --check` и применение к isolated worktree: PASS.
- Swift Package tests: **174 PASS**, включая добавленный disclosure text test.
  Такой тест проверяет текст, а не отсутствие server/provider processing.
- Адресные retention/migration/privacy-default tests: **24 PASS**.
- Полный выбранный CI backend suite внешней копии: **155 PASS** на disposable
  replica set. Адресные 24 tests входят в этот набор, не прибавляются повторно.
- Xcode Release simulator build (`TeaVPN`, arm64/x86_64, signing disabled):
  **BUILD SUCCEEDED**. Это не signed device archive, TestFlight или physical QA.

Первый запуск backend suite не имел доступной disposable Mongo и был остановлен:
27 passed / 5 setup errors. Это ошибка окружения проверки, не доказательство
регрессии patch и не те же «5 failed tests», о которых сообщил внешний автор.
Повтор завершён успешно на отдельной loopback replica set Mongo 7.0.16;
production URI/пользовательские данные не использовались. После проверки
остановлен только созданный для неё disposable Mongo container.

Локальные первичные evidence: `artifacts/external-apple-review-20261216/`:
`source-receipt.json`, patch, `CHANGED_FILES.txt`, `swift-tests.log`,
`backend-focused-tests.log`, `backend-ci-suite.log`, `backend-ci-suite-ready.log`,
`xcode-build.log`. Они не публикуются вместе с сырыми credential/production данными.

## Решение для интеграции

**Не отправлять внешний текст Apple и не применять cleanup в production.**
Не переносить 64 файла целиком. Сначала исправить deployment удаления modules,
охват TTL и scope cleanup, сохранить правдивые disclosure/recipient facts,
закрыть native reason и получить фактические сведения о полномочиях издателя.
Публичный выпуск/Resubmit этим review не разрешены и не выполнялись.
