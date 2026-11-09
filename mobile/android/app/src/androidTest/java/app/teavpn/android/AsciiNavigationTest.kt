package app.teavpn.android

import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.*
import app.teavpn.core.ThemeMode
import org.junit.Assert.assertEquals
import org.junit.Test

/** Navigation/rendering checks use the explicit offline demo, never a production account. */
class AsciiNavigationTest : OfflineComposeTest() {
    private fun openDemo() {
        compose.runOnIdle {
            model.updateSettings { it.copy(theme = ThemeMode.DARK) }
            model.enterDemo()
            nav.navigate("home") { popUpTo(nav.graph.id) { inclusive = true } }
        }
        compose.waitForIdle()
    }

    @Test fun threeTabsAndNestedRegions() {
        openDemo()
        compose.onAllNodes(SemanticsMatcher.expectValue(SemanticsProperties.Role, Role.Tab)).assertCountEquals(3)
        compose.onNodeWithText("Роутер").assertExists()
        compose.onNodeWithText("Настройки").assertExists()
        capture("vpn-dark")
        compose.runOnIdle { nav.navigate("servers") }
        compose.onNodeWithText("Регион").assertExists()
        compose.onNodeWithText("// Выберите сервер").assertExists()
        capture("regions-dark")
        compose.onNodeWithContentDescription("Назад").performClick()
        compose.runOnIdle { assertEquals("home", nav.currentDestination?.route) }
        compose.onNodeWithText("Роутер").performClick()
        compose.runOnIdle { assertEquals("router", nav.currentDestination?.route) }
        capture("router-dark")
        compose.onNodeWithText("Настройки").performClick()
        compose.runOnIdle { assertEquals("settings", nav.currentDestination?.route) }
        capture("settings-dark")
        compose.onNodeWithText("VPN").performClick()
        compose.runOnIdle { assertEquals("home", nav.currentDestination?.route) }
    }

    @Test fun lightThemeKeepsNavigationAvailable() {
        openDemo()
        compose.runOnIdle { model.updateSettings { it.copy(theme = ThemeMode.LIGHT) } }
        compose.onNodeWithText("Настройки").performClick()
        compose.runOnIdle { assertEquals("settings", nav.currentDestination?.route) }
        capture("settings-light")
        compose.onNodeWithText("VPN").performClick()
        compose.runOnIdle { assertEquals("home", nav.currentDestination?.route) }
        capture("vpn-light")
        // The primary action must remain reachable on a small screen with large text.
        compose.onNodeWithText("[ ПРОВЕРИТЬ ДЕМО ]").performScrollTo().assertIsDisplayed()
        capture("vpn-light-action")
    }

    private fun capture(name: String) {
        compose.waitForIdle()
        NativeScreenshot.capture(name)
    }
}
