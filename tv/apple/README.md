# TEA VPN для Apple TV

Нативное приложение SwiftUI для **tvOS 17+**. Это работающий исходный код локального демо-интерфейса: стартовый экран, явное согласие, главная с управлением с пульта, пять примеров регионов, автоматический выбор примера, темы, состояния доступа, успешный/ошибочный/offline-сценарий и помощь по роутерам.

`Sources/TVModel.swift` использует `DemoConnectionMachine`, модели и хранилище настроек непосредственно из `../../mobile/ios/TeaVPN/Core`. Файлы core подключены к Xcode-проекту по ссылке; логика подключения не скопирована. После смены сервера, сценария, доступа, сброса или ухода приложения в фон незавершённая демонстрация отменяется. После перезапуска сохраняются только локальные настройки и демо-доступ, подключение не восстанавливается.

## Запуск

Из корня репозитория:

```sh
open tv/apple/TeaTV.xcodeproj
```

В полном Xcode выберите схему **TEA VPN TV Demo** и Apple TV Simulator. Минимальная версия tvOS — 17.0. Сертификат для сборки симулятора не требуется. Для физического Apple TV потребуется собственная команда подписи в Xcode.

```sh
bash tv/apple/Scripts/build-simulator.sh
```

Скрипт сначала проверяет наличие Apple TV Simulator SDK. В проект не добавлены VPN-entitlements, Network Extension, сертификаты, параметры сервера или учётные данные.

## Проверки без tvOS SDK

```sh
python3 tv/apple/Scripts/generate-project.py
python3 tv/apple/Scripts/verify-project.py
bash tv/apple/Scripts/test-model.sh
bash tv/apple/Scripts/typecheck-ui.sh
```

Генератор воспроизводит Xcode-проект без внешних зависимостей. Проверка модели компилирует **реальный TVModel и общий iOS core** с macOS SDK и выполняет асинхронные сценарии отмены/перезапуска, согласие, выбор серверов, доступ, сохранение и сброс.

В текущем окружении есть Command Line Tools, но нет полного Xcode/tvOS SDK: модель проверена на macOS, исходники SwiftUI прошли typecheck с macOS SDK. **Сборка и визуальная проверка в Apple TV Simulator или на устройстве ещё не выполнены.** Перед поставкой нужны компиляция ресурсов через `actool`, проверка пульта/фокуса/параллакса на tvOS, проверка 1080p/4K, подпись и проверка реальной VPN-интеграции.

## Иконка и Top Shelf

`Resources/TVAssets.xcassets/TEABrand.brandassets` подключён к ресурсам и выбран как app-icon source в обеих конфигурациях Xcode. Он содержит:

- Трёхслойную иконку: контур чашки, тонкая пунктирная рамка и полностью непрозрачный фон `#050807`. Цвет чашки `#9FB98B` соответствует терминальной теме.
- Home icon: 400×240 и 800×480. App Store icon: 1280×768.
- Статические Top Shelf 1920×720 и Wide 2320×720; для обоих также подготовлены изображения @2x.

Предпросмотры: [иконка](Design/Previews/app-icon.png) и [Top Shelf](Design/Previews/top-shelf.png). В Top Shelf нет интерактивных элементов или обещаний работающего VPN. Слои иконки оставлены без внешней маски скругления; важные элементы расположены в центре с запасом по краям.

Готовые PNG включены в проект, поэтому для сборки Xcode не нужен Node. Повторная генерация из локальной векторной геометрии использует `sharp` из установленных зависимостей desktop:

```sh
node tv/apple/Scripts/generate-assets.mjs
python3 tv/apple/Scripts/generate-project.py
python3 tv/apple/Scripts/verify-project.py
```

Локальная проверка сверяет JSON, порядок слоёв, ссылки на файлы, все 13 размеров PNG и наличие/отсутствие alpha-канала; генератор дополнительно проверяет фактическую прозрачность каждого слоя. Это проверка исходного каталога, не результат компиляции `actool`.

Формат и размеры сверены с документацией Apple: [Brand Assets](https://developer.apple.com/library/archive/documentation/Xcode/Reference/xcode_ref-Asset_Catalog_Format/BrandAssetsType.html), [Image Stack](https://developer.apple.com/library/archive/documentation/Xcode/Reference/xcode_ref-Asset_Catalog_Format/ImageStackType.html), [App icons](https://developer.apple.com/design/human-interface-guidelines/app-icons) и [Top Shelf](https://developer.apple.com/design/human-interface-guidelines/top-shelf).

## Поведение и ограничения

- «Демо активно» означает только симуляцию; трафик приложения не защищается.
- Согласие относится к локальной демонстрации, а не к системному VPN-разрешению.
- Пинг, скорость, сетевые устройства и доступность интернета не измеряются.
- При выборе «Нет подписки» / «Доступ истёк» запуск блокируется локальным сценарием; аккаунта, оплаты и проверки подписки нет.
- Инструкция по роутеру ведёт к подготовке плана на компьютере, не меняет настройки сети Apple TV.
- Поддержка Apple TV не означает возможность установить приложение на любой телевизор или проектор; tvOS работает на Apple TV, подключённом к экрану по HDMI.

Фокус сделан штатными SwiftUI Buttons и `focusScope` / `prefersDefaultFocus`; на дополнительных экранах кнопка «Назад» возвращает на главную, на главной сохраняется системный выход. Основа: [Apple SwiftUI Focus](https://developer.apple.com/documentation/swiftui/focus) и [Apple: Build SwiftUI apps for tvOS](https://developer.apple.com/videos/play/wwdc2020/10042/).

## ASCII Terminal

Три главных раздела — VPN, «Роутер» и «Настройки». Регион открывается из VPN, состояния доступа — из VPN/настроек; системная кнопка «Назад» сохранена. `TerminalTheme.swift` задаёт обе палитры и стиль кнопок с видимым фокусом. `TerminalArt.swift` рисует статичные точечные глобус и роутер и контур чашки. Тени, большие градиенты и яркий салатовый удалены. Для уменьшения движения фокус не масштабируется при включённом Reduce Motion.

Скрипт `typecheck-ui.sh` проверяет все SwiftUI-исходники с macOS SDK. Он не заменяет сборку tvOS или проверку Siri Remote на устройстве.
