# TeaVPN 0.5.0 (10): текущая готовность и передача

> Обновление 16.12: новый guest TLS transport использует системную проверку TLS
> Apple. 173 Swift tests PASS, включая отказ недоверенному сертификату. На iPhone
> подтверждены HTTPS и KG2 exit. После Mux: 4/4 HTTPS=200 и authenticated guest
> state через VPN PASS, 5 carriers без отказов вместо прежнего насыщения 32. IPv6
> baseline отсутствует. Подробности: NATIVE_TLS_GUEST_FIX_20261216.md.
> Archive 194829 ниже предшествует этому изменению и будет заменён новым
> подписанным кандидатом; его 43-section comparison не относится к новому коду.
> Новая сборка в Apple не загружалась. Release-ready не подтверждён.

Срез 15 декабря 2026 года. **Подписанный кандидат подготовлен и исходники
переданы в main. К публикации в App Store приложение пока не готово.**
Текущая работа относится только к App Store. Доступ инвестору к приватному
репозиторию выдаёт владелец; Google Console исключена из задачи.

## Сборка и исходники

- Канонический код: https://github.com/nikolasVO/teavpn/tree/main.
- Вход для инвестора: [docs/investor/README.md](../../../docs/investor/README.md).
- Подписанный кандидат: 0.5.0 (10), Team GYKLS69DQ3, Bundle app.teavpn.ios,
  версия disclosure 2026-12-15.2.
- XCArchive: `mobile/ios/build/app-store/20261215-194829/TeaVPN.xcarchive`.
- Distribution IPA: `mobile/ios/build/app-store/20261215-194829/export/TeaVPN.ipa`.
- IPA SHA-256: `91d00df52f8ea12ece30e0b8c964261d8da244f582801340a3cc301aa90be20f`.
- Исходный checkpoint этой сборки: `a58577c4fcd2650923c847fd113077149a433152`;
  последующие диагностические DEBUG-изменения указываются отдельно. История Git
  сохранена, main обновлён fast-forward. Артефакты передаются отдельным private
  prerelease; source ZIP привязан к commit тега. Exact hashes/provenance:
  [BUILD_ARTIFACTS.json](../../../docs/investor/BUILD_ARTIFACTS.json).
- Все четыре code signatures/profiles/entitlements проверены. Архив development
  signed, IPA distribution signed. 43 Mach-O секции туннеля совпали с Build 9;
  pinned криптография не менялась. В Release IPA нет developer launch flags,
  mock guest token, QA suites или пароля ревьюера.
- Предыдущие локальные archives 161401/163415/185531 superseded. Build 10
  в App Store Connect не загружен, в TestFlight не устанавливался.

## Production: что действительно применено

| Пункт | Фактический результат | Ограничение |
| --- | --- | --- |
| Новый сбор истории | Отключён на 10 действующих VPN nodes и обоих API; прежнее registry comparison / ip-api.com enrichment отключено | Не означает отсутствия всех сетевых/system logs |
| Raw Nginx | Отключён на 11 текущих hosts, включая main/stream | UFW/security/system logs сохраняются |
| Точный Mongo purge | Owner approval + no-holds: удалены 34 580 client_domains и 15 581 xray_activity по manifest `4af00ac2c95f36b5a595d0dc67a48005bd1501ce4db07db45d461e651ba1561f`; все 3 replicas: 4 target collections пусты | Файлы/backups/retired copies не входили; повторно apply не запускался |
| Защищённые данные | Инварианты accounts/profiles/balances при purge PASS | Тарифы и действующие VPN права не менялись |
| Retired NL2 | До restart проверены clients=0, established Xray TCP=0; raw Xray и Nginx отключены, non-log Xray hash сохранён, nginx -t PASS | Старые файлы сохранены; 4 других retired hosts недоступны и через alternate route |
| Backend overlay | Checked deployer: candidate health/readiness, 301 route/auth checks; standby LV2 затем API активированы, rollback подготовлен | Присутствие остальных tools в main не означает их deployment |
| Реальное удаление disposable identities | Guest/registered: DELETE и повторный DELETE=200, state/account и старый token/secret после удаления=401; 7 granular game collections=0 | Только специально созданные fixtures; не доказательство уничтожения всех backup |
| Erasure registry / restore | Код установлен и изолированно проверен | Registry disabled: независимые key/authority/latest digest и обязательный restore gate не развёрнуты |
| Серверный data plane после rollout | Повторный authenticated canary: 36/36, up=true, checked_at 2026-12-15T20:17:07.732971+00:00 | Первый прогон 35/36: DNS timeout RU3→SG; сохранён, не переписан как PASS |

Deployment receipts: `artifacts/investor-handoff-20261215/`:
`API-backend-activate.json`, `LV2-backend-activate.json`,
`live-deletion-verification.json`, `production-alternate-acceptance.json`,
`post-erasure-canary.json`, `legacy-minimize.json`, `legacy-nginx-minimize.json`,
`retired-alternate-inspection.json`. Они приватны и не добавляются в Git.
Первичный purge и replica receipts: `artifacts/final-release-20261215/`.

## Проверки и реальные ограничения

