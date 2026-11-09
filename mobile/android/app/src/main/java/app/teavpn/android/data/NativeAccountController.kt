package app.teavpn.android.data

import kotlinx.coroutines.*
import kotlinx.coroutines.flow.*
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.time.Instant

data class NativeUiState(
    val snapshot: NativeSnapshot? = null, val loading: Boolean = false, val issue: String? = null,
    val selectedCountry: String? = null, val selectedProfile: String? = null,
    val signingIn: Boolean = false, val telegramPending: Boolean = false, val browserUrl: String? = null, val userCode: String? = null,
    val loginProvider: NativeLoginProvider = NativeLoginProvider.TELEGRAM, val googleAvailable: Boolean = false, val providersLoaded: Boolean = false
)
class NativeAccountController(
    val session: RouterController,
    private val api: NativeAccountApi,
    private val pendingStore: NativeLoginPersistence,
    private val scope: CoroutineScope,
    private val storageDispatcher: CoroutineDispatcher = Dispatchers.IO,
    private val selectionStore: NativeSelectionPersistence? = null,
    private val pollDelayMillis: (Int) -> Long = { it * 1000L }
) {
    private val mutable = MutableStateFlow(NativeUiState())
    val state = mutable.asStateFlow()
    private var loadJob: Job? = null
    private var authJob: Job? = null
    private var pendingClear: Deferred<Unit>? = null
    private var authGeneration = 0
    private var pending: NativePendingTelegram? = null
    private val storageLock = Mutex()
    init {
        refreshProviders()
        scope.launch {
            session.state.map { it.sessionRevision to it.email }.distinctUntilChanged().collect { (_, email) ->
                loadJob?.cancel()
                mutable.value = state.value.copy(snapshot = null, loading = false, selectedCountry = null, selectedProfile = null)
                if (email != null) {
                    val saved = selectionStore?.read(email)
                    mutable.value = state.value.copy(selectedCountry = saved?.first, selectedProfile = saved?.second)
                    cancelTelegram(); refresh()
                }
            }
        }
        authJob = scope.launch {
            val epoch = authGeneration
            try {
                session.state.first { !it.initializing }
                val saved = withContext(storageDispatcher) { storageLock.withLock { pendingStore.load() } }
                checkAuth(epoch)
                if (saved != null && session.state.value.email == null) {
                    pending = saved; mutable.value = state.value.copy(telegramPending = true, userCode = saved.userCode, loginProvider = saved.provider)
                    pollTelegram(epoch, saved)
                }
            } catch (error: Exception) { authError(error, epoch) }
        }
    }
    fun refreshProviders() {
        scope.launch {
            val available = try { api.providers().google } catch (error: Exception) {
                if (error is CancellationException) throw error
                false
            }
            mutable.value = state.value.copy(googleAvailable = available, providersLoaded = true)
        }
    }
    fun refresh() {
        if (session.state.value.email == null || state.value.loading) return
        val epoch = session.state.value.sessionRevision
        mutable.value = state.value.copy(loading = true, issue = null)
        loadJob = scope.launch {
            try {
                val snapshot = session.authorized { api.snapshot(it) }
                checkSession(epoch)
                mutable.value = reconcile(snapshot, state.value)
            } catch (error: Exception) { if (error is CancellationException) throw error; if (epoch == session.state.value.sessionRevision) mutable.value = state.value.copy(issue = code(error)) }
            finally { if (epoch == session.state.value.sessionRevision) mutable.value = state.value.copy(loading = false) }
        }
    }
    fun login(email: String, password: String) {
        if (state.value.signingIn || session.state.value.initializing) return
        cancelTelegram()
        val clearing = pendingClear
        val epoch = ++authGeneration
        mutable.value = state.value.copy(signingIn = true, issue = null)
        authJob = scope.launch {
            try {
                clearing?.await(); checkAuth(epoch)
                val login = api.login(email, password)
                checkAuth(epoch)
                session.adoptAccount(login.account)
            } catch (error: Exception) { authError(error, epoch) }
            finally { if (epoch == authGeneration) mutable.value = state.value.copy(signingIn = false) }
        }
    }
    fun startTelegram() = startProvider(NativeLoginProvider.TELEGRAM)
    fun startGoogle() { if (state.value.googleAvailable) startProvider(NativeLoginProvider.GOOGLE) }
    private fun startProvider(provider: NativeLoginProvider) {
        if (state.value.signingIn || session.state.value.initializing || session.state.value.email != null) return
        cancelTelegram()
        val clearing = pendingClear
        val epoch = ++authGeneration
        mutable.value = state.value.copy(signingIn = true, issue = null, loginProvider = provider)
        authJob = scope.launch {
            try {
                clearing?.await(); checkAuth(epoch)
                val verifier = NativePkce.verifier()
                val next = if (provider == NativeLoginProvider.GOOGLE) api.startGoogle(verifier) else api.startTelegram(verifier)
                require(next.provider == provider)
                checkAuth(epoch)
                withContext(storageDispatcher) { storageLock.withLock { checkAuth(epoch); pendingStore.save(next) } }
                checkAuth(epoch)
                pending = next
                mutable.value = state.value.copy(telegramPending = true, browserUrl = if (provider == NativeLoginProvider.TELEGRAM) next.verificationUrl else null, userCode = next.userCode, signingIn = false)
                pollTelegram(epoch, next)
            } catch (error: Exception) { authError(error, epoch) }
            finally { if (epoch == authGeneration) mutable.value = state.value.copy(signingIn = false) }
        }
    }
    fun reopenTelegram() { pending?.let { mutable.value = state.value.copy(browserUrl = it.verificationUrl); resumeTelegram() } }
    fun resumeTelegram() {
        val value = pending ?: return
        if (authJob?.isActive == true) return
        val epoch = authGeneration
        mutable.value = state.value.copy(issue = null)
        authJob = scope.launch { try { pollTelegram(epoch, value) } catch (error: Exception) { authError(error, epoch) } }
    }
    fun browserConsumed(opened: Boolean) { mutable.value = state.value.copy(browserUrl = null, issue = if (opened) state.value.issue else "BROWSER_UNAVAILABLE") }
    fun cancelTelegram() {
        ++authGeneration; authJob?.cancel(); authJob = null; pending = null
        mutable.value = state.value.copy(signingIn = false, telegramPending = false, browserUrl = null, userCode = null)
        pendingClear = scope.async(NonCancellable + storageDispatcher) { storageLock.withLock { pendingStore.clear() } }
    }
    fun logout(revokeRemote: Boolean = true) {
        val device = state.value.snapshot?.devices?.firstOrNull { it.current && it.canRevoke }
        cancelTelegram(); loadJob?.cancel(); mutable.value = NativeUiState(googleAvailable = state.value.googleAvailable, providersLoaded = state.value.providersLoaded)
        if (revokeRemote) session.logout(revoke = { token ->
            // A fast logout or failed initial account load must still revoke the captured old app session.
            val current = device ?: api.snapshot(token).devices.firstOrNull { it.current && it.canRevoke }
            if (current != null) api.revoke(token, current.id)
        }) else session.logout()
    }
    fun selectCountry(code: String) {
        if (state.value.snapshot?.servers?.any { it.countryCode == code && it.available } == true) {
            mutable.value = state.value.copy(selectedCountry = code)
            persistSelection()
        }
    }
    fun selectProfile(id: String) {
        if (state.value.snapshot?.profiles?.any { it.id == id && it.status == "active" } == true) {
            mutable.value = state.value.copy(selectedProfile = id)
            persistSelection()
        }
    }
    private fun persistSelection() {
        session.state.value.email?.let { selectionStore?.write(it, state.value.selectedCountry, state.value.selectedProfile) }
    }
    fun revoke(id: String) {
        val device = state.value.snapshot?.devices?.firstOrNull { it.id == id && it.canRevoke } ?: return
        val epoch = session.state.value.sessionRevision
        if (state.value.loading) return
        mutable.value = state.value.copy(loading = true, issue = null)
        loadJob = scope.launch {
            try {
                session.authorized { api.revoke(it, id) }; checkSession(epoch)
                if (device.current) logout(revokeRemote = false) else { mutable.value = state.value.copy(loading = false); refresh() }
            } catch (error: Exception) { if (error is CancellationException) throw error; if (epoch == session.state.value.sessionRevision) mutable.value = state.value.copy(issue = code(error)) }
            finally { if (epoch == session.state.value.sessionRevision) mutable.value = state.value.copy(loading = false) }
        }
    }
    suspend fun connectionConfig(): NativeVpnLease {
        val country = state.value.selectedCountry ?: throw RouterApiException("NO_SERVER")
        if (state.value.snapshot?.requiresSessionUpgrade == true) throw RouterApiException("SESSION_UPGRADE_REQUIRED")
        return session.authorized { api.config(it, country, state.value.selectedProfile) }
    }
    suspend fun heartbeat(connected: Boolean) {
        if (state.value.snapshot?.requiresSessionUpgrade == true) return
        session.authorized { api.heartbeat(it, connected) }
    }
    private suspend fun pollTelegram(epoch: Int, value: NativePendingTelegram) {
        var interval = value.intervalSeconds.coerceIn(3, 15)
        val expiry = Instant.parse(value.expiresAt)
        val finished = withTimeoutOrNull(300_000) {
            while (Instant.now().isBefore(expiry)) {
                delay(pollDelayMillis(interval)); checkAuth(epoch)
                try {
                    when (val result = if (value.provider == NativeLoginProvider.GOOGLE) api.pollGoogle(value) else api.pollTelegram(value)) {
                        is NativeTelegramPoll.Pending -> interval = result.intervalSeconds
                        is NativeTelegramPoll.Approved -> {
                            checkAuth(epoch)
                            session.adoptAccount(result.login.account)
                            return@withTimeoutOrNull true
                        }
                    }
                } catch (error: RouterApiException) {
                    if (error.code != "RATE_LIMITED") throw error
                    interval = minOf(15, interval + 3)
                }
            }
            false
        } ?: false
        checkAuth(epoch)
        if (!finished) throw RouterApiException("AUTH_EXPIRED")
    }
    private suspend fun checkAuth(epoch: Int) { currentCoroutineContext().ensureActive(); if (epoch != authGeneration) throw CancellationException("Stale sign-in") }
    private suspend fun checkSession(epoch: Int) { currentCoroutineContext().ensureActive(); if (epoch != session.state.value.sessionRevision) throw CancellationException("Stale account") }
    private fun authError(error: Exception, epoch: Int) {
        if (error is CancellationException) throw error
        if (epoch != authGeneration) return
        val errorCode = code(error)
        if (errorCode == "AUTH_EXPIRED") cancelTelegram()
        mutable.value = state.value.copy(issue = errorCode, signingIn = false)
    }
    private fun code(error: Exception) = (error as? RouterApiException)?.code ?: "NETWORK_ERROR"
    private fun reconcile(snapshot: NativeSnapshot, previous: NativeUiState): NativeUiState {
        var country: String? = null
        var profile: String? = null
        for (server in snapshot.servers) if (server.available) {
            if (country == null || server.countryCode == previous.selectedCountry) country = server.countryCode
            if (server.countryCode == previous.selectedCountry) break
        }
        for (value in snapshot.profiles) if (value.status == "active") {
            if (profile == null || value.id == previous.selectedProfile) profile = value.id
            if (value.id == previous.selectedProfile) break
        }
        return previous.copy(snapshot = snapshot, selectedCountry = country, selectedProfile = profile)
    }
}
