# TeaVPN — восстановление и первый релиз, 11.12.2026

**Восстановлены MongoDB и Standby API. Первый релиз пока не готов к подаче.**
Работа выполнена без новых функций, тарифов, StoreKit, смены юрлица и Review.
Клиент/native bytes не менялись: новый Build 9 не создавался, сохраняется Build 8.

## Серверы для проверки владельцем у провайдеров

| Роль | IP | Последняя проверка |
| --- | --- | --- |
| Primary API + третий Mongo member | **193.106.175.36** | SSH недоступен напрямую и через LV2; с RU3 порт 22/80 — No route to host, 443 — timeout |
| KG1 | **195.38.165.81** | SSH и TCP 80/443 не отвечают через доступные серверы |
| KG2, бесплатный VPN pool | **195.38.165.108** | Аналогично KG1; реальный бесплатный туннель не подтверждён |
| Standby API / LV2 | 166.0.23.162 | Восстановлен: backend health/readiness 200, HTTPS с правильным SNI/certificate на сервере 200 |
| Mongo PRIMARY / RU3 | 193.106.175.39 | Работает; доступ по SSH через LV2, Mongo PRIMARY |
| Mongo SECONDARY / GB | 166.88.4.145 | Работает, догнал RU3; quorum 2 из 3 |

Неоплата — **неподтверждённая гипотеза**. Из SSH нельзя установить баланс,
статус остановленной VM или восстановить её питание в кабинете провайдера.
Владелец должен проверить баланс, статус существующих VM и их консоль для трёх
выделенных IP. RU3/RU4 не следует считать выключенными из-за прямого SSH с Mac:
через LV2 оба доступны. Принудительный failover / replica reconfiguration не выполнялись.

## Причина ReplicaSetNoPrimary и восстановление

На RU3 Mongo уже был PRIMARY, а GB оставался SECONDARY со старым optime.
На LV2 и GB hostname `mongo-ru-ingress.teavpn.internal` разрешался в 127.0.0.6;
локальный systemd socket-proxy пересылал Mongo-трафик через **10.76.0.2:27018**,
то есть через недоступный Primary API. Этот relay был единой точкой отказа.
Прямой защищённый путь к **10.76.0.6:27017** работал, включая авторизацию Mongo.

Последовательно на GB, затем LV2 применён только systemd drop-in:

```ini
[Service]
ExecStart=
ExecStart=/lib/systemd/systemd-socket-proxyd --connections-max=256 --exit-idle-time=5min 10.76.0.6:27017
```

Публичные DB-порты не открывались, hostname/состав replica set не менялись.
После восстановления связи GB синхронизировался с RU3, API reconnect прошёл без
восстановления dump или перезапуска mongod. Третий member остаётся недоступным;
запас отказоустойчивости сейчас ограничен двумя оставшимися участниками.

Backup/rollback network config на серверах:

- GB: `/var/backups/teavpn/recovery-20261211-030557`
- LV2: `/var/backups/teavpn/recovery-20261211-030656`
- Drop-in: `/etc/systemd/system/teavpn-mongo-primary-path.service.d/10-direct-ru3-recovery.conf`
- Откат только при необходимости: убрать этот конкретный drop-in, daemon-reload,
  restart `teavpn-mongo-primary-path.service`. Старый маршрут зависит от Primary
  API, поэтому при его недоступности такой откат снова нарушит связь.

## Работоспособность и оставшиеся пункты

| Проверка | Результат / граница |
| --- | --- |
| Primary API | НЕ ВОССТАНОВЛЕН: нужен доступ к VM / провайдеру |
| Standby API + Mongo | PASS: health/readiness 200; PRIMARY RU3, SECONDARY GB, синхронизация восстановлена |
| Публичный домен | BLOCKED: A `teavpn.cc` всё ещё 193.106.175.36. DNS failover enabled, но records/keys пусты. На LV2 HTTPS через pinned resolve проходит; внешний путь и iPhone не подтверждены. Возможный standby A — 166.0.23.162, только с последующей внешней TLS/функциональной проверкой |
| KG1/KG2 | UNREACHABLE; нельзя считать выдачу config 200 успешным подключением |
| App Review email/password | PASS на loopback API standby: login 200, роль user, grant active до 08.06.2027, config шести стран 200, admin 403, тестовая сессия отозвана. Публичный login NOT VERIFIED |
| Apple / Telegram / email OTP | Полные интерактивные сценарии NOT RUN; сообщения/OTP этим аудитом не отправлялись |
| Существующий доступ | App Review invitation grant сохранился; users=36, orders=7, VPN profiles=38. Серверные пробы этого профиля через DE и GB прошли HTTPS по IP и домену. Это не проверка физического iPhone и не оплата/продление реальной платной подписки владельца |
| TEA BREW backend | PASS: синтетический QA guest, 1 принятый тап → 1 секунда, повторный state подтвердил баланс. Настройки игры не менялись, призы выключены. Тестовая запись сохранена; production-данные не удалялись |
| TEA BREW / KG на iPhone | NOT RUN: публичный API/DNS и KG недоступны. Владелец подтвердил готовность участвовать; полный тест Wi-Fi/LTE/DNS/IPv6/background/reconnect/expiry ещё предстоит |
| Privacy-only | ЧАСТИЧНО ВЫПОЛНЕНО: API guard на LV2 и destination logging off на 8/10 VPN nodes; Primary/KG, nginx/system sinks и long-run acceptance остаются открытыми |
| Публичная policy | Подготовлена редакция 11.12.2026 и policy-only JS overlay; НЕ ОПУБЛИКОВАНА. Ожидаются явное согласование владельца и восстановление публичного домена |
| Required Reason APIs | CA92.1 app / 35F9.1 app+tunnel остаются. FileTimestamp OPEN: допустимый purpose для всех активных native callers не доказан; reason не выдуман. См. NATIVE_PRIVACY_AUDIT.md |
| Скриншот «Данные и VPN» | Переснят из Build 8 в 1206×2622, 1320×2868, 2064×2752, RGB, без визуальных правок/фиктивных VPN states |
| Build 9 | НЕ НУЖЕН для выполненных server/config изменений. Если потребуется исправить native bytes/disclosure, нужен следующий свободный номер и повторные проверки |

