# TeaVPN 0.5.0/build 5 — Apple Sign In и кандидат TestFlight

Сессия проверки: 9–10 декабря 2026 (МСК); серверные времена — UTC. Версия **0.5.0** выбрана
по уточнению владельца; 0.4.0 ниже в исторических документах — предыдущая версия.
Приложение не загружалось в Apple и не отправлялось в App Review.

## Выполнено

| Задача | Результат |
| --- | --- |
| Аудит iOS/backend | Проверены native AuthenticationServices, state/nonce/PKCE, JWKS/RS256, issuer/audience/expiry и обмен authorization code |
| Переменные окружения | Настроены Team ID, Key ID, путь к ключу и общий постоянный Fernet-ключ на обоих API |
| Установка ключа | Проверенный оригинал перенесён за пределы проекта; SSH stdin, закрытая серверная папка, key `0640` для root/API, `.env` `0600`; чтение процессом API подтверждено |
| Client Secret | ES256, native client ID `app.teavpn.ios`, срок пять минут, генерация по запросу; Apple принял клиентские подписи обоих серверов |
| Защита запросов | Недействительный PEM не включает провайдера; ограничение ответов, запрет redirects/proxy, очистка ошибок от секретов |
| Создание аккаунта | Реальный Apple-вход на iPhone выполнен владельцем и подтверждён сервером |
| Повторный вход | Владелец подтвердил; один Apple-аккаунт, две последовательные сессии, активна одна |
| Hide My Email | В реальном аккаунте подтверждён relay email; повторный вход сохраняет тот же аккаунт; email/Apple subject в отчёт не выгружались |
| Привязка | Пройдены на iPhone привязка к существующему аккаунту и повторный вход через Apple; сервер подтвердил consumed owner-bound link и одну активную сессию. Конфликты другого владельца/Apple ID и запрет email auto-link проверены в изолированной Mongo |
| Удаление/отзыв | Пустой тестовый аккаунт удалён владельцем на iPhone; сервер подтвердил удаление PII, ноль активных сессий, фактический `/auth/revoke` и удаление ciphertext. Повторы при сбое и идемпотентность проверены синтетически |
| Отзыв на iOS | Apple user ID хранится в device-only Keychain; системный credential state/уведомление об отзыве очищают сессию; ошибка сети сохраняет возможность повторить проверку |
| Provisioning | App + PacketTunnel development/distribution profiles действуют до 7 декабря 2027; Apple capability у app, Network Extension у обоих |
| UI-тест | Исправлена прокрутка гостевой кнопки над нижней панелью; локальный проблемный тест прошёл |
| Стабильность CI | В отдельном AppModel-тесте ответы авторизации теперь управляются continuation, а не паузами 10–80 мс |
| Иконка | Новая чашка с Wi-Fi в sage/forest палитре; opaque 1024 × 1024 AppIcon, интегрирована в app/IPA |
| Физическая сборка | Development 0.5.0/build 5 установлен и запущен на iPhone 17 Pro Max, iOS 27.2.1 |

Ключ не включён в Git, клиентское приложение, логи или этот отчёт. Проверено
отсутствие `.p8`, PEM и DER содержимого данного ключа в экспортированном IPA.
Описание протокола и безопасного повторения установки:
[SIGN_IN_WITH_APPLE.md](../Docs/SIGN_IN_WITH_APPLE.md).
Иконка и использованный prompt: [APP_ICON.md](../Docs/APP_ICON.md).

Основной backend активирован как
`3.1.0-checked-api-20261209T204456Z-24d86761`, резервный —
`3.1.0-checked-api-20261209T204438Z-7802a31f`, из auth source
`d673c5dc626ec7879d518a551bafd9f12b34d450`. Checked deployment сохранил
остальные runtime-файлы, проверил health/ready и 301 API path. Внешний HTTPS
с обоих серверов подтверждает `apple/email_otp/telegram enabled` на обоих доменах.
Mac в текущей сети получает TLS EOF при прямом обращении к обоим доменам;
это отдельная сетевая граница проверки, не доказательство недоступности API.
Реальный Apple-вход на iPhone при этом успешен.

## Проверки

- 68 backend-тестов на изолированном loopback Mongo replica set: экономика,
  Apple crypto/transport, регистрация, relay/relogin, link/conflicts,
  deletion/revocation и email transport. Apple-specific DB subset: 7 passed.
- 163 Swift package XCTest, 226 native-account assertions и 39 AppModel
  assertions прошли локально. Новые проверки включают миграцию старой Keychain
  записи и защиту новой сессии от запоздалого отзыва старого Apple-входа.
- Проблемный UI-тест `testFourTabsAndGuestBrewEntry` прошёл локально на
  iPhone 17 Pro Simulator 26.3.1. Он проверяет фактический переход в Brew,
  выбранную вкладку и положение кнопки над панелью, а не только `isHittable`.
