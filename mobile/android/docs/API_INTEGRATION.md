> Monorepo: source of public configuration is `config/public.json` at repository root.
> Run `python3 scripts/configure.py` there after edits. Both apps still use placeholders.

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
| Доступ | GET /api/mobile/subscription | active, expires_at, device_limit |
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
