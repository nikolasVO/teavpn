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
import java.util.concurrent.atomic.AtomicReference
import javax.net.ssl.SSLSocket
import javax.net.ssl.SSLSocketFactory

/** Native Xray TUN. A successful core start alone never means "connected". */
class TeaVpnService : VpnService() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var tun: ParcelFileDescriptor? = null
    private var running = false
    @Volatile private var currentId = -1L
    private var controller: DialerController? = null
    private val probeSocket = AtomicReference<Socket?>()
    private var renewalJob: Job? = null
    // Managed routes explicitly request fail-closed behavior. Legacy profiles
    // keep their previous lifecycle. This guard lasts while the service owns
    // the TUN; process-death lockdown requires a separate always-on lifecycle.
    private var killSwitch = false

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val id = intent?.getLongExtra(EXTRA_GENERATION, -1L) ?: -1L
        if (intent?.action == ACTION_STOP) {
            PhoneVpnManager.stop(this)
            return START_NOT_STICKY
        }
        if (intent?.action != ACTION_START || !PhoneVpnManager.isCurrent(id)) {
            stopSelf(startId)
            return START_NOT_STICKY
        }
        foreground("Подключение VPN…")
        scope.launch {
            coreLock.withLock {
                val request = PhoneVpnManager.take(id) ?: return@withLock
                val requestedKillSwitch = runCatching {
                    JSONObject(request.config).optJSONObject("teavpn")?.optBoolean("kill_switch", false) == true
                }.getOrDefault(false)
                activeService?.shutdown(keepTun = activeService === this@TeaVpnService && killSwitch && requestedKillSwitch)
                killSwitch = requestedKillSwitch
                currentId = id
                activeService = this@TeaVpnService
                try {
                    if (PhoneVpnManager.leaseExpired(id)) throw VpnFailure("access_expired")
                    if (prepare(this@TeaVpnService) != null) throw VpnFailure("permission_required")
                    Seq.setContext(applicationContext)
                    controller = object : DialerController {
                        override fun protectFd(fd: Long): Boolean = fd in 0..Int.MAX_VALUE.toLong() && protect(fd.toInt())
                    }
                    LibXray.registerDialerController(controller)
                    LibXray.registerListenerController(controller)
                    // Only native bootstrap lookups use this protected resolver. User DNS enters
                    // the TUN and is encrypted by the selected VLESS transport like all other UDP.
                    LibXray.setDNS(controller, "${PhoneVpnConfig.DNS}:53")
                    val previousTun = tun
                    val nextTun = Builder().setSession("TeaVPN").setMtu(PhoneVpnConfig.MTU)
                        .addAddress("172.19.0.1", 30).addAddress("fd66:7465:6176::1", 126)
                        .addRoute("0.0.0.0", 0).addRoute("::", 0)
                        .addDnsServer(PhoneVpnConfig.DNS).setBlocking(false).apply {
                            if (Build.VERSION.SDK_INT >= 29) setMetered(false)
                        }.establish() ?: throw VpnFailure("tun_establish_failed")
                    tun = nextTun
                    runCatching { previousTun?.close() }
                    val config = PhoneVpnConfig.prepare(request.config, tun!!.fd)
                    invoke("runXray", JSONObject().put("xrayJson", config))
                    running = true
                    if (!coreRunning()) throw VpnFailure("core_stopped")
                    if (!PhoneVpnManager.isCurrent(id)) { shutdown(); return@withLock }
                    // This Java HTTPS socket is deliberately NOT protected/excluded. It can
                    // return only after traffic has travelled through the native TUN and node.
                    if (!probe(id)) throw VpnFailure("tunnel_unreachable")
                    if (PhoneVpnManager.leaseExpired(id)) throw VpnFailure("access_expired")
                    if (!PhoneVpnManager.isCurrent(id)) { shutdown(); return@withLock }
                    PhoneVpnManager.update(id, PhoneVpnState(PhoneVpnStatus.CONNECTED,
                        startedAtMillis = SystemClock.elapsedRealtime()))
                    foreground("VPN подключён")
                    monitor(id)
                    request.leaseProvider?.let { renewalJob = renew(id, it) }
                } catch (failure: Throwable) {
                    shutdown(keepTun = killSwitch)
                    PhoneVpnManager.update(id, PhoneVpnState(PhoneVpnStatus.ERROR,
                        (failure as? VpnFailure)?.code ?: "core_start_failed"))
                    if (killSwitch && tun != null) foreground("VPN недоступен: интернет заблокирован")
                    else stopSelf(startId)
                }
            }
        }
        // Process recreation has no persisted credentials; never restart a half-configured VPN.
        return START_NOT_STICKY
    }

    private fun monitor(id: Long) = scope.launch {
        while (isActive && PhoneVpnManager.isCurrent(id)) {
            delay(5_000)
            coreLock.withLock {
                if (!PhoneVpnManager.isCurrent(id) || !running) return@withLock
                if (PhoneVpnManager.leaseExpired(id)) {
                    shutdown(keepTun = killSwitch)
                    PhoneVpnManager.update(id, PhoneVpnState(PhoneVpnStatus.ERROR, "access_expired"))
                    if (killSwitch && tun != null) foreground("VPN недоступен: интернет заблокирован")
                    else stopSelf()
                    return@withLock
                }
                if (!runCatching { coreRunning() }.getOrDefault(false)) {
                    shutdown(keepTun = killSwitch)
                    PhoneVpnManager.update(id, PhoneVpnState(PhoneVpnStatus.ERROR, "core_stopped"))
                    if (killSwitch && tun != null) foreground("VPN недоступен: интернет заблокирован")
                    else stopSelf()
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
                        PhoneVpnManager.update(id, PhoneVpnState(PhoneVpnStatus.ERROR, "access_revoked"))
                        if (killSwitch && tun != null) foreground("VPN недоступен: интернет заблокирован")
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

    private fun coreRunning() = invoke("getXrayState").optBoolean("running")

    private fun probe(id: Long): Boolean = runCatching {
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
        val socket = network.socketFactory.createSocket()
        probeSocket.set(socket)
        try {
            val addresses = network.getAllByName(PROBE_HOST)
            if (addresses.isEmpty() || !PhoneVpnManager.isCurrent(id)) return false
            socket.connect(InetSocketAddress(addresses.first(), 443), 12_000)
            socket.soTimeout = 12_000
            val tls = (SSLSocketFactory.getDefault() as SSLSocketFactory)
                .createSocket(socket, PROBE_HOST, 443, true) as SSLSocket
            probeSocket.set(tls)
            tls.use {
                it.soTimeout = 12_000
                it.sslParameters = it.sslParameters.apply { endpointIdentificationAlgorithm = "HTTPS" }
                it.startHandshake()
                it.outputStream.write(("GET /api/health HTTP/1.1\r\nHost: $PROBE_HOST\r\n" +
                    "Connection: close\r\nCache-Control: no-store\r\n\r\n").toByteArray(Charsets.US_ASCII))
                it.outputStream.flush()
                val status = StringBuilder()
                while (status.length < 256) {
                    val next = it.inputStream.read()
                    if (next == -1 || next == '\n'.code) break
                    status.append(next.toChar())
                }
                status.toString().startsWith("HTTP/1.1 200 ") || status.toString().startsWith("HTTP/1.0 200 ")
            }
        } finally {
            probeSocket.getAndSet(null)?.close()
            socket.close()
        }
    }.getOrDefault(false)

    /** Stop native worker before closing the app-owned fd. Native TUN owns its duplicate. */
    private fun shutdown(keepTun: Boolean = false) {
        renewalJob?.cancel()
        renewalJob = null
        val ownsCore = activeService === this
        if (ownsCore) runCatching { invoke("stopXray") }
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
        }
        controller = null
        if (ownsCore && !keepTun) activeService = null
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

    private class VpnFailure(val code: String) : RuntimeException()
    companion object {
        internal const val ACTION_START = "app.teavpn.android.vpn.START"
        internal const val ACTION_STOP = "app.teavpn.android.vpn.STOP"
        internal const val EXTRA_GENERATION = "generation"
        private const val CHANNEL = "teavpn_tunnel"
        private const val NOTIFICATION_ID = 7301
        private const val PROBE_HOST = "vpntea.store"
        private val coreLock = Mutex()
        private var activeService: TeaVpnService? = null
        private val denyController = object : DialerController {
            override fun protectFd(fd: Long) = false
        }
    }
}
