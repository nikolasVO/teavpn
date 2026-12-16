# Что исправлено и что требуется завершить для App Store

Срез 16 декабря 2026 года. Таблица предназначена для совместной работы владельца,
инвестора и технической команды. Это не заявление о готовности к публикации.

| Пункт | Результат / дальнейшее действие | Ответственный |
| --- | --- | --- |
| Live browsing-history Mongo | Разрешённый purge 50 161 records выполнен; все 3 replicas проверены, 4 коллекции пусты; protected profiles/balances не изменены | Выполнено технически после owner approval |
| Current nodes/API collectors | Новый сбор отключён на 10 действующих VPN nodes и обоих API; raw Nginx logging отключён на 11 текущих hosts | Техническая команда; подтверждения в evidence |
| Retired NL2 | Xray raw logging теперь отключено; config clients=0, TCP sessions=0 до перезапуска, non-log config hash сохранён, файлы не удалены | Nginx raw logs также отключены reload; существующие файлы сохранены, остальные старые hosts проверяются отдельно |
| Старые logs/backups/disks | Остаточные файлы и backup не входили в разрешённую очистку; 4 прежних hosts полностью не обследованы | Нужны доступы/подтверждения и отдельный точный reviewed deletion scope/holds |
| Retention/restore | Кандидаты log retention и independent erasure registry/restore gate подготовлены; не объявлены полностью deployed | Утвердить основания/сроки/copy policy и independent authority, затем rollout/verification |
| Guest deletion | iOS button + confirm/result + durable marker + explicit new guest реализованы и проверены unit/UI | Owner-assisted physical deletion PASS; после relaunch marker=true, token/identity отсутствуют, UI предлагает явное создание нового гостя. XCTest automation mode не запустился — это не автоматический PASS |
| Потеря DELETE response | Scoped idempotent retry собственного уже удалённого guest/registered identity и truthful partial-erasure receipt проверены | Overlay активирован на API/LV2 после проверки 301 routes/auth/health. Live disposable guest/registered DELETE и repeated DELETE=200, state после удаления=401; registry остаётся disabled |
| Release test flags | DEBUG gate; реальные IPA bytes не содержат test flags/mock token/QA suite/reviewer password | Выполнено, signed artifact проверен |
| Privacy Policy | RU/EN подготовлены и согласованы по содержанию, source согласован с документами, local render PASS | До публикации подтвердить operator/publisher/legal conditions; фактические updates отражаются отдельно |
| App Privacy | Live опубликованные 14 категорий совпали с таблицей, linked/no tracking, Analytics только User ID | Не снимать Browsing History только из-за live purge: copies/provider scope остаются |
| Подпись/криптография | Team/Bundle/entitlements/profiles/signatures/crypto locks проверены | Подпись не заменяет export classification или права издателя |
| FileTimestamp | В pinned Go/OpenSSL есть stat-family paths без доказанного допустимого purpose | Нужны reachable iOS call sites/purpose и SDK manifest либо безопасный rebuild + regression; reason не выдумывать |
| AVISEN / Skill Genius | Разные signing/operator names зафиксированы, отношения не подтверждены | Дать сведения из AVISEN_OPERATOR_INFORMATION_REQUEST.md |
| РФ/export/5.4 | Фактические recipient/crypto data собраны, применение требований не подтверждено полностью | Уполномоченный owner/специалист: документы/классификация/условия конкретной поставки |
| Physical QA | TLS TeaVPN/Apple 200/200; guest UI taps подтверждены. Registered QA: password/account, GB VPN, HTTPS IP/domain 200/200, ожидаемый выход PASS, session revoked. Guest KG2: после system TLS/Mux 4/4 HTTPS=200, API/state через VPN, exit/country KG PASS | IPv6 baseline отсутствует; Wi-Fi/LTE/lock/reconnect/interactive auth остаются; см. VERIFICATION_20261215.md |
| Новый guest TLS transport | Apple system TLS, strict verification; 173 unit tests PASS, self-signed peer rejected before app bytes. На iPhone 4/4 HTTPS, guest API/state, KG2 exit/country PASS; после Mux 5 carriers, без отказов | Новый signed archive 20261216-042234/IPA 01e3d1a… включает изменение; прежний 194829 superseded. См. NATIVE_TLS_GUEST_FIX_20261216.md |
| Review credentials | Real HTTPS API login/account 200, active до 08.06.2027, созданный QA session отозван | Выполнено на серверном vhost; не равнозначно physical sign-in |
| Apple access | Developer account читает app/privacy/TestFlight; pricing/availability 403 | Owner/Admin/App Manager того же provider; пароль/2FA не передавать в Git |
| Apple status | 0.5.0 REJECTED, Build 9 attached, release MANUAL, TeaVPN Internal существует | После закрытия blockers загрузить final build, дождаться processing, проверить exact binary/permissions/territory |
| Resubmit/public release | Ни reply, ни resubmit, ни public release не выполнены | Единое подтверждение resubmit после готовности; отдельное подтверждение public release после Apple approval |

## Что является требованием Apple, а что результатом внутренней проверки

Apple фактически задала три VPN-вопроса по 2.1. Ответы подготовлены в
[APP_REVIEW_VPN_RESPONSE_EN.md](../../mobile/ios/Release/APP_REVIEW_VPN_RESPONSE_EN.md).
FileTimestamp, exact export classification, publisher/operator authority,
остаточные данные/сроки и непройденный physical QA — выявленные условия подготовки,
а не выдуманные дополнительные письма Apple. Наличие unresolved вопросов раскрыто.

## Проверки кода

Для текущего source checkpoint выполнены 204 backend tests: Brew, erasure/restore,
checkout validation, X-Hub, recurring, native route, host persistence, provisioning
index, scope/privacy и Apple transport. Использовалась отдельная loopback Mongo,
production URI в тесты не подставлялся. Ранний запуск до готовности disposable
replica set дал setup errors; последующий полный прогон 204 PASS сохранён.

iOS: 173 Swift tests (включая недоверенный TLS peer), AppModel 39 assertions, Release flags guard; Store Preview
23 tests/9 expected skips/0 failures, полный iPad 23/8/0, privacy 5/5. Debug initial failures
сохранены; после исправления прокрутки language row адресные 2/2 PASS. Canary
36/36 после Mongo purge — серверная проверка, не physical iPhone QA.

Remote GitHub Actions run 49635570963 для main dd65755 полностью SUCCESS:
оба jobs, 170 Swift tests, Debug/Store Preview iPhone UI и полный iPad UI PASS.
Run 49715719365 выявил несинхронизированный generated project; исправлено
в 7cef200, локальная reproducibility проверка PASS. Run 49716988933 для 7cef200
не запустил jobs: GitHub сообщает failed account payments/spending limit. Это
внешний billing blocker, не зелёная проверка нового source. Локальные unit,
подписи/Release markers и UI suites описаны в VERIFICATION_20261215.md.
Бинарная передача связана с exact commit/asset checksums в release metadata.
