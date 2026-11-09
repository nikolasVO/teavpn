# TeaVPN — итог редизайна ASCII Terminal

Состояние на **7 ноября 2026 года**. Отчёт объединяет текущие локальные результаты для телефонов, компьютеров, телевизоров и роутеров. Исторические APK, IPA, сетевые проверки и публикации, упомянутые в прежних документах, не считаются проверкой этого редизайна. В рамках этой работы новые версии не развёртывались на серверах и рабочих роутерах, в магазины ничего не отправлялось.

## Общая система

Источник оформления — предоставленный мобильный референс и [общая спецификация](../mobile/ASCII_TERMINAL.md). Тёмная тема использует фон `#050807`, поверхность `#0B100D`, акцент `#9FB98B`, текст `#E8ECE8` и рамки `#35453B`. Светлая тема использует `#F3F5EF`, `#FAFCF6`, `#19271D` и `#B5C2AF`; акцентный текст — `#46643A`.

Моноширинная кириллица, тонкие пунктирные панели, кнопки в скобках, контур чашки и точечные глобус/роутер перенесены на остальные приложения. Телефоны, Desktop и TV используют три главных раздела: **VPN · Роутер · Настройки**. Регион, профиль, подписка и исключения открываются внутри разделов. Сайт и локальная административная панель сохраняют свою навигацию и реальные функции.

В Android/iOS сохранено разделение регионов телефона и роутера. Отправка команды не объявляется её выполнением: результат сверяется с квитанцией и наблюдаемым состоянием. Пинг и скорость не выдаются за измеренные при отсутствии источника данных. В Desktop/TV демонстрация явно отделена от защиты трафика.

## Исходники

| Платформа | Основные файлы оформления и экранов |
| --- | --- |
| Android, телефон | [навигация Compose](../mobile/android/app/src/main/java/app/teavpn/android/ui/navigation/TeaApp.kt), [тема](../mobile/android/app/src/main/java/app/teavpn/android/ui/theme/Theme.kt), [точечная графика](../mobile/android/app/src/main/java/app/teavpn/android/ui/components/TerminalArt.kt), [экраны](../mobile/android/app/src/main/java/app/teavpn/android/ui/screens) |
| iOS / iPadOS | [корневая навигация](../mobile/ios/TeaVPN/Navigation/TeaRootView.swift), [DesignSystem](../mobile/ios/TeaVPN/DesignSystem), [экраны](../mobile/ios/TeaVPN/Features), [Xcode-проект](../mobile/ios/TeaVPN.xcodeproj) |
| Windows / Linux / macOS | [React UI](../desktop/src/ui), [оболочка Electron](../desktop/electron), [модель локальной демонстрации](../desktop/src/core/model.ts) |
| Android TV / Google TV / совместимые Fire TV и проекторы | [нативный TV UI](../mobile/android/tv/src/main/java/app/teavpn/tv/TvUi.kt), [тема](../mobile/android/tv/src/main/java/app/teavpn/tv/TerminalTheme.kt), [графика](../mobile/android/tv/src/main/java/app/teavpn/tv/TerminalArt.kt) |
| Samsung Tizen / LG webOS / TV-браузер | [веб-приложение TV](../tv/web/src), [платформенные манифесты](../tv/platforms) |
| Apple TV | [SwiftUI-экраны, тема и графика](../tv/apple/Sources), [Xcode-проект](../tv/apple/TeaTV.xcodeproj) |
| Консоль подготовки роутера | [React UI](../routers/console/src/ui), [локальная модель планов](../routers/console/src/core/model.ts) |
| Реальная локальная панель прошивки | [React UI и API-клиент](../routers/firmware/ui/src), [тема встроенного LuCI](../routers/firmware/ui/src/nativeTheme.ts) |
| Сайт, кабинет и Telegram Mini App | [frontend](../frontend/src), [общие токены](../frontend/src/styles/tokens.css), [Mini App](../frontend/src/miniapp), [Telegram theme/safe area](../frontend/src/telegram/hooks.ts) |
| Существующий production web UI | [общая тема](../production/web/src/theme.css), [стили](../production/web/src/index.css) |

