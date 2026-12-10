# TeaVPN 0.5.0 — финальная подготовка, 10 декабря 2026

**Дополнение к этому исходному отчёту:** [BLOCKERS_REPORT.md](BLOCKERS_REPORT.md)
с повторным production preflight, новыми тестами и готовыми node rollback copies;
единый файл [APP_STORE_CONNECT_FINAL.md](APP_STORE_CONNECT_FINAL.md).
Сведения о предыдущем CI/1690 tests ниже исторические; build 7 клиента тот же.

**Кандидат подготовлен; к отправке в App Review пока не готов.** Подписанный
архив не устраняет несоответствие сведений Apple Developer, действующий сбор
истории на серверах, открытый native privacy/export review и недостающий QA.
Загрузка в Apple, отправка на ревью и публикация не выполнялись.

Репозиторий: `https://github.com/nikolasVO/teavpn.git`, ветка
`codex/ios-release-final-050`. Предыдущие локальные изменения сохранены;
baseline snapshot лежит в игнорируемом `artifacts/release-final-20261210/`.
Пароли, серверные ключи, private inventory и generated build artifacts в Git
не включены. Изменения серверов/сайта этой ветки **ещё не развёрнуты**.

## Параметры и результаты по ТЗ

| Часть | Результат / оставшееся условие |
| --- | --- |
| 1. Релиз | TeaVPN, 0.5.0/build 7, ru, iPhone/iPad iOS 17+, app `app.teavpn.ios`, extension `.PacketTunnel`, Team `GYKLS69DQ3`, ASC ID `6845230672` из ТЗ. Бесплатное скачивание и Россия — подготовленные параметры, не утверждение, что Connect уже изменён |
| 2. Монетизация | StoreKit/IAP/checkout не добавлялись. Release channel запрещает purchaseURL независимо от remote config; Google/development flow не показывается. Бесплатный Brew/существующая подписка сохраняются. Допустимость paid access без IAP остаётся вопросом Apple |
| 3. Web тарифы | Подтверждён каталог: 450 ₽/30 дней; 1 200 ₽/90 дней; 5 профилей, 500 ГБ на 30 дней; профиль 200 ₽/месяц; 100 ГБ/100 ₽ только первый расчётный месяц заказа, без переноса. Mobile 6/12 месяцев не создавались. Recurring — отдельное согласие после первой покупки |
| 4. Роутеры | Backend дополнительно ограничивает native config и все portable subscription formats по server-owned scope и исходному заказу. Router/combined settlement не выдаёт mobile VPN. Новые router grants явно scope=router, mobile retail=mobile. Клиентский platform/scope не расширяет право. Legacy отдельные mobile purchases без нового маркера сохраняются |
| 5. Apple login | На обоих API-хостах правильный key/team, root-owned `.p8` 0640, encryption key настроен, ключ не world-readable. Автоматические тесты проверяют токены, nonce/PKCE, повторный/HME login, явную привязку, replay/error и revoke. Недавнюю проверку на iPhone подтвердил владелец; новая системная авторизация/удаление на его телефоне в этой проверке не выполнялись |
| 6. App Privacy | [Полная таблица всех категорий](APP_PRIVACY_AUDIT.md), live fleet/DB/logging audit. Сейчас Browsing History YES; Crash/Performance NO; Other Diagnostics/Other Data YES. Manifest и pre-use disclosure отражают обнаруженные данные |
| 7. VPN 5.4 | NetworkExtension/NETunnelProviderManager, scoped extension token, отказ до сервисных запросов, локальный RU/EN disclosure, policy из Settings. Остались live history/processor/retention issues, native required reasons, реальный publisher и территориальная правовая проверка |
| 8. Crypto | [Инвентаризация и ответы для анкеты](ENCRYPTION_REVIEW.md). libXray/Go и patched OpenSSL/GOST — встроенная сторонняя криптография. ITSAppUsesNonExemptEncryption отсутствует, NO не выставлялся. Export exemption/classification не подтверждены |
| 9. Legal URL | Политика, оферта, help и company отрендерены Chromium через внешнюю сеть без авторизации, HTTP 200 и правильные заголовки. Новый раздел iOS/детальная инструкция удаления подготовлены в source, но не опубликованы. Названия компаний не подменялись |
| 10. Удаление | User PII/session/VPN/Apple revoke/recurring shutdown проверены кодом и isolated Mongo integration. Дополнительно стираются granular game events и encrypted prize contact/tracking. Исторические network records/backups/финансовый retention остаются незакрытой частью процедуры |
| 11. Reviewer | Создан отдельный user account без административных прав, complimentary VPN до 08.06.2027, password login без OTP. Проверены login/account/config и реальный HTTPS IP+domain через все шесть направлений. Инструкция на текущем подписанном бинарнике в стране ревьюера ещё требует физического QA |
| 12. Стабильность | 1690 backend tests passed, 22 skipped; 168 Swift XCTest passed. Финальный CI успешен: 131 backend test, 168 Swift test и 34 выполненных UI case на iPhone/iPad. 17 UI skips относятся к физическому устройству/неподходящей ориентации; это не подтверждение live DEVICE_QA |
| 13. Материалы | Русские метаданные подготовлены, App Store icon 1024×1024 RGB без alpha. Снято 12 настоящих Release simulator guest captures iPhone/iPad; размеры/PNG проверены, contact sheets просмотрены. Активное подключение/подписку/Brew с серверным балансом не подменяем макетами. Полный store set пока не закрыт |
| 14. Будущий IAP | [План StoreKit 2 / server API / Notifications V2](FUTURE_IAP_PLAN.md), без реализации, Product ID и новых цен |
| 15. Архив | Новый локальный signed archive/export build 7, версии app/extension совпадают; App Store profiles/entitlements проверены. Уникальность 7 относительно ранее загруженных builds в Connect ещё не подтверждена |
| 16. Передача | Этот отчёт, privacy/crypto/IAP документы, Review Notes, приватный файл логина, build/test evidence и список оставшихся действий |

