package app.teavpn.tv

import app.teavpn.core.AccessStatus
import app.teavpn.core.AppLanguage
import app.teavpn.core.ConnectionStatus
import app.teavpn.core.DemoData
import app.teavpn.core.DemoScenario
import app.teavpn.core.ThemeMode
import app.teavpn.core.VpnEngine
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow

enum class TvPage { WELCOME, PAIRING, HOME, ROUTER, LOCATIONS, ACCESS, SETTINGS, PROFILE }
enum class TvDialog { NONE, CONNECTION_EXPLANATION, LOGOUT, EXIT }

data class TvPreferences(
    val theme: ThemeMode = ThemeMode.DARK,
    val language: AppLanguage = AppLanguage.RU,
    val selectedServerId: String = "nl",
    val connectOnEntry: Boolean = false
)

data class TvUiState(
    val page: TvPage = TvPage.WELCOME,
    val dialog: TvDialog = TvDialog.NONE,
    val inDemo: Boolean = false,
    val preferences: TvPreferences = TvPreferences(),
    val access: AccessStatus = AccessStatus.ACTIVE,
    val explanationAccepted: Boolean = false,
    val scenario: DemoScenario = DemoScenario.NORMAL
)

/** Also guards secondary actions while a modal is open or the local session is closed. */
object TvRules {
    fun canStart(state: TvUiState): Boolean =
        state.inDemo && state.access == AccessStatus.ACTIVE &&
            state.explanationAccepted && state.dialog == TvDialog.NONE

    fun pageAfterBack(state: TvUiState): TvPage = when (state.page) {
        TvPage.PAIRING -> if (state.inDemo) TvPage.PROFILE else TvPage.WELCOME
        TvPage.ROUTER, TvPage.LOCATIONS, TvPage.ACCESS, TvPage.SETTINGS, TvPage.PROFILE -> TvPage.HOME
        else -> state.page
    }
}

interface TvStorage {
    fun loadPreferences(): TvPreferences
    fun save(preferences: TvPreferences)
    var access: AccessStatus
    var explanationAccepted: Boolean
    fun clearDemo()
}

class TvSession(private val engine: VpnEngine, private val store: TvStorage) {
    private val mutableUi = MutableStateFlow(
        TvUiState(
            preferences = store.loadPreferences(),
            access = store.access,
            explanationAccepted = store.explanationAccepted
        )
    )
    val ui = mutableUi.asStateFlow()
    val connection = engine.state

    fun enterDemo() {
        if (ui.value.inDemo || ui.value.dialog != TvDialog.NONE) return
        mutableUi.value = ui.value.copy(inDemo = true, page = TvPage.HOME)
        if (ui.value.preferences.connectOnEntry) requestConnection()
    }

    fun open(page: TvPage) {
        if (ui.value.dialog != TvDialog.NONE) return
        if (!ui.value.inDemo && page != TvPage.WELCOME && page != TvPage.PAIRING) return
        if (ui.value.inDemo && page == TvPage.WELCOME) return
        mutableUi.value = ui.value.copy(page = page)
    }

    fun back() {
        if (ui.value.dialog != TvDialog.NONE) {
            dismissDialog()
        } else if (ui.value.page == TvPage.HOME) {
            showDialog(TvDialog.EXIT)
        } else {
            open(TvRules.pageAfterBack(ui.value))
        }
    }

    fun requestConnection() {
        if (!ui.value.inDemo || ui.value.dialog != TvDialog.NONE) return
        if (connection.value.status == ConnectionStatus.CONNECTING ||
            connection.value.status == ConnectionStatus.DEMO_CONNECTED) {
            engine.disconnect()
            return
        }
        if (ui.value.access != AccessStatus.ACTIVE) {
            open(TvPage.ACCESS)
            return
        }
        if (!ui.value.explanationAccepted) {
            showDialog(TvDialog.CONNECTION_EXPLANATION)
            return
        }
        startIfAllowed()
    }

    fun acceptExplanation() {
        if (ui.value.dialog != TvDialog.CONNECTION_EXPLANATION) return
        store.explanationAccepted = true
        mutableUi.value = ui.value.copy(explanationAccepted = true, dialog = TvDialog.NONE)
        startIfAllowed()
    }

    private fun startIfAllowed() {
        if (TvRules.canStart(ui.value)) {
            engine.connect(ui.value.preferences.selectedServerId, ui.value.scenario)
        }
    }

    fun selectServer(id: String) {
        if (!ui.value.inDemo || ui.value.dialog != TvDialog.NONE || DemoData.servers.none { it.id == id }) return
        if (id != ui.value.preferences.selectedServerId) engine.disconnect()
        updatePreferences(ui.value.preferences.copy(selectedServerId = id))
        open(TvPage.HOME)
    }

    fun setAccess(access: AccessStatus) {
        if (!ui.value.inDemo || ui.value.dialog != TvDialog.NONE) return
        // Revoking access also invalidates any pending simulated connection.
        if (access != AccessStatus.ACTIVE) engine.disconnect()
        store.access = access
        mutableUi.value = ui.value.copy(access = access)
    }

    fun setTheme(theme: ThemeMode) = updatePreferences(ui.value.preferences.copy(theme = theme))
    fun setLanguage(language: AppLanguage) = updatePreferences(ui.value.preferences.copy(language = language))
    fun toggleConnectOnEntry() = updatePreferences(
        ui.value.preferences.copy(connectOnEntry = !ui.value.preferences.connectOnEntry)
    )

    private fun updatePreferences(preferences: TvPreferences) {
        store.save(preferences)
        mutableUi.value = ui.value.copy(preferences = preferences)
    }

    fun setScenario(scenario: DemoScenario) {
        if (!ui.value.inDemo || ui.value.dialog != TvDialog.NONE) return
        engine.disconnect()
        mutableUi.value = ui.value.copy(scenario = scenario)
    }

    fun showDialog(dialog: TvDialog) {
        if (ui.value.inDemo && ui.value.dialog == TvDialog.NONE) {
            mutableUi.value = ui.value.copy(dialog = dialog)
        }
    }

    fun dismissDialog() { mutableUi.value = ui.value.copy(dialog = TvDialog.NONE) }

    fun logout() {
        if (ui.value.dialog != TvDialog.LOGOUT) return
        engine.disconnect()
        store.clearDemo()
        mutableUi.value = TvUiState(preferences = ui.value.preferences)
    }

    /** An offline simulation never continues in the background on a TV. */
    fun stopConnection() { engine.disconnect() }

}
