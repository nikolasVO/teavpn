# iOS-кандидат TeaVPN — 2 декабря 2026

Подготовлен кандидат 0.3.0 для iPhone/iPad (iOS 17+), Bundle ID `app.teavpn.ios`.
Изменения доступны в [draft PR #1](https://github.com/nikolasVO/teavpn/pull/1).
Это не опубликованное приложение и не утверждение о готовности отправки в Apple.

## Реализовано

- Отдельный Packet Tunnel target с закреплённым Apple libXray v26.10.31; сверяются
  SHA-256 архива и файлов XCFramework. Бинарники хранятся в игнорируемом Vendor.
- NETunnelProviderManager, системное VPN-разрешение, маршруты IPv4/IPv6 и DNS,
  подключение/отключение, отмена, отражение системного состояния без имитации.
- Отдельная device-only Keychain-сессия расширения; API origin закреплён,
  cookies и переадресации отключены. Выход/смена аккаунта останавливают VPN.
- Короткое серверное разрешение, продление расширением в фоне, контроль срока
  по календарным и монотонным часам, обработка отзыва доступа и остановки движка.
- В магазинных схемах — существующий аккаунт/email, без регистрации,
  социальных провайдеров и внешней покупки. В Debug сохранены Telegram/Google.
- Реальные legal/support-ссылки, раскрытие данных, privacy manifest, лицензии,
  скрипт signed archive/export и черновики метаданных/App Review notes.

## Проверки и точные границы

Первый полный успешный прогон:
[run 46741450274](https://github.com/nikolasVO/teavpn/actions/runs/46741450274),
commit `a18039dc2ac2eae2ded410be8334b303b6b57e5e`: Xcode 26.3,
133 XCTest, Release arm64 iPhone app/extension, по 5 UI-тестов двух схем iPhone.
Его unsigned IPA скачан и независимо проверен:
`952eb1336345b8264eaec0ac16205d2091e57d57792fa739eb40955ebf73c55b`.

Дополнительный успешный прогон:
[run 46743971368](https://github.com/nikolasVO/teavpn/actions/runs/46743971368),
commit `d2bf629aa97c651ba4a451b63cb65bb4c53fd095`: добавлены iPad Pro 13-inch (M5),
проверка входа с раскрытием данных и экспорт скриншотов. Снимки экрана iPhone
и iPad просмотрены; ожидание завершения поворота iPad затем усилено отдельно.

Финальный прогон усиленных проверок **успешен**:
[run 46747890809](https://github.com/nikolasVO/teavpn/actions/runs/46747890809),
source commit `ed93aa45bd96f7dae89a899b6ef3cb2887f536f6`.
Xcode 26.3: 133 XCTest, Release arm64 iPhone app/extension, 8 UI-тестов Debug
на iPhone (1 iPad-only skip), 8 Store Preview на iPhone (1 iPad-only skip),
8 Store Preview на iPad без пропусков. Итого 22 выполненных UI-запуска,
2 неприменимых к iPhone пропущены; ошибок нет. Проверены отсутствие стороннего
входа/внешней покупки в магазинной схеме и центрированная компоновка iPad после
завершения поворота. Экспортированы xcresult и скриншоты.

Итоговый unsigned IPA скачан в `build/ci/46747890809/device-unsigned/` и проверен
по сопровождающему checksum: `c1f0e9a8d92d44f7e5f2cd42316526890b2653ee13cf8c49a2d483f744b54c7b`.
Внутри проверены `app.teavpn.ios` и `app.teavpn.ios.PacketTunnel`, версия 0.3.0,
SDK iPhoneOS 26.2. Этот IPA не подписан и не установлен на физическое устройство.

Локально прошли проверка типов SwiftUI с macOS SDK, 506 структурных проверок,
23 проверки VPN-конфигурации/lease, 14 repository config tests, 4 теста упаковки
и загрузка/проверка/запуск/state/остановка Apple Xray на macOS.
macOS-проверки не заменяют iOS build; iOS Simulator не доказывает VPN-трафик.

## До подачи остаётся

1. Подпись команды Apple, provisioning двух targets и общий Keychain access group.
   Локально найдено 0 действительных code-signing identities. Подготовлен
   `Scripts/archive-app-store.sh`; подписанный архив не создавался.
2. Подписанная сборка на физическом iPhone: реальный трафик, DNS/IPv6/NAT64,
   Wi-Fi/cellular, фон/блокировка экрана, память extension, истечение/отзыв,
   отмена и Keychain. Протокол: [DEVICE_QA.md](DEVICE_QA.md).
3. Завершение [privacy-аудита Go-библиотеки](PRIVACY_REVIEW.md), VPN-раздела
   публичной политики, App Privacy, export compliance и storefront/payment-модели.
4. App Store Connect: карточка, корректные финальные скриншоты, доступ ревьюера,
   согласованные территории. Данные аккаунта Apple здесь не проверялись.

Прямой HTTPS-пробник с этого Mac для `/legal/privacy`, `/legal/terms` и `/help`
получил таймаут соединения (20 секунд на адрес). Это не устанавливает причину
и не доказывает глобальную недоступность, но доступность API и документов из
сети ревьюера перед подачей нужно подтвердить отдельно.

PINNED_RU_STRICT и resilience-профили не реализованы в iOS-кандидате. Клиент не
заявляет эти capabilities и отклоняет такие политики; выдача доступа владельцам
соответствующих профилей остаётся ограничением первого релиза. Не обходить
enrollment/политику на backend ради успешного подключения.

Рабочее дерево основной папки сохранено с изменениями iOS; в draft PR включена
только эта работа и синхронизация публичной конфигурации. Существующие посторонние
правки не включались. Apple upload/submission/publication не выполнялись.
