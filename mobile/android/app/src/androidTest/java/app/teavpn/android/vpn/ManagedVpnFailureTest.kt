package app.teavpn.android.vpn

import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.net.InetSocketAddress
import java.time.Instant

/** Explicit opt-in; uses an invalid local fixture, no account or external VPN endpoint. */
@RunWith(AndroidJUnit4::class)
class ManagedVpnFailureTest {
    @Test fun failedManagedCoreKeepsIpv4Ipv6AndDnsInsideTunUntilDisconnect() {
        assumeTrue(InstrumentationRegistry.getArguments().getString("managedVpnFailureE2e") == "true")
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        assertNull("Grant VPN consent for this isolated emulator test", PhoneVpnManager.permissionIntent(context))
        // Validation fails after VpnService establishes the TUN, before native
        // Xray can open a socket. No working credential or server is involved.
        val source = JSONObject().put("teavpn", JSONObject().put("kill_switch", true))
            .put("outbounds", JSONArray().put(JSONObject().put("protocol", "vless")))
        val connectivity = context.getSystemService(ConnectivityManager::class.java)
        try {
            assertNotNull(PhoneVpnManager.start(context, source.toString(), Instant.now().plusSeconds(120).toString()))
            val deadline = System.nanoTime() + 15_000_000_000L
            while (System.nanoTime() < deadline && PhoneVpnManager.state.value.status == PhoneVpnStatus.CONNECTING) Thread.sleep(50)
            assertEquals(PhoneVpnStatus.ERROR, PhoneVpnManager.state.value.status)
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
            // Explicitly bound fresh sockets cannot escape the retained TUN.
            for (address in listOf("192.0.2.1", "2001:db8::1")) {
                network.socketFactory.createSocket().use { socket ->
                    var connected = false
                    try { socket.connect(InetSocketAddress(address, 443), 700); connected = true }
                    catch (_: java.io.IOException) { }
                    assertFalse("Failure used a direct fallback", connected)
                }
            }
        } finally {
            PhoneVpnManager.stop(context)
            val deadline = System.nanoTime() + 8_000_000_000L
            while (System.nanoTime() < deadline && PhoneVpnManager.state.value.status != PhoneVpnStatus.DISCONNECTED) Thread.sleep(50)
            assertEquals(PhoneVpnStatus.DISCONNECTED, PhoneVpnManager.state.value.status)
        }
    }
}
