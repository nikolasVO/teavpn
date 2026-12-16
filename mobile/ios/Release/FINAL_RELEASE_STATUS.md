> Продолжение 16.12: интегрируется проверенный Build 11, disclosure 2026-12-16.1.
> Удалены history collectors/jobs/routes из source; checked manifest v2 и
> source-only node retirement проверены. TTL по умолчанию disabled, массовая
> очистка заменена read-only census. 173 Swift tests и основной backend suite
> 228 PASS; дополнительные TTL/helper safety tests PASS. UI/новый signed archive
> и production activation оформляются отдельными receipts. Build 10 ниже —
> предыдущий подписанный кандидат; неподтверждённые statements внешнего patch
> не приняты. Юридические/native/backup/physical условия не объявлены закрытыми.

# TeaVPN 0.5.0 (10): текущая готовность и передача

Срез 16 декабря 2026 года (МСК). **Новый кандидат подписан, исправленный гостевой
VPN проверен на iPhone. К публикации в App Store приложение пока не готово.**
Продолжать с прежним Build 9 как с исправленным кандидатом нельзя: новое
раскрытие, guest deletion и guest TLS/Mux требуют нового бинарного Build 10.
Production-изменения сами по себе не обновляют установленный Build 9.
Работа относится только к App Store. Доступ инвестору к приватному репозиторию
выдаёт владелец; Google Console исключена из задачи.

## Сборка и исходники

- Канонический код: https://github.com/nikolasVO/teavpn/tree/main.
- Вход для инвестора: [docs/investor/README.md](../../../docs/investor/README.md).
- Кандидат 0.5.0 (10), Team GYKLS69DQ3, Bundle app.teavpn.ios,
  disclosure 2026-12-15.2.
- XCArchive: `mobile/ios/build/app-store/20261216-042234/TeaVPN.xcarchive`.
- Distribution IPA: `mobile/ios/build/app-store/20261216-042234/export/TeaVPN.ipa`.
- IPA SHA-256: `01e3d1a6e4576d15b2de856ce8a0e148c9b9f457bf845184c6101cfe60d7c592`.
- Exact clean source: `7cef200670cdc729eff595780b59eba051f4f52a`.
  Последующие main/tag changes — документы и DEBUG-only marker inspector;
  они не выдаются за source использованного IPA. Git history сохранена.
