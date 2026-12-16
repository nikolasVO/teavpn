# Проверенные результаты на 16 декабря 2026 года

Это технический срез для инвестора. Он не подтверждает готовность к публикации.
Первичные receipts хранятся приватно в `artifacts/investor-handoff-20261215/`;
дампы аккаунтов, tokens, cookies и сырые production logs в комплект не входят.
[Сводка JSON](VERIFICATION_SUMMARY.json), [exact artifact provenance](BUILD_ARTIFACTS.json).

## Подписанный кандидат и локальные проверки

Чистый source `7cef200670cdc729eff595780b59eba051f4f52a`, disclosure .2,
archive `20261216-042234`, IPA SHA-256 `01e3d1a6e4576d15b2de856ce8a0e148c9b9f457bf845184c6101cfe60d7c592`.
Все четыре archive/IPA app/extension подписи, profiles и entitlements PASS.
Archive development signed; IPA distribution signed. Фактические Release bytes
не содержат developer QA markers. Native library payloads/locks проверены,
Swift extension изменился; прежнее 43-section comparison с Build 9 не применимо.

204 backend tests PASS с отдельной loopback Mongo replica set. 173 Swift tests
PASS, включая self-signed TLS rejection до передачи VLESS app bytes.
Generated project reproducibility/verify и Release flags guard PASS.
Полный локальный iPhone Store Preview: 23 tests, 9 expected skips, 0 failures.
Полный локальный iPad Store Preview: 23 tests, 8 expected skips, 0 failures.
Последующий main содержит документы и DEBUG-only marker inspector; для exact
binary source нужно использовать указанный commit, а не произвольный HEAD.

## GitHub CI

Run [49635570963](https://github.com/nikolasVO/teavpn/actions/runs/49635570963)
для `dd65755d1c86631a18d46785d5259f52160289f0`: SUCCESS обоих jobs. Проверены
170 Swift tests, native lock, project generation, Release guard, unsigned device
Release build, iPhone Debug/Store Preview и полный iPad UI. Это прежний commit.

Run [49715719365](https://github.com/nikolasVO/teavpn/actions/runs/49715719365)
для acee76b failed: test source добавлен после project generation. Project
синхронизирован в 7cef200; локальная reproducibility проверка PASS.
Run [49716988933](https://github.com/nikolasVO/teavpn/actions/runs/49716988933)
для подписанного source НЕ запустил jobs. Check annotations: failed account
payments / spending limit; runner_id=0, steps отсутствуют. Это внешний GitHub
Billing blocker. Успех старого run не выдаётся за CI нового commit; billing
настройки и расходы не менялись.

## Физический iPhone

Изолированное QA-хранилище; личный аккаунт владельца не загружается.
Проверки development сборкой используют shipping VPN transport/configuration;
Distribution IPA через TestFlight не устанавливался.

- Строгий TLS к TeaVPN/Apple: HTTP 200/200. Guest API/state и 40 реальных UI taps:
  начисление подтверждено.
- Registered QA: настоящий password login/account, active subscription, GB
  REALITY VPN, HTTPS по IP/domain HTTP 200/200, ожидаемый GB exit PASS.
  Созданная QA session отозвана. Это SDK/API device test, не весь sign-in UI.
- Guest KG2: прежние timeout/TLS failures сохранены. System TLS adapter с
  обычной проверкой сертификата и Mux: 4/4 HTTPS probes HTTP 200, включая API;
  authenticated guest state через VPN PASS, ожидаемый KG2 exit/country PASS.
  После Mux 5 carriers/0 rejects; прежнее насыщение 32 carriers/217 rejects
  устранено в наблюдаемом прогоне. Exact underlying SDK/network cause прежнего
  TLS поведения не установлен. См. NATIVE_TLS_GUEST_FIX_20261216.md.
- Владелец вручную прошёл UI-удаление QA-гостя и подтвердил кнопку нового гостя.
  После preserving-keychain reinstall/relaunch marker=true, token/identity=false,
  registered account=false. Фактический screenshot проверен: результат удаления
  и CREATE A NEW GUEST; новый гость автоматически не создан. Это human-assisted
  evidence. XCTest не смог включить automation mode до test body — не PASS.
- IPv6 baseline и tunnel IPv6 недоступны на текущей сети. Это НЕ доказательство
  отсутствия IPv6 leaks. Wi-Fi/LTE, lock/reconnect и interactive Apple/email OTP/
  Telegram ещё не объявлены PASS.

Xcode control channel при VPN может теряться; самостоятельные device probes
позволяют проверить HTTP независимо. Standalone baseline подтвердил обычный HTTPS
без GB/KG2 exit. Device idle timer после проверки восстановлен перезапуском без
QA keep-awake флагов.

## Production и документы

После checked backend rollout живые disposable guest/registered DELETE и retry
дают 200; старые token/secret/account — 401, 7 granular game collections пусты.
Independent registry остаётся disabled. Все 3 replicas после согласованного
Mongo purge проверены; files/backups не удалялись. Серверный canary после rollout:
первый прогон 35/36 с DNS timeout RU3→SG; повтор 36/36 up=true. Оба сохранены.
Recheck 16.12: API/LV2 health/ready/providers 200, target history 0/0/0/0.

RU/EN policy .2 прошла 4 local browser render checks: iPhone/iPad × RU/EN,
все paragraphs видимы, overflow нет. Это local intercept production assets с
policy-only overlay; сайт не публиковался. Terms/refund byte-preserved.
Notes укладываются в 4000 символов. Ответ Apple/Notes не отправлялись, Build 10
не загружен, resubmit/public release не выполнялись. Юридические/provider/
retention/backup/FileTimestamp/export вопросы — в [worklist](APP_STORE_WORKLIST.md).