## Подписанная сборка

Итоговый архив после UI-исправлений:
`mobile/ios/build/app-store/20261210-035957/TeaVPN.xcarchive`.
IPA: `mobile/ios/build/app-store/20261210-035957/export/TeaVPN.ipa`.
SHA-256: `8d370cc8ffcf4e74b888a9937eb387b57d8312befde464657d84785b4c330856`.
Полный receipt: `artifacts/release-final-20261210/signed-archive.json`.
Более ранний `20261210-034355` не является итоговым архивом этой ветки.

- Подписи app и extension проверены `codesign --verify --deep --strict`.
- Provisioning: Store profiles для обоих Bundle ID, expiration 07.12.2027,
  Team `GYKLS69DQ3`, get-task-allow=false, packet-tunnel-provider.
- App: Sign in with Apple Default; app/private и shared Keychain groups.
  Extension имеет только shared Keychain group, не основной login credential.
- Manifest включён в оба target; export compliance key отсутствует в обоих.
- Полных private-key PEM блоков и `.p8`/`.key`/`.pem`/credentials файлов
  в экспортированном payload не обнаружено. App Store icon непрозрачный 1024².
- Номер build 7 больше локальных прежних 5/6. Перед upload проверить Connect:
  локальный просмотр не устанавливает уникальность номера на сервере Apple.

1942 прежних linker warnings происходили из GOST objects, собранных с minimum
iOS 26.2 при deployment target 17.0; build toolchain ранее исправлен, в текущем
archive этих предупреждений нет. Остались четыре диагностических сообщения
(один umbrella-header warning дополнительно повторён в snippet): LibXray
umbrella не включает соседний TeaGOST header, два AppIntents metadata skipped
(framework не используется), signed extension не stripping. Сборку и подпись
они не останавливают. Header packaging стоит исправлять в воспроизводимой
поставке библиотеки, не редактированием закреплённого Vendor вручную.

