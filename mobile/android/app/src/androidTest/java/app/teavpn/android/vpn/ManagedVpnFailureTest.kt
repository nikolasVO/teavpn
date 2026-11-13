package app.teavpn.android.vpn

import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.content.Intent
import androidx.core.content.ContextCompat
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.net.InetSocketAddress
import java.net.Socket
import java.time.Instant

/** Explicit opt-in; uses an invalid local fixture, no account or external VPN endpoint. */
@RunWith(AndroidJUnit4::class)
class ManagedVpnFailureTest {
    @Test fun failedManagedCoreKeepsIpv4Ipv6AndDnsInsideTunUntilDisconnect() {
        assumeTrue(InstrumentationRegistry.getArguments().getString("managedVpnFailureE2e") == "true")
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        assertNull("Grant VPN consent for this isolated emulator test", PhoneVpnManager.permissionIntent(context))
        assertTrue("Start the isolated host HTTP fixture on 127.0.0.1:18889",
            fixtureResponse(Socket(), "/baseline").contains("TEAVPN_MANAGED_GUARD_FIXTURE"))
        // The Kotlin validator accepts this shape, while native Xray rejects
        // the invalid REALITY key after TUN creation, before opening a socket.
        val user = JSONObject().put("id", "11111111-1111-4111-8111-111111111111").put("encryption", "none")
        val endpoint = JSONObject().put("address", "192.0.2.1").put("port", 443).put("users", JSONArray().put(user))
        val stream = JSONObject().put("network", "tcp").put("security", "reality")
            .put("realitySettings", JSONObject().put("serverName", "example.com").put("publicKey", "invalid-key"))
        val outbound = JSONObject().put("protocol", "vless").put("settings", JSONObject().put("vnext", JSONArray().put(endpoint)))
            .put("streamSettings", stream)
        val source = JSONObject().put("teavpn", JSONObject().put("kill_switch", true)).put("outbounds", JSONArray().put(outbound))
        val connectivity = context.getSystemService(ConnectivityManager::class.java)
        try {
            assertNotNull(PhoneVpnManager.start(context, source.toString(), Instant.now().plusSeconds(120).toString()))
            val deadline = System.nanoTime() + 15_000_000_000L
            while (System.nanoTime() < deadline && PhoneVpnManager.state.value.status == PhoneVpnStatus.CONNECTING) Thread.sleep(50)
            assertEquals(PhoneVpnStatus.ERROR, PhoneVpnManager.state.value.status)
            assertTrue("Managed packet sink/process route was not ready", TeaVpnService.guardProtected())
            var vpn = connectivity.activeNetwork
            val publishDeadline = System.nanoTime() + 8_000_000_000L
            while (System.nanoTime() < publishDeadline &&
                connectivity.getNetworkCapabilities(vpn)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) != true) {
                Thread.sleep(50)
                vpn = connectivity.activeNetwork
            }
            assertTrue("Failed core released the VPN network", connectivity.getNetworkCapabilities(vpn)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true)
            val network = vpn!!
            val links = connectivity.getLinkProperties(network)!!
            assertTrue(links.routes.any { it.isDefaultRoute && it.destination.address.address.size == 4 })
            assertTrue(links.routes.any { it.isDefaultRoute && it.destination.address.address.size == 16 })
            assertTrue(links.dnsServers.any { it.hostAddress == PhoneVpnConfig.DNS })
            // A SYN/connect result in the emulator is not a payload roundtrip.
            // The fixture is known reachable before the VPN. Both fresh socket
            // paths must now fail to receive its actual application response.
            assertFalse("Default app socket escaped the retained TUN",
                fixtureResponse(Socket(), "/guarded-default").contains("TEAVPN_MANAGED_GUARD_FIXTURE"))
            assertFalse("VPN-bound socket escaped the retained TUN",
                fixtureResponse(network.socketFactory.createSocket(), "/guarded-bound").contains("TEAVPN_MANAGED_GUARD_FIXTURE"))
            assertNull(PhoneVpnManager.start(context, "{}", Instant.now().plusSeconds(120).toString()))
            Thread.sleep(200)
            assertTrue("Rejected refresh released the managed guard",
                connectivity.getNetworkCapabilities(connectivity.activeNetwork)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true)
            assertFalse("Rejected refresh allowed application traffic",
                fixtureResponse(Socket(), "/guarded-refresh").contains("TEAVPN_MANAGED_GUARD_FIXTURE"))
            ContextCompat.startForegroundService(context, Intent(context, TeaVpnService::class.java)
                .setAction(TeaVpnService.ACTION_START).putExtra(TeaVpnService.EXTRA_GENERATION, -1L))
            Thread.sleep(200)
            assertTrue("A stale START stopped the current guard",
                connectivity.getNetworkCapabilities(connectivity.activeNetwork)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true)
            assertFalse("A stale START allowed application traffic",
                fixtureResponse(Socket(), "/guarded-stale").contains("TEAVPN_MANAGED_GUARD_FIXTURE"))
        } finally {
            PhoneVpnManager.stop(context)
            val deadline = System.nanoTime() + 8_000_000_000L
            while (System.nanoTime() < deadline && PhoneVpnManager.state.value.status != PhoneVpnStatus.DISCONNECTED) Thread.sleep(50)
            assertEquals(PhoneVpnStatus.DISCONNECTED, PhoneVpnManager.state.value.status)
            val routeDeadline = System.nanoTime() + 8_000_000_000L
            while (System.nanoTime() < routeDeadline &&
                connectivity.getNetworkCapabilities(connectivity.activeNetwork)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true) Thread.sleep(50)
            assertFalse("Explicit disconnect retained the VPN network",
                connectivity.getNetworkCapabilities(connectivity.activeNetwork)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true)
            assertTrue("The host fixture must work again after explicit disconnect",
                fixtureResponse(Socket(), "/after").contains("TEAVPN_MANAGED_GUARD_FIXTURE"))
            val status = fixtureResponse(Socket(), "/status")
            assertTrue("A guarded request reached the host despite the missing response: $status", status.contains("GUARDED_REQUESTS=0"))
        }
    }

    private fun fixtureResponse(socket: Socket, path: String = "/guarded"): String {
        val result = StringBuilder()
        socket.use {
          try {
            // Abort queued probe bytes on close. A graceful close can otherwise
            // retransmit them after the user explicitly removes the VPN route,
            // incorrectly counting post-disconnect traffic as a guard leak.
            it.setSoLinger(true, 0)
            it.connect(InetSocketAddress("10.0.2.2", 18889), 900)
            it.soTimeout = 900
            it.outputStream.write("GET $path HTTP/1.0\r\nHost: fixture\r\n\r\n".toByteArray(Charsets.US_ASCII))
            val data = ByteArray(1024)
            while (result.length < 2048) {
                val count = it.inputStream.read(data)
                if (count < 0) break
                result.append(String(data, 0, count, Charsets.US_ASCII))
            }
          } catch (_: java.io.IOException) { }
        }
        return result.toString()
    }
}
