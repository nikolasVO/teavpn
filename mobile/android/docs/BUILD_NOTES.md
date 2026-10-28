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

Открывайте в Android Studio каталог с `settings.gradle.kts`, а не старый проект сайта. Build variant: `websiteDebug`, `googlePlayDebug` или `rustoreDebug`. Debug APK только для тестирования на своём устройстве.

Тесты на запущенном эмуляторе Android 8+ (ещё не выполнены в этой поставке):

```bash
adb shell pm clear app.teavpn.android.demo
./gradlew :app:connectedWebsiteDebugAndroidTest
```

Перед публикацией необходима полная сборка, исправление возможных compiler/lint замечаний, прогон на устройствах и реальная интеграция.