## Проверки и ограничения QA

Логи этой работы: `artifacts/release-final-20261210/`. Полный backend прогон
`backend-full-final.log`: **1690 passed / 22 skipped / 5 warnings**,
194.67 секунды. Skips относятся к отдельным opt-in/live suites; они не означают
успешный live VPN QA. Warnings — HTTP test client и устаревшие FastAPI lifecycle
hooks, не crash клиента. База была disposable local Mongo 7.0.16 replica set;
пользовательские/production данные тестами не изменялись.

`swift-tests.log`: **168 passed / 0 failures**. Проверка структуры Xcode и
SwiftUI typecheck прошли; macOS typecheck не заменяет iOS build. Production
frontend build проверяется отдельно в `frontend-build.log`.

CI финального кода `18fde81d14e0e4484840f87b67c4bd8e7a040cbd`:
[run 48468811373](https://github.com/nikolasVO/teavpn/actions/runs/48468811373).
**Оба job завершились успешно.** Backend: 131 passed / 0 failures.
Swift package: 168 passed / 0 failures. Три UI-прогона: iPhone development
11 выполненных + 6 skip; iPhone store preview 11 + 6 skip; iPad store preview
12 + 5 skip. Всего **34 выполненных UI-теста, 17 пропусков, 0 ошибок**.
Пропущены 5 физических сценариев в каждом симуляторе и iPad-only тест на двух
iPhone-прогонах. Release/native/offline checks и экспорт evidence также прошли.
Предварительный run 48466767023 заменён текущим после исправлений. Старый
успешный run 48403899586 не выдаётся за результат новых файлов.

Свежий локальный регрессионный UI-тест прокрутки прошёл в чистой сборке:
`Brew-scroll-clean.xcresult`, 1 passed / 0 failures. Убрано избыточное внешнее
clipping ScrollView, проверяется конечный frame целой кнопки выше tab bar,
жест привязан к видимой области окна, после движения ожидается стабилизация.
Проверка положения не удалена и не заменена простым exists/isHittable.

| Проверка | Установленный статус |
| --- | --- |
| First-use consent / отказ / повторный просмотр RU/EN | 3 локальных UI-теста и соответствующие тесты всех трёх финальных CI прогонов прошли |
| Guest launch / navigation / no purchase controls | Локальные UI проверки и свежие CI development/store iPhone + store iPad прошли |
| Brew accrual, idempotency, expiry, concurrent taps, quota/leases | Автоматические интеграционные тесты; текущий binary + Wi-Fi/LTE ещё не проверен полностью |
| Apple first/repeat/HME/link/delete | Автотесты и недавнее подтверждение владельца. Не заявляется новая проверка системных диалогов на его телефоне |
| Email/Telegram | Backend/transport tests и существующее owner confirmation; внешние Telegram меню/support conversations не воспроизводились отправкой сообщений |
| Reviewer login и права | Live API login 200; configs DE/FI/GB/KG/PL/SG 200; через каждое направление прошли HTTPS к literal IP и домену, DNS verified, egress для обоих запросов совпал; admin endpoint 403, setup session revoked |
| Router bundle не выдаёт phone VPN | Новый scope regression suite; live найдено 0 router-only profiles среди references текущих mobile sessions. Перед deployment сделать полный preflight прав без изменения данных |
| Все страны, DNS leak, IPv6/NAT64, Wi-Fi/LTE, экран/фон/reconnect | **Нужен DEVICE_QA текущего подписанного кандидата**, серверный DE canary этого не заменяет |
| Subscription expiry/traffic exhausted/offline/server unavailable | Model/backend tests; полный физический сценарий ещё не подтверждён |
| Real delete + payment provider cancellation | Очереди/integration проверены; current production deployment и end-to-end backup/provider receipt остаются открытыми |

Протокол: [DEVICE_QA.md](DEVICE_QA.md). Владелец сообщил, что Apple-вход
проверяли несколькими часами ранее и всё работало. Это записано как его
подтверждение, а не превращено в новый полный TestFlight QA.

## URL и поля App Store Connect

| Поле | Подготовленное значение / статус |
| --- | --- |
| Privacy Policy URL | https://teavpn.cc/legal/privacy — публично 200, действующая общая политика; source iOS update ещё нужно развернуть |
| Support URL | https://teavpn.cc/help — публично 200 |
| Terms / renewal terms | https://teavpn.cc/legal/terms — публичная оферта, условия добровольного recurring и его отмены |
| Company | https://teavpn.cc/legal/company — публично 200, ТОО «Skill Genius» |
| Deletion / Privacy Choices | https://teavpn.cc/legal/privacy — текущий запрос удаления через контакты; подробная in-app инструкция подготовлена в source, отдельный рабочий `/delete-account` не выдумывается |
| App Review contact | Madina Zhetibayeva, +77474208854, admin@teavpn.cc |
| Sign-in required | YES для доступа к существующей подписке; guest Brew отдельно без регистрации |
| Notes | [REVIEW_NOTES.md](REVIEW_NOTES.md), копировать только английский блок |
| Review username/password | Игнорируемый локальный `artifacts/app-review-20261210/APP_REVIEW_FIELDS.private.txt`, 0600, каталог 0700. Пароль не переносить в Git или обычный отчёт |

Страницы проверялись не только HTTP SPA-shell: браузер получил соответствующие
H1 и содержимое. Проверка через один внешний выход не доказывает доступность
из всех стран Apple Review. С этого Mac прямой TLS был нестабилен; глобальный
proxy/сетевые настройки Mac не менялись.

На iOS не найдены прямые checkout/WebView/payment CTAs или remote purchase
toggle. Общий сайт и Telegram-бот существуют с коммерческими функциями;
отсутствие прямой iOS кнопки не доказывает допустимость любой внешней цепочки.
Перед подачей пройти фактический Telegram login/support/referral journey,
не добавлять в него приглашения купить VPN вне приложения.

## Блокеры публикации и решения владельца

1. **Apple Developer identity.** По словам владельца аккаунт куплен у третьей
   стороны и создан со случайными сведениями; AVISEN не подтверждена как
   издатель TeaVPN. Сертификат Team и пометка Organization не удостоверяют
   полномочия ТОО «Skill Genius». Нельзя исправлять это переименованием
   оператора в политике или ложной связью компаний. Обратиться в Apple Developer
   Support с правдивыми данными и документами реального юрлица/полномочий;
   получить допустимый порядок исправления membership либо оформления
   корректного аккаунта. Возможность переноса этой карточки заранее не обещается.
   [Apple account information](https://developer.apple.com/help/account/membership/updating-your-account-information),
   [enrollment](https://developer.apple.com/help/account/membership/program-enrollment/).
2. **5.4/privacy в production.** Развернуть и проверить API/site/node fixes,
   прекратить историю/анализ посещений, утвердить retention/deletion/backups
   и условия processors. Текущая правдивая галочка Browsing History YES сама
   по себе не исправляет VPN-specific processing issue. См. полный privacy audit.
3. **Required-reason API / export.** У Go native library остаётся проверка
   file timestamp/uptime APIs и реальных paths; C617.1 не назначен вслепую
   системным timezone/resolver files. Отдельно пройти crypto classification.
4. **Paid access без IAP.** Подтвердить применимость модели у Apple по
   [3.1.1, 3.1.3 и 5.4](https://developer.apple.com/app-store/review/guidelines/).
   VPN не объявлен автоматически reader/companion exception. Router-only scope
   предотвращает обход цифровой оплаты физическим комплектом, но не одобряет
   всю модель. Storefront-specific разрешения не предполагаются.
5. **Россия.** Юрлицо Казахстана известно; заключения о применимых требованиях
   распространения VPN в России и разрешений, если они нужны, владелец не
   предоставил. Это открытая правовая проверка, не заявление, что всем VPN
   обязательно выдают один универсальный документ. Не ставить NO/YES в
   юридических анкетах только из предположения.
6. **Физический QA / store materials / Connect.** Проверить текущий binary
   по DEVICE_QA, инструкции reviewer и действительно connected/subscription/
   Brew screenshots, сверить build uniqueness, категории,
   возрастную анкету, privacy/export/территории в реальной карточке. После
   устранения блокеров отдельно подтвердить upload/TestFlight и submission.

Подготовленный текст обращения (не отправлен):

> We are preparing TeaVPN, operated by Skill Genius LLP in Kazakhstan. The
> current Developer membership (Team GYKLS69DQ3) displays AVISEN and was arranged
> by a third party using inaccurate organization information. We need to resolve
> this before submitting a VPN app. Please advise the verified procedure for
> correcting the membership or enrolling the actual legal entity, including
> required identity and authority documents and the handling of the existing
> app record. We do not claim an affiliation between these entities.

## Подтверждённые коммерческие данные

| Домашний комплект | 3 месяца | 6 месяцев | 12 месяцев |
| --- | ---: | ---: | ---: |
| TeaVPN Router MAX | 6 750 ₽ | 12 150 ₽ | 16 650 ₽ |
| TeaVPN Router ULTRA | 7 500 ₽ | 13 500 ₽ | 18 500 ₽ |

Доставка оплачивается отдельно после согласования. Продление домашнего доступа
по опубликованным условиям — 2 500 ₽/месяц; точная аппаратная комплектация,
наличие и квота домашнего трафика требуют подтверждения до продажи.
Безлимитный трафик роутера не заявлен. Мобильные тарифы на 6/12 месяцев не
подтверждены. Эти данные описывают действующий сайт, не checkout в iOS.

Оператор по предоставленным реквизитам и публичной company page:
ТОО «Skill Genius», БИН 230940003876, Казахстан, 050016 Алматы,
Медеуский район, ул. Пушкина, 2/76. Контакт App Review admin@teavpn.cc не
подменяет корпоративный info@life-global.kz в юридических реквизитах.
Наличие этих реквизитов не подтверждает связь с AVISEN или корректность membership.

## Материалы магазина

Актуальные размеры проверены по
[Apple screenshot specifications](https://developer.apple.com/help/app-store-connect/reference/app-information/screenshot-specifications/):
iPhone 6.9″ 1320×2868, iPad 13″ 2064×2752 поддерживаются. Приложение universal,
поэтому iPad комплект нужен. Native captures не растягивать и не подменять
нарисованными балансами/состоянием CONNECTED.

Старый набор `artifacts/app-store-screenshots-0.5.0/` относится к build 5 и
не объявляется новым. Текущий Release capture workspace и результаты:
`artifacts/release-final-20261210/release-screenshots/`. Автоматизация использует
реальный Release UI с изолированным пустым guest storage; аккаунт, balance,
router и CONNECTED не подставляются. Такие guest captures не заменяют снимки
работающего Brew, активной подписки и настоящего VPN на текущем устройстве.

ZIP: `release-screenshots/TeaVPN-0.5.0-build7-RU-candidate-screenshots.zip`
в каталоге evidence. Внутри 12 PNG RGB без alpha, по 6 на каждое устройство,
manifest с SHA-256 и явным списком недостающих состояний. Пункт 02 — гостевая
информация об Авто/KG, а не платный selector серверов. Визуальный просмотр
contact sheets выполнен. Весь набор не помечен как окончательно готовый к подаче.

Полный перечень: [CHANGED_FILES.md](CHANGED_FILES.md).
Изменённые файлы также доступны через `git diff --stat 1c95880..HEAD`; группы:
iOS privacy consent/navigation/manifest/project/build metadata; default-off
network history API/node code; server mobile/router scope и deletion;
их regression tests/CI; canonical policy и старый policy redirect; Release
отчёты и будущий IAP plan. Финансовые тарифы и юридические реквизиты не менялись.
