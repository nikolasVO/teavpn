# TEA VPN — единый проект

Основной репозиторий проекта: [nikolasVO/teavpn](https://github.com/nikolasVO/teavpn).
Все новые изменения и ветки публикуются только туда.

**App Store 0.5.0 (10):** [пакет для инвестора](docs/investor/README.md),
[текущий статус релиза](mobile/ios/Release/FINAL_RELEASE_STATUS.md).
Подписанная сборка передаётся как кандидат; готовность к App Store не подтверждена.

Один репозиторий: действующий сервис в `production/`, новый React/TypeScript-сайт
из [VPN_NEW](https://github.com/Tea82MD/VPN_NEW), нативные Android- и iOS-приложения,
клиенты для других платформ и инструменты роутеров.

**Основной сайт: https://teavpn.cc. Прежний https://vpn-free.org перенаправляет на новый домен.** Сайт обращается к API через собственный `/api`; прежний API https://vpntea.store сохранён для совместимости приложений. Backend и интерфейс действующего сервиса находятся в [`production/`](production/README.md). Сайт в `frontend/` переработан в ASCII Terminal Edition: интерактивные 3D-роутеры, подписки MAX/ULTRA, инструкции и кабинет, подключённый к действующему API. [Описание реализации и выпуска](docs/WEBSITE_TERMINAL.md). Первоначальный `backend/` остаётся отдельным стартовым каркасом.

Все исходники опубликованы в `main`. Текущий выпуск: [приложения](https://teavpn.cc/apps),
[операционный отчёт 14.11.2026](docs/PINNED_RU_RELEASE_2026-11-14.md)
и [сценарий показа инвестору](docs/INVESTOR_DEMO_2026-11-14.md).
[Отчёт 06.11](routers/firmware/DEPLOYMENT_2026-11-06.md) сохраняет историю предыдущей поставки.

**Официальный Android 0.2.4 подписан и опубликован на сайте.** Он использует настоящий
аккаунт, подписку, устройства и VPN телефона. Xray/VpnService, signed policy,
managed DNS, always-on/lockdown и штатный учёт проверены на Android API35 AVD.
Физический AX3000T RD23 обновлён до OpenWrt 25.12.6/runtime 0.2.1 с сохранением
настроек; отдельный signed-API/native пилот завершён. Backend, web и browser worker
развёрнуты. Границы проверки физических телефонов, магазинов, browser-профилей
и остальных платформ перечислены в [отчёте выпуска](docs/PINNED_RU_RELEASE_2026-11-14.md).

Figma: https://www.figma.com/design/AkuH6tXFjOJNX4JQdbuzkU

**Серверный аудит 28–29 октября 2026:** рабочий сайт найден на `vpntea.store`,
его API и Xray размещены в Амстердаме; локальная копия backend отличается от
действующей. Карта адресов, каталогов, проверка туннелей и найденные ошибки:
[отчёт по серверам](docs/SERVER_AUDIT_2026-10-29.md).

## Структура

```text
teavpn/
├── backend/                   первоначальный FastAPI-каркас + локальная Docker-сборка
├── frontend/                  ASCII Terminal Edition: React 19/TypeScript/Three.js + API
├── production/                API и web-интерфейс действующего сервиса
├── mobile/
│   ├── android/               Kotlin + Jetpack Compose, три канала сборки
│   └── ios/                   Swift + SwiftUI, готовый TeaVPN.xcodeproj
├── config/
│   ├── public.json            общие ПУБЛИЧНЫЕ настройки мобильных приложений
│   └── public.schema.json     схема этих настроек
├── scripts/                   синхронизация настроек, проверки и проверка backend
├── tests/                     тесты API и конфигурации монорепозитория
├── docs/                      запуск, статус интеграций, изменения и отчёт
├── memory/                    историческая документация вашего проекта
├── compose.yaml               локальные backend + MongoDB и отдельный новый web
└── Makefile                   команды из корня репозитория
```

`backend/` и `frontend/` оставлены в корне, чтобы не менять их привычные пути.
Корень проекта — корень Git-репозитория `nikolasVO/teavpn`.
Отдельные вложенные `.git` и активные вложенные workflows не используются.

## Настольные приложения

Windows, Linux и macOS Intel / Apple Silicon: [Desktop README](desktop/README.md).
Автономная версия открывается отдельным системным окном; сервер для неё не нужен.
Пакеты и команды запуска описаны в этом разделе.

## Телевизоры, проекторы и роутеры

[TV README](tv/README.md): отдельный Android TV модуль, приложение Apple TV,
веб-интерфейс Samsung Tizen / LG webOS и совместимых браузеров. Управление
стрелками, OK и «Назад», крупный интерфейс в стилистике мобильных приложений.

[Панель роутеров](routers/README.md): локальные профили OpenWrt, MikroTik,
ASUS / Merlin, Keenetic, pfSense, OPNsense и других прошивок; проверки подсетей,
маршрутов и DNS, импорт/экспорт плана. Сервер и доступ к роутеру не нужны.

[Прошивка Xiaomi AX3000T RD23](routers/firmware/README.md): образ OpenWrt с
панелью TeaVPN, Xray, выбором страны, доменными исключениями и привязкой к
оплаченному профилю. [Сервис и проверки](routers/firmware/DEVELOPMENT.md).
API и пилотный RD23 уже работают; VPN проверен через реальную Wi-Fi-сеть.
Центральный реестр, массовые задания и станции macOS/Windows находятся в
`production/api/services/router_fleet.py`, `production/web/src/pages/admin/AdminRouters.jsx`
и [помощнике станции](routers/station/README.md). Первая прошивка каждой единицы
требует собственного профиля, резервной копии и локального подтверждения;
автоматическое OTA пока недоступно.

В нативные [Android](mobile/android/README_RU.md) и [iPhone-приложение](mobile/ios/README_RU.md)
добавлен отдельный рабочий раздел «Роутер»: вход TeaVPN, удалённое включение VPN
и исключения доменов. Управление использует аккаунт владельца и серверную очередь
с подтверждением устройства. Официальный подписанный Android APK доступен на сайте;
iOS-клиент проверен на Mac,
полная сборка и установка на iPhone требуют Xcode. В Android общий настоящий
аккаунт теперь также загружает профиль, подписку, страны и сеансы приложения;
главная управляет системным VPN телефона. Телефонный VPN iOS пока демонстрационный.

[Матрица платформ и ограничения](docs/PLATFORM_SUPPORT.md) отделяет готовую
локальную функциональность от интеграции настоящего VPN. Поддержка семейства
не означает проверку всех моделей. Закрытым устройствам нужен совместимый
роутер или внешняя приставка. В магазинах приложения пока не опубликованы.

## 1. Открыть мобильные приложения

**Android:** откройте `mobile/android` в Android Studio. Нужны JDK 17 и Android SDK 36.
Для первоначальной подготовки из корня репозитория:

```bash
python3 scripts/configure.py --check
cd mobile/android
./gradlew wrapper --gradle-version 8.13 --distribution-type bin
./gradlew :core:test :app:assembleWebsiteDebug
```

В архиве сохранён исходный bootstrap `gradlew`, а не готовый Gradle Wrapper JAR.
Первая команда скачает Gradle и сгенерирует стандартный wrapper; требуется сеть.
Подробности: [Android / README](mobile/android/README_RU.md).

**iPhone:** на Mac откройте `mobile/ios/TeaVPN.xcodeproj` в Xcode. Выберите
`TeaVPN Demo`, симулятор iPhone и нажмите ⌘R. Проект рассчитан на iOS 17+.
Для просмотра интерфейса на стартовом экране выберите «Посмотреть демоверсию».
Подробности: [iOS / README](mobile/ios/README_RU.md).

Можно запускать приложения независимо от backend: это предусмотрено деморежимом.
Статус сборок и проверок мобильных клиентов указан в `docs/MOBILE_VERIFICATION.md`;
отдельная Android TV сборка описана в `tv/README.md`.

## 2. Общие настройки

Откройте [`config/public.json`](config/public.json). Адрес сайта уже указан;
непредоставленные данные оставлены пустыми, включая базу мобильного API.

После изменения файла выполните **из корня репозитория**:

```bash
python3 scripts/configure.py
python3 scripts/configure.py --check
```

Скрипт синхронизирует `mobile/android/gradle.properties` и
`mobile/ios/TeaVPN/Configuration/Info.plist`. Эти файлы затем нужно закоммитить
вместе с `config/public.json`; CI проверяет, что значения не разошлись.

Здесь задаются сайт, страница покупки, база API, Telegram username поддержки,
ссылки на документы и публичные OAuth Client ID. Указание Client ID или API URL
само по себе **не реализует авторизацию и сетевую интеграцию**. Настройка
`allow_development_website_link` относится только к iOS-схеме Development.
Ограничения ссылок в Google Play / Store Preview остаются в коде и не снимаются.

Не помещайте сюда пароли MongoDB, bot token, OAuth client secret, приватные ключи
и платёжные секреты: настройки приложений извлекаются из сборки. Серверные
секреты задаются отдельно через окружение backend.

## 3. Локальный backend и база

Нужен Docker с Docker Compose. Это новый рецепт **для локальной разработки**,
не инструкция замены работающего сайта и не production deployment.

```bash
# Для мобильной демоверсии эти команды не требуются.
python3 scripts/configure.py --check

docker compose up --build -d backend
python3 scripts/probe_backend.py
```

После успешного старта: API `http://localhost:8001/api/`, документация
`http://localhost:8001/docs`. HTTP-проверка по умолчанию ничего не записывает.

Полная локальная проверка записи/чтения MongoDB:

```bash
python3 scripts/probe_backend.py --write-status
```

Она оставит **одну диагностическую строку** в вашей тестовой базе.
В исходном API нет удаления. Используйте свежую локальную базу, не production.
MongoDB не публикует порт на хост; backend слушает на хосте только `127.0.0.1`.
Данные хранятся в Docker volume и не удаляются обычной остановкой:

```bash
docker compose --profile web down
```

При изменении портов в `.env` также поправьте browser URL и CORS origins.
Дополнительные сценарии: [локальная разработка](docs/LOCAL_DEVELOPMENT.md).

## 4. Новый React-сайт

```bash
docker compose --profile web up --build -d frontend
```

После успешного старта сайт откроется на `http://localhost:3000`.
Контейнер `frontend` запускается самостоятельно; для него не нужны локальные
backend и MongoDB. Для запуска без Docker:

```bash
cd frontend
cp -n .env.example .env
npx --yes yarn@1.22.22 install --frozen-lockfile
npx --yes yarn@1.22.22 start
```

Зависимости зафиксированы в `frontend/yarn.lock`; используйте Yarn 1.22.22.
Сборка: `npx --yes yarn@1.22.22 build` из `frontend/`.

По умолчанию используется реальный API через same-origin `/api`. Локально
`TEAVPN_DEV_API_PROXY` направляет запросы на действующий сервис. Для отдельного
дизайн-превью откройте `/?preview=1`: демонстрационные и реальные сессии разделены.
Серверный код и прежний интерфейс находятся в `production/`.

## 5. Проверки и сборки

Быстрые проверки файлов и общей конфигурации (без сторонних Python-пакетов):

```bash
python3 scripts/check.py
```

Дополнительные проверки:

```bash
# В отдельном virtualenv, не в системном Python:
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r backend/requirements.test.txt
python -m pytest tests/backend -q

# Отдельно от Python, из корня репозитория:
bash mobile/android/scripts/test-core-offline.sh
bash mobile/ios/Scripts/test-core-offline.sh
# При наличии XCTest (полный Xcode):
(cd mobile/ios && swift test)
```

`make help` покажет короткие команды. Тесты backend используют явно подменённую
базу; для настоящего MongoDB предназначен `probe_backend.py --write-status`.

В исходной поставке описаны следующие CI workflows:

- `repository-checks.yml` — общая проверка, unit-тесты backend и изолированный
  MongoDB smoke test в CI.
- `android-demo.yml` — website / Google Play / RuStore debug APK, Google Play debug AAB.
- `ios-demo.yml` — обе iOS-схемы, сборка для симулятора и UI-тесты на macOS.

Каталог `.github/workflows/` в текущей локальной папке отсутствует; эти workflows
сейчас не запускаются. Команды локальных native-проверок приведены выше.
Защита от случайного релиза демоверсий сохранена.

## Что ещё не подключено

Для нового сайта ещё не настроены коммерческие цены/наличие роутеров, периоды
VPN на 6 месяцев и тариф ULTRA в серверном каталоге. Эти позиции обозначены
явно и не создают фиктивных покупок. Google/Apple и email OTP не поддерживаются
действующим API; доступны email/пароль и подтверждение через Telegram.

См. [фактический статус интеграций](docs/INTEGRATION_STATUS.md),
[что изменено при объединении](docs/MERGE_NOTES.md) и
[проверки этой поставки](docs/VERIFICATION.md).
