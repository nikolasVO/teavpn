# TeaVPN 0.5.0 (8) — результат privacy remediation

> 11.12.2026: Mongo/Standby API восстановлены; privacy guard активирован на LV2,
> Xray logging отключён на 8/10 VPN nodes. Primary API/KG1/KG2 недоступны,
> nginx/system/backup sinks и полный fleet acceptance остаются открытыми.
> Browsing History всё ещё SELECT. Текущие доказательства, IP для владельца и
> оставшиеся проверки: [RELEASE_RECOVERY_20261211.md](RELEASE_RECOVERY_20261211.md).
> Предыдущие статусы «не deployed» ниже относятся к 10.12 и являются историческими.


10.12.2026. **Подписанный локальный кандидат подготовлен; к отправке не готов.**
По решению владельца серверные вопросы отложены. В Apple ничего не загружено,
Review не отправлен, labels и публичная policy не опубликованы. Production-данные,
старые журналы, backup и ключи не удалялись. Тарифы, права, юрлицо не менялись.

## Сборка

- IPA: `mobile/ios/build/app-store/20261210-200824/export/TeaVPN.ipa`
- Archive: `mobile/ios/build/app-store/20261210-200824/TeaVPN.xcarchive`
- Version/build обоих targets: **0.5.0 (8)**; свободность номера в ASC UNVERIFIED.
- SHA-256 IPA: `198750a477e835325113e574543666d15621f531a2f361fca59848996df366fe`
- Apple Distribution / Team GYKLS69DQ3, strict signatures обоих bundles проверены.
  App IDs соответствуют provisioning, get-task-allow=false, profiles до 07.12.2027.
  IPA экспортирован из cached signing без разрешения provisioning updates.
- App manifest: 14 типов; tunnel: 6. Linked=true, Tracking=false, Analytics только
  User ID приложения. UserDefaults CA92.1 только app, SystemBootTime 35F9.1 оба.
- ITSAppUsesNonExemptEncryption=NO не добавлен. Native stat/fstat/lstat imports
  остаются в обоих targets; **FileTimestamp/SDK purpose не закрыт**.
- Проверка 19 файлов exported bundle не нашла private-key/GitHub-token patterns
  или известный пароль review account; private key/credentials files отсутствуют.
  Это не гарантия отсутствия всех возможных секретов зависимостей. Receipts:
  `artifacts/privacy-remediation-20261210/build8-secret-scan.json` и
  `artifacts/privacy-remediation-20261210/build8-verification.json`.
- Загруженный Build 7 и его старые manifests не изменены.

## Подготовленные изменения

1. Privacy-only API overlay из хешированного LV2 baseline: collectors/ingest и
   history views прекращают обращение к истории при default-off; views 410/no-store.
   Reverse lookup перестаёт обращаться к ip-api.com и внешнему reverse DNS даже
   при legacy flag=true. Traffic/quota diagnostics сохранены без history reads.
2. В payload нет новых mobile/router scope, account/subscription/commerce changes:
   восемь точечно изменённых файлов + новый helper + пять неизменных файлов.
   Для primary пакет нужно пересоздать из его собственного live baseline.
3. Guard prize claim проверяет league/rules до encryption/записи контакта.
   Владелец подтвердил: призы не запускались, выдачи нет. Клиент не обещает
   текущий сбор телефона/адреса, форма требует email/Telegram и скрыта без лиги.
   Name остаётся в декларации из-за account/Telegram, не из-за доставки.
4. Обновлены consent 2026-12-10.3, отдельные manifests и таблица App Privacy:
   **14 SELECT / 21 DO NOT SELECT**. Browsing History всё ещё SELECT: серверный
   сбор продолжается, а старые данные/копии не уничтожены.
5. Policy подготовлена в исходниках и отдельным AST overlay существующего LV2
   public bundle: меняется только LEGAL_DOCS.privacy, остальной bundle неизменен.
   Текст честно описывает продолжающийся сбор, старые записи и незапущенные призы.
   Он не опубликован и после остановки сбора потребует следующей актуализации.

## Production и границы результата

