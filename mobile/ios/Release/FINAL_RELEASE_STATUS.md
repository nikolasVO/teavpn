> Актуальное продолжение 15.12: raw Xray/Nginx logging на NL2 отключены с сохранением
> старых файлов; проверены zero configured clients/established Xray TCP sessions.
> Backend deletion-retry overlay активирован на API/LV2: 301 paths + auth/health
> PASS, live disposable guest/registered delete/retry PASS, revoked access=401.
> Registry code присутствует, feature/independent authority остаётся disabled.
> Physical TLS теперь PASS (TeaVPN/Apple 200); старт VPN оборвал Xcode remote
> channel, полный цикл ещё проверяется. Source публикуется в main по прямому
> поручению владельца. Текущий candidate: 20261215-194829, disclosure .2;
> 185531 также superseded. Последующие документы инвестора: docs/investor.
> Исторические результаты ниже, где они расходятся с этим update, не являются
> текущими. App Store upload/resubmit/public release не выполнялись.

# TeaVPN 0.5.0 (10): FINAL RELEASE STATUS

15 декабря 2026 года, МСК. **Подписанный финальный кандидат подготовлен;
загрузка/повторная отправка/публичный выпуск не выполнены.** Условия технической
и юридической готовности не закрыты. Этот отчёт имеет приоритет над прежними
BUILD9_HANDOFF/BUILD10_FINAL_REPORT и historical baseline.

## Статусы этапов

| Этап | Статус | Выполнено / оставшееся препятствие |
| --- | --- | --- |
| 1. Исходные данные и прежняя работа | DONE | Прочитаны задание, локальные изменения, доказательства; ASC прочитана непосредственно. Build 10 свободен: в ASC 9/8/7. Bundle/team/version сохранены |
| 2. Историческая Mongo-история | DONE | После явного owner/legal-hold подтверждения удалены ровно 50 161 records по согласованному manifest. Все 3 replicas: четыре коллекции 0. Protected users/profiles/balances не изменены |
| 3. Все privacy-блокеры production | BLOCKED | Файлы/backup/старые узлы не входят в разрешённую очистку; NL2 network logging остаётся; 4 прежних узла полностью недоступны. Общие конечные сроки/полный erasure/registry/restore gate не deployed |
| 4. RU/EN Privacy Policy | OWNER ACTION REQUIRED | Полные тексты согласованы владельцем; факт выполненного purge обновлён, предыдущие редакции сохранены. Source и policy-only overlay готовы, 4 browser render checks PASS. Публикация удержана до подтверждения operator/publisher/legal conditions |
| 5. iOS-клиент | DONE | Guest deletion, confirm/cancel, durable deletion marker, RU/EN disclosure; новый fix: UI-test/live-QA paths только DEBUG, Release test flags всегда false. Дизайн/тарифы/IAP не менялись |
| 6. Локальные unit/integration/UI проверки | DONE | Swift 170; AppModel 39; flags guard PASS. Store Preview 23 tests/9 skips/0 failures, iPad13 privacy 5/5. Debug initial 2 failures и targeted reruns сохранены; после исправления scroll теста финальные 2/2 PASS. Remote Actions не запускался |
| 7. Physical/network/auth QA | OWNER ACTION REQUIRED | Предыдущий physical API TLS −9816/utun5[lte] не закрыт; подтверждения готовности телефона после отключения других VPN/фильтров пока нет. Apple/email OTP/Telegram interactive, Wi-Fi/LTE/lock/reconnect/leaks/IPv6 на physical не PASS |
| 8. Финальная сборка | DONE | 0.5.0 (10), archive 20261215-194829. XCArchive/IPA, 4 signatures/entitlements/profiles/cert checks PASS; IPA Distribution, arm64, manifests 14/6, native sections 43/43 unchanged |
| 9. Загрузка в Apple | BLOCKED | Developer может быть допустим для upload, но пользователь разрешил загрузку после обязательных технических/юридических проверок. FileTimestamp, export, publisher и physical/residual privacy ещё open; upload не запускался. Нужный архив открыт в Xcode |
| 10. Export Compliance | OWNER ACTION REQUIRED | Фактическое шифрование проверено. У Build 9/8/7 сохранено usesNonExemptEncryption=false; основание exemption не доказано. Новые ответы/коды не назначены наугад. Нужны классификация exact supplied crypto и полномочия экспортёра |
| 11. TestFlight | BLOCKED | Existing TeaVPN Internal найдена, новая группа не создавалась; 9/8/7 остаются. Build 10 отсутствует, поэтому добавить его/проверить установку пока невозможно |
| 12. Скриншоты | DONE | 34 реальных simulator PNG RU/EN: iPhone17ProMax 1320×2868, iPad13 2064×2752; ZIP/receipt готовы. Guest result — isolated mock UI evidence, не production erasure. Снимки в ASC не заменялись |
| 13. App Privacy | DONE | Реальная опубликованная декларация прочитана: 14 категорий/15 purposes, linked/no tracking, Analytics только User ID. Совпадает с таблицей/manifest. Browsing History сохраняется из-за остаточных copies/provider scope; новое publish не требовалось/не выполнялось |
| 14. Карточка/территории/контакты | OWNER ACTION REQUIRED | Имя/Bundle/Utilities, primary en-US, content-rights, 4+, review contact/credentials и MANUAL прочитаны. Pricing/availability — 403 под Developer, RUS-only/free не подтверждены независимо. Advertising=true/contests=INFREQUENT_OR_MILD questionnaire нужно сверить под нужной ролью |
| 15. Ответ Apple/Notes | DONE | EN/RU ответы обновлены после purge; Notes 3939 символов сохраняют login/VPN/Brew/router/deletion инструкции и 3 ответа. В переписку и live Notes не отправлены |
| 16. Resubmit | BLOCKED | Нельзя просить единое подтверждение «всё готово», пока открыты критические требования. После их закрытия — итоговый отчёт/одно подтверждение, затем Reply + Notes + processed final build + resubmit + receipt статуса |
| 17. После одобрения / public release | BLOCKED | Сейчас REJECTED, не Pending Developer Release. Публичный выпуск потребует отдельного подтверждения после одобрения и свежего smoke |