## Готовые локальные артефакты

Артефакты ниже существуют локально. Наличие пакета означает успешную сборку или упаковку, а не испытание на каждом целевом устройстве.

- **Android, телефон:** [website debug APK](../mobile/android/app/build/outputs/apk/website/debug/app-website-debug.apk). Источник, SHA-256 и результаты — в [JSON проверки](../mobile/android/docs/checks/ascii-terminal-20261107.json). Это внутренняя debug-сборка, не магазинный релиз.
- **Desktop 0.2.1:** [macOS Intel](../desktop/release/TEA-VPN-0.2.1-macOS-Intel.zip), [macOS Apple Silicon](../desktop/release/TEA-VPN-0.2.1-macOS-AppleSilicon.zip), [Windows x64](../desktop/release/TEA-VPN-0.2.1-Windows-x64.zip), [Linux x64](../desktop/release/TEA-VPN-0.2.1-Linux-x64.tar.gz). Размеры и архитектуры — в [manifest.json](../desktop/release/manifest.json), суммы — в [SHA256SUMS](../desktop/release/SHA256SUMS). Пакеты не подписаны и macOS не проходил notarization.
- **Android TV:** [debug APK](../mobile/android/tv/build/outputs/apk/debug/tv-debug.apk) и [готовая копия в TV release](../tv/release/TEA-VPN-TV-0.1.0-Android-demo.apk).
- **LG webOS:** [IPK](../tv/release/app.teavpn.tv.demo_0.1.0_all.ipk) и [ZIP статических файлов](../tv/release/TEA-VPN-TV-0.1.0-webos.zip).
- **Samsung Tizen:** [unsigned source ZIP](../tv/release/TEA-VPN-TV-0.1.0-tizen-unsigned-source.zip). Это исходники собранного веб-приложения с манифестом, **не подписанный устанавливаемый WGT**. Для установки нужны Tizen Studio и сертификат.
- **TV-браузер:** [ZIP](../tv/release/TEA-VPN-TV-0.1.0-browser.zip). Контрольные суммы TV-пакетов — [SHA256SUMS](../tv/release/SHA256SUMS).
- **Консоль роутера:** [автономный ZIP](../routers/release/TEA-VPN-Router-0.1.0.zip), [исходники пакета для OpenWrt SDK](../routers/release/TEA-VPN-Router-0.1.0-OpenWrt-sdk-source.zip), [SHA256SUMS](../routers/release/SHA256SUMS). SDK ZIP содержит Makefile и публичный статический интерфейс; бинарный пакет OpenWrt в этой работе не собирался.
- **Панель прошивки:** [собранные статические файлы](../routers/firmware/ui/dist). Это UI payload, не персональный образ прошивки и не результат установки на роутер.
- **Сайт и Mini App:** [frontend/build](../frontend/build); отдельный существующий web UI — [production/web/build](../production/web/build). Сборки оставлены локально.
- **iOS и Apple TV:** подготовлены исходники и Xcode-проекты. IPA с текущим дизайном и готовой tvOS-сборки нет. Ранее созданный unsigned IPA не включён в перечень результатов редизайна.

## Выполненные проверки

Числа ниже относятся к разным видам проверки. Утверждения, проверки файлов и повторные прогоны не складываются в число независимых пользовательских сценариев.