## Фактически выполненный privacy rollout

Перед API rollout: свежий полный Mongo dump с oplog, зашифрован для существующего
ключа владельца. В изолированном Docker успешно восстановлены 1 947 281 документа,
ошибок 0; users validation=true, проверены counts семи основных коллекций.
Ключ остался на Mac, временные plaintext и изолированный контейнер удалены.
Старые production-записи, архивы, журналы и ключи не удалялись / не pruned.

- Encrypted backup: `artifacts/release-recovery-20261211/mongo-preprivacy-20261211.archive.gz.age`
- SHA: `0824828b7807553562240878eee8d9f064b837c0f72c100f0a19c351e1297ed7`
- Receipt: `artifacts/release-recovery-20261211/fresh-backup-receipt.json`

API release подготовлен из повторно снятого точного LV2 baseline (125 файлов,
тот же hash, что 10.12), а не из всей ветки. Scope/auth/subscription/commerce
изменения исключены. Сначала активирован защитный fallback с закрытой
диагностикой, затем основной вариант с сохранением traffic/quota diagnostics.
В нём collectors/ingest/history views закрыты при default-off, ip-api.com/reverse
DNS lookup удалён, незапущенные prize claims запрещены до encryption/storage.
Проверены 301 существующий path и 3 auth/no-store guards; login/config/grant
повторно проверены после активации.

- Active LV2: `/opt/teavpn/releases/3.1.0-checked-api-20261211T031752Z-730ffdac`
- Protected rollback: `/opt/teavpn/releases/3.1.0-checked-api-20261211T031505Z-54994eba`
- Первое prepare основного варианта завершилось OSError без переключения live;
  повторное prepare и activation успешны. Точная причина transient ошибки не доказана.
- Checked-deployer STATE: `/var/backups/teavpn/checked-api-deployments/`
- Rollback основного релиза сохраняет privacy fallback; не возвращать незащищённый
  исходный API ради обычного отката и не восстанавливать Mongo dump поверх живой БД.

На DE4 canary, затем DE3/GB/SG/FI/LV2/RU3/RU4:

- Сохранены root-only snapshots, проверен `xray -test`, выполнена log-only активация.
- В точном live hardener добавлен принудительный logging none; domains helper
  закрыт до чтения файлов. Остальные functions AST сохранены; результат harden
  совпадает с прежним во всём, кроме `log`: маршруты/users/quota не менялись.
- `access=none, error=none, loglevel=none, dnsLog=false`; все 8 Xray active.
- Два повторных наблюдения подтвердили неизменность старых log sizes/mtime.
  Это короткий интервал наблюдения, не полный acceptance двух длительных циклов.
- Source/cfg backups: `/var/backups/teavpn/helper-privacy/` и
  `/var/backups/teavpn/privacy-node/`; точные STATE каждого узла в receipts.

На LV2 history_enabled=false, ip-api literal отсутствует, Uvicorn access log off.
Осталось `client_domains=34565`, `xray_activity=15581`; прежние данные сохранены.
Nginx raw logs и все system/backup sinks этим rollout не закрыты. На Primary API
и KG код/конфиги непроверены. **Browsing History остаётся SELECT**; обещания
полного no-logs отсутствуют. Полное согласование retention по-прежнему отдельно.

## Подготовленные файлы

- App Privacy: [APP_PRIVACY_CONNECT_FINAL.md](APP_PRIVACY_CONNECT_FINAL.md).
- Policy для согласования: [PRIVACY_POLICY_APPROVAL_20261211.md](PRIVACY_POLICY_APPROVAL_20261211.md).
- Native review: [NATIVE_PRIVACY_AUDIT.md](NATIVE_PRIVACY_AUDIT.md).
- Скриншоты: `artifacts/release-recovery-20261211/TeaVPN-build8-data-disclosure-screenshots.zip`
- Screenshot SHA: `3a6eb5e9e57d8358725d003d6c3749e878684696d8e2619935e031cc8df6f1ce`
- Node activation/audit: `artifacts/release-recovery-20261211/node-privacy-states.json`,
  `post-privacy-nodes-*.json`, `node-audit-comparison-final.json`.
- API/backend proofs: `post-privacy-api.json`, `reviewer-after-privacy.json`,
  `review-profile-tunnel-check.json`, `brew-backend-qa.json`, `mongo-after-lv-repair.json`
  в том же ignored/private каталоге.

В Apple ничего не загружено, Review не отправлен, privacy declaration не опубликована.
Членство/издатель, территория России и модель оплаты без IAP остаются прежними
открытыми вопросами; этот технический ремонт их не разрешает.
