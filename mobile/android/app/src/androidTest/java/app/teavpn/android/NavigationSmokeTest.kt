package app.teavpn.android

import androidx.compose.ui.test.*
import org.junit.Test

/** Emulator tests are provided, but were not run in the source-generation environment. */
class NavigationSmokeTest : OfflineComposeTest() {

    @Test fun canEnterDemoAndSeeTrafficWarning() {
        compose.onNodeWithText("Посмотреть демоверсию").performScrollTo().performClick()
        compose.onNodeWithText("VPN-туннель не создан. Трафик не защищён.").assertExists()
        compose.onNodeWithText("Не подключено").assertExists()
    }

    @Test fun serverSelectionShowsFlagCountry() {
        compose.onNodeWithText("Посмотреть демоверсию").performScrollTo().performClick()
        compose.onNodeWithText("Серверы").performClick()
        compose.onNodeWithText("Германия").performScrollTo().performClick()
        compose.onNodeWithText("Германия").assertExists()
        compose.onNodeWithText("Не подключено").assertExists()
    }

    @Test fun appearanceAndSupportAreReachable() {
        compose.onNodeWithText("Посмотреть демоверсию").performScrollTo().performClick()
        compose.onNodeWithText("Профиль").performClick()
        compose.onNodeWithText("Техническая поддержка").performScrollTo().performClick()
        compose.onNodeWithText("Поддержка будет в Telegram").assertExists()
        compose.onNodeWithText("Понятно").performClick()
        compose.onNodeWithText("Настройки").performScrollTo().performClick()
        compose.onNodeWithText("Тема оформления").performScrollTo().performClick()
        compose.onNodeWithText("Светлая").performScrollTo().performClick()
        compose.onNodeWithText("Готово").performScrollTo().performClick()
        compose.onNodeWithText("Светлая").assertExists()
    }
}
