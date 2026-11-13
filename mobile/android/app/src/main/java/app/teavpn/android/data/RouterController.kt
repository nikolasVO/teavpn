package app.teavpn.android.data

import kotlinx.coroutines.*
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.UUID
import kotlin.coroutines.ContinuationInterceptor

data class RouterUiState(
    val sessionRevision: Int = 0,
    val initializing: Boolean = true, val email: String? = null, val routers: List<AccountRouter> = emptyList(),
    val selectedId: String? = null, val busy: Boolean = false, val pending: PendingRouterCommand? = null,
    val commandStatus: String? = null, val message: String? = null
) {
    val selected: AccountRouter? get() = routers.firstOrNull { it.id == selectedId }
    val canChange: Boolean get() = !busy && pending == null && selected?.online == true &&
        selected?.managementAvailable == true && selected?.observedAt != null
}

/** Account generation and a serialized journal fence network completions across logout/login/process restarts. */
class RouterController(
    private val api: RouterAccountApi,
    private val store: RouterSessionPersistence,
    private val scope: CoroutineScope,
    private val storageDispatcher: CoroutineDispatcher = Dispatchers.IO,
    private val pollDelayMs: Long = 2500,
    private val pollTimeoutMs: Long = 150_000
) {
    private var account: RouterAccount? = null
    private val mutable = MutableStateFlow(RouterUiState())
    val state: StateFlow<RouterUiState> = mutable
    private var operation: Job? = null
    @Volatile private var generation = 0
    private val storageLock = Mutex()
    private val stateDispatcher = scope.coroutineContext[ContinuationInterceptor] as? CoroutineDispatcher ?: Dispatchers.Default

    init {
        val epoch = generation
        operation = scope.launch {
            try {
                val saved = withContext(storageDispatcher) { storageLock.withLock { store.load() } }
                checkCurrent(epoch)
                account = saved?.account
                mutable.value = RouterUiState(initializing = false, email = saved?.account?.email,
                    pending = saved?.pending, selectedId = saved?.pending?.routerId, sessionRevision = epoch)
                if (saved != null) refresh()
            } catch (error: Exception) {
                if (error is CancellationException) throw error
                if (epoch == generation) mutable.value = RouterUiState(initializing = false, message = "SESSION_STORAGE_FAILED")
            }
        }
    }
    fun login(email: String, password: String) {
        if (state.value.busy || state.value.initializing || email.isBlank() || password.isEmpty()) return
        val epoch = ++generation
        operation?.cancel()
        mutable.value = state.value.copy(busy = true, message = null)
        operation = scope.launch {
            try {
                val result = api.login(email, password)
                checkCurrent(epoch)
                save(epoch, result)
                account = result
                mutable.value = RouterUiState(initializing = false, email = result.email, busy = true, sessionRevision = epoch)
                loadRouters(epoch, result.token)
            } catch (error: Exception) { handle(error, epoch) }
            finally { finish(epoch) }
        }
    }
    fun logout(message: String? = null, revoke: (suspend (String) -> Unit)? = null) {
        val previousToken = account?.token
        val epoch = ++generation
        operation?.cancel()
        account = null
        mutable.value = RouterUiState(initializing = true, message = message, sessionRevision = epoch)
        // This is deliberately separate from cancellable network operations. A fast new login cannot cancel clearing.
        scope.launch(NonCancellable) {
            var cleared = true
            try {
                withContext(storageDispatcher) { storageLock.withLock { store.clear() } }
            } catch (_: Exception) { cleared = false }
            if (epoch == generation) mutable.value = RouterUiState(initializing = false,
                message = if (cleared) message else "SESSION_STORAGE_FAILED", sessionRevision = epoch)
        }
        if (previousToken != null && revoke != null) scope.launch(NonCancellable) {
            // The captured old session only revokes its own old device; late cleanup never mutates new UI/auth state.
            try { withTimeoutOrNull(5_000) { revoke(previousToken) } } catch (_: Exception) { }
        }
    }
    /** A verified Telegram exchange enters the same encrypted account session as email and router controls. */
    fun adoptAccount(verified: RouterAccount) {
        if (state.value.initializing || state.value.busy) return
        require(verified.token.length in 16..16384 && verified.token.none { it.isWhitespace() || it.code < 32 })
        val epoch = ++generation
        operation?.cancel()
        mutable.value = state.value.copy(busy = true, message = null, sessionRevision = epoch)
        operation = scope.launch {
            try {
                save(epoch, verified)
                account = verified
                mutable.value = RouterUiState(initializing = false, email = verified.email, busy = true, sessionRevision = epoch)
                loadRouters(epoch, verified.token)
            } catch (error: Exception) { handle(error, epoch) }
            finally { finish(epoch) }
        }
    }
    /** Bearer credentials never enter UI state or intent URLs. Late account responses are discarded on logout. */
    suspend fun <T> authorized(block: suspend (String) -> T): T {
        val current = account ?: throw RouterApiException("UNAUTHORIZED")
        val epoch = generation
        checkCurrent(epoch)
        try {
            val result = block(current.token)
            checkCurrent(epoch)
            return result
        } catch (error: RouterApiException) {
            if (error.code == "UNAUTHORIZED") withContext(stateDispatcher) { handle(error, epoch) }
            throw error
        }
    }
    fun select(id: String) {
        if (state.value.busy || state.value.pending != null) return
        if (state.value.routers.any { it.id == id }) mutable.value = state.value.copy(selectedId = id, message = null, commandStatus = null)
    }
    fun refresh() {
        val current = account ?: return
        if (state.value.busy || state.value.initializing) return
        val epoch = generation
        mutable.value = state.value.copy(busy = true, message = null)
        operation = scope.launch {
            try {
                loadRouters(epoch, current.token)
                state.value.pending?.let { executeAndPoll(epoch, current, it) }
            } catch (error: Exception) { handle(error, epoch) }
            finally { finish(epoch) }
        }
    }
    fun change(action: String, domain: String? = null) {
        val current = account ?: return
        if (!state.value.canChange || action !in setOf("vpn_enable", "vpn_disable", "bypass_add", "bypass_remove", "lan_vpn_enable", "lan_vpn_disable")) return
        val router = state.value.selected ?: return
        if (action.startsWith("lan_vpn_") && (!router.canSetLanVpn || router.networks?.lanVpn == null)) return
        val normalized = try {
            if (action.startsWith("bypass_")) RouterDomain.normalize(requireNotNull(domain)) else null
        } catch (_: Exception) { mutable.value = state.value.copy(message = "DOMAIN_INVALID"); return }
        val pending = PendingRouterCommand(router.id, action, normalized, UUID.randomUUID().toString())
        val epoch = generation
        mutable.value = state.value.copy(busy = true, pending = pending, message = null, commandStatus = "queued")
        operation = scope.launch {
            try {
                executeAndPoll(epoch, current, pending)
            } catch (error: Exception) { handle(error, epoch) }
            finally { finish(epoch) }
        }
    }
    fun changeCountry(country: String) {
        val current = account ?: return
        val router = state.value.selected ?: return
        if (!state.value.canChange || !router.canSetCountry || country == router.country ||
            !country.matches(Regex("[A-Z]{2}")) || router.countries.none { it.id == country }) return
        val pending = PendingRouterCommand(router.id, "set_country", null, UUID.randomUUID().toString(), country = country)
        val epoch = generation
        mutable.value = state.value.copy(busy = true, pending = pending, message = null, commandStatus = "queued")
        operation = scope.launch {
            try { executeAndPoll(epoch, current, pending) }
            catch (error: Exception) { handle(error, epoch) }
            finally { finish(epoch) }
        }
    }
    fun acknowledgeUnknown() {
        if (state.value.busy || state.value.commandStatus !in setOf("unknown", "expired", "cancelled")) return
        val current = account ?: return
        val epoch = generation
        mutable.value = state.value.copy(busy = true)
        operation = scope.launch {
            try {
                loadRouters(epoch, current.token)
                save(epoch, current)
                mutable.value = state.value.copy(pending = null, commandStatus = null, message = "OBSERVED_REFRESHED")
            } catch (error: Exception) { handle(error, epoch) }
            finally { finish(epoch) }
        }
    }
    private suspend fun save(epoch: Int, current: RouterAccount, pending: PendingRouterCommand? = null) {
        withContext(storageDispatcher) {
            storageLock.withLock {
                checkCurrent(epoch)
                store.save(current, pending)
            }
        }
        checkCurrent(epoch)
    }
    private suspend fun loadRouters(epoch: Int, token: String) {
        val routers = api.routers(token)
        checkCurrent(epoch)
        mutable.value = state.value.copy(routers = routers,
            selectedId = state.value.selectedId?.takeIf { id -> routers.any { it.id == id } } ?: routers.firstOrNull()?.id)
    }
    private suspend fun executeAndPoll(epoch: Int, current: RouterAccount, original: PendingRouterCommand) {
        var pending = original
        var command = try {
            if (pending.id == null) {
                // Also fence resumed POSTs: an earlier storage failure must never send an unjournaled write.
                save(epoch, current, pending)
                if (pending.action == "set_country") api.setCountry(current.token, pending.routerId, requireNotNull(pending.country), pending.key)
                else api.command(current.token, pending.routerId, pending.action, pending.domain, pending.key)
            }
            else api.commandStatus(current.token, pending.routerId, pending.id!!)
        } catch (error: RouterApiException) {
            checkCurrent(epoch)
            // Preserve 429 too: a replay after a lost acknowledgement may be rate-limited before idempotency lookup.
            // Definitive ownership/validation rejection can clear the intent; network/5xx failures stay journaled.
            if (pending.id == null && error.code in setOf("FORBIDDEN", "NOT_FOUND", "CONFLICT", "INVALID_REQUEST")) {
                save(epoch, current)
                mutable.value = state.value.copy(pending = null, commandStatus = null)
            }
            throw error
        }
        checkCurrent(epoch)
        pending = pending.copy(id = command.id)
        save(epoch, current, pending)
        mutable.value = state.value.copy(pending = pending, commandStatus = command.status)
        val finished = withTimeoutOrNull(pollTimeoutMs) {
            while (!command.terminal) {
                delay(pollDelayMs)
                command = api.commandStatus(current.token, pending.routerId, pending.id!!)
                checkCurrent(epoch)
                mutable.value = state.value.copy(commandStatus = command.status)
            }
            true
        } ?: false
        checkCurrent(epoch)
        if (!finished) {
            mutable.value = state.value.copy(message = "COMMAND_PENDING")
            return
        }
        loadRouters(epoch, current.token)
        val actual = state.value.routers.firstOrNull { it.id == pending.routerId }
        val observedChange = actual != null && actual.observedAt != null && when (pending.action) {
            "vpn_enable" -> actual.enabled
            "vpn_disable" -> !actual.enabled
            "set_country" -> actual.country == pending.country
            "lan_vpn_enable" -> actual.networks?.lanVpn == true
            "lan_vpn_disable" -> actual.networks?.lanVpn == false
            "bypass_add" -> pending.domain in actual.bypassDomains
            "bypass_remove" -> pending.domain !in actual.bypassDomains
            else -> false
        }
        if (command.status == "succeeded" && !observedChange) {
            mutable.value = state.value.copy(commandStatus = "unknown", message = "OUTCOME_UNKNOWN")
            return
        }
        if (command.status in setOf("succeeded", "failed")) {
            save(epoch, current)
            mutable.value = state.value.copy(pending = null,
                message = if (command.status == "succeeded") "COMMAND_SUCCEEDED" else "COMMAND_FAILED")
        } else mutable.value = state.value.copy(message = "OUTCOME_UNKNOWN")
    }
    private suspend fun checkCurrent(epoch: Int) {
        currentCoroutineContext().ensureActive()
        if (epoch != generation) throw CancellationException("Stale account operation")
    }
    private fun finish(epoch: Int) { if (epoch == generation) mutable.value = state.value.copy(busy = false) }
    private fun handle(error: Exception, epoch: Int) {
        if (error is CancellationException) throw error
        if (epoch != generation) return
        val code = (error as? RouterApiException)?.code ?: "NETWORK_ERROR"
        if (code == "UNAUTHORIZED" && account != null) {
            logout("SESSION_EXPIRED")
        } else mutable.value = state.value.copy(message = code)
    }
}
