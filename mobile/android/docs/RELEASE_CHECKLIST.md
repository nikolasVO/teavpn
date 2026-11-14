# Android 0.2.4: подписанные release-кандидаты

14 ноября 2026 владелец явно разрешил новый постоянный ключ подписи.
Официальный package — `app.teavpn.android`, versionCode `6`.
Публичная идентичность закреплена в [android-signing-lock.json](native/android-signing-lock.json):
RSA4096, SHA-256 сертификата
`2f10e06c88a0c2aeeb56930c65ed22e96c7bfd5330afe9716a569e3705dfb16b`.

Это отдельная установка рядом с опубликованным `app.teavpn.android.demo`.
Она не является обновлением demo: потребуется заново войти в аккаунт и
выбрать новое приложение в Android VPN/always-on settings. Существующие
аккаунт, подписка и серверные ключи этой процедурой не отзываются.

## Подпись и сборка

Приватные JKS и properties хранятся вне репозитория в защищённом каталоге
владельца; пароли не передаются в командной строке. Второй проверенный
локальный экземпляр и `OWNER-RECOVERY.txt` сохранены отдельно. Обе копии
на одном Mac: зашифрованную копию вне этого устройства должен хранить владелец.
Новый ключ нельзя пересоздавать для следующих обновлений этого package.

```sh
export TEAVPN_ANDROID_SIGNING_PROPERTIES="$HOME/.config/teavpn/android-release/keystore.properties"
./gradlew :app:assembleWebsiteRelease :app:assembleRustoreRelease :app:bundleGooglePlayRelease -PofficialReleaseCandidate=true
```

`verifyOfficialReleaseSigning` выполняется и при повторном использовании
готовых package/bundle tasks: необходимы явный candidate flag, полный signing
config и точное совпадение сертификата с публичным lock. Отсутствующий flag
и чужой/debug сертификат действительно отклонены тестами.
`allowDemoRelease=true` остаётся отдельным внутренним QA override;
официальные кандидаты собраны без него. Packaging не публикует приложение.

## Фактическая проверка

- Website/RuStore APK и Google Play AAB подписаны одной новой идентичностью.
- 72 JVM-теста release приложения прошли; release lint всех трёх каналов прошёл.
- На отдельном API35 x86_64 AVD установлен настоящий minified release,
  `debuggable=false`, package `app.teavpn.android`. Семь instrumentation-тестов
  прошли: установленный сертификат, рабочий policy anchor/signature,
  настоящий native marker, persistent FakeDNS restart/corruption,
  сохранение policy floor/init и Android always-on/lockdown.
- Для тестирования production APK сохраняет ABI VPN-модуля и общих
  Kotlin/tracing API; остальные классы проходят обычную release-оптимизацию.
- APK проверяются `apksigner` и `zipalign -P 16`; ELF LOAD alignment всех
  упакованных `.so` проверяется отдельно, JNI SHA совпадает с native lock.
- Подпись AAB проверяется `jarsigner` и точным сертификатом из PKCS7.

Отчёты: игнорируемый каталог `artifacts/android-official-release-20261114/`.
Физический телефон и реальное устройство с 16KiB pages не проверялись;
эмулятор не объявляется физическим испытанием. Магазинная модерация не пройдена.

## Каналы поставки

Кандидаты находятся в игнорируемом `mobile/android/artifacts/`:

- `teavpn-0.2.4-website-release.apk` — HTTPS-публикация с SHA-256 и явной
  инструкцией отдельной установки. Старый immutable demo APK не заменяется.
- `teavpn-0.2.4-rustore-release.apk` — кандидат загрузки в RuStore;
  требуется аккаунт разработчика, сведения о VPN/данных и проверка магазина.
- `teavpn-0.2.4-google-play-release.aab` — подписанный upload-кандидат.
  До первой публикации необходимо настроить Play App Signing с этим же
  app-signing key, чтобы сохранить совместимость обновлений с website/RuStore.
  Генерация Google другого app-signing key изменит совместимость каналов.
  Прямые внешние покупки в Play flavor отключены. Store-аккаунт,
  декларации и принятие приложения магазином этим build не создаются.

Проверенные официальные источники:

- [Подпись и Play App Signing](https://developer.android.com/studio/publish/app-signing).
- [16KiB pages](https://developer.android.com/guide/practices/page-sizes).
- [Android VPN и always-on](https://developer.android.com/develop/connectivity/vpn).
- [RuStore Developers](https://www.rustore.ru/help/developers).