## Проблема / исправление / проверка / доказательство / остаточный риск

| Проблема | Исправление | Проверка | Доказательство | Остаточный риск |
| --- | --- | --- | --- | --- |
| История в live Mongo | Точный history-only purge после owner approval | 34 580 + 15 581 удалены, все 3 replicas 0; protected invariant PASS | approved-history-erasure.json, history-after-commit.json, gb-replica-check.json | Старые файлы/copies не удалены; без restore gate возможен возврат из старого backup |
| Тестовые аргументы в Release | DEBUG gate и RuntimeFlags=false | Actual IPA markers absent; отдельный Release/Debug executable guard PASS | RuntimeFlags.swift, release-content-check.json | Native FileTimestamp этим не устраняется |
| Guest deletion отсутствовал | UI confirm/result/marker и explicit new guest | Unit/UI PASS, no silent recreation | BrewModel/Profile/tests | Current backend erasure частичный; физический полный цикл не PASS |
| Language UI test ошибочно нажимал невидимую строку | Scroll выше tab bar перед tap с frame assertion | Targeted Debug 2/2 PASS | demo-scroll-fixed.xcresult | Первый full Debug run не объявляется задним числом успешным |
| Policy устарела | RU/EN, источник синхронизирован, policy-only AST overlay | TSC + 4 local render checks PASS; terms/refund byte-preserved | policy-source-sync.json, policy-browser.json | Public URL ещё старой редакции; юридические условия не подтверждены |
| Прямой маршрут к production failed | Проверка через авторизованный GB hop | API/LV2 health/ready/providers 200; reviewer login/account 200, QA session revoked | production-alternate-acceptance.json, review-account-verification-on-api.json | Не доказательство работы с physical RUS Wi-Fi/LTE; direct failures сохранены |
| Native/export/publisher | Exact binary dossier + legal decisions | Crypto bytes unchanged, AVISEN signer подтверждён | candidate-verification.json, RUSSIA_EXPORT_PUBLISHER_DECISIONS.md | Нужны фактические документы/допустимые purposes; не заменять согласием или подписью |

Все receipts этого обновления — `artifacts/final-release-20261215/`.
Детальная текущая матрица VPN-данных и исторический baseline:
[APP_REVIEW_VPN_EVIDENCE.md](APP_REVIEW_VPN_EVIDENCE.md).

## Фактическая передача и 13 обязательных пунктов

