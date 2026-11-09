package app.teavpn.android

import androidx.compose.ui.test.*
import app.teavpn.core.ThemeMode
import org.junit.Assert.assertEquals
import org.junit.Test

class NavigationSmokeTest : OfflineComposeTest() {
    @Test fun explicitDemoShowsUnprotectedTrafficWarning() {
        compose.onNodeWithText("Посмотреть демоверсию").performScrollTo().performClick()
        compose.onNodeWithText("Демо · трафик не защищён").assertExists()
    }

    @Test fun regionSelectionUpdatesTheSavedChoice() {
        enterDemo()
        compose.runOnIdle { nav.navigate("servers") }
        compose.onNodeWithText("Германия").performScrollTo().performClick()
        compose.onNodeWithText("Германия").assertExists()
        compose.runOnIdle {
            assertEquals("home", nav.currentDestination?.route)
            assertEquals("de", model.settings.value.selectedServerId)
        }
    }

    @Test fun appearanceCanBeChangedFromSettings() {
        enterDemo()
        compose.onNodeWithText("Настройки").performClick()
        compose.onNodeWithText("Тема").performScrollTo().performClick()
        compose.onNodeWithText("Светлая").performScrollTo().performClick()
        compose.onNodeWithText("Готово", substring = true).performScrollTo().performClick()
        compose.runOnIdle {
            assertEquals("settings", nav.currentDestination?.route)
            assertEquals(ThemeMode.LIGHT, model.settings.value.theme)
        }
    }

    private fun enterDemo() {
        compose.runOnIdle {
            model.enterDemo()
            nav.navigate("home") { popUpTo(nav.graph.id) { inclusive = true } }
        }
        compose.waitForIdle()
    }
}
