package app.teavpn.tv

import androidx.compose.ui.input.key.Key
import androidx.compose.ui.test.ExperimentalTestApi
import androidx.compose.ui.test.assertIsFocused
import androidx.compose.ui.test.getUnclippedBoundsInRoot
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performKeyInput
import androidx.compose.ui.test.pressKey
import androidx.test.ext.junit.runners.AndroidJUnit4
import app.teavpn.core.AccessStatus
import app.teavpn.core.ConnectionStatus
import app.teavpn.core.DemoVpnEngine
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
@OptIn(ExperimentalTestApi::class)
class RemoteNavigationTest {
    @get:Rule val compose = createComposeRule()
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private lateinit var session: TvSession

    @Before fun prepare() {
        val store = object : TvStorage {
            private var preferences = TvPreferences()
            override fun loadPreferences() = preferences
            override fun save(preferences: TvPreferences) { this.preferences = preferences }
            override var access = AccessStatus.ACTIVE
            override var explanationAccepted = false
            override fun clearDemo() { access = AccessStatus.ACTIVE; explanationAccepted = false }
        }
        session = TvSession(DemoVpnEngine(scope, connectDelayMillis = 50), store)
        compose.setContent { TeaTvApp(session, onExit = {}) }
    }

    @After fun cleanup() { session.stopConnection(); scope.cancel() }

    @Test fun dpadEntersDemoAndCancelIsInitiallyFocused() {
        compose.onNodeWithTag("enter_demo").assertIsFocused()
            .performKeyInput { pressKey(Key.DirectionCenter) }
        assertTrue("Initial focus must not scroll the heading under the clipped viewport",
            compose.onNodeWithTag("page_title").getUnclippedBoundsInRoot().top >=
                compose.onNodeWithTag("content_scroll").getUnclippedBoundsInRoot().top)
        compose.onNodeWithTag("connect").assertIsFocused()
            .performKeyInput { pressKey(Key.DirectionCenter) }
        compose.onNodeWithTag("dialog_cancel").assertIsFocused()
            .performKeyInput { pressKey(Key.DirectionCenter) }
        compose.onNodeWithTag("connect").assertIsFocused()
        compose.runOnIdle {
            assertEquals(TvDialog.NONE, session.ui.value.dialog)
            assertEquals(ConnectionStatus.DISCONNECTED, session.connection.value.status)
        }
    }

    @Test fun dpadSelectsConfirmationAndPageFocusReturnsAfterCountrySelection() {
        compose.onNodeWithTag("enter_demo").performKeyInput { pressKey(Key.DirectionCenter) }
        compose.onNodeWithTag("connect").performKeyInput { pressKey(Key.DirectionCenter) }
        compose.onNodeWithTag("dialog_cancel").performKeyInput { pressKey(Key.DirectionRight) }
        compose.onNodeWithTag("dialog_confirm").assertIsFocused()
            .performKeyInput { pressKey(Key.DirectionCenter) }
        compose.waitUntil(timeoutMillis = 3_000) { session.connection.value.status == ConnectionStatus.DEMO_CONNECTED }
        compose.runOnIdle { session.open(TvPage.LOCATIONS) }
        compose.onNodeWithTag("location_nl").assertIsFocused()
            .performKeyInput { pressKey(Key.DirectionDown) }
        compose.onNodeWithTag("location_de").assertIsFocused()
            .performKeyInput { pressKey(Key.DirectionCenter) }
        compose.onNodeWithTag("connect").assertIsFocused()
        compose.runOnIdle {
            assertEquals("de", session.ui.value.preferences.selectedServerId)
            assertEquals(ConnectionStatus.DISCONNECTED, session.connection.value.status)
        }
    }
}
