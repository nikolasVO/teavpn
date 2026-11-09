# ASCII Terminal — 7 ноября 2026

Редизайн выполнен в существующем Kotlin/Compose-приложении с сохранением настоящего Android VpnService/Xray и аккаунтного API. Три основные вкладки, вложенные регионы/исключения/профиль/подписка, тёмная и светлая палитры, точечная графика.

Фактические проверки на этой машине:

- Gradle: `:core:test :app:testWebsiteDebugUnitTest` — **56 тестов**, ошибок нет.
- `:app:assembleWebsiteDebug :app:assembleWebsiteDebugAndroidTest :app:lintWebsiteDebug` — **BUILD SUCCESSFUL** после финальных исправлений иконок, контраста кнопок и адаптивных подписей.
- Эмулятор Android35/x86_64: **14 уникальных инструментальных сценариев прошли** в нескольких запусках. Навигация, возврат из вложенных экранов, регион, смена темы, отсутствие ложной защиты в демо, ожидание квитанции для VPN роутера и его отдельного региона, настоящий Android Keystore и загрузка упакованного Xray26.10.31.
- Источники и суммы сборки: `checks/ascii-terminal-20261107.json`.
- Дополнительно повторены два сценария обычной раскладки и один на **320×640 dp / font scale 150%**: три вкладки доступны, основная кнопка достижима прокруткой. Подписи вкладок и двухбуквенные коды стран не разрываются; текст основных экранов сохраняет системное масштабирование.
- [Нативные снимки](ascii-screenshots/README.md): `normal/` и `compact/`. Для интерфейса использованы явный деморежим и отдельный in-memory router fixture; это не скриншоты реального оплаченного соединения.

APK: `app/build/outputs/apk/website/debug/app-website-debug.apk` относительно Android-проекта. Package ID — `app.teavpn.android.demo`, минимальная версия Android8. Новая версия не опубликована и на физический телефон не устанавливалась.

Живое включение VPN с учётными данными, реальная смена страны сервера, удалённые мутации рабочего роутера и прохождение трафика по исключениям этой задачей не проверялись. Wi-Fi через удалённый owner API недоступен и не имитируется. Данные о тарифе и странах поступают только из аккаунта. Смена активного региона выполняет остановку и новый запуск; выбор сохраняется по аккаунту.

Ниже сохранены прежние отчёты; указанные в них старые ограничения среды и старые APK не относятся к текущей сборке.

---

# Проверка поставки TEA VPN Android

## Native account и VPN — 6 ноября 2026

Нормальный интерфейс версии `0.2.0-native` переведён на реальный `/api/mobile/v1` account API и Android VpnService. Одна защищённая сессия используется также для роутеров; старый макет включается только явно.

Выполнены: **50 JVM-тестов приложения** (20 native account/PKCE/lease-authority, 16 router, 10 native core config, 4 monotonic lease clock), **59 проверок ядра**, **65 статических проверок**. `assembleWebsiteDebug`, `assembleWebsiteDebugAndroidTest` и `lintWebsiteDebug` успешны; lint — 0 ошибок, 12 рекомендаций, 2 подсказки. AAR проверяется закреплённым SHA-256 перед каждой сборкой.

Native-тесты используют точную сериализацию backend service с синтетическими владельцем, подпиской, профилем, DE/NL каталогом и сеансом. Проверены uppercase country contract, RFC 7636 challenge, allowlist browser handoff, отсутствие токенов в URL, один JWT для account/config/router, сохранённый Telegram proof после перезапуска, потерянный approval response, HTTP 429, отменённые и запоздавшие ответы, logout cleanup старого устройства, и read-only authority фоновому продлению.

Новый APK: `artifacts/live-account/teavpn-live-account-20261106-debug.apk`, SHA-256 `910f347ea7121b6714aeea3ec733ae6e4c1d9401f93727561e2f46158e96e276`. Proof: `checks/live-account-20261106.json`.

**Настоящий сетевой тест прошёл на Android-эмуляторе API 35, x86_64, именно на этом APK.** Получены реальные account/profile/DE-NL catalog данные, аутентифицированная VPN-конфигурация и список собственного роутера с тем же native JWT. Android восстановил защищённую сессию, запустил Xray и native TUN; HTTPS через VPN-сеть, IPv4/IPv6 маршруты и DNS проверены. Отдельный 45-секундный контрольный срок по монотонным часам действительно остановил ядро. Временный native-сеанс затем отозван; native и router API ответили 401. Секреты тестового сеанса и конфигурация в публичный proof не включены.

