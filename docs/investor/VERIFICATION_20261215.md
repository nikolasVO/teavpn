# Проверки Build 11 на 16 декабря 2026 года

Имя файла сохранено для прежних ссылок. Exact signed app source89f6419,
clean at archive090743, disclosure16.1. [Manifest](BUILD_ARTIFACTS.json),
[JSON summary](VERIFICATION_SUMMARY.json). Primary private receipts:
`artifacts/build11-remediation-20261216/`; credentials/raw dumps не публикуются.

## Код и локальные проверки

173 Swift tests; 228 selected backend; дополнительно12 retention (9 пересекаются),
4 node-helper, 88 commerce/native, 6 download-retry tests PASS. Не суммировать
пересекающиеся suites. Project572 checks, reproducibility/config sync, Release
guard, все offline core/model/router/native-account/phone-VPN/macOS-Xray PASS.
Четыре archive/IPA signatures/profiles/entitlements PASS, native locks проверены,
actual Release QA markers absent. Все58 shipping source hashes по прежнему совпадают.

iPhone Store Preview полный:23 tests/9 expected skips/0fail.
iPad initial полный:23/8/1 — общий automation timer5.595s >5.0s. Старый адресный
повтор PASS, следующий полный повтор снова5.871s. По step logs общая метрика
включала queries, tap, idle checks и polling. В test source1eb938b выделены
snapshot<3s и tap<5s, destination timeout3s; shipping app source не менялся.
Полный прогон нового теста:23/8/1, tap8.386s при параллельной загрузке символов
отладчиком. Последующий адресный прогон без отладчика и concurrent local build
PASS. Затем полный Store Preview с Swift -O, как в shipping Release,
и сохранёнными DEBUG/APP_STORE_PREVIEW flags:23 tests/8 expected skips/0fail
PASS, test-source95d963a. Все privacy5/5 PASS. Receipt:
`store-pad-release-optimization.xcresult`/summary/exit.json. Подписанный app
source не менялся. Прежние failures и их timing сохранены как история.
После изменения helper86fc25c отдельный regression всех5 PrivacyConsentUITests
PASS,0 skips/0fail: `store-pad-privacy-synchronization.xcresult`.

## GitHub Actions

Последний завершённый [CI run 49898033849](https://github.com/nikolasVO/teavpn/actions/runs/49898033849), source `303000d`, итог FAIL: verify/Release build PASS; Store iPhone 23 tests/9 expected skips/0 failures; Development iPhone 23/9/1 (промах acknowledgement tap); iPad 23/8/1 (ожидание landscape layout). Backend: первая попытка остановилась на Docker Hub Mongo image pull до тестов; неизменённый повтор дал 220 PASS. В `182d312` тесты используют явную координату видимого переключателя и ждут landscape до нажатия. Оба исправленных сценария локально прошли по 3 последовательных повтора без ошибок; ни один case не исключён, согласие не предвыбирается, проверки off→on и центрирования сохранены. Полный пяти-job [повтор 49911920668](https://github.com/nikolasVO/teavpn/actions/runs/49911920668) запущен на `182d312`; на момент упаковки in_progress, итог PASS не заявлен.

История:49760099208 — native download504, retryfix сохраняет strict TLS/URL/SHA.
49761541878 — hosted arm64 runner не назначен/capacity constraint, retry superseded.
49768335416 — generated project drift из нового Python test. Test перемещён в
Verification, discovery path исправлен; reproducibility PASS. Intel runner
поддерживает Xcode26.3. Serial run49857604936 выявил реальные UI failures:
4s startup ожидание принимало пустой экран за уже принятое consent, состояние
кнопки проверялось немедленно после checkbox, unoptimized cup tap5.229s>5s.
Run отменён при переходе на пять независимых jobs, не является PASS.
В86fc25c helper ждёт disclosure либо home до20s и enabled acceptance до8s,
не предвыбирая consent. Три полных UI suites выполняются отдельно с -O,
timeout75 минут на job; backend и unsigned-device/offline проверки сохранены.
Billing относится к раннему run49716988933 и не является
текущим диагнозом. Промежуточные cancelled runs не объявляются green.

Run49873363176: verify/Release build и backend220 PASS; iPad23/8skips/1fail,
из-за offscreen acknowledgement control; privacy5/5 PASS. Video/event coordinates
и xcresult сохранены privately. Новый helper67b5b9e проверяет viewport containment,
стабильные frames и переключение0→1 реальным tap. Локально6/6 PASS: five privacy
и animated cup. Новый test-ios.sh ограничивает отдельный test300s, чтобы сохранять
ошибку зависания; assertions/анимации и состав suites сохранены.

При получении phone job logs обнаружен также завершённый Store suite23/9skips/2fail:
checkbox и9.788s driver tap, из них >7s SpringBoard interruption handling.
Privacy5/5 PASS; job помечен cancelled при supersede. Development navigation
10/1skip/0fail; финальные privacy screenshots прерваны, полного PASS нет.
Финальный cup test записывает driver round-trip как attachment; ошибочный
порог tap<5s удалён, snapshot<3s и destination3s сохранены. Это коррекция
измерения, не доказательство задержки приложения<5s и не скрытый skip case.

Run49884105392/source9960292: backend220/verify/Release PASS; Development Runner
не подключился к XCTest, system watchdog0x2182BAAD на Initialization. Store phone
23/9skips/1fail на7.787s AX round trip, privacy5/5 PASS. iPad: первый account-screen
test превысил300s, затем terminate/launch errors; последующий recovery14 tests
PASS, общий результатFAIL. Эти результаты не объявляются green.

Source303000d убирает также неверный snapshot wall-time threshold: сохраняет
3s cup/destination existence waits и label assertions; оба driver round trips
записываются как attachments. Добавлен simctl boot/bootstatus перед XCTest для
полной инициализации Simulator. Нет обещания app latency<3s/5s. На локальном
iOS26.0.1 consent1/1 и новый navigation1/1 PASS, Demo26.3.1 с300s flags1/1 PASS.
Все тестовые cases остаются, shipping app source по прежнему89f6419.

## Физический iPhone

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
не засчитаны; [оставшийся план](../../mobile/ios/Release/PHYSICAL_QA_REMAINING.md).

## Production и policy

API/LV2 deployed:8 legacy modules/jobs и32 history paths retired,269 других paths
и auth/health сохранены. 10/10 node helpers retired, config SHA/Xray PID неизменны
при rollout. Retention disabled/indexes0, independent registry disabled.
Разрешённый ранее50 161-record purge не повторялся; все3 replicas read-only
перепроверены16.12, four history counts0. Files/backups не удалялись.
Canary36/36 up=true, checked_at09:22:17UTC. Вечерний API/LV2 recheck PASS.

RU/EN prepared policy/website source синхронизированы с Build11, edition16.12:
10 sections каждого языка exact match, terms/refund/прочие source bytes preserved,
frontend typecheck PASS. Policy не опубликована; owner content approval не
устанавливает publisher/operator/provider facts. Notes<4000 chars.
App Store upload/reply/resubmit не выполнялись. Последний ASC read15.12:
REJECTED, Build9 attached, MANUAL; текущей авторизованной вкладки нет.