Локально: 204 backend tests PASS с отдельной loopback Mongo replica set;
170 Swift tests PASS, AppModel 39 assertions и Release flags guard PASS.
Store Preview: 23 tests, 9 expected skips, 0 failures; iPad privacy 5/5.
После disclosure .2 адресные privacy/guest UI: 2/2 iPhone и 2/2 iPad PASS.
Initial Debug failures сохранены; language-row scroll исправлен и адресно
проверен 2/2. Remote CI для main dd65755 полностью SUCCESS (оба jobs):
https://github.com/nikolasVO/teavpn/actions/runs/49635570963.
Debug iPhone 23 tests/9 skips/0 failures, Store Preview iPhone 23/9/0,
iPad 23/8/0. Следующий диагностический checkpoint проверяется отдельно.

Physical iPhone: после отключения других VPN/filters строгий TLS к TeaVPN/Apple
200/200. Реальный guest загрузился, 40 UI taps начислены. При старте VPN
потерян Xcode control channel. Отдельная автономная on-device проверка получила
connected=true, но HTTPS/DNS probes завершились timeout; полноценный VPN PASS
не заявляется. Повтор с HTTPS по literal IP и удержанием экрана включённым
проводится отдельно. Registered QA на iPhone: настоящий password login, account
load/active subscription, GB VPN, HTTPS по IP/domain 200/200, expected GB exit
подтверждены. Созданная QA session отозвана. Это SDK/API device test, не проверка
всего sign-in UI. Guest deletion UI на физическом устройстве,
IPv6 baseline/tunnel/leak, Wi-Fi/LTE, lock/reconnect и interactive Apple/email OTP/
Telegram ещё не объявлены PASS. Simulator/server проверки их не заменяют.

## Документы, право и App Store Connect

RU/EN политики подготовлены и согласованы по содержанию, source согласован с
документами. Текущая редакция отражает purge и отключение NL2 logging.
Policy-only overlay подготовлен; terms/refund byte-preserved. Новый текст
**не опубликован**: остаются ранее установленные operator/publisher/legal
условия. Согласие с текстом не устанавливает фактические договоры/страны/сроки.

App Privacy: live 14 категорий совпали с таблицей, linked/no tracking,
Analytics только User ID. Browsing History не снята из-за неустранённых copies.
Notes включают прежние reviewer instructions и три ответа, меньше 4000 символов.
Ответы Apple и Notes не отправлены.

Критические открытые вопросы:

1. Реальная передача трафика на iPhone и остальные physical auth/network сценарии.
2. AVISEN / ТОО «Skill Genius»: юрлицо, membership/team, право публикации и
   operator/processor roles. Владелец обещал сведения позднее; NDA по KG не
   позволяет объявлять неизвестную инфраструктуру собственной.
3. FileTimestamp в pinned Go/OpenSSL: нужны реальные reachable call sites и
   допустимые purposes/SDK manifest либо безопасный rebuild + regression.
   Подпись/совпадение crypto bytes не устраняют этот вопрос.
4. Exact export classification, условия РФ и Guideline 5.4: все получатели,
   договорная цепочка, физические страны copies, доступ и retention.
5. Retired hosts, log/backup copies, обоснованные сроки и independent restore
   suppression. На blanket удаление 419 inventory files разрешения нет;
   нужен отдельный reviewed content scope/holds. Разрешённый Mongo purge завершён.
6. Законная роль Owner/Admin/App Manager того же provider: текущий Developer
   получает 403 на prices/territories. Фактические RUS-only/free пока не доказаны.

ASC: версия 0.5.0 REJECTED, submission UNRESOLVED_ISSUES, Build 9 attached,
release MANUAL. TeaVPN Internal существует, 9/8/7 в группе; Build 10 не загружен.
Reviewer password login/account проверены на HTTPS vhost: 200/200, access до
08.06.2027, созданная QA session отозвана. Это не physical sign-in.
Новые сертификаты не создавались/не отзывались. Цены не менялись.

После закрытия требований: exact build upload → processing/export → проверить
App Privacy/metadata/территорию/цену → разрешённая TestFlight проверка → итоговый
отчёт и одно подтверждение resubmit. Reply/Notes/resubmit затем выполняются
вместе с фиксацией exact attached build. Публичный выпуск — отдельное
подтверждение после Apple approval и свежего smoke. Активный storefront URL
не заявляется; известный App ID 6845230672 не является receipt публикации.

## Материалы

- [Ответ Apple EN](APP_REVIEW_VPN_RESPONSE_EN.md), [перевод RU](APP_REVIEW_VPN_RESPONSE_RU.md),
  [Notes](APP_REVIEW_NOTES_FINAL.md), [полная evidence matrix](APP_REVIEW_VPN_EVIDENCE.md).
- [Policy RU](PRIVACY_POLICY_FINAL.md), [Policy EN](PRIVACY_POLICY_FINAL_EN.md),
  [App Privacy](APP_PRIVACY_FINAL.md), [owner approvals](FINAL_OWNER_APPROVALS.md).
- [Подробный запрос инвестору по AVISEN](../../../docs/investor/AVISEN_OPERATOR_INFORMATION_REQUEST.md),
  [worklist](../../../docs/investor/APP_STORE_WORKLIST.md),
  [проверка кода/IPA](../../../docs/investor/BUILD_AND_REVIEW.md).

Исторические baseline и ранние ограничения остаются в evidence и Git history.
Этот документ заменяет прежний срез готовности; прошлые FAIL не удалены.