На предыдущей совместимой сборке также прошли три инструментальных теста: загрузка реального JNI-ядра Xray 26.10.31, Android Keystore round-trip и отклонение изменённого ciphertext. Реализации ядра и Keystore в финальном проверенном APK не менялись. Холодный запуск обычного интерфейса проверен отдельно; снимок сохранён в `artifacts/live-account-20261106/welcome-emulator.png`. Это испытания эмулятора, **не настоящего телефона**; публикация в магазинах не выполнялась.

Также на эмуляторе API 35, x86_64 прошёл `NativeTelegramHandoffTest`: **1 тест, PASS, 0,965 с**. Штатный `HttpNativeAccountApi` выполнил настоящий HTTPS-запрос начала Telegram-входа, проверил адрес перехода на разрешённом origin и получил `pending` при опросе. Браузер не открывался, сообщения в Telegram не отправлялись, подтверждение от имени пользователя не выполнялось. Проверка успешного подтверждения человеком остаётся отдельным шагом. Proof: `artifacts/live-account-20261106/telegram-handoff-proof.json`; основной APK не менялся.

Доказательства сетевого теста: `artifacts/live-account-20261106/live-native-proof.json`, `native-tunnel-instrumentation.txt` (1 тест, PASS).

Ниже — отчёты предыдущих этапов, сохранённые как история; их старые ограничения не описывают текущий native APK.

## Раздел роутера — 6 ноября 2026

Выполнены настоящие Gradle/Android-сборки на JDK 17, SDK Platform 36 / Build Tools 35.0.0:

```text
:core:test                                PASS — 59 проверок ядра
:app:testWebsiteDebugUnitTest              PASS — 16 тестов роутера
:app:compileWebsiteDebugAndroidTestKotlin  PASS — инструментальные тесты компилируются
:app:assembleWebsiteDebug                 PASS — APK собран
:app:lintWebsiteDebug                     PASS — 0 ошибок, 10 рекомендаций, 1 подсказка
verification/static_checks.py            PASS — 63 проверки
```

JVM-набор проверяет hostname/IDNA и отклонение опасных доменов, owner API маршруты, сохранение UUID идемпотентности после потерянного ответа и HTTP 429 при следующей попытке, отсутствие оптимистичного успеха, возобновление сохранённой команды после перезапуска, ограничение времени ожидания и блокировку неизвестного результата. Отдельные гонки подтверждают, что поздний вход/401 старого аккаунта не восстанавливает его после выхода и не отключает новый аккаунт, а очистку хранилища нельзя отменить быстрым входом. Ошибка записи журнала запрещает отправку команды, включая ручное обновление.