- [Private prerelease с файлами](https://github.com/nikolasVO/teavpn/releases/tag/ios-0.5.0-build10-review-candidate),
  [asset/source hashes](../../../docs/investor/BUILD_ARTIFACTS.json).
- Четыре archive/IPA app/extension signatures/profiles/entitlements PASS.
  Archive development signed, IPA distribution signed. Native library locks и
  payloads проверены; Swift extension изменился. Старое сравнение 43 секций с
  Build 9 относится к superseded archive 194829, не новому кандидату.
- Release app/extension bytes не содержат developer QA flags, mock tokens,
  QA suites/input paths. Guest TLS marker присутствует. Все прежние локальные
  кандидаты superseded; Build 10 в Apple не загружен и не установлен TestFlight.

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

## Проверки и ограничения

204 backend tests PASS, disposable loopback Mongo. 173 Swift tests PASS,
включая недоверенный TLS peer без передачи VLESS app bytes. Generated project,
Release flags/markers и native locks проверены. Полный iPhone Store Preview:
23 tests/9 expected skips/0 failures. Полный iPad Store Preview:
23 tests/8 expected skips/0 failures. Актуальный CI статус и первичные
receipts: [verification](../../../docs/investor/VERIFICATION_20261215.md).

На physical iPhone registered GB/REALITY, настоящий password/account, HTTPS
IP/domain и ожидаемый exit PASS, QA session отозвана. Guest KG2 после system
TLS/Mux: 4/4 HTTPS=200, API/state через VPN PASS, ожидаемые exit/country KG PASS,
5 carriers без отказов. Прежние timeouts и pre-Mux saturation сохранены.
Exact SDK/network root cause прежнего TLS не установлен.

Владелец вручную удалил QA-гостя. После relaunch token/identity отсутствуют,
durable marker=true, экран показывает результат и CREATE A NEW GUEST.
Это human-assisted check; XCTest automation mode не включился до test body.
Личный аккаунт не загружался. IPv6 baseline отсутствует; leak freedom не доказана.
Wi-Fi/LTE, lock/reconnect, interactive Apple/email OTP/Telegram не объявлены PASS.

Последний remote green run 49635570963 относится к dd65755. Generated-project
failure acee76b исправлен в 7cef200. Run 49716988933 для нового source не стартовал:
GitHub account payments/spending limit (check annotations). Новый source нельзя
объявлять remote CI green; локальные результаты раскрыты отдельно.

## Что действительно мешает дальнейшей отправке

1. AVISEN / ТОО «Skill Genius»: юрлицо, membership/team, право публикации,
   controller/processor roles. Владелец даст сведения позднее. NDA по KG не
   позволяет объявлять неизвестную инфраструктуру собственной.
2. Hosting/DNS/backup recipients: полная договорная цепочка, safeguards, реальные
   страны всех copies, доступ и retention. Указанные service locations — не
   полное документальное подтверждение физического хранения.
3. FileTimestamp в pinned Go/OpenSSL: нужны reachable call sites и допустимые
   purposes/SDK manifest либо безопасный rebuild + regression. Reason не выдуман.
4. Exact export classification, условия РФ и Guideline 5.4. Сохранённый exemption
   flag Build 9 и использование Apple TLS не классифицируют bundled Go/GOST.
5. Retired hosts/log/backup copies, обоснованные сроки и independent restore
   suppression. Разрешённый Mongo purge завершён; blanket deletion 419 files
   не разрешён. Нужен отдельный reviewed content scope/holds и доступ к 4 hosts.
6. Оставшиеся physical QA сценарии и GitHub CI billing.
7. Owner/Admin/App Manager того же provider: Developer получает 403 на prices/
   territories. Фактические RUS-only/free пока не доказаны имеющимися правами.

## Документы и App Store Connect

RU/EN policy подготовлены, содержание согласовано; source соответствует .2,
policy-only overlay и local iPhone/iPad RU/EN render PASS, terms/refund сохранены.
Новая policy не опубликована: operator/publisher/legal условия не закрыты.
Согласие с текстом не устанавливает фактические договоры/страны/сроки.

App Privacy: live 14 linked/no-tracking категорий совпали с таблицей, Analytics
только User ID. Browsing History не снимается из-за остаточных copies и scope.
Notes содержат прежние инструкции ревьюеру и три ответа; менее 4000 символов.
Reply/Notes не отправлены. На последнем чтении ASC: 0.5.0 REJECTED,
UNRESOLVED_ISSUES, Build 9 attached, release MANUAL, TeaVPN Internal с 9/8/7.
Новые сертификаты не создавались/не отзывались, тарифы и цены не менялись.

После закрытия требований: exact build upload → processing/export → проверить
App Privacy/metadata/территорию/цену → разрешённая TestFlight проверка → итоговый
отчёт и одно подтверждение resubmit. Reply/Notes/resubmit затем вместе с exact
attached build. Public release — отдельное подтверждение после Apple approval
и свежего smoke. App ID 6845230672 не является receipt опубликованного storefront.

## Материалы

- [Ответ Apple EN](APP_REVIEW_VPN_RESPONSE_EN.md), [перевод RU](APP_REVIEW_VPN_RESPONSE_RU.md),
  [Notes](APP_REVIEW_NOTES_FINAL.md), [evidence matrix](APP_REVIEW_VPN_EVIDENCE.md).
- [Policy RU](PRIVACY_POLICY_FINAL.md), [Policy EN](PRIVACY_POLICY_FINAL_EN.md),
  [App Privacy](APP_PRIVACY_FINAL.md), [owner approvals](FINAL_OWNER_APPROVALS.md).
- [Запрос по AVISEN](../../../docs/investor/AVISEN_OPERATOR_INFORMATION_REQUEST.md),
  [worklist](../../../docs/investor/APP_STORE_WORKLIST.md),
  [код/IPA](../../../docs/investor/BUILD_AND_REVIEW.md),
  [TLS change evidence](NATIVE_TLS_GUEST_FIX_20261216.md).

Исторические baseline и ранние ограничения остаются в evidence и Git history.
Этот документ заменяет прежний срез готовности; прошлые FAIL не удалены.
