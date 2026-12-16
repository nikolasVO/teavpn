# Операторские инструменты

Эти программы запускаются от root на принадлежащих владельцу серверах. Секреты берутся из приватных серверных файлов; передавать пароли или Mongo URI аргументами команд не нужно.

- `harden_xray.py`: первоначальная изоляция служебных адресов, проверка Xray и откат.
- `node_control.py`: ограниченный JSON-протокол узла, атомарное применение клиентов, локальные сроки, Hysteria ACL и накопительные счётчики. Конфигурации и manifest доступны только root.
- `migrations/drop_history_collections.py` и `privacy_cleanup_production.sh`: ручное удаление старой истории доменов/DNS, логов и backup-ов; по умолчанию dry-run / требуют явного подтверждения. Порядок: [docs/PRIVACY_CLEANUP_RU.md](../../docs/PRIVACY_CLEANUP_RU.md).
- `xray_control.py`: контроллер основного сервера. Читает актуальную БД после блокировки; root-пароли API не получает. Узлы принимают отдельный SSH-ключ только с основного IP и только для fixed command.
- `install_nodes.py`: первоначальная установка через имеющийся административный доступ; установка обновлённого кода узла после отключения паролей выполняется владельцем через его обычный SSH-ключ. Не открывайте bootstrap-доступ ради автоматического обновления.
- `install_vpn_node.py`: установка нового REALITY-выхода Ubuntu через уже проверенный SSH-ключ владельца. В `--stage` заранее помещаются доверенный бинарник `xray`, действующие `node_control.py`/`harden_xray.py` и публичный `controller.pub`; обязательный `--xray-sha256` проверяет бинарник. Существующий VPN-конфиг не перезаписывается. Устанавливает loopback API статистики, блокировку частных адресов, expiry timer, firewall и вход по ключам. Регистрация в `/etc/teavpn/nodes.json`, закрепление SSH host keys, синхронизация доступов, каталог и публикация шаблона выполняются отдельно после проверки обоих направлений трафика. Пароли и приватные ключи в payload не входят.
- `setup_mongo.py`: первоначальный перевод MongoDB на аутентификацию и single-member replica set. Для уже настроенной базы сначала проверяйте её состояние; не применяйте повторно как скрипт восстановления.
- `migrate_data.py`: идемпотентная миграция каталога, кошельков, служебной идентичности и индексов; сохраняет существующие доступы и историю.
- `fix_tls.py`: первоначальная настройка CDN/ACME и выпуск сертификата. Для регулярного продления используется certbot, а не повторный `--force-renewal`.
- `configure_renewal.py`: согласование webroot всех трёх сертификатов основного хоста и deploy-hook для перечитывания сертификатов nginx.
- `persist_hosts.py`, `teavpn-host-records.service`: сохраняют внутренние имена MongoDB в `/etc/hosts` и шаблоне cloud-init, восстанавливают их до запуска БД/API после перезагрузки. Адреса задаются отдельно для каждого хоста; loopback-прокси резерва сохраняются. Установка и проверка: [восстановление backend 14.12.2026](../../docs/BACKEND_RECOVERY_2026-12-14.md).
- `deploy_release.py`: неизменяемый каталог релиза, проверка отдельного кандидата, переключение API/сайта с сохранением unit для отката.
- `migrate_site_domain.py`: смена основного сайта на `teavpn.cc` из уже опубликованного статического релиза. Сохраняет старые immutable assets и API, добавляет 308 с `vpn-free.org`, выпускает сертификат и согласует публичные URL backend. `prepare`, `activate`, `rollback` запускаются отдельно с ролью `gateway` или `backend`; приватные снимки остаются на соответствующем хосте. Порядок и фактический выпуск описаны в [инструкции сайта](../../docs/WEBSITE_TERMINAL.md).
- `deploy_fleet_release.py`: изолированный выпуск управления роутерами на `teavpn.cc`. Сохраняет действующие HA-vhosts `/etc/nginx/sites-enabled/teavpn-ha`, публичную SPA, legacy-админку, systemd и environment; проверяет маршруты до переключения API и восстанавливает предыдущий релиз при ошибке. Пакет содержит fleet API, сервисные сеансы, регистрацию установщиком, панель `/admin/routers/` и публичный архив Station без секретов. `package_router_management.py --output artifacts/management-NEW` собирает и проверяет такой пакет.
- `deploy_router_control_release.py`: владелец управляет своим роутером из мобильного приложения через `/api/router/v1/account/routers`. Развёртывает только API-модули и их регистрацию/индексы поверх текущего релиза, с отдельным кандидатом localhost:18005, 20 проверками авторизации, замороженными хешами и откатом. Frontend, nginx, systemd и environment не меняет. Использует locks обоих предыдущих router/fleet deployer. Привязка требует одновременно device- и management-ключ; поле client_email в реестре прав не выдаёт. `prepare`, `activate`, `rollback` имеют тот же порядок, что fleet. Нужны соседние `deploy_router_release.py` и `deploy_fleet_release.py`.
- `deploy_mobile_account_release.py`: настоящий Android account API `/api/mobile/v1`, revocable сессии и Telegram PKCE. Копирует текущий релиз, заменяет только два native API-модуля, AST-тело `get_current_user` и добавляет fingerprinted Telegram bridge в существующий index. Кандидат localhost:18007 проходит 34 проверки, включая неподтверждённый Telegram start/poll/redirect без сообщений. Исходные web assets, billing, nginx, systemd и environment сохраняются; переключение атомарное с откатом. Нужны три соседних router/fleet helper. Native-сессии отзываются и для прежнего router API.
- `deploy_workspace_release.py`: согласованное обновление 19 API-файлов и 11 файлов панелей/станции поверх действующего релиза. Сохраняет основной SPA и дополнительные live-модули; проверяет все прежние API-пути и HTTP-методы. `prepare --payload DIR --expected-current RELEASE` проверяет кандидата на localhost:18009, `activate TAG` переключает релиз с откатом, `rollback TAG` восстанавливает предыдущий. Операторские helpers на VPN-узлах, файлы `/downloads/` и observe-only failover устанавливаются отдельно с резервными копиями. Настройки, ключи и клиентские данные в payload не входят.