HTTP fixtures проверяют закреплённый HTTPS origin, отказ от перенаправлений с учётными данными, таймауты и лимит JSON 1 МБ. Пароль не сохраняется; сессия и незавершённая команда шифруются AES-GCM с Android Keystore. При выходе удаляется и шифрующий ключ. Облачное резервирование и перенос устройства исключены явными XML-правилами; основание — [документация Android](https://developer.android.com/identity/data/autobackup).

APK для внутреннего тестирования: `artifacts/router-controls/teavpn-router-controls-20261106-debug.apk` (Android 8+). Подпись APK v2 проверена `apksigner`; фактический package ID — `app.teavpn.android.demo`. SHA-256 и размер записаны в `checks/router-controls-20261106.json`.

Эмулятор и настоящий Android не запускались. Два теста настоящего Keystore предоставлены и скомпилированы, но не исполнены. Живое управление роутером проверяется отдельно после развёртывания owner API; JVM fixtures этого не подтверждают. В магазины ничего не опубликовано. VPN телефона, OAuth и его демонстрационные вкладки этой задачей не подключались.

Ниже сохранён исторический отчёт первоначальной демопоставки; его ограничения Android toolchain не относятся к сборке от 6 ноября.

## Что выполнено

**JVM/Kotlin: 59 утверждений прошли.** Проверены валидация email/паролей/внешних URL, отсутствие фиктивного успеха авторизации, политика трёх каналов, переходы DemoVpnEngine, отмена, быстрые повторные нажатия, отсутствие позднего результата отменённой операции, смена страны, ошибка и offline. Выполнен `scripts/test-core-offline.sh` с доступным Kotlin 1.9 и bundled coroutines JAR. Это не выполнение Gradle-тестов на закреплённых в проекте версиях зависимостей. Лог — `checks/core.log`.

**Статический контроль: 59 проверок прошли.** XML/SVG, локальные ресурсы, 19 маршрутов, флаги, поля каналов, release guard, отсутствие шрифтов/keystore, INTERNET/VpnService в demo. Команда: `python3 verification/static_checks.py`. Отчёт — `checks/static.json`. Это не компиляция приложения.

**Браузерное превью: 24 проверки прошли в Chromium/Playwright.** Навигация, выбор страны, переключение темы, формы-заглушки, отсутствие кнопки покупки в Google Play, отмена демо-подключения, отсутствие горизонтального переполнения на ширинах 320/393/480 px. Ошибок JavaScript во время тестов не обнаружено. Отчёт — `checks/browser.json`.

Навигация Chromium к file/HTTP URL в среде заблокирована; HTML рендерился офлайн через `page.set_content`. Сохранение browser localStorage через перезагрузку страницы не проверено. Скриншоты `preview-screenshots/` получены из браузерного превью, НЕ с Android-устройства.

## Что НЕ выполнено

- Android/Compose/Gradle compilation: не выполнена. В среде нет Android SDK и Gradle, DNS-загрузка дистрибутивов/зависимостей недоступна.
- APK/AAB: не получены. В архиве нет готового installable artifact.
- Эмулятор/реальный Android: не запускались. `NavigationSmokeTest.kt` предоставлен, но не исполнялся.
- GitHub Actions: workflow подготовлен, но не запущен и не загружен в пользовательский репозиторий.
- OAuth, API, реальные покупки, настоящий VPN-туннель: не реализованы, оставлены заглушками согласно запросу.
- Публикация в Google Play/RuStore: не выполнялась; соответствие магазинам не сертифицировано.

## Исходный архив

Проверен `TEA_VPN-main(1).zip`, SHA-256 `aff8e283b0891cf05c9b720303f7e55a4b7ac3d48c2fe1e14591ca79ac65c810`. `backend/server.py` содержит префикс `/api` и маршруты `/`, `/status`. Android-исходников в архиве нет. Старые документация/секреты/служебные файлы не копировались в Android-проект.

Живой сайт не удалось прочитать из среды подготовки; его URL сохранён как предоставленная пользователем конфигурация, а не как проверенная интеграция.
# Provider login update — 8 November 2026

- `0.2.1-auth`, versionCode 3: Telegram and Google share the native device session and router account. Google remains disabled on the live API pending the owner's Web Client ID.
- `:app:testWebsiteDebugUnitTest`: **58 tests, zero failures/errors/skips**. New cases cover Google PKCE contract and URL restrictions, availability, canonical session adoption, encrypted pending-state restoration and cancellation of late approval.
- `:app:assembleWebsiteDebug` and `:app:lintWebsiteDebug`: **PASS**. Test APK: `artifacts/teavpn-0.2.1-auth-website-debug.apk` (debug signing, no store publication).
- Static project audit: **67 checks**. Updated existing asset/route inventory for the previously added router screens.
- Shared server suite: **613 tests** plus **6 deployment-boundary tests**. Browser handoff: **144 Chrome/WebKit checks** with synthetic Google credentials. The Google account itself and physical Android device were not exercised.
- Build tools restored under `~/.cache/teavpn-native-tools` from verified Amazon Corretto 17 and official Android SDK downloads; SDK 36, Build Tools 35.0.0.


## Login cleanup · 8 November 2026

Website debug 0.2.2 (versionCode 4): removed the login back arrow and the server/Keystore explanation. Other screens keep their back navigation. Assemble and lint passed; installed in the persistent Pixel 7 / Android 15 emulator. The rendered login screen was checked with UI Automator and a screenshot. Receipt: `checks/login-polish-20261108.json`; screenshot: `checks/login-0.2.2.png`. A separate ordinary review account was registered and native email login verified through the real API; no subscription or admin rights were granted. Credentials are not stored in this repository.
