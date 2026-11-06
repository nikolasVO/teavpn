package app.teavpn.android.vpn

import android.content.Intent
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.lifecycle.ViewModelProvider
import app.teavpn.android.MainActivity
import app.teavpn.android.LiveAccountViewModel
import app.teavpn.android.data.RouterAccount
import app.teavpn.android.data.RouterSessionStore
import libXray.LibXray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.net.InetSocketAddress
import java.net.Socket
import java.time.Instant

/**
 * Opt-in owner smoke. The host serves an in-memory, short-lived config through adb reverse.
 * No JWT/config in shell arguments, on shared storage, in fixtures or in test output.
 * Default instrumentation runs skip this test: -e nativeVpnE2e true opts in explicitly.
 */
@RunWith(AndroidJUnit4::class)
class NativeVpnTunnelTest {
    @Test fun realTunPassesHealthProbeAndDisconnectsWithoutKeepingCredentials() {
        assumeTrue(InstrumentationRegistry.getArguments().getString("nativeVpnE2e") == "true")
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val context = instrumentation.targetContext
        val fixture = readMemoryFixture()
        val config = fixture.getJSONObject("config").toString()
        val store = RouterSessionStore(context)
        val previous = store.readOnly()
        val account = fixture.optJSONObject("account")?.let { RouterAccount(it.getString("token"), it.getString("email")) }
        if (account != null) store.save(account)
        val activity = instrumentation.startActivitySync(Intent(context, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)) as MainActivity
        lateinit var live: LiveAccountViewModel
        instrumentation.runOnMainSync { live = ViewModelProvider(activity)[LiveAccountViewModel::class.java] }
        val seconds = InstrumentationRegistry.getArguments().getString("nativeVpnLeaseSeconds")?.toLongOrNull()?.coerceIn(30, 120)
        try {
            val restoreDeadline = System.nanoTime() + 15_000_000_000L
            while (System.nanoTime() < restoreDeadline && live.session.value.initializing) Thread.sleep(50)
            assertFalse("Encrypted account restore did not finish", live.session.value.initializing)
            if (account != null) assertEquals("Seeded account was not restored by the real app", account.email, live.session.value.email)
            instrumentation.waitForIdleSync()
            assertNull("Owner must grant the Android VPN consent before this opt-in smoke", PhoneVpnManager.permissionIntent(context))
            PhoneVpnManager.start(context, config, seconds?.let { Instant.now().plusSeconds(it).toString() })
            val deadline = System.nanoTime() + 80_000_000_000L
            while (System.nanoTime() < deadline && PhoneVpnManager.state.value.status == PhoneVpnStatus.CONNECTING) Thread.sleep(100)
            val state = PhoneVpnManager.state.value
            assertEquals("Native tunnel failed: ${state.errorCode ?: "none"}", PhoneVpnStatus.CONNECTED, state.status)
            assertNotNull(state.startedAtMillis)
            // CONNECTED already requires a new TLS request through the native TUN (no socket pool).
            val connectivity = context.getSystemService(ConnectivityManager::class.java)
            val network = connectivity.activeNetwork
            assertTrue(connectivity.getNetworkCapabilities(network)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true)
            val links = connectivity.getLinkProperties(network)!!
            assertTrue(links.routes.any { it.isDefaultRoute && it.destination.address.address.size == 4 })
            assertTrue(links.routes.any { it.isDefaultRoute && it.destination.address.address.size == 16 })
            assertTrue(links.dnsServers.any { it.hostAddress == PhoneVpnConfig.DNS })
            if (seconds != null) {
                val expiryDeadline = System.nanoTime() + (seconds + 10) * 1_000_000_000L
                while (System.nanoTime() < expiryDeadline && PhoneVpnManager.state.value.status == PhoneVpnStatus.CONNECTED) Thread.sleep(100)
                assertEquals("access_expired", PhoneVpnManager.state.value.errorCode)
                assertEquals(PhoneVpnStatus.ERROR, PhoneVpnManager.state.value.status)
            }
        } finally {
            PhoneVpnManager.stop(context)
            instrumentation.runOnMainSync { activity.finish() }
            instrumentation.waitForIdleSync()
            if (account != null) {
                if (previous == null) store.clear() else store.save(previous.account, previous.pending)
            }
            val deadline = System.nanoTime() + 10_000_000_000L
            while (System.nanoTime() < deadline) {
                val nativeState = JSONObject(LibXray.invoke("""{"apiVersion":3,"method":"getXrayState","payload":{}}"""))
                if (!nativeState.getJSONObject("data").getBoolean("running")) break
                Thread.sleep(100)
            }
            assertEquals(PhoneVpnStatus.DISCONNECTED, PhoneVpnManager.state.value.status)
            val stopped = JSONObject(LibXray.invoke("""{"apiVersion":3,"method":"getXrayState","payload":{}}"""))
            assertFalse("Native worker still running after disconnect", stopped.getJSONObject("data").getBoolean("running"))
        }
    }

    private fun readMemoryFixture(): JSONObject = Socket().use { socket ->
        socket.connect(InetSocketAddress("127.0.0.1", 18888), 5_000)
        socket.soTimeout = 5_000
        socket.getOutputStream().write("GET /native-config HTTP/1.0\r\nHost: localhost\r\nConnection: close\r\n\r\n".toByteArray(Charsets.US_ASCII))
        val response = socket.getInputStream().readBytesLimited(PhoneVpnConfig.MAX_CONFIG_BYTES + 4096).toString(Charsets.UTF_8)
        val split = response.indexOf("\r\n\r\n")
        require(split in 1..4096 && response.startsWith("HTTP/1.0 200 ")) { "Private in-memory smoke fixture unavailable" }
        JSONObject(response.substring(split + 4))
    }

    private fun java.io.InputStream.readBytesLimited(limit: Int): ByteArray {
        val output = java.io.ByteArrayOutputStream()
        val block = ByteArray(8192)
        while (true) {
            val count = read(block)
            if (count < 0) break
            require(output.size() + count <= limit) { "Private smoke fixture exceeds size limit" }
            output.write(block, 0, count)
        }
        return output.toByteArray()
    }
}
