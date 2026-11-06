package app.teavpn.android

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import app.teavpn.android.data.PreferencesStore
import app.teavpn.android.data.OfflineDemoStore
import app.teavpn.core.*
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.*
import kotlinx.coroutines.launch

class TeaViewModel(
    application: Application,
    private val preferences: PreferencesStore,
    private val demo: OfflineDemoStore
) : AndroidViewModel(application) {
    constructor(application: Application) : this(application, PreferencesStore(application), OfflineDemoStore(application))
    val settings = preferences.state
    private val mutableDemoMode = MutableStateFlow(false)
    val demoMode = mutableDemoMode.asStateFlow()
    var exampleExpiryMillis = demo.exampleExpiryMillis
        private set
    private var refreshJob: Job? = null
    private var refreshGeneration = 0L
    private val engine = DemoVpnEngine(viewModelScope)
    val connection = engine.state
    val accounts: AccountGateway = PlaceholderAccountGateway()
    private val mutableAccess = MutableStateFlow(demo.access)
    val access = mutableAccess.asStateFlow()
    private val mutableScenario = MutableStateFlow(DemoScenario.NORMAL)
    val scenario = mutableScenario.asStateFlow()
    private val mutableDevices = MutableStateFlow(if (demo.otherDevicesRemoved) DemoData.devices.filter { it.current } else DemoData.devices)
    val devices = mutableDevices.asStateFlow()
    private val mutableElapsed = MutableStateFlow(0L)
    val elapsed = mutableElapsed.asStateFlow()
    private val mutableRefreshing = MutableStateFlow(false)
    val refreshing = mutableRefreshing.asStateFlow()
    var demoPermissionAccepted = demo.explanationAccepted
        private set

    init {
        viewModelScope.launch {
            connection.collectLatest { state ->
                mutableElapsed.value = 0
                if (state.status == ConnectionStatus.DEMO_CONNECTED) {
                    val start = state.startedAtMillis ?: return@collectLatest
                    while (true) {
                        mutableElapsed.value = ((System.nanoTime() / 1_000_000 - start) / 1000).coerceAtLeast(0)
                        delay(1000)
                    }
                }
            }
        }
    }
    fun updateSettings(block: (UserSettings) -> UserSettings) {
        val previous = settings.value
        preferences.update(block)
        if (previous.autoServer != settings.value.autoServer || previous.selectedServerId != settings.value.selectedServerId) {
            engine.disconnect()
        }
    }
    fun resetSettings() { engine.disconnect(); preferences.reset() }
    fun selectServer(id: String?) {
        if (id != null && DemoData.servers.none { it.id == id }) return
        engine.disconnect()
        preferences.update { it.copy(autoServer = id == null, selectedServerId = id ?: "nl") }
    }
    fun connect() {
        if (access.value != AccessStatus.ACTIVE || !demoPermissionAccepted) return
        engine.connect(if (settings.value.autoServer) "nl" else settings.value.selectedServerId, scenario.value)
    }
    fun disconnect() = engine.disconnect()
    fun acceptDemoPermission() { demoPermissionAccepted = true; demo.explanationAccepted = true; connect() }
    fun enterDemo() {
        mutableDemoMode.value = true
        if (settings.value.connectOnLaunch && demoPermissionAccepted) connect()
    }
    fun logout() {
        mutableDemoMode.value = false
        engine.disconnect()
        refreshGeneration++
        refreshJob?.cancel()
        refreshJob = null
        mutableRefreshing.value = false
        mutableElapsed.value = 0
        demo.reset()
        exampleExpiryMillis = demo.exampleExpiryMillis
        demoPermissionAccepted = false
        mutableAccess.value = AccessStatus.ACTIVE
        mutableScenario.value = DemoScenario.NORMAL
        mutableDevices.value = DemoData.devices
    }
    fun setAccess(status: AccessStatus) { engine.disconnect(); mutableAccess.value = status; demo.access = status }
    fun setScenario(value: DemoScenario) { engine.disconnect(); mutableScenario.value = value }
    fun revokeOtherDevices() { mutableDevices.value = mutableDevices.value.filter { it.current }; demo.otherDevicesRemoved = true }
    fun refreshServers() {
        if (mutableRefreshing.value) return
        mutableRefreshing.value = true
        val generation = ++refreshGeneration
        refreshJob = viewModelScope.launch {
            try { delay(650) } finally {
                if (generation == refreshGeneration) mutableRefreshing.value = false
            }
        }
    }
    override fun onCleared() { engine.disconnect(); super.onCleared() }
}
