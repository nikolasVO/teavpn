> Monorepo: source of public configuration is `config/public.json` at repository root.
> Run `python3 scripts/configure.py` there after edits. Normal Android account/VPN flows use the real native API below.

## Единый native account API — 6 ноября 2026

Origin: `https://vpntea.store`. JWT из native email/Telegram входа используется и для существующих owner router APIs. Это пользовательская сессия, не admin/fleet credential.

| Операция | Маршрут |
|---|---|
| Вход email + регистрация сеанса | `POST /api/mobile/v1/auth/email` |
| Начало Telegram PKCE | `POST /api/mobile/v1/auth/telegram/start` |
| Проверка подтверждения | `POST /api/mobile/v1/auth/telegram/poll` |
| Публичный переход в Telegram | `GET /api/mobile/v1/auth/telegram/open/{request_id}` |
| Подтверждение через обычный чат бота | `POST /api/mobile/v1/auth/telegram/webhook` с Telegram secret header |
| Профиль, подписка, профили доступа, страны, сеансы | `GET /api/mobile/v1/account` |
| Конфигурация и срок разрешения | `POST /api/mobile/v1/vpn/config` |
| Отзыв сеанса приложения | `DELETE /api/mobile/v1/devices/{id}` |
| Подтверждение активности | `POST /api/mobile/v1/devices/heartbeat` |

Вход передаёт `device_name`, `platform:android`, случайный UUID `installation_id`. Telegram start получает только SHA-256 challenge; verifier и `device_code` хранятся как Keystore ciphertext и передаются только в polling JSON. Browser URL содержит публичный непрозрачный request ID, без JWT/verifier/device credential. Запрос HTTP 410 завершает одноразовый вход с предложением начать новый; сетевой сбой не создаёт фиктивный аккаунт.

Развёрнут обычный chat flow бота `@oficialteavpnbot`: приложение открывает
фиксированный HTTPS-переход, затем Telegram `/start` с публичным request ID.
Пользователь сравнивает код и нажимает подтверждение в своём приватном чате.
Webhook проверяет secret header, числового отправителя, приватный chat ID,
идентификаторы бота/сообщения и hash одноразового nonce. Подтверждение ещё не
выдаёт JWT: его получает только исходный клиент с правильным device code и PKCE.
Клиент также совместим с WebApp flow, если боту позже настроят Main Mini App.
Нативный ключ хранится на сервере в `TEAVPN_MOBILE_TELEGRAM_BOT_TOKEN`; общий
ключ старых уведомлений не включался. Аккаунт/подписка автоматически не создаются.

Коды стран native API — **UPPERCASE ISO alpha-2**, например `NL`, `DE`. `NativeSnapshot` декодируется в тесте из фактической сериализации backend service на синтетической БД (`app/src/test/resources/native-account-backend-fixture.json`). Country/profile ownership проверяется сервером при каждой выдаче конфигурации.

Поле `subscription.device_limit` в текущем backend означает число доступных VPN-профилей. В обычном Android-интерфейсе оно подписано «Активных профилей»; это не лимит физических устройств и не обещание количества одновременных VPN-туннелей.

Ответ config включает `config`, `expires_at`, `refresh_after`. Эти поля сохраняются как `NativeVpnLease` в памяти. Foreground-сервис продлевает разрешение через независимый `NativeVpnLeaseRenewer`; он читает только текущую защищённую сессию, сравнивает digest первоначального токена, использует неизменные profile/country и не удерживает Activity/ViewModel. HTTP 401/403 и смена аккаунта останавливают соединение; сбои сети не продлевают старый срок. Фоновый reader не удаляет credentials, поэтому запоздавший отказ старого соединения не может стереть новый вход.

Старый JWT без mobile session может получить account/router data, но возвращается `requires_session_upgrade:true`. Для VPN телефона требуется новый общий вход. Отображаемые устройства — именно сессии приложения; успешный DELETE отзывает их API-доступ, а не означает отключение общего UUID оплаченного VPN-профиля на сервере.

Демонстрационные экраны доступны только после отдельного явного входа в демонстрацию. Приведённый внизу первоначальный `/api/mobile/...` план — исторический материал, не контракт текущего native API.

## Реальный API управления роутером — 6 ноября 2026

Раздел «Роутер» реализован независимо от демонстрационного VPN телефона. Origin закреплён как `https://vpntea.store`; не использует незаполненный `TEA_API_BASE_URL`. Cookie, admin JWT и ключи fleet не используются.

| Операция | Маршрут |
|---|---|
| Вход настоящего аккаунта | `POST /api/auth/login-email` с `{email,password}` → `{token,user}` |
| Собственные роутеры | `GET /api/router/v1/account/routers` → `{routers:[...]}` |
| Состояние роутера | `GET /api/router/v1/account/routers/{id}` → `{router}` |
| Команда | `POST /api/router/v1/account/routers/{id}/commands` с `{action,parameters,idempotency_key}` → `{command}` |
| Подтверждение | `GET /api/router/v1/account/routers/{id}/commands/{commandId}` → `{command}` |