1. **Финальная локальная сборка:** 0.5.0 (10). В Apple фактически загружена последней 0.5.0 (9). Ранние локальные Build 10 archives 161401/163415 superseded.
2. **XCArchive:** `mobile/ios/build/app-store/20261215-194829/TeaVPN.xcarchive`. **IPA:** `mobile/ios/build/app-store/20261215-194829/export/TeaVPN.ipa`. Архив открыт в Xcode; Distribute/Upload/Submit не нажимались.
3. **IPA SHA-256:** `91d00df52f8ea12ece30e0b8c964261d8da244f582801340a3cc301aa90be20f`.
4. **CI:** локальные результаты выше; remote GitHub Actions не запускался, незакоммиченное дерево целиком не публиковалось. Backend 65 + отдельная selection 89 PASS из предыдущего прогона применимы к неизменившимся модулям, hashes backend-пакета проверяются. Full Debug initial FAIL/targeted corrected PASS явно разделены.
5. **Physical:** новый PASS не получен; прежний TLS −9816, необходим повтор после действий с телефоном. Canary/core/UI не заменяют physical сценарии.
6. **Production:** разрешённый Mongo purge committed, все три replicas 0/0/0/0; API/LV2 health/ready/providers 200 после purge. Reviewer account: 200/200, active до 08.06.2027, созданный QA session отозван=200. Post-purge data-plane canary: 36/36 routes, up=true, checked_at 2026-12-15T19:27:41.137009+00:00; receipt post-erasure-canary.json. Защитные механизмы/активные права/тарифы не отключались и не менялись.
7. **Privacy Policy:** RU/EN подготовлены, owner agreed; фактическое изменение после purge отражено, предыдущий текст сохранён. Локальный render 4/4 PASS. Не опубликованы до operator/publisher/legal closure; live `/legal/privacy` пока прежний, HTTP 200 через task proxy. English candidate `/legal/privacy-en` только подготовлен.
8. **App Privacy:** опубликованные 14 категорий прочитаны/совпали; не снимали Browsing History. Новая публикация не выполнялась.
9. **Export Compliance:** OPEN. Сохранённый false у Build 9 не равен доказанной корректности; новый exemption/CCATS/ANSSI code не выдуман.
10. **TestFlight:** группа TeaVPN Internal существует; 9/8/7 остаются; Build 10 не загружен, установки Build 10 через TestFlight нет.
11. **App Review:** 0.5.0 REJECTED, submission UNRESOLVED_ISSUES, Build 9 attached; release MANUAL. Ответ/Notes/resubmit этой работой не отправлены.
12. **Действия владельца:** вход с правами в подготовленном отдельном Chrome; документы AVISEN/Skill Genius (уже обещаны позднее); решения по РФ/export/5.4 и поставщикам/срокам; отдельный reviewed scope для files/backups/retired/registry rollout; подготовка iPhone и интерактивных auth accounts. A-purge уже разрешён/выполнен, повторного разрешения на него не нужно.
13. **Публичная ссылка:** фактический storefront listing после выпуска не подтверждён; активную ссылку не заявляем. App ID 6845230672 известен, но это не receipt публикации.

## Документы и пакеты

- [Русская policy](PRIVACY_POLICY_FINAL.md), [English policy](PRIVACY_POLICY_FINAL_EN.md).
- [Все 35 App Privacy categories](APP_PRIVACY_FINAL.md).
- [Ответ Apple EN](APP_REVIEW_VPN_RESPONSE_EN.md), [перевод RU](APP_REVIEW_VPN_RESPONSE_RU.md).
- [Notes ≤4000](APP_REVIEW_NOTES_FINAL.md), [доказательства](APP_REVIEW_VPN_EVIDENCE.md).
- [Решения владельца](FINAL_OWNER_APPROVALS.md), [production scope](PRIVACY_PRODUCTION_APPROVAL_BUILD10.md), [юридические/export decisions](RUSSIA_EXPORT_PUBLISHER_DECISIONS.md).
- `artifacts/final-release-20261215/TeaVPN-Build10-privacy-screenshots.zip` — 34 PNG + receipt/README.
- `artifacts/final-release-20261215/policy-publication-candidate/` — точный двуязычный overlay; hashes в policy-publication-receipt.json. Previous approved/pre-erasure texts сохранены отдельно. Публиковать только после проверки baseline hashes на обоих roots и согласования актуальных фактов.
- Backend-кандидат: `artifacts/build10-privacy-20261215/production-payload.tar.gz`, SHA `742a5b8c1db4f0df6be6142d41988b5d3d3132d644c55c9b7e52d8ae4c46dcf8`; checked-deployer validation PASS, не deployed.
- Итоговая проверка передачи: `artifacts/final-release-20261215/final-handoff-receipt.json`, `SHA256SUMS`.

## Минимальный следующий шаг для доступа и дальнейшая отправка

В отдельном обычном Google Chrome профиле открыт Apple login через task-only
SOCKS на 127.0.0.1:10882 (GB). Общий proxy Mac не менялся; cookies/профиль приватны
и gitignored. Окно Chrome for Testing закрыто после проблемы entitlement Touch ID;
использовать обычный Chrome. Доступ владельца/2FA выполняются пользователем,
пароли и коды в чат не передаются. Task session metadata хранится приватно.
Прокси нужен, пока открыто это окно; после завершения его следует закрыть вместе
с task SSH session, не затрагивая другие VPN/процессы.

Одна только смена роли не закрывает legal/native/device requirements. Сейчас
upload не запускается и «готовность к resubmit» не запрашивается. После закрытия
условий загрузка разрешена заданием: проверить доступный Xcode/Transporter/ASC
способ, загрузить exact approved IPA, дождаться processing, проверить warnings,
выбрать его в существующей версии и группе. После отдельного финального
подтверждения — Reply/Notes/resubmit. Public release — ещё одно подтверждение
после одобрения, вручную, с проверкой реальной storefront-ссылки.