| Часть | Результат текущей работы | Что подтверждено |
| --- | --- | --- |
| Android, телефон | **56 unit-тестов**, сборка приложения/test APK и lint — PASS; **14 уникальных instrumentation-сценариев** — PASS | Три вкладки и вложенная навигация, тема, независимый регион роутера, ожидание квитанции, Android Keystore, загрузка упакованного Xray без открытия живого туннеля. Дополнительно прошли повторные прогоны двух сценариев на обычном экране и одного на компактном; это не ещё три уникальных сценария |
| iOS | **607 автономных утверждений**: Core 145 + AppModel 39 + Router 243 + NativeAccount 180; **449 статических проверок проекта**; typecheck **33 SwiftUI-файлов** с macOS SDK — PASS | Поведение моделей/API fixtures, сохранение команд, поздние ответы, ссылки и структура проекта. Typecheck использует явные macOS input-shims и не является сборкой iOS |
| Общий backend account/router | **60 offline contract tests** — PASS | Контракты аккаунта, права доступа, квитанции и состояния команд; без мутаций рабочего роутера |
| Desktop | **23 unit/policy-теста**, production build, **7 UI-сценариев Electron** — PASS | Навигация, отмена демо, формы, хранение предпочтений, русский/английский, обе темы, окно 800×600. Упакованная macOS Intel `.app` также запущена, `isPackaged=true`, ошибок renderer нет |
| TV Web | **4 unit-теста + 4 Playwright-сценария**, production build и упаковка — PASS | D-pad/OK/Back, фокус и диалоги, темы, состояние доступа, три раздела, раскладки 1920×1080 и 1280×720 |
| Android TV | Unit-задача, debug APK/test APK и lint — PASS; **3 instrumentation-теста** пульта — PASS | Приложение на Android-эмуляторе 1920×1080, фокус, согласие/отмена, выбор страны, разделы и темы. [Лог](../mobile/android/tv/verification/android-tv-terminal-instrumentation.txt). Дополнительный повторный прогон для чистых снимков: 1 тест — PASS, 15,071 с; это повтор существующего сценария. [Лог capture](../mobile/android/tv/verification/android-tv-terminal-capture.txt) |
| Apple TV | **39 проверок модели**, проверка Xcode-проекта/13 PNG, SwiftUI typecheck с macOS SDK — PASS | Модель, исходники и ресурсы. Сборка tvOS, `actool`, Siri Remote и визуальная проверка на Apple TV не выполнялись |
| Консоль роутера | **24 unit-теста + 5 Playwright-сценариев**, TypeScript/build и упаковка — PASS | Профили, CIDR/DNS/маршруты, импорт/экспорт, подтверждения, темы и ширины 320–1440 px. После уточнения шрифта повторно прошёл сценарий тем/адаптивности |
| Панель прошивки / LuCI | **31 Playwright-сценарий**, TypeScript/build — PASS | Авторизация/CSRF, Wi-Fi, VPN enabled/connected, ошибки/offline, pairing, исключения, защита от старого polling, LuCI SSO. Тема LuCI меняется без повторного входа и потери введённых данных. Проверены все вкладки на 320/390/768/1440 px; после уточнения шрифта повторно прошли два визуальных сценария |
| Сайт / кабинет / Mini App | Build — PASS; `npm run test:contracts` — **25 тестов**; `npm run test:terminal-ui` — **22 сочетания темы/ширины/среды**, **0 runtime errors** | Главная, роутеры, тарифы, кабинет и TG на 390/1440 px, обе темы. Telegram host fixtures проверяют safe area, смену темы и сохранение палитры TeaVPN при синих цветах клиента; CDP проверяет отсутствие Times fallback у кириллицы. [JSON-отчёт](../frontend/screenshots/ascii-terminal/verification.json) |
| Существующий production web UI | `npm run build` — PASS; `npm run test:admin-telegram` — **12 тестов** | Собран bundle с общей палитрой; пройдены контрактные проверки Telegram admin. Отдельная браузерная проверка этого UI не выполнялась |

