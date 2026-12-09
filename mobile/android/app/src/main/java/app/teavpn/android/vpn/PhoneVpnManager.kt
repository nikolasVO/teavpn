package app.teavpn.android.vpn

import android.content.Context
import android.content.Intent
import android.net.VpnService
import android.os.SystemClock
import androidx.core.content.ContextCompat
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.util.concurrent.atomic.AtomicLong
import java.util.concurrent.atomic.AtomicReference

enum class PhoneVpnStatus { DISCONNECTED, CONNECTING, CONNECTED, DISCONNECTING, ERROR }

data class PhoneVpnState(
    val status: PhoneVpnStatus = PhoneVpnStatus.DISCONNECTED,
    val errorCode: String? = null,
    /** Monotonic Android elapsedRealtime, not a wall-clock timestamp. */
    val startedAtMillis: Long? = null,
    val strictMode: Boolean = false,
    val systemLockdown: Boolean = false,
    val appliedPolicyVersion: Long? = null,
    val receivedPolicyVersion: Long? = null,
    val oldConnectionsResetAtMillis: Long? = null,
    val policyApplicationStatus: String? = null,
    val routingScope: String? = null,
    val directFallbackActive: Boolean = false,
) {
    /** Keep the last verified policy visible while its native worker is unavailable. */
    internal fun withFailure(code: String, strictEnrolled: Boolean = strictMode,
                             lockdown: Boolean = systemLockdown,
                             receivedVersion: Long? = receivedPolicyVersion): PhoneVpnState = copy(
        status = PhoneVpnStatus.ERROR, errorCode = code, startedAtMillis = null,
        directFallbackActive = false,
        strictMode = strictEnrolled, systemLockdown = lockdown,
        receivedPolicyVersion = receivedVersion,
        policyApplicationStatus = when {
            !strictEnrolled -> null
            code == "pinned_lockdown_required" -> "protection_required"
            code == "pinned_policy_rejected" -> "rejected"
            receivedVersion != null || appliedPolicyVersion != null -> "verified_not_applied"
            else -> "rejected"
        })
}

/** Short-lived, authenticated native configuration; held only in this process. */
data class PhoneVpnLease(val configJson: String, val expiresAt: String, val refreshAfterSeconds: Int = 300)

class PhoneVpnLeaseFailure(val code: String, val terminal: Boolean = false) : Exception()

/** Memory-only handoff. Credentials never enter Intents, preferences, saved state or logcat. */
object PhoneVpnManager {
    internal data class StartRequest(val id: Long, val config: String, val leaseProvider: (suspend () -> PhoneVpnLease)?)
    private data class Lease(val id: Long, val configHash: String, val deadline: Long)
    private val generation = AtomicLong()
    private val pending = AtomicReference<StartRequest?>()
    private val lease = AtomicReference<Lease?>()
    private val mutableState = MutableStateFlow(PhoneVpnState())
    val state: StateFlow<PhoneVpnState> = mutableState.asStateFlow()

    fun permissionIntent(context: Context): Intent? = VpnService.prepare(context)

    @Synchronized
    fun start(context: Context, configJson: String, expiresAt: String? = null,
              leaseProvider: (suspend () -> PhoneVpnLease)? = null): Long? {
        if (permissionIntent(context) != null) {
            failStart(context, "permission_required")
            return null
        }
        val configHash = try { fingerprint(configJson) } catch (_: Exception) {
            failStart(context, "invalid_config")
            return null
        }
        val deadline = try { PhoneVpnLeaseClock.deadline(expiresAt, System.currentTimeMillis(), SystemClock.elapsedRealtime()) }
        catch (_: Exception) {
            failStart(context, "access_expired")
            return null
        }
        val id = generation.incrementAndGet()
        pending.set(StartRequest(id, configJson, leaseProvider))
        lease.set(Lease(id, configHash, deadline))
        mutableState.value = mutableState.value.copy(status = PhoneVpnStatus.CONNECTING,
            errorCode = null, startedAtMillis = null,
            policyApplicationStatus = if (mutableState.value.strictMode) "verified_not_applied" else null)
        try {
            ContextCompat.startForegroundService(context, Intent(context, TeaVpnService::class.java)
                .setAction(TeaVpnService.ACTION_START).putExtra(TeaVpnService.EXTRA_GENERATION, id))
        } catch (_: Exception) {
            pending.set(null)
            lease.set(null)
            // An unsuccessful service handoff must not leave the previous
            // generation's native core running without its expiry watchdog.
            if (!TeaVpnService.blockManagedTraffic("service_start_failed")) {
                TeaVpnService.disconnect()
                runCatching { context.stopService(Intent(context, TeaVpnService::class.java)) }
            }
            updateFailure(id, "service_start_failed")
            return null
        }
        return id
    }

