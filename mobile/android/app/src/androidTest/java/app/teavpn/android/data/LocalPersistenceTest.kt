package app.teavpn.android.data

import android.content.Context
import androidx.test.platform.app.InstrumentationRegistry
import app.teavpn.core.*
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import java.util.UUID

/** Uses an isolated preference file; never modifies the demo installed by the user. */
class LocalPersistenceTest {
    private lateinit var context: Context
    private lateinit var name: String

    @Before fun prepare() {
        context = InstrumentationRegistry.getInstrumentation().targetContext
        name = "tea.test." + UUID.randomUUID()
    }

    @After fun cleanup() { context.deleteSharedPreferences(name) }

    @Test fun demoStateSurvivesRepositoryRecreation() {
        val first = OfflineDemoStore(context, name) { 1_000L }
        val expiry = first.exampleExpiryMillis
        first.access = AccessStatus.EXPIRED
        first.otherDevicesRemoved = true
        first.explanationAccepted = true

        val restored = OfflineDemoStore(context, name) { 9_000L }
        assertEquals(AccessStatus.EXPIRED, restored.access)
        assertTrue(restored.otherDevicesRemoved)
        assertTrue(restored.explanationAccepted)
        assertEquals(expiry, restored.exampleExpiryMillis)
    }

    @Test fun resetClearsDemoAndCreatesANewExamplePeriod() {
        val demo = OfflineDemoStore(context, name) { 1_000L }
        demo.access = AccessStatus.NONE
        demo.otherDevicesRemoved = true
        demo.explanationAccepted = true
        val oldExpiry = demo.exampleExpiryMillis
        demo.reset()

        val reset = OfflineDemoStore(context, name) { 2_000L }
        assertEquals(AccessStatus.ACTIVE, reset.access)
        assertFalse(reset.otherDevicesRemoved)
        assertFalse(reset.explanationAccepted)
        assertEquals(oldExpiry + 1_000L, reset.exampleExpiryMillis)
    }

    @Test fun demoResetPreservesAppearanceAndLanguage() {
        val preferences = PreferencesStore(context, name + ".ui")
        try {
            preferences.update { it.copy(theme = ThemeMode.LIGHT, language = AppLanguage.EN) }
            OfflineDemoStore(context, name).reset()
            val restored = PreferencesStore(context, name + ".ui").state.value
            assertEquals(ThemeMode.LIGHT, restored.theme)
            assertEquals(AppLanguage.EN, restored.language)
        } finally { context.deleteSharedPreferences(name + ".ui") }
    }

    @Test fun invalidSavedEnumAndServerFallBackToUsableDefaults() {
        context.getSharedPreferences(name, Context.MODE_PRIVATE).edit()
            .putString("theme", "future-theme").putString("language", "future-language")
            .putString("server", "removed-server").putString("access", "future-access").commit()
        val preferences = PreferencesStore(context, name)
        assertEquals(ThemeMode.DARK, preferences.state.value.theme)
        assertEquals(AppLanguage.RU, preferences.state.value.language)
        assertEquals("nl", preferences.state.value.selectedServerId)
        assertEquals(AccessStatus.ACTIVE, OfflineDemoStore(context, name).access)
        preferences.update { it.copy(selectedServerId = "invalid") }
        assertEquals("nl", preferences.state.value.selectedServerId)
        assertEquals("nl", PreferencesStore(context, name).state.value.selectedServerId)
    }
}