Telegram нового Android использует `TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN` и
`TEAVPN_MOBILE_TELEGRAM_BOT_USERNAME`, с fallback на уже настроенный общий ключ.
Отдельный native-ключ не включает прежние массовые уведомления. Webhook
`/api/mobile/v1/auth/telegram/webhook` проверяет существующий
`TELEGRAM_WEBHOOK_SECRET`. Боту с Main Mini App доступно подтверждение через WebApp;
обычный бот подтверждает вход кнопкой в приватном чате. Аккаунт определяется по
проверенному числовому Telegram ID, а не нику; новый аккаунт или VPN-грант не создаётся.
- `canary.py`: передача данных через действующие VLESS-каналы со служебной идентичностью. Сохраняет агрегированный результат, не печатает UUID или ссылки подписок.
- `mobile_ingress.py`: формирует три входа RU: прежний REALITY, XHTTP/TLS и отдельный REALITY с `max.ru`. HAProxy принимает публичный 443 и передаёт PROXY protocol на loopback-входы; nginx проверяет TLS upstream и не буферизует XHTTP. Сам модуль ничего не устанавливает и не перезапускает.
- `prepare_mobile_release.py`: готовит минимальное добавление `/api/sub/{token}/mobile` поверх проверенного действующего API. Сохраняет прежний startup и обычные экспорты, отвергает неизвестный исходный код. Публикация транспорта отдельно подтверждается root-файлом `/etc/teavpn/mobile-entries.json`. Порядок, отзыв доступа и продление TLS описаны в [CONTROL_PLANE_HA.md](../../docs/CONTROL_PLANE_HA.md).
- `prepare_country_menu_release.py`: поверх проверенного мобильного выпуска переводит старые подписки на JSON-массив Happ: автоматический режим первым, затем страны с флагами и русскими названиями. `/full-config` остаётся одним объектом с новыми транспортами. Изменяет только обработчик `/happ` и экспорт подписки, сохраняет startup, внутренний шаблон нативных клиентов и назначенные администратором маршруты. Параметры `--server ... --subscriptions ... --output-dir ...` создают только кандидаты; утилита не устанавливает файлы и отвергает неизвестный исходный код.
- `backup.py`: полный Mongo dump с oplog, восстановление в отдельный временный mongod, шифрование age, SFTP на отдельный хост и проверка скачанного архива. Ключ расшифрования хранится у владельца отдельно от серверов.
- `setup_backup_host.py`: настройка закрытого SFTP-хранилища и ограниченного по объёму retention, без создания ключей расшифрования; актуальная схема — [BACKUPS.md](../../docs/BACKUPS.md).
- `failover_controller.py`, `timeweb_provider.py`: контроллер смены VPN-узлов и адаптер Timeweb, по умолчанию только наблюдение, не более двух новых VM за 24 часа, денежные лимиты нулевые.
- `failover_standby_hook.py`, `failover_probe.py`: проверка установленного резерва и измерения из независимых сетей. Требования и оставшиеся шаги для нового VPS — в [инструкции](../../docs/FAILOVER_TIMEWEB.md).