Повторный read-only preflight 19:27 UTC: RU3/RU4/DE3/DE4/LV2/GB/SG/FI доступны;
primary API недоступен, в том числе через RU3/LV2 — No route to host. KG1/KG2
не отвечают по SSH. Причина владельцу неизвестна. Standby readiness=503,
Mongo ReplicaSetNoPrimary. Новые DB counts не получены; значения из 16:43 UTC
в прежнем аудите нельзя считать повторным подтверждением после исправления.

**Никаких production activation/restart/staging в этой итерации.** Не выполнен
post-deployment acceptance: развёртывания не было. Прежние Xray logging candidates
остались неактивными. На восьми доступных VPN узлах destination logging ещё
включён. API/nginx/system journals/backups не получили нового privacy acceptance.
Failover, изменение Mongo topology и восстановление старого dump не выполнялись.

Порядок rollout, preflight, риски и rollback:
[PRIVACY_REMEDIATION_PLAN.md](PRIVACY_REMEDIATION_PLAN.md).
Сроки старых данных и отдельное разрешение на их удаление:
[PRIVACY_RETENTION_APPROVAL.md](PRIVACY_RETENTION_APPROVAL.md) — **не утверждено**.

Локальные пакеты (не deployed):

- `artifacts/privacy-remediation-20261210/LV2-privacy-payload-v2.tar.gz`
- `artifacts/privacy-remediation-20261210/LV2-privacy-payload-v2/manifest.json`
- `artifacts/privacy-remediation-20261210/LV2-web-privacy-payload/`
- `artifacts/privacy-remediation-20261210/LV2-web-privacy-payload-receipt.json`
- `artifacts/privacy-remediation-20261210/overlay-validation.json`

## Проверки

- Backend полный: **1698 passed, 22 skipped**, 5 warnings.
- Swift unit: **168 passed**.
- Release UI / PrivacyConsentUITests, iPhone simulator: **3 passed, 0 failures**.
  Первое выполнение остановилось на дублировании manifest resource; generator
  исправлен, повторные build/test и signed export успешны.
- Project/static audit: **562 checks passed**; release-preflight и public configuration проверены.
- API payload: checked-deployer validate_payload принят, 14 SHA проверены, exact function diff, collectors early-exit,
  reverse lookup без network, отсутствие scope/subscription changes.
- Policy overlay: валидный JS AST и неизменность всех байтов вне policy object.
- CI: запущен для source commit f500a0200b067f3208c6da906ab689ef4ef46b7b:
  https://github.com/nikolasVO/teavpn/actions/runs/48637236543
  **SUCCESS**: backend 138 passed; UI 34 passed, 17 skipped, 0 failures
  (development iPhone, store iPhone/iPad). Итог в verification.json и
  `artifacts/privacy-remediation-20261210/ci-final-summary.json`.
- Physical QA: **NOT RUN**, включая реальный VPN, DNS/IPv6, все серверы,
  background/reconnect, Wi-Fi/LTE, login, lease/time/subscriptions/deletion.
  Ранее владелец принял риск отсутствия проверки; успешные UI tests её не заменяют.
- Screenshot ZIP Build 7 сохранён, но экран «Данные и VPN» не соответствует новому
  тексту Build 8; его нужно переснять перед использованием. Недостающие реальные
  active VPN/subscription/earned-time screenshots остаются NOT CAPTURED.

## Что остаётся до подачи

Восстановить API/Mongo и доступ к KG; выполнить отдельный privacy rollout и
post-deployment audit; опубликовать фактически верную policy; решить retention.
Закрыть native FileTimestamp/SDK manifest вопрос, затем при изменении native
bytes пересобрать новый кандидат. Проверить membership/издателя, условия
распространения VPN в России и допустимость монетизации без IAP. Это отдельные
открытые вопросы; решение отложить серверную работу их не подтверждает.

App Privacy ответы: [APP_PRIVACY_CONNECT_FINAL.md](APP_PRIVACY_CONNECT_FINAL.md).
Native evidence: [NATIVE_PRIVACY_AUDIT.md](NATIVE_PRIVACY_AUDIT.md).
