package app.teavpn.android.vpn

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.VpnService
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.os.Build
import android.os.ParcelFileDescriptor
import android.os.SystemClock
import androidx.core.app.NotificationCompat
import app.teavpn.android.MainActivity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import go.Seq
import libXray.DialerController
import libXray.LibXray
import org.json.JSONObject
import java.net.InetSocketAddress
import java.net.Socket
import java.net.URL
import java.net.HttpURLConnection
import java.util.concurrent.atomic.AtomicReference
import javax.net.ssl.SSLSocket
import javax.net.ssl.SSLSocketFactory

/** Native Xray TUN. A successful core start alone never means "connected". */
class TeaVpnService : VpnService() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    @Volatile private var tun: ParcelFileDescriptor? = null
    private var running = false
    @Volatile private var currentId = -1L
    private var controller: DialerController? = null
    private val probeSocket = AtomicReference<Socket?>()
    private var renewalJob: Job? = null
    // Managed routes explicitly request fail-closed behavior. Legacy profiles
    // keep their previous lifecycle. This guard lasts while the service owns
    // the TUN; process-death lockdown requires a separate always-on lifecycle.
    @Volatile private var killSwitch = false
    private var guardReady = false
    private var boundGuardNetwork: Network? = null
    private var managedRetries = 0
    private var strictActive = false
    private var gostBridge: GostBridges? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val id = intent?.getLongExtra(EXTRA_GENERATION, -1L) ?: -1L
        if (intent?.action == ACTION_STOP) {
            PhoneVpnManager.stop(this)
            return START_NOT_STICKY
        }
        if (intent?.action != ACTION_START || !PhoneVpnManager.isCurrent(id)) {
            // A delayed old START must not destroy a newer/retained TUN.
            if (activeService !== this || tun == null) stopSelf(startId)
            return START_NOT_STICKY
        }
        foreground("Подключение VPN…")
        scope.launch {
            coreLock.withLock {
                val request = PhoneVpnManager.take(id) ?: return@withLock
                val store = PinnedRuStore(this@TeaVpnService)
                val requestedKillSwitch = store.enrolled() || runCatching {
                    val metadata = JSONObject(request.config).optJSONObject("teavpn")
                    metadata?.has("pinned_ru") == true || metadata?.optBoolean("kill_switch", false) == true
                }.getOrDefault(false)
                activeService?.shutdown(keepTun = activeService === this@TeaVpnService && (killSwitch || requestedKillSwitch),
                    startBlocker = false)
                killSwitch = requestedKillSwitch
                currentId = id
                activeService = this@TeaVpnService
                var receivedPolicy: PinnedRuPolicy.Verified? = null
                try {
                    if (prepare(this@TeaVpnService) != null) throw VpnFailure("permission_required")
                    Seq.setContext(applicationContext)
                    // Enrolled/requiring-guard profiles acquire a blocking TUN
                    // before parsing signatures, leases, native versions or
                    // local allocator files. First-start failures must retain
                    // the same guard as failures of an already running core.
                    if (killSwitch && tun == null) tun = establishTun()
                    if (PhoneVpnManager.leaseExpired(id)) throw VpnFailure("access_expired")
                    val strictPolicy = try { store.verify(request.config) }
                        catch (_: Exception) { throw VpnFailure("pinned_policy_rejected") }
                    receivedPolicy = strictPolicy
                    strictActive = strictPolicy != null
                    val routingScope = strictPolicy?.routingScope
                    val fakeDnsDirectory = if (strictActive) {
                        try {
                            PinnedRuFakeDnsState.requireCompatibleCore(invoke("xrayVersion").optString("version"))
                        } catch (_: Exception) { throw VpnFailure("pinned_core_upgrade_required") }
                        try { store.fakeDnsDirectory() }
                        catch (_: Exception) { throw VpnFailure("pinned_allocator_unavailable") }
                    } else null
                    controller = object : DialerController {
                        override fun protectFd(fd: Long): Boolean = fd in 0..Int.MAX_VALUE.toLong() && protect(fd.toInt())
                    }
                    LibXray.registerDialerController(controller)
                    LibXray.registerListenerController(controller)
                    // Only native bootstrap lookups use this protected resolver. User DNS enters
                    // the TUN and is encrypted by the selected VLESS transport like all other UDP.
                    LibXray.setDNS(controller, "${PhoneVpnConfig.DNS}:53")
                    val previousTun = tun
                    val nextTun = establishTun()
                    tun = nextTun
                    runCatching { previousTun?.close() }
                    // These system APIs recognize only the established VPN
                    // owner. Before establish() they report false on a cold
                    // start even when the package's system settings are on.
                    // No packet processing has started; this TUN is a guard.
                    if (strictActive && (Build.VERSION.SDK_INT < 29 || !isAlwaysOn || !isLockdownEnabled))
                        throw VpnFailure("pinned_lockdown_required")
                    GostProfile.parseAll(request.config).takeIf { it.isNotEmpty() }?.let { gostBridge = GostBridges(this@TeaVpnService, it) }
                    val config = PhoneVpnConfig.prepare(request.config, tun!!.fd, strictVerified = strictPolicy != null,
                        persistentFakeDnsStateDir = fakeDnsDirectory?.absolutePath,
                        mandatoryDomains = strictPolicy?.mandatoryDomains.orEmpty(),
                        safeRuOnly = strictPolicy?.routingScope == "all_public_ru_safe", gostLocalPorts = gostBridge?.ports.orEmpty())
                    invoke("runXray", JSONObject().put("xrayJson", config))
                    running = true
                    if (!coreRunning()) throw VpnFailure("core_stopped")
                    if (!PhoneVpnManager.isCurrent(id)) { shutdown(keepTun = killSwitch); return@withLock }
                    // This Java HTTPS socket is deliberately NOT protected/excluded. It can
                    // return only after traffic has travelled through the native TUN and node.
                    val resilient = JSONObject(request.config).optJSONObject("teavpn")?.has("resilience") == true
                    var verified = probe(id)
                    // A leastPing pool starts with no observations. Keep the
                    // blocking TUN while its first authenticated probes finish.
                    val observationDeadline = SystemClock.elapsedRealtime() + 12_000
                    while (resilient && !verified && PhoneVpnManager.isCurrent(id)
                        && !PhoneVpnManager.leaseExpired(id) && SystemClock.elapsedRealtime() < observationDeadline) {
                        delay(500)
                        verified = probe(id)
                    }
                    if (!verified) throw VpnFailure("tunnel_unreachable")
                    if (PhoneVpnManager.leaseExpired(id)) throw VpnFailure("access_expired")
                    if (!PhoneVpnManager.isCurrent(id)) { shutdown(keepTun = killSwitch); return@withLock }
                    strictPolicy?.let { store.applied(it) }
                    PhoneVpnManager.update(id, PhoneVpnState(PhoneVpnStatus.CONNECTED,
                        startedAtMillis = SystemClock.elapsedRealtime(), strictMode = strictActive,
                        systemLockdown = strictActive && Build.VERSION.SDK_INT >= 29 && isAlwaysOn && isLockdownEnabled,
                        appliedPolicyVersion = strictPolicy?.version, receivedPolicyVersion = strictPolicy?.version,
                        oldConnectionsResetAtMillis = if (strictActive) System.currentTimeMillis() else null,
                        policyApplicationStatus = if (strictActive) "applied" else null, routingScope = routingScope))
                    managedRetries = 0
                    foreground("VPN подключён")
                    monitor(id, request.leaseProvider, resilient)
                    request.leaseProvider?.let { renewalJob = renew(id, it) }
                } catch (failure: Throwable) {
                    shutdown(keepTun = killSwitch)
                    PhoneVpnManager.updateFailure(id,
                        (failure as? VpnFailure)?.code ?: "core_start_failed", strictEnrolled = store.enrolled(),
                        lockdown = store.enrolled() && Build.VERSION.SDK_INT >= 29 && isAlwaysOn && isLockdownEnabled,
                        receivedVersion = receivedPolicy?.version ?: PhoneVpnManager.state.value.receivedPolicyVersion)
                    if (killSwitch && tun != null) {
                        foregroundGuard()
                        request.leaseProvider?.let { renewalJob = retryManaged(id, it) }
                    }
                    else stopSelf(startId)
                }
            }
        }
        // Process recreation has no persisted credentials; never restart a half-configured VPN.
        return START_NOT_STICKY
    }

    /** Reconnect only with a newly authenticated server-resolved configuration. */
    private fun retryManaged(id: Long, provider: suspend () -> PhoneVpnLease) = scope.launch {
        while (isActive && PhoneVpnManager.isCurrent(id) && !PhoneVpnManager.leaseExpired(id)) {
            val backoff = (5L * (1L shl managedRetries.coerceAtMost(6))).coerceAtMost(300L)
            managedRetries = (managedRetries + 1).coerceAtMost(7)
            delay(backoff * 1000)
            if (!PhoneVpnManager.isCurrent(id) || PhoneVpnManager.leaseExpired(id)) return@launch
            try {
                val lease = provider()
                ensureActive()
                if (!PhoneVpnManager.isCurrent(id)) return@launch
                // No client-side server list or latency balancer. This remains
                // the primary or an administrator-authorized server fallback.
                PhoneVpnManager.start(this@TeaVpnService, lease.configJson, lease.expiresAt, provider)
                return@launch
            } catch (failure: Exception) {
                if (failure is CancellationException) throw failure
                if (failure is PhoneVpnLeaseFailure && failure.terminal) {
                    PhoneVpnManager.updateFailure(id, "access_revoked")
                    return@launch
                }
            }
        }
    }

    private fun monitor(id: Long, provider: (suspend () -> PhoneVpnLease)?, resilient: Boolean) = scope.launch {
        var probeTicks = 0
        var failedProbes = 0
        while (isActive && PhoneVpnManager.isCurrent(id)) {
            delay(5_000)
            coreLock.withLock {
                if (!PhoneVpnManager.isCurrent(id) || !running) return@withLock
                if (strictActive && (Build.VERSION.SDK_INT < 29 || !isAlwaysOn || !isLockdownEnabled)) {
                    shutdown(keepTun = true)
                    PhoneVpnManager.updateFailure(id, "pinned_lockdown_required", strictEnrolled = true, lockdown = false)
                    foregroundGuard()
                    return@withLock
                }
                if (PhoneVpnManager.leaseExpired(id)) {
                    shutdown(keepTun = killSwitch)
                    PhoneVpnManager.updateFailure(id, "access_expired")
                    if (killSwitch && tun != null) foregroundGuard()
                    else stopSelf()
                    return@withLock
                }
                if (!runCatching { coreRunning() }.getOrDefault(false)) {
                    shutdown(keepTun = killSwitch)
                    PhoneVpnManager.updateFailure(id, "core_stopped")
                    if (killSwitch && tun != null) {
                        foregroundGuard()
                        provider?.let { renewalJob = retryManaged(id, it) }
                    }
                    else stopSelf()
                    return@withLock
                }
                if (killSwitch && ++probeTicks >= 6) {
                    probeTicks = 0
                    failedProbes = if (probe(id)) 0 else failedProbes + 1
                    if (resilient && failedProbes == 0) {
                        val fallback = !probe(id, ruOnly = true)
                        if (PhoneVpnManager.isCurrent(id)) {
                            PhoneVpnManager.update(id, PhoneVpnManager.state.value.copy(directFallbackActive = fallback))
                            foreground(if (fallback) "Резервный VPN · сайты без VPN временно недоступны" else "VPN подключён")
                        }
                    }
                    if (failedProbes >= 2) {
                        shutdown(keepTun = true)
                        PhoneVpnManager.updateFailure(id, "tunnel_unreachable")
                        foregroundGuard()
                        provider?.let { renewalJob = retryManaged(id, it) }
                    }
                }
            }
        }
    }

    /** Renewal runs independently of Activity/ViewModel lifetime and the native lifecycle lock. */
    private fun renew(id: Long, provider: suspend () -> PhoneVpnLease) = scope.launch {
        var nextSeconds = 300
        while (isActive && PhoneVpnManager.isCurrent(id)) {
            delay(nextSeconds * 1000L)
            if (!PhoneVpnManager.isCurrent(id)) return@launch
            try {
                val value = provider()
                ensureActive()
                if (!PhoneVpnManager.isCurrent(id) || PhoneVpnManager.leaseExpired(id)) return@launch
                if (!PhoneVpnManager.renewLease(id, value.configJson, value.expiresAt)) {
                    // Topology/credential rotation: apply the newly authenticated configuration
                    // through the normal start/TUN/probe path. Never just extend the old node.
                    PhoneVpnManager.start(this@TeaVpnService, value.configJson, value.expiresAt, provider)
                    return@launch
                }
                nextSeconds = value.refreshAfterSeconds.coerceIn(30, 300)
            } catch (failure: Exception) {
                if (failure is CancellationException) throw failure
                if (!PhoneVpnManager.isCurrent(id)) return@launch
                if (failure is PhoneVpnLeaseFailure && failure.terminal) {
                    coreLock.withLock {
                        if (!PhoneVpnManager.isCurrent(id)) return@withLock
                        shutdown(keepTun = killSwitch)
                        PhoneVpnManager.updateFailure(id, "access_revoked")
                        if (killSwitch && tun != null) foregroundGuard()
                        else stopSelf()
                    }
                    return@launch
                }
                // A temporary API/network failure never lengthens the current lease. The
                // independent watchdog stops the tunnel at its monotonic expiration deadline.
                nextSeconds = 30
            }
        }
    }

    private fun invoke(method: String, payload: JSONObject = JSONObject()): JSONObject {
        val response = JSONObject(LibXray.invoke(JSONObject().put("apiVersion", 3)
            .put("method", method).put("payload", payload).toString()))
        // Native errors may include complete transport credentials. Never log or expose them.
        if (!response.optBoolean("success")) throw VpnFailure("core_start_failed")
        return response.optJSONObject("data") ?: JSONObject()
    }

    private fun establishTun(): ParcelFileDescriptor = Builder().setSession("TeaVPN").setMtu(PhoneVpnConfig.MTU)
        .addAddress("172.19.0.1", 30).addAddress("fd66:7465:6176::1", 126)
        .addRoute("0.0.0.0", 0).addRoute("::", 0).addDnsServer(PhoneVpnConfig.DNS).setBlocking(false)
        .apply { if (Build.VERSION.SDK_INT >= 29) setMetered(false) }
        .establish() ?: throw VpnFailure("tun_establish_failed")

    private fun coreRunning() = invoke("getXrayState").optBoolean("running")

    private fun probe(id: Long, ruOnly: Boolean = false): Boolean = runCatching {
        // A fresh socket is essential: pooled HTTPS sockets from account API requests may have
        // been opened before the TUN. Such a connection would falsely confirm tunnel reachability.
        // Wait for Android to publish the VPN and explicitly bind both DNS and TCP to that
        // Network. A fresh default socket immediately after establish() could race publication.
        val connectivity = getSystemService(ConnectivityManager::class.java)
        val deadline = SystemClock.elapsedRealtime() + 8_000
        var vpn: Network? = null
        while (PhoneVpnManager.isCurrent(id) && SystemClock.elapsedRealtime() < deadline) {
            val candidate = connectivity.activeNetwork
            val links = candidate?.let { connectivity.getLinkProperties(it) }
            val ownsAddresses = links != null && links.linkAddresses.any { it.address.hostAddress == "172.19.0.1" } &&
                links.linkAddresses.any { it.address.address.contentEquals(byteArrayOf(
                    0xfd.toByte(), 0x66, 0x74, 0x65, 0x61, 0x76, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1)) }
            if (candidate != null && ownsAddresses && connectivity.getNetworkCapabilities(candidate)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true) {
                vpn = candidate
                break
            }
            Thread.sleep(25)
        }
        val network = vpn ?: return false
        val host = if (ruOnly) "www.gstatic.com" else PROBE_HOST
        val socket = if (ruOnly) Socket(java.net.Proxy(java.net.Proxy.Type.SOCKS,
            InetSocketAddress("127.0.0.1", ResilientVpnConfig.RU_PROBE_PORT))) else network.socketFactory.createSocket()
        probeSocket.set(socket)
        try {
            val address = if (ruOnly) InetSocketAddress.createUnresolved(host, 443) else {
                val addresses = network.getAllByName(host)
                if (addresses.isEmpty() || !PhoneVpnManager.isCurrent(id)) return false
                InetSocketAddress(addresses.first(), 443)
            }
            socket.connect(address, if (ruOnly) 4_000 else 12_000)
            socket.soTimeout = if (ruOnly) 4_000 else 12_000
            val tls = (SSLSocketFactory.getDefault() as SSLSocketFactory)
                .createSocket(socket, host, 443, true) as SSLSocket
            probeSocket.set(tls)
            tls.use {
                it.soTimeout = if (ruOnly) 4_000 else 12_000
                it.sslParameters = it.sslParameters.apply { endpointIdentificationAlgorithm = "HTTPS" }
                it.startHandshake()
                val path = if (ruOnly) "/generate_204" else "/api/health"
                it.outputStream.write(("GET $path HTTP/1.1\r\nHost: $host\r\n" +
                    "Connection: close\r\nCache-Control: no-store\r\n\r\n").toByteArray(Charsets.US_ASCII))
                it.outputStream.flush()
                val status = StringBuilder()
                while (status.length < 256) {
                    val next = it.inputStream.read()
                    if (next == -1 || next == '\n'.code) break
                    status.append(next.toChar())
                }
                val expected = if (ruOnly) "204" else "200"
                status.toString().startsWith("HTTP/1.1 $expected ") || status.toString().startsWith("HTTP/1.0 $expected ")
            }
        } finally {
            probeSocket.getAndSet(null)?.close()
            socket.close()
        }
    }.getOrDefault(false)

    /** Stop native worker before closing the app-owned fd. Native TUN owns its duplicate. */
    private fun shutdown(keepTun: Boolean = false, startBlocker: Boolean = keepTun) {
        guardReady = false
        renewalJob?.cancel()
        renewalJob = null
        val ownsCore = activeService === this
        if (ownsCore && boundGuardNetwork != null) {
            // Real Xray dialers must use their protected underlying sockets,
            // rather than inheriting the failed-state process VPN binding.
            runCatching { getSystemService(ConnectivityManager::class.java).bindProcessToNetwork(null) }
            boundGuardNetwork = null
        }
        if (ownsCore) runCatching { invoke("stopXray") }
        gostBridge?.close(); gostBridge = null
        running = false
        if (ownsCore) {
            runCatching { LibXray.resetDNS() }
            // Native global callbacks must not retain the stopped Service and its Context.
            runCatching { LibXray.registerDialerController(denyController) }
            runCatching { LibXray.registerListenerController(denyController) }
        }
        if (!keepTun) {
            runCatching { tun?.close() }
            tun = null
        } else if (ownsCore && startBlocker) {
            // Drain packets into a local blackhole instead of leaving a queued
            // TUN backlog that could outlive the failed transport. This worker
            // has no outbound socket or DNS resolver and is never CONNECTED.
            tun?.let { descriptor -> guardReady = runCatching {
                invoke("runXray", JSONObject().put("xrayJson", PhoneVpnConfig.blocking(descriptor.fd)))
                coreRunning() && bindGuardNetwork()
            }.getOrDefault(false) }
        }
        controller = null
        if (ownsCore && !keepTun) activeService = null
    }

    private fun bindGuardNetwork(): Boolean {
        val connectivity = getSystemService(ConnectivityManager::class.java)
        val deadline = SystemClock.elapsedRealtime() + 1_500
        while (SystemClock.elapsedRealtime() < deadline) {
            val network = connectivity.allNetworks.firstOrNull { candidate ->
                connectivity.getNetworkCapabilities(candidate)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true &&
                    connectivity.getLinkProperties(candidate)?.linkAddresses?.any { it.address.hostAddress == "172.19.0.1" } == true
            }
            if (network != null && connectivity.bindProcessToNetwork(network)) {
                boundGuardNetwork = network
                return true
            }
            Thread.sleep(25)
        }
        return false
    }

    override fun onRevoke() {
        PhoneVpnManager.revoked(currentId)
        stopSelf()
        super.onRevoke()
    }

    override fun onDestroy() {
        probeSocket.getAndSet(null)?.let { runCatching { it.close() } }
        scope.cancel()
        // Cleanup cannot block Android's main thread while a native start is in progress.
        // Every service generation shares the same native lock and owner identity, so a late
        // cleanup from an old instance cannot stop a newly connected instance.
        CoroutineScope(Dispatchers.IO).launch {
            coreLock.withLock { shutdown() }
            PhoneVpnManager.serviceStopped(currentId)
        }
        stopForeground(STOP_FOREGROUND_REMOVE)
        super.onDestroy()
    }

    private fun foreground(text: String) {
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(NotificationChannel(CHANNEL, "Подключение TeaVPN", NotificationManager.IMPORTANCE_LOW))
        val stop = PendingIntent.getService(this, 1,
            Intent(this, TeaVpnService::class.java).setAction(ACTION_STOP), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val open = PendingIntent.getActivity(this, 2, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val notification: Notification = NotificationCompat.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_lock_lock).setContentTitle("TeaVPN")
            .setContentText(text).setOngoing(true).setContentIntent(open)
            .addAction(0, "Отключить", stop).setCategory(NotificationCompat.CATEGORY_SERVICE).build()
        if (Build.VERSION.SDK_INT >= 34) startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        else startForeground(NOTIFICATION_ID, notification)
    }

    private fun foregroundGuard() = foreground(if (guardReady) "VPN недоступен: интернет заблокирован"
        else "VPN недоступен: проверьте защиту подключения")

    private class VpnFailure(val code: String) : RuntimeException()
    companion object {
        internal const val ACTION_START = "app.teavpn.android.vpn.START"
        internal const val ACTION_STOP = "app.teavpn.android.vpn.STOP"
        internal const val EXTRA_GENERATION = "generation"
        private const val CHANNEL = "teavpn_tunnel"
        private const val NOTIFICATION_ID = 7301
        private const val PROBE_HOST = "teavpn.cc"
        private val coreLock = Mutex()
        @Volatile private var activeService: TeaVpnService? = null
        internal fun guardProtected(): Boolean = activeService?.guardReady == true
        internal fun systemProtection(): Pair<Boolean, Boolean> = activeService?.let { service ->
            if (Build.VERSION.SDK_INT >= 29) service.isAlwaysOn to service.isLockdownEnabled else false to false
        } ?: (false to false)
        internal fun openControlConnection(url: URL): HttpURLConnection {
            val service = activeService
            if (service != null && service.killSwitch && ControlPlaneEndpoint.allowed(url)) {
                val connectivity = service.getSystemService(ConnectivityManager::class.java)
                val network = connectivity.allNetworks.mapNotNull { candidate ->
                    val capabilities = connectivity.getNetworkCapabilities(candidate)
                    if (capabilities?.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) == true &&
                        !capabilities.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) candidate to capabilities else null
                }.sortedByDescending { (_, capabilities) -> capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED) }
                    .firstOrNull()?.first
                // The VPN owner may explicitly bind this one HTTPS control
                // request to WAN. User sockets, DNS and arbitrary URLs cannot.
                if (network != null) return network.openConnection(url) as HttpURLConnection
            }
            return url.openConnection() as HttpURLConnection
        }
        /** The OS binds a live VpnService; stopService alone need not destroy it. */
        internal fun disconnect() {
            val service = activeService ?: return
            val targetId = service.currentId
            service.scope.launch {
                coreLock.withLock {
                    if (activeService !== service || service.currentId != targetId) return@withLock
                    service.shutdown()
                    PhoneVpnManager.serviceStopped(targetId)
                    service.stopSelf()
                }
            }
        }
        /** Rejected rotations revoke the worker while keeping the existing guard. */
        internal fun blockManagedTraffic(code: String): Boolean {
            val service = activeService ?: return false
            if (!service.killSwitch) return false
            service.scope.launch {
                coreLock.withLock {
                    if (activeService !== service || !service.killSwitch) return@withLock
                    service.shutdown(keepTun = true)
                    PhoneVpnManager.updateFailure(service.currentId, code)
                    if (service.tun != null) service.foregroundGuard()
                    else service.stopSelf()
                }
            }
            return true
        }
        private val denyController = object : DialerController {
            override fun protectFd(fd: Long) = false
        }
    }
}
