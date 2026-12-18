# TeaVPN 0.5.0: текущий план публикации и история Build 11

Обновление18.12: исправлена координата переключателя согласия **в UI-тесте**.
Причина подтверждена артефактом последнего CI main50233506417: широкая строка
на iPad делала процентную координату неточной. Локально с оптимизацией-O прошли
3 выбранных теста iPad и2 iPhone,0 failures; это симуляторы, не новый физический
QA12 и не результат полного повторного GitHub workflow. Изменения только
статусного Release Plan исключены из автоматического полного CI; изменения
приложения/тестов продолжают запускать проверки. Shipping174 hashes и SHA IPA12
сохранились. Пересборка/замена загруженного12 из-за исправления теста не нужна.
Анкета шифрования, native Required Reasons и operator/provider/policy остаются
открытыми. Практические owner steps и два готовых технических обращения:
[актуальная инструкция](APP_STORE_PUBLISH_GUIDE_RU.md).

Последнее указание18.12: повторную установку и ручной smoke текущей12 на
физическом iPhone владелец просит не делать, опираясь на прежние проверки.
Этот повтор больше не является обязательным owner action. Отдельный физический
PASS12 не заявляется; receipts11 сохраняют свой номер/дату. Остальные активные
условия (исправление None, operator/privacy/native, Review) не отменены.

Последнее уточнение владельца18.12: **этапы3–5 не отложены, все этапы активны**.
Предыдущее понимание об отсрочке отменено. Декларация, operator/privacy/native и отправка выполняются по
[единой текущей инструкции](APP_STORE_PUBLISH_GUIDE_RU.md); завершение этих
действий пока не подтверждено. Страны первого выпуска: исключены FRA/CHN.

Последнее решение владельца18.12: первый выпуск без Франции (FRA) и
материкового Китая (CHN). Сохранение исключения FRA в ASC ещё не подтверждено.
Владелец сам отправит текст Support; исправление декларации, QA/privacy/legal
и Review активны и не подтверждены как завершённые. None пока не исправлен.

Последний owner report18.12: в версии0.5.0 выбран **build12**; повторная
отправка не подтверждена. None в анкете шифрования требует исправления;
ANSSI/CCATS/одобренная Apple декларация не подтверждены владельцем («Нет или
неизвестно»). Повторная локальная проверка: IPA hash и174 pinned shipping hashes
совпадают. Отсутствие прямого ASC tool/сессии не заменено предположением об
исправлении. Декларация и privacy/legal/native остаются открытыми; повторный
физический smoke12 не обязателен по последнему решению владельца.
Точные поля/актуальные страны: [ENCRYPTION_FORM.md](ENCRYPTION_FORM.md).

