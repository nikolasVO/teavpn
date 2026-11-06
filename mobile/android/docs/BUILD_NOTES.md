# Локальная сборка на macOS

После установки Android Studio и SDK Platform 36 / Build Tools 35.0.0:

```bash
export ANDROID_HOME="$HOME/Library/Android/sdk"
export JAVA_HOME=$(/usr/libexec/java_home -v 17)
chmod +x gradlew scripts/*.sh
./gradlew wrapper --gradle-version 8.13 --distribution-type bin
./gradlew :core:test :app:assembleWebsiteDebug
```

Команда JAVA_HOME требует установленный JDK 17. Если Android SDK установлен в другом месте, укажите свой путь. Для первой сборки нужен доступ к Google Maven, Maven Central и официальному Gradle downloads.

Проверки нового раздела роутера:

```bash
./gradlew :app:testWebsiteDebugUnitTest :app:compileWebsiteDebugAndroidTestKotlin :app:assembleWebsiteDebug :app:lintWebsiteDebug
python3 verification/static_checks.py
```

`RouterAccountTest` выполняет JVM-проверки контрактов, отказа от HTTP-перенаправлений, лимита ответа, идемпотентности, ожидания подтверждения и гонок logout/нового входа. `RouterSessionPersistenceTest` требует настоящий Android runtime для Keystore; компиляция теста не означает его выполнение.

Открывайте в Android Studio каталог с `settings.gradle.kts`, а не старый проект сайта. Build variant: `websiteDebug`, `googlePlayDebug` или `rustoreDebug`. Debug APK только для тестирования на своём устройстве.

Инструментальные тесты на запущенном эмуляторе Android 8+:

```bash
adb shell pm clear app.teavpn.android.demo
./gradlew :app:connectedWebsiteDebugAndroidTest
```

На Android-эмуляторе API 35 выполнены загрузка JNI-ядра, Keystore-проверки и реальный TUN/HTTPS тест с контролируемым сроком разрешения. Опциональный сетевой `NativeVpnTunnelTest` требует временную подтверждённую сервером конфигурацию; запускать его с реальными секретами через командную строку нельзя. Подробности и доказательства — `VERIFICATION.md`. Перед публикацией остаются испытания на физических устройствах и подпись владельца.