Доступные действия: `vpn_enable`, `vpn_disable`, `bypass_add`, `bypass_remove`. Последние два передают ASCII IDNA hostname в `{domain}`. Исключение относится к домену и его поддоменам, для всех устройств за роутером.

Клиент хранит только зашифрованную сессию и незавершённую команду в Android Keystore/AES-GCM хранилище. Сначала записывает UUID идемпотентности, затем отправляет команду. При потере ответа повторный запрос использует тот же UUID. Отображение `queued`/`leased`/`awaiting_reconnect` не означает выполнение; `unknown`/`expired` не трактуются как успех. По таймауту 150 секунд опрос приостанавливается с сохранением незавершённой команды. Выйти из аккаунта можно во время ожидания; поколение аккаунта отсекает поздние результаты старой операции.

Ниже сохранён первоначальный план интеграции; его предлагаемые `/api/mobile/...` маршруты заменены текущим `/api/mobile/v1/...` контрактом выше.

# План интеграции, НЕ существующий API

В пользовательском архиве найден FastAPI starter с `/api/` и `/api/status`. Документация проекта описывает больше возможностей, чем реализовано в переданном коде. Живой сайт из среды подготовки прочитать не удалось; это не доказывает, что сайт недоступен для пользователей.

Контракты ниже — предложение для дальнейшего backend, а не подтверждённые маршруты сайта.

## Границы

- `AccountGateway`: login/register/requestPasswordReset/startSocialSignIn. Сейчас всегда NotConfigured.
- `VpnEngine`: наблюдаемое состояние, connect/disconnect. Сейчас DemoVpnEngine. В production заменить на адаптер Android VpnService и проверенного VLESS/Xray-совместимого движка.
- Каталог серверов, подписки, устройства: сейчас DemoData/TeaViewModel; выделить ServerRepository, SubscriptionRepository, DeviceRepository при подключении API. Эти репозитории ещё не реализованы.
- PreferencesStore хранит исключительно UI-предпочтения. Для токенов нужен отдельный механизм с Android Keystore; не добавлять их в обычные preference-поля.

## Минимальный серверный контракт

| Операция | Предлагаемый маршрут | Что вернуть |
|---|---|---|
| Вход email | POST /api/mobile/auth/login | Короткоживущий access token + схема безопасного обновления |
| Регистрация | POST /api/mobile/auth/register | Результат регистрации/подтверждения email |
| OAuth | Серверные endpoints + одноразовый code/PKCE | Проверенную сервером сессию, не сырой provider secret |
| Текущий аккаунт | GET /api/mobile/me | user id и данные профиля |
| Доступ | GET /api/mobile/subscription | Исторический план: active, expires_at, device_limit; в текущем native API device_limit означает число доступных VPN-профилей |
| Каталог | GET /api/mobile/servers | id, country_code, город, доступность, версия |
| Параметры VPN | POST /api/mobile/connections | Device-bound профиль/временная конфигурация, expiry |
| Устройства | GET /api/mobile/devices | id, label, current, last_active |
| Отзыв устройства | DELETE /api/mobile/devices/{id} | Подтверждённый сервером revoke |
| Выход | POST /api/mobile/auth/logout | Отзыв сессии/refresh-token |
| Восстановление | POST /api/mobile/auth/password-reset | Одинаковый внешне ответ для существующих и отсутствующих email |

Успех оплаты не принимать из query-параметра deep link, локального SharedPreferences или сообщения UI. После возврата с сайта запрашивать серверный статус. Не передавать долгоживущий access token в URL checkout. Обработать 401, 403, expired entitlement, timeout, offline и повторное нажатие.

## Настоящий VPN

Нужны отдельные: системное согласие `VpnService.prepare`, объявление службы с `BIND_VPN_SERVICE`, foreground notification и актуальные требования Android, TUN/маршрутизация/DNS, защита исходящих сокетов от петли, корректный stop/revoke, переживание смены сети и lifecycle. Не вызывайте `Builder.establish()` в демо ради вида: это может перехватить трафик без транспорта и сломать интернет.

Выбор библиотеки/лицензии движка, native ABI и совместимости современных Android — отдельная интеграционная задача. В поставке нет скрытого native бинарника и нет настоящего сервера.

## Обязательные проверки до включения production

Сопоставить аккаунт сайта и приложения; проверить срок/отзыв доступа, разрешение/отказ Android, фактическую смену IP и DNS-маршрутизацию, отключение/отзыв профиля, смену Wi-Fi/мобильной сети, фон/блокировку экрана, отсутствие логирования ключей и отключение демо-панели. Затем выполнить инструментальные тесты на реальных устройствах.