Порядок и фактическая проверка выполненного развёртывания описаны в [отчёте](../../docs/DEPLOYMENT_2026-10-29.md). Исходный небезопасный backend не является обычной целью отката. Храните рабочий защищённый релиз и проверенную резервную копию.

## Telegram-бот входа Android

Бот работает по webhook внутри `vpntea-backend.service`; отдельный polling-процесс
запускать не нужно. Systemd запускает API после перезагрузки сервера. Ответы `/start`
и `/help` объясняют вход из приложения; запрос `mobile_mra_…` предлагает сверить код
и подтвердить или отклонить вход. Telegram ID связывается только с уже существующим
аккаунтом. Автоматической регистрации и выдачи VPN-доступа нет.

Секреты хранятся в приватном `/var/www/vpntea/.env`:
`TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN`, `TEAVPN_MOBILE_TELEGRAM_BOT_USERNAME` и
`TELEGRAM_WEBHOOK_SECRET`. Scoped native-ключ не включает прежние массовые
уведомления. Локальный `config/.env.telegram.private` исключён из Git.

Webhook: `https://teavpn.cc/api/mobile/v1/auth/telegram/webhook`. При его настройке
передаётся `secret_token` из приватного environment, разрешены `message` и
`callback_query` и `pre_checkout_query`, `drop_pending_updates=false`. Для доставки
Telegram используется `ip_address=166.0.23.162` — действующий резервный API в Польше
с сертификатом `teavpn.cc`; соединение Telegram с основным сервером при проверке
24 ноября завершалось по таймауту. После смены серверов проверяйте
`getWebhookInfo.ip_address`, очередь и ошибки доставки отдельно от `/api/health`.
Закреплённый IP старого LV `62.192.174.21` оставался после его отключения
17 ноября и вызывал `502 Bad Gateway`; 24 ноября webhook переведён на новый резерв.
Не запускайте `getUpdates` параллельно
с webhook и не меняйте существующий webhook чужого бота.

Проверка сервиса выполняется на сервере: `systemctl is-active vpntea-backend` и
`systemctl is-enabled vpntea-backend`. `getMe` должен возвращать нужное имя бота,
`getWebhookInfo` — указанный URL без ошибки доставки. Токен при этих проверках
не выводится. Проверка человеком: открыть бота и нажать «Запустить», затем начать
вход через Telegram в Android-приложении и сверить код перед подтверждением.

`deploy_mobile_account_release.py` публикует native account API поверх действующего
router-control релиза. Рядом нужны `deploy_router_release.py`, `deploy_fleet_release.py`
и `deploy_router_control_release.py`. Payload содержит ровно `api/routes/mobile_account.py`,
`api/services/mobile_account.py`, `api/core/dependencies.py` и bridge
`web/mobile-auth/bridge-<первые 16 символов SHA256>.js` из
`production/web/mobile-auth-bridge.js`. `prepare --payload ... --expected-current ...`
проверяет отдельного кандидата, `activate TAG` переключает релиз с откатом при ошибке.
Рабочие SPA assets, биллинг, nginx, systemd и environment сохраняются.