Подробные основания и команды повторения: [Android](../mobile/android/docs/VERIFICATION.md), [iOS](../mobile/ios/Docs/VERIFICATION.md), [Desktop](../desktop/VERIFICATION.md), [TV](../tv/README.md), [Apple TV](../tv/apple/README.md), [панель прошивки](../routers/firmware/ui/README.md), [консоль роутера](../routers/README.md), [Web](../frontend/README.md).

## Снимки интерфейса

- [Android: каталог нативных снимков](../mobile/android/docs/ascii-screenshots). Обычная раскладка — [normal/](../mobile/android/docs/ascii-screenshots/normal); компактная 320×640 dp с масштабом шрифта 150% — [compact/](../mobile/android/docs/ascii-screenshots/compact). [Основная кнопка после прокрутки](../mobile/android/docs/ascii-screenshots/compact/vpn-light-action.png). Старые промежуточные кадры заменены.
- [Desktop: фактический Electron и упакованное приложение](../desktop/docs/screenshots).
- [TV Web](../tv/docs/screenshots) и [Android TV: шесть чистых кадров](../mobile/android/tv/verification/screenshots/terminal): VPN dark/light, роутер dark/light, настройки light и стартовый экран.
- [Консоль роутера](../routers/docs/screenshots) и [реальная панель прошивки с тестовыми ответами API](../routers/firmware/ui/screenshots).
- [Web / кабинет / Mini App: 26 PNG](../frontend/screenshots/ascii-terminal), включая [Telegram dark](../frontend/screenshots/ascii-terminal/telegram-native-390-dark.png) и [Telegram light](../frontend/screenshots/ascii-terminal/telegram-native-390-light.png).

Android и TV кадры получены с эмулятора; web/Electron-кадры — из соответствующего приложения. Демо и router fixtures обозначены явно. Снимки не подтверждают оплаченное соединение, работу живого VPN или результат команды на физическом роутере. Нативных снимков нового iOS/tvOS интерфейса в этой среде нет.

## Границы готовности

- **iOS:** на Mac нет полного Xcode, iOS SDK и Simulator. XCUITest подготовлены, но не запускались. Нет текущего IPA и работающего NetworkExtension / Packet Tunnel target; VPN телефона показан недоступным. Keychain подписанного приложения, запуск на iPhone/iPad и рендеринг требуют отдельной проверки.
- **Desktop и TV:** остаются локальными демоверсиями, без настоящего VPN, аккаунтов и оплаты. Недоступное управление роутером не заменяется фиктивными переключателями. macOS Intel проверен фактически; Windows, Linux и macOS ARM64 упакованы, но на своих ОС/процессорах не запускались.
- **Телевизоры и проекторы:** Samsung/LG, физические Android TV/Fire TV и Apple TV не проверялись. Браузерный QA не эмулирует Tizen/webOS, производительность устройства или физический пульт. Для Apple TV отсутствует tvOS SDK; для Tizen нужен подписанный WGT. Устройства без поддерживаемой ОС используют внешний роутер или приставку, отдельная нативная сборка для них не заявляется.
- **Android:** существующая реальная VpnService/Xray-интеграция сохранена. Текущий редизайн проверен сборкой и эмулятором; живой VPN, реальная смена сервера и маршрутизация исключений на новой версии не испытывались. Установка на физический телефон и магазинная публикация не выполнялись.
- **Роутеры:** консоль является редактором локального плана. Панель прошивки использует настоящий локальный API, но в QA ответы подменены тестовыми. На рабочем устройстве не менялись Wi-Fi, WAN, VPN или исключения; персональные образы не прошивались. DNS, IPv4/IPv6, блокировка при обрыве и обход доменов на живом трафике этой работой не подтверждены.
- **Поставка и приватность:** деплоя, публикации и live-оплаты не было. Архивы консоли/OpenWrt проверены по составу и SHA-256: только публичные UI/упаковочные файлы. Персональные образы, ключи Wi-Fi, конфигурации аккаунтов, токены и служебные файлы доступа в отчёт и публичные пакеты не включены.
