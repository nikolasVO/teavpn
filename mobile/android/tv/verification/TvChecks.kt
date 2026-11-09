package app.teavpn.tv.verification

import app.teavpn.core.*
import app.teavpn.tv.*
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.first

private class MemoryStore : TvStorage {
    var preferences = TvPreferences()
    override fun loadPreferences() = preferences
    override fun save(preferences: TvPreferences) { this.preferences = preferences }
    override var access = AccessStatus.ACTIVE
    override var explanationAccepted = false
    override fun clearDemo() { access = AccessStatus.ACTIVE; explanationAccepted = false }
}

/** Uses the actual controller and shared asynchronous engine, without an Android runtime. */
object TvChecks {
    suspend fun runAll(): Int {
        var count = 0
        fun expect(value: Boolean, message: String) { check(value) { message }; count++ }
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        val engine = DemoVpnEngine(scope, connectDelayMillis = 30)
        val store = MemoryStore()
        val session = TvSession(engine, store)
        suspend fun awaitStatus(status: ConnectionStatus) {
            withTimeout(2000) { session.connection.first { it.status == status } }
        }
        try {
            expect(session.ui.value.page == TvPage.WELCOME, "starts at welcome")
            session.requestConnection()
            expect(engine.state.value.status == ConnectionStatus.DISCONNECTED, "no connection without entering demo")
            session.open(TvPage.SETTINGS)
            expect(session.ui.value.page == TvPage.WELCOME, "private routes blocked before demo")
            session.open(TvPage.PAIRING)
            expect(!session.ui.value.inDemo, "pairing does not invent authentication")
            session.back()
            expect(session.ui.value.page == TvPage.WELCOME, "pairing returns to welcome before entry")
            session.enterDemo()
            expect(session.ui.value.page == TvPage.HOME, "demo opens home")
            session.open(TvPage.ROUTER)
            expect(session.ui.value.page == TvPage.ROUTER, "router help is reachable inside demo")
            session.back()
            expect(session.ui.value.page == TvPage.HOME && engine.state.value.status == ConnectionStatus.DISCONNECTED, "router help Back returns home without connecting")
            session.requestConnection()
            expect(session.ui.value.dialog == TvDialog.CONNECTION_EXPLANATION, "first start requires explanation")
            expect(engine.state.value.status == ConnectionStatus.DISCONNECTED, "dialog does not silently connect")
            session.open(TvPage.SETTINGS)
            session.selectServer("fr")
            expect(session.ui.value.page == TvPage.HOME && session.ui.value.preferences.selectedServerId == "nl", "modal blocks background actions")
            session.back()
            expect(session.ui.value.dialog == TvDialog.NONE && !store.explanationAccepted, "back cancels explanation without accepting")
            session.acceptExplanation()
            expect(engine.state.value.status == ConnectionStatus.DISCONNECTED, "stale confirm is ignored")
            session.requestConnection()
            session.acceptExplanation()
            expect(store.explanationAccepted, "explanation persists after affirmative action")
            expect(engine.state.value.status == ConnectionStatus.CONNECTING, "affirmative start begins asynchronously")
            session.requestConnection()
            delay(80)
            expect(engine.state.value.status == ConnectionStatus.DISCONNECTED, "cancel prevents late connection completion")
            session.requestConnection()
            awaitStatus(ConnectionStatus.DEMO_CONNECTED)
            session.enterDemo()
            expect(engine.state.value.status == ConnectionStatus.DEMO_CONNECTED, "duplicate entry cannot toggle connection")
            session.open(TvPage.WELCOME)
            expect(session.ui.value.page == TvPage.HOME, "welcome cannot hide active local session")
            session.open(TvPage.LOCATIONS)
            session.selectServer("de")
            expect(session.ui.value.page == TvPage.HOME && store.preferences.selectedServerId == "de", "country selection persists and returns home")
            expect(engine.state.value.status == ConnectionStatus.DISCONNECTED, "country switch disconnects")
            session.selectServer("unknown")
            expect(store.preferences.selectedServerId == "de", "unknown country ignored")
            session.requestConnection()
            session.setAccess(AccessStatus.EXPIRED)
            delay(80)
            expect(engine.state.value.status == ConnectionStatus.DISCONNECTED, "access revoked during connect prevents late completion")
            session.requestConnection()
            expect(session.ui.value.page == TvPage.ACCESS, "expired access routes to subscription")
            session.setAccess(AccessStatus.NONE)
            expect(store.access == AccessStatus.NONE, "no-plan state persists")
            session.setAccess(AccessStatus.ACTIVE)
            session.open(TvPage.HOME)
            session.setScenario(DemoScenario.CONNECTION_ERROR)
            session.requestConnection()
            awaitStatus(ConnectionStatus.ERROR)
            expect(engine.state.value.startedAtMillis == null, "error has no demo timer")
            session.setScenario(DemoScenario.OFFLINE)
            expect(engine.state.value.status == ConnectionStatus.DISCONNECTED, "scenario change clears prior state")
            session.requestConnection()
            expect(engine.state.value.status == ConnectionStatus.OFFLINE, "offline scenario is explicit")
            session.setScenario(DemoScenario.NORMAL)
            session.requestConnection()
            awaitStatus(ConnectionStatus.DEMO_CONNECTED)
            session.stopConnection()
            expect(engine.state.value.status == ConnectionStatus.DISCONNECTED, "background/exit lifecycle stops simulation")
            session.setTheme(ThemeMode.LIGHT)
            session.setLanguage(AppLanguage.EN)
            session.toggleConnectOnEntry()
            expect(store.preferences.theme == ThemeMode.LIGHT && store.preferences.language == AppLanguage.EN &&
                store.preferences.connectOnEntry, "device settings persist")
            session.open(TvPage.PROFILE)
            session.open(TvPage.PAIRING)
            session.back()
            expect(session.ui.value.page == TvPage.PROFILE, "pairing returns to profile inside demo")
            session.back()
            expect(session.ui.value.page == TvPage.HOME, "secondary page back returns home")
            session.back()
            expect(session.ui.value.dialog == TvDialog.EXIT, "home Back asks before exit")
            session.back()
            expect(session.ui.value.dialog == TvDialog.NONE, "second Back cancels exit")
            session.requestConnection()
            session.showDialog(TvDialog.LOGOUT)
            session.logout()
            delay(80)
            expect(engine.state.value.status == ConnectionStatus.DISCONNECTED, "logout cancels pending connection")
            expect(!session.ui.value.inDemo && session.ui.value.page == TvPage.WELCOME, "logout returns welcome")
            expect(!store.explanationAccepted && session.ui.value.scenario == DemoScenario.NORMAL, "logout clears demo consent and scenario")
            expect(session.ui.value.preferences == store.preferences && store.preferences.language == AppLanguage.EN, "logout retains device settings")
            session.enterDemo()
            expect(session.ui.value.dialog == TvDialog.CONNECTION_EXPLANATION, "auto start still requires renewed explanation after logout")
            session.acceptExplanation()
            awaitStatus(ConnectionStatus.DEMO_CONNECTED)
            session.stopConnection()
            val relaunched = TvSession(engine, store)
            expect(!relaunched.ui.value.inDemo && relaunched.ui.value.page == TvPage.WELCOME, "process restart never restores a session")
            expect(relaunched.connection.value.status == ConnectionStatus.DISCONNECTED, "process restart never claims connected")
            relaunched.enterDemo()
            awaitStatus(ConnectionStatus.DEMO_CONNECTED)
            expect(relaunched.connection.value.serverId == "de", "auto entry uses saved consent and country")
            relaunched.stopConnection()
            store.access = AccessStatus.EXPIRED
            val expired = TvSession(engine, store)
            expired.enterDemo()
            expect(expired.ui.value.page == TvPage.ACCESS && expired.connection.value.status == ConnectionStatus.DISCONNECTED,
                "auto start respects expired saved access")
            for (access in AccessStatus.entries) for (accepted in listOf(true, false)) for (inside in listOf(true, false)) {
                val state = TvUiState(inDemo = inside, access = access, explanationAccepted = accepted)
                expect(TvRules.canStart(state) == (inside && access == AccessStatus.ACTIVE && accepted), "start policy matrix")
                expect(!TvRules.canStart(state.copy(dialog = TvDialog.LOGOUT)), "modal blocks start policy")
            }
        } finally {
            engine.disconnect()
            scope.cancel()
        }
        return count
    }
}

fun main() = runBlocking {
    println("PASS: ${TvChecks.runAll()} TV assertions (actual session + shared engine; no Android runtime)")
}