18.12, последующее уточнение владельца: в анкете шифрования сохранён
вариант **None of the algorithms mentioned above**. Он не соответствует
встроенной сторонней криптографии сборки12; исправление декларации ещё не
выполнено. Ready to Test не закрывает этот вопрос. Apple документирует
[изменение encryption setting существующей сборки](https://developer.apple.com/documentation/appstoreconnectapi/patch-v1-builds-_id_);
это не подтверждает наличие кнопки редактирования в текущем UI или exemption.
Для просмотра документации: Distribution → General → App Information →
App Encryption Documentation. Точный выбор standard-only/both для ГОСТ остаётся
неподтверждённым; [запрос поддержке](EXPORT_COMPLIANCE_SUPPORT_REQUEST_EN.md)
дополнен просьбой исправить сохранённый None для12. Запрос не отправлен.

18.12: по сообщению владельца снят Enable automatic distribution; на новом
скриншоте TeaVPN QA12 уже содержит0.5.0(12), Ready to Test,0 Testers.
Это закрывает назначение внутренней группы. Установка/QA12, новая привязка
App Store вместо9 и отправка Review не подтверждены. Ответ анкеты шифрования
не виден; native/export/legal/policy условия ниже этим статусом не закрываются.

Позже17.12: владелец сообщил о сохранении настроек ASC и показал uploaded12/9/8/7.
Подготовлен [подписанный локальный кандидат0.5.0(12)](BUILD12_CANDIDATE.md), source3e1df90.
Archive/export/4 signatures PASS; upload выполнен владельцем, TestFlight12 Complete
с предупреждением90725. В текущей заявке App Review на скриншоте пока9;
TestFlight QA12 не проводился. Старые credentials повторно проверены17.12:
login/account200, active до08.06.2027, созданная QA-сессия отозвана200.
Это обновляет прежние ниже строки о необходимости нового архива, но не закрывает
остальные условия Review. Номер версии в ASC остаётся0.5.0.

17.12.2026: цель изменена владельцем — публикация в App Store, все текущие страны кроме материкового Китая (CHN), без конкурсов. Исходники после Build 11 очищены от оставшихся конкурсных моделей/панели и содержат disclosure 2026-12-17.1. Кандидат12 загружен владельцем; проверки и SHA Build11 ниже относятся только к прежнему бинарю. Владелец сообщил о сохранении настроек ASC; независимое чтение значений не выполнено. См. [BUILD12_CANDIDATE.md](BUILD12_CANDIDATE.md). Актуальная инструкция: [APP_STORE_PUBLISH_GUIDE_RU.md](APP_STORE_PUBLISH_GUIDE_RU.md).

## Исторический срез Build 11

Срез 16 декабря 2026 года, МСК. **Код исправлен, production обновлён, Build 11
подписан. К отправке в App Store кандидат пока не готов:** остаются подтверждения
по native privacy/export, издателю/оператору, поставщикам/остаточным копиям и QA.
Работа относится только к App Store; Google исключён. Apple reply/Notes, upload,
resubmit, public App Store release и публикация policy не выполнялись.

## Сборка и передача

- Канонический код: https://github.com/nikolasVO/teavpn/tree/main.
- [Пакет сборки 11: IPA, XCArchive, скриншоты, checksums](https://github.com/nikolasVO/teavpn/releases/tag/ios-0.5.0-build11-review-candidate).
  Это GitHub prerelease кандидата; установка через TestFlight не подтверждена.
- Версия 0.5.0 (11), Team GYKLS69DQ3, Bundle app.teavpn.ios,
  disclosure 2026-12-16.1.
- Exact clean source: `89f64193a8e7f34fe5a4eebaf4ff63cba6ddb2a7`.
  Последующие commits меняют tooling, CI, UI tests и документы; SHA всех
  shipping sources сопоставлены с archive receipt. Не выдавать main HEAD за
  точный исходный commit IPA.
- Archive: `mobile/ios/build/app-store/20261216-090743/TeaVPN.xcarchive`.
- IPA: `mobile/ios/build/app-store/20261216-090743/export/TeaVPN.ipa`.
- SHA-256 IPA: `57a8ed077086761495a40c99c06c082c6d0581129bed84b8ed0edd8d096de581`.
- Четыре archive/IPA app/extension signatures/profiles/entitlements PASS.
  Archive development signed, IPA distribution signed. Native locks/payloads
  проверены; actual Release bytes не содержат developer QA markers.
- Build 10 сохранён как предыдущий кандидат. Build 9 не содержит новых
  disclosure/deletion/TLS/UI исправлений и не заменяет Build 11.
- [Вход инвестору](../../../docs/investor/README.md),
  [manifest](../../../docs/investor/BUILD_ARTIFACTS.json).
  Репозиторий на повторной проверке public; его visibility нами не менялась.

## Что применено в production

| Пункт | Результат | Граница |
| --- | --- | --- |
| Collector source | На API и standby LV2 удалены 8 legacy modules, scheduler jobs, 32 history paths | 269 остальных API paths и 3 auth checks сохранены; старый immutable release доступен для rollback |
| Все 10 действующих VPN nodes | Удалены domains function/dispatch из установленного node helper | Все config hashes и Xray PIDs сохранены, Xray active; без restart, смены профилей/балансов/тарифов |
| Live DB history | Разрешённый ранее purge 34 580 client_domains + 15 581 xray_activity завершён; все 3 replicas проверены, 4 target collections пусты | Manifest `4af00ac2c95f36b5a595d0dc67a48005bd1501ce4db07db45d461e651ba1561f`; повторно не применялся |
| Raw logs | На 11 текущих hosts raw nginx off; retired NL2 raw Xray/nginx off по проверке 15.12 | UFW/security/system logs и прежние файлы остаются; 4 retired hosts полностью недоступны |
| Retention | Исправлены BSON markers, terminal-only sessions и fail-closed index validation | Новые TTL disabled, indexes=0; сроки не выдуманы, автоматического backfill/удаления нет |
| Guest/registered deletion | Live disposable fixtures: DELETE и retry 200, старые token/secret/account 401; primary login fields erased, 7 game collections=0 | Не означает удаления всех backups/accounting records; independent registry disabled |
| Reviewer account | Повторный настоящий HTTPS password login/account 200, созданная QA session отозвана 200 | Пароль не записан в Git; не заменяет проверку UI входа на iPhone |
| После rollout | Authenticated service canary 36/36, up=true, checked_at 2026-12-16T09:22:17.253804+00:00 | Серверная проверка; не physical iPhone QA |

Активные releases:
API `3.1.0-checked-api-20261216T091736Z-a8c58623`;
LV2 `3.1.0-checked-api-20261216T091156Z-26312479`.
Они используют live-preserving merge privacy delta с реальным production source;
auth/config/subscription baseline не заменялся старой копией из Git.
Первый staging выявил unused imports и остановился до activation; исправленный
staging и activation PASS. Source-only rollback сохранён. Исторический source
в rollback/backups не является доказательством действующего collection job.

Private receipts: `artifacts/build11-remediation-20261216/`:
`API-activate.json`, `LV2-activate.json`, `production-acceptance.json`,
`node-retirement-applied.json`, `live-deletion-verification.json`,
`review-account.json`, `post-erasure-canary.json`. Они не публикуются в Git.
Старые purge/replica receipts остаются в `artifacts/final-release-20261215/`.

Расширенный census17:53UTC: ещё domain_stats/rkn_cache/blocked_attempts=0.
Остаются legacy registry cache1 918 343 entries,55 import logs и1 collector state;
они не входили в разрешённую очистку. Классификация по старому import source/
выборке schema и её пределы — в evidence; не объявлять всю БД очищенной.

## Проверки

173 Swift,228 selected backend,12 retention (9 пересекаются),4 helper-retirement,
88 commerce/native,6 download-retry PASS. Project572, config/reproducibility,
Release guard, offline checks и4 bundle signatures PASS. Все58 shipping source
hashes совпадают с signed source89f6419; последующие изменения относятся к
инструментам/тестам/документам и policy draft.

iPhone Store Preview23/9skips/0fail. iPad Store Preview полный23/8skips/0fail
PASS с Swift -O, как в shipping Release, и прежними DEBUG/APP_STORE_PREVIEW flags.
Исторические failures5.595/5.871s combined timer и8.386s tap не скрыты:
snapshot<3s/tap<5s/destination3s измеряются отдельно; full optimized suite PASS.
Privacy5/5 PASS. Позже в phone CI9.788s driver tap включал >7s SpringBoard
handling; query/tap driver durations теперь диагностические, финальный тест
использует3s ожидания cup/destination и проверку label. App-latency SLA не
объявляется. Это не TestFlight. Receipts и границы:
[verification](../../../docs/investor/VERIFICATION_20261215.md).

Последний завершённый [CI run 49898033849](https://github.com/nikolasVO/teavpn/actions/runs/49898033849), source `303000d`, итог FAIL: verify/Release build PASS; Store iPhone 23 tests/9 expected skips/0 failures; Development iPhone 23/9/1 (промах acknowledgement tap); iPad 23/8/1 (ожидание landscape layout). Backend: первая попытка остановилась на Docker Hub Mongo image pull до тестов; неизменённый повтор дал 220 PASS. В `182d312` тесты используют явную координату видимого переключателя и ждут landscape до нажатия. Оба исправленных сценария локально прошли по 3 последовательных повтора без ошибок; ни один case не исключён, согласие не предвыбирается, проверки off→on и центрирования сохранены. Полный пяти-job [повтор 49911920668](https://github.com/nikolasVO/teavpn/actions/runs/49911920668) запущен на `182d312`; на момент упаковки in_progress, итог PASS не заявлен.

Свежие Build 11 development checks на iPhone17 Pro Max, isolated QA:
новое consent16.1 подтверждено; guest KG2 — 32 taps, 4/4 HTTPS200, expected
exit/country и authenticated state через VPN PASS. Registered reviewer QA:
password/account/active access PASS, GB/REALITY, 2/2 HTTPS200, expected exit,
созданная QA session revoked. Старые device files определены по времени/probe ID
и исключены; свежие sentinel/probe-ID checks сохранены.

Владелец сначала отменил, затем подтвердил DELETE GUEST ACCOUNT нового QA-гостя.
После relaunch: guest_deleted=true, token/identity=false, registered=false;
реальный экран показывает результат и CREATE NEW GUEST, скрытого создания нет.
Read-only backend verification именно этого guest: deleted profile, devices
cleared, balance0, signup_network removed, семь granular game collections=0,
active leases0. Остались 22 ledger, 1 lease, 8 lots, 1 score и tombstone:
это частичное удаление, не обещание уничтожения accounting/backups.
После реальных VPN-проверок все четыре history counts по прежнему0.

QA VPN отключён, session отозвана, input с паролем удалён, app перезапущен только
с флагом изоляции, без diagnostic/keep-awake tasks. Личный аккаунт не загружен.
TestFlight/IPv6 baseline/Wi-Fi-LTE/lock-reconnect/interactive Apple/OTP/Telegram
не засчитаны; [оставшийся план](PHYSICAL_QA_REMAINING.md).

## Оставшиеся условия

1. AVISEN / ТОО «Skill Genius»: точное юрлицо, membership/team, право публикации,
   controller/processor roles. Владелец предоставит сведения позднее; договор
   не выдуман. NDA по KG не подтверждает собственную инфраструктуру.
2. Hosting/DNS/backup: цепочка договоров, реальные страны всех copies, доступ,
   safeguards и retention. Service labels/IP geolocation этого не доказывают.
3. Native FileTimestamp: в Go/OpenSSL есть stat-family/system-file paths без
   доказанного допустимого purpose. Не добавлен произвольный C617.1; нужен
   подтверждённый vendor/Apple-compatible reason либо проверенный native rebuild.
4. Exact export classification, условия РФ и 5.4; Apple TLS и saved Build 9
   exemption flag не классифицируют bundled Go/GOST/OpenSSL.
5. Старые logs/backups/retired copies, основания/сроки и independent restore
   suppression. Разрешённый Mongo purge завершён; broad deletion файлов не
   разрешён. Нужен reviewed content scope/holds и доступ к 4 old hosts.
6. Оставшийся TestFlight/network-switch/IPv6/interactive-auth QA и итог remote macOS проверки.
7. ASC Owner/Admin/App Manager того же provider: Developer получает 403 на
   prices/territories. План после решения17.12 — все текущие страны, кроме материкового Китая, free; фактические настройки
   этими правами пока не подтверждены.
8. Платный доступ, приобретённый на сайте, остаётся доступен после входа без IAP.
   Удаление purchase CTA и переименование UI не подтверждают исключение из3.1.
   Нужны фактическая модель и обоснование: [purchase review](../../../docs/investor/PURCHASE_MODEL_REVIEW.md).
   Если потребуются StoreKit/изменения продукта — это отдельный согласованный
   объём и новая сборка; коммерческие тарифы в этой работе сохранены.

RU/EN policy content согласован, публикация удержана до operator/legal условий.
App/tunnel manifests сохраняют 14/6 типов, Browsing History не снята из-за
остаточных copies/provider scope. App Privacy последнего чтения 15.12: 14 linked,
no tracking, Analytics только User ID; Email Address уже выбран.
Notes укладываются в 4000 символов. Последнее чтение ASC 15.12: 0.5.0 REJECTED,
Build 9 attached, release MANUAL, Internal group с 9/8/7. Мы Build 11 не загружали;
это не утверждение о действиях других участников после последнего чтения.

## Материалы и дальнейший порядок

[Ответ EN](APP_REVIEW_VPN_RESPONSE_EN.md), [перевод RU](APP_REVIEW_VPN_RESPONSE_RU.md),
[Notes](APP_REVIEW_NOTES_FINAL.md), [evidence](APP_REVIEW_VPN_EVIDENCE.md),
[submission packet](BUILD11_SUBMISSION.md), [App Privacy](APP_PRIVACY_FINAL.md),
[policy RU](PRIVACY_POLICY_FINAL.md)/[EN](PRIVACY_POLICY_FINAL_EN.md),
[owner approvals](FINAL_OWNER_APPROVALS.md),
[запрос издателю/оператору](../../../docs/investor/AVISEN_OPERATOR_INFORMATION_REQUEST.md).
После закрытия условий: policy → разрешённый upload/processing/export →
TestFlight/metadata/privacy/price/territory/exact attached build → один итоговый
review и подтверждение resubmit. Public App Store release отдельно после Apple
approval и свежего smoke. Тарифы, балансы и действующие VPN права не менялись.

Все3 Mongo replicas read-only перепроверены16.12: primary/RU3 direct и GB loopback;
four history counts0. Вечерний API/LV2 recheck и history0 после device QA PASS.

Final read-only fleet recheck:10/10 active, legacy history function absent,
Xray access/error/loglevel none; known capture/collector process matches0.
UFW/OS/security logs и неразрешённые старые copies остаются отдельно.