- Полный [GitHub CI](https://github.com/nikolasVO/teavpn/actions/runs/48403899586)
  **успешен**, commit `92cb7bacf83f4cadbd20f150b72a9cb22cc01f12`, 18m45s:
  pinned native libraries, конфигурация/проект, Swift unit/offline/transport,
  Release app + extension, development iPhone UI, Store Preview iPhone и iPad UI.
  Старые failed/cancelled прогоны не являются результатом этого кандидата.
- Telegram и email-вход в обычном приложении подтверждены владельцем ранее.

## Архив и предупреждения

- Source commit приложения: `af2eb055b239230fcae94e39e81745e31e4dfd85`.
  Следующие изменения `d03d65f` и `92cb7ba` касаются проверочного runner и
  запуска CI/метаданных, без изменения кода приложения или номера версии.
- Archive: `mobile/ios/build/app-store/20261209-204758/TeaVPN.xcarchive`.
- App Store export: `mobile/ios/build/app-store/20261209-204758/export/TeaVPN.ipa`.
- IPA SHA-256: `6d64e438c7d37bf5a21d6c296051e15e2d12e8555a651d876c956d49f3ddf938`.
- Размер: 21 383 585 байт. App/extension — 0.5.0/build 5, iOS 17.0 minimum,
  SDK 26.2. Проверены подписи архива и экспортированного IPA, distribution
  profiles, Apple entitlement и отсутствие `get-task-allow` в экспорте.
- Файлы сборки, диагностические данные и проверочные логи игнорируются Git.

В старых архивах 7 декабря было 1942 linker warnings: объектные файлы
TeaGOST/OpenSSL имели minimum iOS 26.2 при deployment target 17.0. Одни и те же
объекты линковались в app и PacketTunnel, поэтому счётчики почти дублировались.
Исправление build minimum и проверки Mach-O уже было в исходниках; новый
подписанный архив подтверждает **ноль** `was built for newer iOS version`.

В новом archive.log пять строк `warning:`, соответствующих четырём диагностикам:

1. LibXray umbrella header не перечисляет соседний `TeaGOST/bridge.h` в общей
   Xcode include-папке; текст повторяется в Swift diagnostic. Это упаковка
   заголовков отдельных статических модулей, не прежнее несоответствие minimum
   OS. Native transport smoke/build checks проверяются отдельно.
2. Два сообщения `Metadata extraction skipped`: app/extension не используют
   AppIntents.framework. Фиктивная зависимость и подавление предупреждений
   не добавлялись.
3. Xcode не strip-ит уже подписанный PacketTunnel при встраивании. Проверка
   встроенного бинарника и итоговой подписи успешна.

## Оставшиеся проверки перед публикацией

- Загрузить кандидат, дождаться App Store Connect processing и проверить
  распространяемую через TestFlight сборку. Локальный export не заменяет эти
  проверки. Номер build 5 должен быть свободен для версии 0.5.0 в аккаунте Apple.
- Пройти оставшуюся [DEVICE_QA.md](DEVICE_QA.md): смены сети, фон/блокировка,
  DNS/IPv6/NAT64, память расширения, срок доступа и отзыв. Старый отдельный
  Cloudflare TLS-сбой не объявлен исправленным этим изменением авторизации.
- Закрыть [PRIVACY_REVIEW.md](PRIVACY_REVIEW.md), VPN-specific политику,
  export compliance Xray/OpenSSL/ГОСТ и выбранные территории; подтвердить
  Organization membership и storefront/payment policy.
- Заполнить карточку App Store Connect, скриншоты и приватный тестовый доступ
  ревьюера. Не использовать личные аккаунты/ключи в публичных notes.

## Загрузка в TestFlight

1. В [App Store Connect](https://appstoreconnect.apple.com/) открыть или создать
   iOS-приложение TeaVPN с bundle ID `app.teavpn.ios` в команде `GYKLS69DQ3`.
2. В Xcode Organizer открыть подготовленный archive, выбрать Distribute App →
   App Store Connect → Upload. Альтернатива — добавить указанный IPA в Transporter
   и нажать Deliver. Ключ Sign in with Apple для загрузки не используется.
3. После processing открыть TestFlight → iOS → 0.5.0 (5), заполнить сведения
   о шифровании и beta review по требованиям Apple, добавить тестеров.
4. Проверить Apple/email/Telegram и VPN на установленной TestFlight-сборке.
   Для внешних тестеров может требоваться Beta App Review.
5. Подача в основной App Review выполняется отдельно, после закрытия блокеров:
   выбрать build, заполнить метаданные/декларации и App Review information,
   затем Add for Review → Submit for Review.

Официальные источники: [загрузка сборок](https://developer.apple.com/help/app-store-connect/manage-builds/upload-builds),
[минимум SDK](https://developer.apple.com/support/upcoming-requirements/requirement-20260428a/).
