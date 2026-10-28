package app.teavpn.core

import kotlinx.coroutines.*
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/** Replace with a real VpnService-backed engine after supplying a test configuration.
 *  DEMO_CONNECTED is deliberately NOT named CONNECTED/PROTECTED. */
interface VpnEngine {
    val state: StateFlow<ConnectionState>
    fun connect(serverId: String, scenario: DemoScenario = DemoScenario.NORMAL)
    fun disconnect()
}

/** No sockets, TUN interface, system VPN permission, foreground service or traffic interception. */
class DemoVpnEngine(
    private val scope: CoroutineScope,
    private val connectDelayMillis: Long = 1_200,
    private val now: () -> Long = { System.nanoTime() / 1_000_000 }
) : VpnEngine {
    private val mutableState = MutableStateFlow(ConnectionState())
    override val state = mutableState.asStateFlow()
    private var pending: Job? = null
    private var generation: Long = 0

    @Synchronized
    override fun connect(serverId: String, scenario: DemoScenario) {
        require(DemoData.servers.any { it.id == serverId }) { "Unknown demo server" }
        disconnect()
        if (scenario == DemoScenario.OFFLINE) {
            mutableState.value = ConnectionState(ConnectionStatus.OFFLINE, serverId)
            return
        }
        val ticket = ++generation
        mutableState.value = ConnectionState(ConnectionStatus.CONNECTING, serverId)
        pending = scope.launch {
            delay(connectDelayMillis)
            synchronized(this@DemoVpnEngine) {
                if (generation == ticket) {
                    mutableState.value = if (scenario == DemoScenario.CONNECTION_ERROR)
                        ConnectionState(ConnectionStatus.ERROR, serverId)
                    else ConnectionState(ConnectionStatus.DEMO_CONNECTED, serverId, now())
                }
            }
        }
    }

    @Synchronized
    override fun disconnect() {
        generation++
        pending?.cancel()
        pending = null
        mutableState.value = ConnectionState()
    }
}
