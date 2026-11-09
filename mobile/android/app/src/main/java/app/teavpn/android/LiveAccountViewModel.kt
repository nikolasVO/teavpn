package app.teavpn.android

import android.app.Application
import android.os.Build
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import app.teavpn.android.data.*
import app.teavpn.android.vpn.PhoneVpnManager
import app.teavpn.android.vpn.PhoneVpnStatus
import app.teavpn.android.vpn.PhoneVpnLease
import app.teavpn.android.vpn.PhoneVpnLeaseFailure
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.*
import java.util.UUID

class LiveAccountViewModel(application: Application) : AndroidViewModel(application) {
    val router = RouterController(RouterApi(), RouterSessionStore(application), viewModelScope)
    private val identity = application.getSharedPreferences("native_installation_v1", Application.MODE_PRIVATE)
    private val installationId = identity.getString("id", null) ?: UUID.randomUUID().toString().also {
        check(identity.edit().putString("id", it).commit())
    }
    private val nativeApi = HttpNativeAccountApi(installationId, (Build.MANUFACTURER + " " + Build.MODEL).take(96).ifBlank { "Android" })
    val account = NativeAccountController(router, nativeApi, NativePendingStore(application), viewModelScope, selectionStore = NativeSelectionStore(application))
    val state = account.state
    val session = router.state
    val phone = PhoneVpnManager.state
    private val mutablePreparing = MutableStateFlow(false)
    val preparing = mutablePreparing.asStateFlow()
    private val mutablePhoneError = MutableStateFlow<String?>(null)
    val phoneError = mutablePhoneError.asStateFlow()
    private var connectJob: Job? = null
    private var connectionGeneration = 0
    init {
        viewModelScope.launch {
            session.map { Triple(it.email, it.initializing, it.sessionRevision) }.distinctUntilChanged().collect {
                if (it.first == null && (!it.second || it.third > 0)) disconnect()
            }
        }
        viewModelScope.launch {
            combine(session, phone, state.map { it.snapshot?.requiresSessionUpgrade }.distinctUntilChanged()) { auth, connection, upgrade ->
                Triple(auth.email, connection.status, upgrade)
            }.distinctUntilChanged().collectLatest { (email, status, upgrade) ->
                if (email != null && upgrade == false) while (true) {
                    try { account.heartbeat(status == PhoneVpnStatus.CONNECTED) }
                    catch (error: Exception) { if (error is CancellationException) throw error }
                    delay(30_000)
                }
            }
        }
    }
    fun connect() {
        if (mutablePreparing.value || session.value.email == null) return
        val epoch = session.value.sessionRevision
        val attempt = ++connectionGeneration
        mutablePreparing.value = true; mutablePhoneError.value = null
        connectJob = viewModelScope.launch {
            try {
                val lease = account.connectionConfig()
                ensureActive()
                if (epoch != session.value.sessionRevision || attempt != connectionGeneration) return@launch
                val expectedToken = router.authorized { NativeVpnLeaseRenewer.fingerprint(it) }
                val credentialStore = RouterSessionStore(getApplication())
                val renewer = NativeVpnLeaseRenewer(expectedToken, lease.country, lease.profileId, nativeApi, { credentialStore.readOnly()?.account })
                val provider: suspend () -> PhoneVpnLease = {
                    try {
                        val renewed = renewer.renew()
                        PhoneVpnLease(renewed.configJson, renewed.expiresAt, renewed.refreshAfterSeconds)
                    } catch (error: CancellationException) {
                        if (currentCoroutineContext().isActive) throw PhoneVpnLeaseFailure("session_changed", true) else throw error
                    } catch (error: RouterApiException) {
                        throw PhoneVpnLeaseFailure(error.code.lowercase(), error.code in setOf("UNAUTHORIZED", "FORBIDDEN", "SESSION_CHANGED"))
                    }
                }
                PhoneVpnManager.start(getApplication(), lease.configJson, lease.expiresAt, provider)
            } catch (error: Exception) {
                if (error is CancellationException) throw error
                if (epoch == session.value.sessionRevision && attempt == connectionGeneration) mutablePhoneError.value = (error as? RouterApiException)?.code ?: "NETWORK_ERROR"
            } finally { if (attempt == connectionGeneration) mutablePreparing.value = false }
        }
    }
    fun disconnect() {
        reconnectJob?.cancel(); reconnectJob = null
        ++connectionGeneration; connectJob?.cancel(); connectJob = null
        mutablePreparing.value = false
        PhoneVpnManager.stop(getApplication())
    }
    private var reconnectJob: Job? = null
    fun selectCountry(country: String) {
        if (country == state.value.selectedCountry || state.value.snapshot?.servers?.none { it.countryCode == country && it.available } != false) return
        val shouldReconnect = phone.value.status in setOf(PhoneVpnStatus.CONNECTED, PhoneVpnStatus.CONNECTING) || mutablePreparing.value
        disconnect()
        account.selectCountry(country)
        if (shouldReconnect) {
            val epoch = session.value.sessionRevision
            reconnectJob = viewModelScope.launch {
                phone.first { it.status != PhoneVpnStatus.DISCONNECTING }
                if (session.value.sessionRevision == epoch && session.value.email != null) connect()
            }
        }
    }
    fun selectProfile(id: String) { disconnect(); account.selectProfile(id) }
    fun logout() { disconnect(); account.logout() }
    override fun onCleared() { connectJob?.cancel(); super.onCleared() }
}