## Вход администратора через Telegram

Страница `/admin/telegram/` использует отдельный административный запрос PKCE.
Нажмите «Войти через Telegram», откройте бота, сверьте код и подтвердите вход,
затем вернитесь в исходную вкладку. Пароль не требуется. Бот проверяет Telegram ID
по активной записи `admins`; ник и права обычного пользователя доступа не дают.
Административная сессия действует 24 часа; роль и статус проверяются при обращениях.
Обычный вход Android через тот же бот остаётся пользовательским.

`deploy_admin_telegram_release.py` публикует два native API-модуля, проверенное
тело `get_current_user` и четыре файла `/admin/telegram/`. В существующий SPA
добавляется ссылка из формы входа. Нужны соседние `deploy_mobile_account_release.py`
и его три router/fleet helper. `prepare --payload DIR --expected-current RELEASE`
проверяет кандидата на localhost:18007, включая неподтверждённый admin start/poll;
`activate TAG` переключает релиз с проверками и откатом. Старые bundles, настройки
и пользовательские сессии сохраняются.

Учётную запись создаёт оператор на основном сервере:

```sh
/opt/teavpn/venv-3.1.0/bin/python grant_telegram_admin.py \
  --telegram-id TELEGRAM_ID --reason 'Explicit owner request'
```

Инструмент требует root, создаёт приватную резервную копию и отдельные записи
пользователя и superadmin. Выдаёт стандартный `router_operator`/`max_forever` грант
без срока и квоты трафика, синхронизирует VPN-узлы и только затем активирует доступ.
Покупок и пополнений не создаёт. Повторный запуск продолжает тот же грант;
exit 2 означает ожидание синхронизации, а не готовый VPN. Receipt не содержит
VPN-ключей. Создание аккаунта не подтверждает вход от имени владельца Telegram.

`check_telegram_admin.py --telegram-id TELEGRAM_ID` проверяет эти записи и
действующие router/native правила без записей в БД и создания сессий. Опция
`--probe` дополнительно выполняет небольшие HTTPS-запросы через уже выданные
VPN-каналы с этой идентичностью, не меняя конфигурацию узлов. Запускать тем же
серверным Python от root; результаты не содержат UUID VPN и ссылок подписки.

## Старый индекс очереди выдачи подписок

`migrate_provisioning_job_index.py` исправляет старый уникальный `id_1` в
`provisioning_jobs`: очередь использует `_id`, поэтому несколько записей без
`id` не должны конфликтовать. По умолчанию инструмент только показывает план;
`--apply` сначала создаёт частичный уникальный индекс для строковых `id`, затем
удаляет старый. Документы задач и уникальность `_id` сохраняются. Неожиданная
конфигурация индексов вызывает отказ. По умолчанию подключение берётся из
`/var/www/vpntea/.env`; секреты не выводятся. Запускать серверным Python.
Причина и проверка: [инцидент с платежом 14 декабря](../../docs/PAYMENT_SETTLEMENT_2026-12-14.md).

## Privacy source retirement / Build 11

Use checked API manifest schema 2 to remove the eight obsolete history source
files and exact history paths, with old source SHA-256/absence pins. Schema 1
remains additive for unrelated rollouts. Legacy workspace publication refuses
a release still containing those collectors. The previous release is retained
for verified rollback. User records, logs, backups and VPN configs are not
removed by source retirement. See `docs/PRIVACY_CLEANUP_RU.md`.

`retire_node_history.py plan/apply` removes only the legacy `domains` function
and dispatch branch from the owned node helper. It preserves all other source
bytes and keeps a private rollback copy; there is no Xray restart or config
change. Apply requires the exact source-retirement plan SHA and unchanged input.

New record-retention indexes are opt-in, require explicit reviewed durations,
and never perform automatic collMod or legacy backfill. The default is disabled.
The externally proposed blanket cleanup is replaced by a read-only census.
