Android 0.2.4 / versionCode 6, проверено 14 ноября 2026 года.

Строгий клиент требует capability `persistent-fakedns-v1` вместе с тремя
прежними capabilities. Встроено настоящее ядро Xray
`26.10.31-teavpn-persistent-fakedns-v1`, собранное из закреплённых исходников
с расширением [persistent-fakedns](../../../../shared/network/persistent-fakedns/).
SHA-256 AAR:
`f742dfd1bc89d5a6dec06f6d0803d991b2aa92b299499889cbbbf00c834b5dff`.
Все четыре ABI включены; у всех PT_LOAD проверено выравнивание 16384 байта.
Gradle получает имя файла и SHA из `libXray-artifact-lock.json`. Подмена
официальным upstream AAR не проходит проверку и native feature gate.

`PinnedRuStore` хранит политику и монотонный floor в `noBackupFilesDir`.
Отдельный каталог `pinned-ru-fakedns-v1` содержит журнал и checkpoint
постоянного распределителя. Флаг `fake_dns_initialized` записывается
**до** единственного явного создания каталога. Существующий, пропавший
после инициализации или повреждённый каталог не пересоздаётся.
Журнал/директория имеют права 0600/0700. Глубокую проверку журнала,
checkpoint, уникальности адресов и блокировки файла выполняет ядро.

Приложение передаёт `TEAVPN_FAKEDNS_STATE_DIR` только из собственного
локального каталога. `TEAVPN_FAKEDNS_MANDATORY_DOMAINS` получается только
из глобальной политики после проверки RSA. Режим `routing_scope` входит
в подписанный transport binding. `TEAVPN_FAKEDNS_SAFE_RU_ONLY=1` разрешён
только для подписанного `all_public_ru_safe`; изменение неподписанной
метаинформации отклоняется. Обновление подписи или key ID меняет fingerprint
и возвращает конфигурацию через проверку, включая продление lease.

Для `pinned_ru_split` распознанные обязательные сервисы идут через RU либо
блокируются. Зарубежные назначения допускаются только при однозначном
HTTP/1 или TLS с совпадающим SNI без HTTP/2, HTTP/3 и ECH; неоднозначный
foreign TLS и foreign UDP блокируются. Интерфейс показывает это ограничение.
Для подписанного `all_public_ru_safe` весь публичный трафик остаётся RU/BLOCK.

Manifest разрешает always-on VPN. Системные `isAlwaysOn` и
`isLockdownEnabled` проверяются после установления TUN: до `establish()`
Android ещё не признаёт процесс владельцем активной VPN и возвращает false.
Для требующего защиты профиля первый блокирующий TUN создаётся до проверки
политики, срока lease, feature marker и локального распределителя. Поэтому
ошибка первой подписи или локального состояния также сохраняет guard.
После смерти процесса защиту обеспечивает включённый системный lockdown;
строгий режим требует Android 10+.

В `pinned-ru-keys.json` встроен публичный ключ
`teavpn-policy-20261113`, RSA 3072. SHA-256 публичного PEM:
`9d3fc1bbe3175228aa911565c51394ab16a1b37148bcee95042f8f89b8c34446`.
Ключ подписания APK и этот ключ политики имеют разные назначения.
Тестовый подписанный fixture использует только `example.com` и фиктивный
UUID; действующие VPN credentials в нём отсутствуют.

Проверки выполнены на отдельном API 35 x86_64 AVD:

- 72 JVM-теста прошли; website/RuStore release APK и Google Play release AAB
  собраны, release lint и проверка APK zipalign с размером страницы 16 KiB прошли.
- 6 instrumentation-проверок прошли: настоящий native marker, FakeDNS после
  перезапуска без переназначения IP, отказ запуска с повреждённым журналом,
  сохранение подписи/floor и одноразового init, системный always-on/lockdown
  у настоящего VpnService и guard при отклонении первой подписи.
- После встраивания рабочего публичного якоря отдельно прошли 3 проверки:
  подпись настоящим policy signer на устройстве и две native smoke-проверки.
- Смерть VPN-процесса проверена отдельным обычным приложением UID 10211;
  VPN имела UID 10209. До lockdown HTTP fixture был доступен. При guard,
  после `am force-stop` VPN и после повторного запуска VPN-приложения запросы
  обычного приложения блокировались; сервер fixture получил 0 guarded-запросов.
  После явного выключения lockdown доступ восстановился. Удерживаемая
  instrumentation-сессия при этом намеренно завершена убийством процесса;
  её `Process crashed` является ожидаемой частью этого отдельного сценария.

Машинные отчёты находятся в игнорируемом каталоге
`artifacts/pinned-ru-stage1-20261113/`: `android-v6-final-instrumentation.txt`,
`android-v6-trust-anchor-smoke.txt`, `android-v6-process-death.json`,
`android-v6-candidates.json`. Физическое Android-устройство не проверялось.

Сборка воспроизводит зафиксированный локальный AAR:

```sh
python3 mobile/android/scripts/fetch-phone-core.py --from-build /path/to/reviewed/libXray-teavpn-persistent-fakedns-v1.aar
cd mobile/android
./gradlew :app:testWebsiteDebugUnitTest :app:assembleWebsiteDebug :app:assembleWebsiteDebugAndroidTest
./gradlew :app:assembleWebsiteRelease :app:bundleGooglePlayRelease :app:assembleRustoreRelease -PallowDemoRelease=true
```

Последняя команда создаёт внутренние QA-кандидаты. `allowDemoRelease=true`
сохраняет назначение внутреннего QA override и не означает публикацию.
Owner release keystore/configuration в рабочем окружении не обнаружены.
Website/RuStore release APK остаются неподписанными; опубликованный APK
не заменялся. Фактически опубликованная 0.2.3 имеет package
`app.teavpn.android.demo` и Android Debug certificate SHA-256
`335ffd812db77c013664dbc1684c44157edd2846955234f9de99186a2b49e25d`.
Обычная release-конфигурация использует `app.teavpn.android`; её нельзя
считать совместимым обновлением опубликованного package. Новая production
signing identity не создавалась, схема обновления владельца не менялась.

## Официальный signing key — 14 ноября 2026

Предыдущий раздел описывает QA-поставку до решения владельца. Владелец
явно разрешил новый постоянный ключ для `app.teavpn.android`.
Signed website/RuStore APK и Play AAB подготовлены; новый package проверен
на API35 настоящими release instrumentation-тестами, включая policy/native
и системный lockdown. Это отдельная установка, не обновление старой `.demo`.
Точные данные подписи, проверок и ограничения публикации приведены в
[актуальном release checklist](../RELEASE_CHECKLIST.md).
