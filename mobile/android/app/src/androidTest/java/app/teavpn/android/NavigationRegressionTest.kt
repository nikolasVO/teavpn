package app.teavpn.android

import androidx.compose.ui.test.*
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** Real NavHost checks with isolated offline storage. */
class NavigationRegressionTest : OfflineComposeTest() {
    @Test fun regionBackReturnsToHome() {
        enterDemo()
        compose.runOnIdle { nav.navigate("servers") }
        compose.onNodeWithContentDescription("Назад").performClick()
        compose.runOnIdle { assertEquals("home", nav.currentDestination?.route) }
    }

    @Test fun settingsChildReturnsToSettings() {
        enterDemo()
        compose.onNodeWithText("Настройки").performClick()
        compose.onNodeWithText("Тема").performScrollTo().performClick()
        compose.onNodeWithContentDescription("Назад").performClick()
        compose.runOnIdle { assertEquals("settings", nav.currentDestination?.route) }
    }

    @Test fun changingTabsClearsNestedRegionHistory() {
        enterDemo()
        compose.runOnIdle { nav.navigate("servers") }
        compose.onNodeWithText("Настройки").performClick()
        compose.onNodeWithText("VPN").performClick()
        compose.runOnIdle {
            assertEquals("home", nav.currentDestination?.route)
            assertNull("VPN remains the root after leaving a nested region screen", nav.previousBackStackEntry)
        }
    }

    @Test fun nestedProfileReturnsToSettings() {
        enterDemo()
        compose.onNodeWithText("Настройки").performClick()
        compose.runOnIdle { nav.navigate("profile") }
        compose.onNodeWithContentDescription("Назад").performClick()
        compose.runOnIdle { assertEquals("settings", nav.currentDestination?.route) }
    }

    private fun enterDemo() {
        compose.runOnIdle {
            model.enterDemo()
            nav.navigate("home") { popUpTo(nav.graph.id) { inclusive = true } }
        }
        compose.waitForIdle()
    }
}
