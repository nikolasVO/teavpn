# Проверенные результаты на 15 декабря 2026 года

Это технический срез для инвестора. Он не подтверждает готовность к публикации.
Первичные receipts хранятся приватно в `artifacts/investor-handoff-20261215/`;
дампы аккаунтов, tokens, cookies и сырые production logs в комплект не входят.

## GitHub CI

Run [49635570963](https://github.com/nikolasVO/teavpn/actions/runs/49635570963)
для main commit `dd65755d1c86631a18d46785d5259f52160289f0`: **SUCCESS**.
Оба jobs `backend-access` и `verify` завершились успешно. Native library lock,
project generation, Release guard, Swift unit/offline, unsigned Release device
build и UI suites проверены. Physical device tests в simulator ожидаемо skipped.
После этого checkpoint добавляются только явно указанные диагностические
инструменты; успех старого run не выдаётся за проверку другого commit.

## Физический iPhone

Используется изолированное QA-хранилище; личный аккаунт владельца не загружается.
Другие VPN/filters выключены владельцем. Проверки ниже выполнены development
сборкой с тем же VPN core/configuration code, не установкой Distribution IPA
через TestFlight.

- Строгий TLS: TeaVPN API и Apple HTTP 200/200.
- Guest API/state и 40 реальных UI taps: начисление подтверждено.
- Registered QA: настоящий password login и account load на iPhone — PASS,
  active subscription. VPN GB — connected; HTTPS literal IP и domain — 200/200,
  ожидаемый выход 166.88.4.145 подтверждён без записи исходного IP телефона.
  Созданная для этого прогона QA session отозвана, account не удалялся.
- Guest KG2: connected/control stream/renewal сами по себе не доказывают
  передачу пользовательского трафика. Автономные HTTPS/IP/domain probes пока
  дают timeout. Привязка физического интерфейса и альтернативный TLS fingerprint
  не решили проблему; эти неподтверждённые изменения отменены.
- Xcode connection при VPN старте терялся; отдельный автономный on-device probe
  позволяет отделить эту потерю control channel от настоящих HTTP результатов.

Guest physical deletion, IPv6 baseline/tunnel/leak, Wi-Fi/LTE switch,
lock/reconnect и interactive Apple/email OTP/Telegram не объявляются PASS.
Root cause guest data plane ещё устанавливается, general VPN failure не
приписывается всем режимам после успешной registered проверки.

## Production и документы

После checked backend rollout живые disposable guest/registered DELETE и retry
дают 200; старые token/secret/account — 401, 7 granular game collections пусты.
Independent registry остаётся disabled. Все 3 replicas после согласованного
Mongo purge проверены; files/backups не удалялись. Серверный canary после rollout:
первый прогон 35/36 с DNS timeout RU3→SG; повтор 36/36 up=true. Оба результата
сохранены. Это серверные проверки, не доказательство iPhone data plane.

Локальные backend 204 PASS, Swift 170 PASS. Текущая RU/EN policy .2 прошла
4 browser render checks: iPhone/iPad × RU/EN, все paragraphs видимы, overflow нет.
Проверка — local intercept production assets с точным policy-only overlay;
сайт пока не публиковался. Terms/refund byte-preserved.

В Notes 3939 Unicode characters. Ответ Apple/Notes не отправлялись, Build 10
не загружен, resubmit/public release не выполнялись. Закрытие юридических,
provider/retention/backup, FileTimestamp/export вопросов проверяется отдельно
по [worklist](APP_STORE_WORKLIST.md).