    @Synchronized
    fun stop(context: Context) {
        generation.incrementAndGet()
        pending.set(null)
        lease.set(null)
        val hadService = mutableState.value.status in setOf(PhoneVpnStatus.CONNECTED, PhoneVpnStatus.CONNECTING, PhoneVpnStatus.DISCONNECTING)
        mutableState.value = PhoneVpnState(if(hadService) PhoneVpnStatus.DISCONNECTING else PhoneVpnStatus.DISCONNECTED)
        TeaVpnService.disconnect()
        if (!context.stopService(Intent(context, TeaVpnService::class.java))) mutableState.value = PhoneVpnState()
    }

    /** A renewed lease can extend only the same native transport and service generation. */
    @Synchronized
    fun renewLease(generation: Long, configJson: String, expiresAt: String): Boolean {
        if (!isCurrent(generation)) return false
        val previous = lease.get() ?: return false
        if (previous.id != generation || previous.deadline <= SystemClock.elapsedRealtime()) return false
        val renewedHash = runCatching { fingerprint(configJson) }.getOrNull() ?: return false
        if (renewedHash != previous.configHash) return false
        val deadline = runCatching {
            PhoneVpnLeaseClock.deadline(expiresAt, System.currentTimeMillis(), SystemClock.elapsedRealtime())
        }.getOrNull() ?: return false
        lease.set(previous.copy(deadline = deadline))
        return true
    }

    internal fun leaseExpired(id: Long): Boolean {
        val current = lease.get()
        return current == null || current.id != id || current.deadline <= SystemClock.elapsedRealtime()
    }

    private fun fingerprint(config: String): String = PhoneVpnConfig.fingerprint(config)

    private fun failStart(context: Context, code: String) {
        if (TeaVpnService.blockManagedTraffic(code)) {
            pending.set(null)
            lease.set(null)
            mutableState.value = mutableState.value.withFailure(code)
            return
        }
        generation.incrementAndGet()
        pending.set(null)
        lease.set(null)
        TeaVpnService.disconnect()
        runCatching { context.stopService(Intent(context, TeaVpnService::class.java)) }
        mutableState.value = mutableState.value.withFailure(code)
    }

    internal fun take(id: Long): StartRequest? {
        val value = pending.get() ?: return null
        if (value.id != id || !isCurrent(id)) return null
        return if (pending.compareAndSet(value, null)) value else null
    }

    internal fun isCurrent(id: Long) = generation.get() == id

    @Synchronized
    internal fun update(id: Long, state: PhoneVpnState) {
        if (isCurrent(id)) mutableState.value = state
    }

    @Synchronized
    internal fun updateFailure(id: Long, code: String, strictEnrolled: Boolean = mutableState.value.strictMode,
                               lockdown: Boolean = mutableState.value.systemLockdown,
                               receivedVersion: Long? = mutableState.value.receivedPolicyVersion) {
        if (isCurrent(id)) mutableState.value = mutableState.value.withFailure(code, strictEnrolled, lockdown, receivedVersion)
    }

    @Synchronized
    internal fun revoked(id: Long) {
        if (!isCurrent(id)) return
        generation.incrementAndGet()
        pending.set(null)
        lease.set(null)
        mutableState.value = mutableState.value.withFailure("permission_revoked", lockdown = false)
    }

    @Synchronized
    internal fun serviceStopped(id: Long) {
        if ((isCurrent(id) && mutableState.value.status != PhoneVpnStatus.ERROR) ||
            (mutableState.value.status == PhoneVpnStatus.DISCONNECTING && lease.get() == null && pending.get() == null)) {
            mutableState.value = if (mutableState.value.strictMode) mutableState.value.withFailure("core_stopped") else PhoneVpnState()
        }
    }
}
