package app.teavpn.android

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import app.teavpn.android.data.*
import app.teavpn.android.ui.components.BottomTabs
import app.teavpn.android.ui.i18n.LanguageProvider
import app.teavpn.android.ui.screens.RouterRegionsScreen
import app.teavpn.android.ui.screens.RouterScreen
import app.teavpn.android.ui.theme.TeaTheme
import app.teavpn.android.ui.theme.tea
import app.teavpn.core.AppLanguage
import app.teavpn.core.ThemeMode
import kotlinx.coroutines.*
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Rule
import org.junit.Test

/** Native router rendering and receipt handling against an isolated in-memory fixture. */
class RouterDesignTest {
    @get:Rule val compose = createComposeRule()
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private val api = FixtureRouterAPI()
    private lateinit var controller: RouterController

    @Before fun prepare() {
        val credential = RouterAccount("synthetic-rendering-token-only", "fixture@example.test")
        val memory = object : RouterSessionPersistence {
            private var value: SavedRouterSession? = SavedRouterSession(credential, null)
            override fun load() = value
            override fun save(account: RouterAccount, pending: PendingRouterCommand?) { value = SavedRouterSession(account, pending) }
            override fun clear() { value = null }
        }
        controller = RouterController(api, memory, scope, pollDelayMs = 20)
        compose.setContent {
            var route by remember { mutableStateOf("router") }
            TeaTheme(ThemeMode.DARK) {
                LanguageProvider(AppLanguage.RU) {
                    Column(Modifier.fillMaxSize().background(tea.background).windowInsetsPadding(WindowInsets.safeDrawing)) {
                        Box(Modifier.weight(1f)) {
                            if (route == "router-regions") RouterRegionsScreen(controller) { route = "router" }
                            else RouterScreen(controller) { route = it }
                        }
                        BottomTabs("router") { route = "router" }
                    }
                }
            }
        }
        compose.waitUntil(10_000) { controller.state.value.canChange }
    }

    @After fun cleanup() { scope.cancel() }

    @Test fun vpnSwitchWaitsForRouterReceipt() {
        compose.onNode(isToggleable()).assertIsOn()
        capture("router-online-dark")
        compose.onNode(isToggleable()).performClick()
        compose.waitUntil(5_000) { controller.state.value.pending != null }
        compose.onNode(isToggleable()).assertIsOn().assertIsNotEnabled()
        compose.runOnIdle { api.receipt.complete(Unit) }
        compose.waitUntil(5_000) { controller.state.value.canChange && controller.state.value.selected?.enabled == false }
        compose.onNode(isToggleable()).assertIsOff()
        assertEquals("vpn_disable", api.submittedAction)
    }

    @Test fun routerRegionUsesIndependentAcknowledgedCommand() {
        compose.onNodeWithText("Страна (роутер)").performScrollTo().performClick()
        compose.onNodeWithText("Германия").performScrollTo().performClick()
        compose.waitUntil(5_000) { controller.state.value.pending?.country == "DE" }
        assertEquals("NL", controller.state.value.selected?.country)
        compose.runOnIdle { api.receipt.complete(Unit) }
        compose.waitUntil(5_000) { controller.state.value.canChange && controller.state.value.selected?.country == "DE" }
        assertEquals("set_country", api.submittedAction)
    }

    private fun capture(name: String) {
        compose.waitForIdle()
        NativeScreenshot.capture(name)
    }

    private class FixtureRouterAPI : RouterAccountApi {
        val receipt = CompletableDeferred<Unit>()
        var submittedAction: String? = null
        private var submittedCountry: String? = null
        private var actual = AccountRouter("fixture-router", "TeaVPN", "Fixture", true, true, true, true,
            "NL", emptyList(), "2026-11-07T09:41:00+03:00", true,
            listOf(RouterCountry("NL", "Нидерланды"), RouterCountry("DE", "Германия")))
        override suspend fun login(email: String, password: String) = RouterAccount("synthetic-rendering-token-only", email)
        override suspend fun routers(token: String) = listOf(actual)
        override suspend fun router(token: String, id: String) = actual
        override suspend fun command(token: String, id: String, action: String, domain: String?, key: String): RouterCommand {
            submittedAction = action
            return RouterCommand("fixture-command", action, "queued", null)
        }
        override suspend fun setCountry(token: String, id: String, country: String, key: String): RouterCommand {
            submittedCountry = country
            return command(token, id, "set_country", null, key)
        }
        override suspend fun commandStatus(token: String, id: String, commandId: String): RouterCommand {
            receipt.await()
            actual = if (submittedAction == "set_country") actual.copy(country = submittedCountry)
                else actual.copy(enabled = false, connected = false)
            return RouterCommand(commandId, requireNotNull(submittedAction), "succeeded", null)
        }
    }
}
