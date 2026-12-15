> Переход на 0.5.0 (9): [BUILD9_HANDOFF_20261215.md](BUILD9_HANDOFF_20261215.md). Прежние статусы ниже относятся к указанным в них датам и сборкам.

# Состояние выпуска 0.5.0/build 7 — 10 декабря 2026 (МСК)

Дополнение после разбора блокеров: [BLOCKERS_REPORT.md](BLOCKERS_REPORT.md).
Новый backend regression: 1692 passed / 22 skipped; 133 release tests passed.
Общий rollout остановлен: 5 существующих mobile-разрешений затронет новый scope.
Primary Mongo backup реально расшифрован/восстановлен в изоляции; standby
code/config copy расшифрована и проверены 340 hashes. На 10 узлах подготовлены и проверены
log-only candidates/rollback, **без активации и перезапуска**. Сбор истории в
production продолжается. Единый [Connect файл](APP_STORE_CONNECT_FINAL.md) готов
как draft; native FileTimestamp в обоих targets остаётся блокером.
Новый CI: [48475294709](https://github.com/nikolasVO/teavpn/actions/runs/48475294709),
**SUCCESS, оба job:** 133 backend, 168 Swift, 34 выполненных UI case,
17 UI skips, 0 failures. Следующий блок описывает предыдущий прогон.
Владелец принял риск отсутствия физического QA; статусы остаются NOT RUN.

Текущий отчёт: [FINAL_PREPARATION.md](FINAL_PREPARATION.md).
Полная таблица категорий: [APP_PRIVACY_AUDIT.md](APP_PRIVACY_AUDIT.md).
Создан отдельный reviewer account; пароль хранится только в игнорируемом
приватном файле. Прошли 1690 backend и 168 Swift тестов. Финальный
[CI](https://github.com/nikolasVO/teavpn/actions/runs/48468811373) успешен:
131 backend test, 168 Swift и 34 выполненных UI case, 0 ошибок.
Итоговый signed archive: `build/app-store/20261210-035957/TeaVPN.xcarchive`.
Подготовлены 12 русских Release guest screenshots; полный набор рабочих
VPN/subscription/Brew состояний ещё требует реального устройства.

**Подача заблокирована:** недостоверные сведения Apple membership, работающий
сбор истории, незавершённые retention/deletion/native privacy/export проверки,
paid model без IAP и территориальная правовая проверка, физический QA текущего
бинарника. Владелец подтвердил недавний Apple login, но это не полный DEVICE_QA.
Серверные изменения этой ветки не развёрнуты; приложение в Apple не загружено.

---

Исторический статус build 6:

# Состояние выпуска 0.5.0/build 6 — 10 декабря 2026 (МСК)

Добавлен обязательный экран «Данные и VPN» до первого использования, явное
согласие, сохранение версии/даты и повторное чтение в настройках. Подготовлены
изменения политики, API и настроек узлов для прекращения сбора истории.
Подписанный App Store IPA: `build/app-store/20261210-025139/export/TeaVPN.ipa`.
Версия приложения сохранена 0.5.0; изменён только build: 6.

Проверки, точные границы и требования к развёртыванию:
[PRIVACY_CONSENT_VERIFICATION.md](PRIVACY_CONSENT_VERIFICATION.md).
Серверные изменения ещё не развёрнуты; журналы работающих узлов и публичная
политика не подтверждены. Organization, территории/лицензии, required-reason API,
export compliance и полная QA остаются условиями выпуска. Новый IPA не загружен
в App Store Connect и не отправлен на ревью.

---

Исторический статус build 5:

# Состояние выпуска 0.5.0/build 5 — 10 декабря 2026 (МСК)

Подготовлен подписанный кандидат для загрузки в TestFlight. В App Store Connect
он ещё не загружен, в App Review не отправлен. Подробный текущий отчёт:
[APPLE_SIGNIN_READINESS.md](APPLE_SIGNIN_READINESS.md).
Порядок выпуска: [APP_STORE.md](../Docs/APP_STORE.md#подача-050--10-декабря-2026-мск).
Исторические результаты 0.3.0/0.4.0 ниже не удостоверяют новый кандидат.

- Apple настроен на основном и резервном API. На физическом iPhone владелец
  прошёл регистрацию с Hide My Email и повторный вход. Удаление тестового
  аккаунта подтверждено сервером: PII удалены, все его сессии отозваны,
  Apple `/auth/revoke` выполнен worker, зашифрованный токен удалён из очереди.
- Владелец также подтвердил явную привязку Apple к существующему почтовому
  аккаунту и вход в этот аккаунт через Apple. Telegram и email работают.
- Development 0.5.0/build 5 установлен на iPhone. App Store export с новой
  иконкой, корректными capabilities/profiles и минимумом iOS 17.0 подготовлен
  в `build/app-store/20261209-204758/`. Ключ в Git и IPA отсутствует.
- Старых 1942 linker warnings о minimum iOS 26.2 в новом архиве нет; оставшиеся
  четыре диагностики инструментов описаны в отчёте. Подписи app/extension
  и экспортированного IPA проходят проверку.
- Локально прошли 68 backend-тестов, 163 Swift XCTest, 226 native-account и
  39 AppModel assertions, а также исправленный гостевой UI-тест. Полный
  [CI](https://github.com/nikolasVO/teavpn/actions/runs/48403899586) успешен:
  Release/native проверки и все три UI-прогона iPhone/iPad.
- Бесплатный VPN работает через `kg-brew-02`; прежняя проверка build 4
  подтверждает реальный LTE-трафик с выходом KG2. Она не заменяет QA текущей
  TestFlight-сборки. Отдельный Cloudflare TLS-сбой не объявлен устранённым.
- До публикации остаются TestFlight processing/QA, полная DEVICE_QA,
  privacy/required-reason native APIs и export compliance, Organization
  membership, storefront/payment policy, карточка/скриншоты и доступ ревьюера.

---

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
