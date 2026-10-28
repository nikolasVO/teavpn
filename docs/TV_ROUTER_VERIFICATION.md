# Проверка телевизоров, проекторов и панели роутеров

Дата: 28 октября 2026. Выполнялась локально, без VPN-сервера и доступа к реальным роутерам. GitHub и магазины приложений не получали эти изменения.

## Что проверено

| Часть | Проверка | Результат |
| --- | --- | --- |
| Android TV | Kotlin TV-контроллер и общий движок | 64 проверки согласия, состояний, отмены, доступа, локаций, хранения и навигации |
| Android TV | `assembleDebug`, `testDebugUnitTest`, `lintDebug` | APK собран, unit-тесты и lint проходят |
| Android TV | Android TV API 30 emulator, реальные D-pad/OK события | 2 теста управления пультом проходят; исправлена гонка запроса фокуса внутри окна диалога |
| TV Web | TypeScript strict + production bundle | Проходят; локальные IIFE JS/CSS/изображения, без CDN |
| TV Web | Unit-тесты | 4/4: пространственная навигация, коды клавиш, распознавание ОС |
| TV Web | Chrome UI | 4/4: согласие/отмена, доступ/ошибки, настройки, Tab-trap, выход на реальной ОС, достижимость контролов D-pad в 1080p/720p |
| LG webOS | Официальный `@webos-tools/cli` | Пакет IPK собран; установки на телевизор ещё не было |
| Samsung Tizen | Манифест + локальная упаковка веб-файлов | ZIP исходников подготовлен; сертификата, WGT и проверки на TV нет |
| Apple TV | Реальная модель с общим iOS core | 39 проверок проходят с macOS SDK |
| Apple TV | SwiftUI source / metadata / icons | Typecheck с macOS SDK; проверены ссылки проекта, схема, plists, 13 PNG, размеры/слои/прозрачность |
| Роутеры | TypeScript strict + production build | Проходят |
| Роутеры | Unit-тесты | 24/24: CIDR/IP/DNS, черновики, импорт/экспорт, отмена, хранение |
| Роутеры | Chrome UI | 5/5: CRUD 7 семейств, формы/фокус, маршруты/DNS, JSON-обмен, подтверждения, тема/перезапуск, ширины 320/390/768/1024 |
| OpenWrt | Подготовка SDK package source | 6 Python-тестов staging проходят; содержимое только Makefile + статические файлы. Бинарник SDK не собирался |
| Репозиторий | `python3 scripts/check.py` | Общая конфигурация, 14 unit-тестов, существующие Android/iOS статические проверки проходят |
| Мобильный Android | Дополнительная сборка после подготовки SDK | `:app:assembleWebsiteDebug` и `:core:test` проходят; телефонный APK собран |

Тесты браузера выполнялись в установленном Google Chrome на macOS. Это не эмуляция Tizen, webOS или производительности маломощного роутера. Для Tizen 6 предусмотрен CSS fallback; его фактическая работа на телевизоре ещё не проверена. Роутерная панель не отправляет запросы к устройствам; тесты проверяют отсутствие сетевых обращений вне локальных файлов и ошибок загрузки/выполнения.

## Исправления, найденные проверкой

- Android TV: запрос фокуса перенесён внутрь композиции диалога; ранее он мог выполняться до создания отдельного окна. Автопрокрутка теперь минимально раскрывает выбранное действие и не обрезает заголовок; границы заголовка проверяются runtime-тестом.
- TV Web: выбор платформы в справке отделён от определения настоящей ОС для выхода. Удерживается клавиатурный фокус в диалоге, корректно возвращается после отмены; LG NetCast не принимается за webOS.
- Роутеры: исправлены относительные пути иконок, выбор нового черновика и отмена DNS-правок. Импорт сначала проверяется и только затем предлагает заменить данные; лишний четвёртый DNS не теряется молча.

## Просмотр интерфейсов

- [TV · главная, 1080p](../tv/docs/screenshots/tv-home.png).
- [Android TV · главная](../mobile/android/tv/verification/screenshots/home.png).
- [TV · помощь по роутеру, 720p](../tv/docs/screenshots/tv-router-light-720p.png).
- [Роутеры · обзор](../routers/docs/screenshots/overview-dark.png).
- [Роутеры · профиль, светлая тема](../routers/docs/screenshots/profile-light.png).
- [Роутеры · мобильный экран](../routers/docs/screenshots/mobile.png).
- [Apple TV · иконка](../tv/apple/Design/Previews/app-icon.png) и [Top Shelf](../tv/apple/Design/Previews/top-shelf.png).

## Воспроизведение

```sh
# Зависимости Node.js предварительно установлены через npm ci в соответствующих папках.
(cd tv/web && npm test && npm run build && npm run test:ui && npm run package)
(cd routers/console && npm test && npm run build && npm run test:ui && npm run package)

# JDK 17, SDK 36; для connected test также Android TV emulator / устройство.
(cd mobile/android && ./gradlew :tv:assembleDebug :tv:testDebugUnitTest :tv:lintDebug)
(cd mobile/android && ./gradlew :tv:connectedDebugAndroidTest)

python3 tv/apple/Scripts/verify-project.py
bash tv/apple/Scripts/test-model.sh
python3 scripts/check.py
```

Для Apple TV не выполнены `actool` и tvOS-сборка/запуск: в окружении нет полного Xcode и tvOS SDK. Физические TV/проекторы/роутеры, системные VPN-движки, DNS/IPv6/kill switch на реальной сети, серверная авторизация и подпись дистрибутивов остаются отдельным этапом. Тесты локальной логики не доказывают готовность к боевому VPN или поддержку всех устройств.
