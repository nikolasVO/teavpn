package app.teavpn.android.vpn

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import libXray.LibXray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.json.JSONArray
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.ServerSocket
import java.io.File
import java.util.UUID

/** Runs the packaged ABI, not a host stub; intentionally needs no VPN credentials. */
@RunWith(AndroidJUnit4::class)
class NativeCoreLoadTest {
    @Test fun strictFakeDnsRunsInsidePackagedNativeCoreWithoutWan() {
        val allocator = File(InstrumentationRegistry.getInstrumentation().targetContext.noBackupFilesDir,
            "native-fakedns-${UUID.randomUUID()}")
        PinnedRuFakeDnsState.provision(allocator)
        val dnsPort = ServerSocket(0).use { it.localPort }
        val config = JSONObject().put("log", JSONObject().put("loglevel", "none"))
            .put("env", JSONObject().put("TEAVPN_FAKEDNS_STATE_DIR", allocator.absolutePath)
                .put("TEAVPN_FAKEDNS_MANDATORY_DOMAINS", "[\"ozon.ru\"]"))
            .put("fakedns", JSONArray().put(JSONObject().put("ipPool", "198.18.0.0/15").put("poolSize", 65535)))
            .put("dns", JSONObject().put("queryStrategy", "UseIPv4").put("servers", JSONArray().put("fakedns")))
            .put("inbounds", JSONArray().put(JSONObject().put("tag", "dns").put("listen", "127.0.0.1").put("port", dnsPort)
                .put("protocol", "dokodemo-door").put("settings", JSONObject().put("address", "1.1.1.1").put("port", 53).put("network", "udp"))))
            .put("outbounds", JSONArray().put(JSONObject().put("tag", "dns-out").put("protocol", "dns")
                .put("settings", JSONObject().put("nonIPQuery", "drop"))).put(JSONObject().put("tag", "block").put("protocol", "blackhole")))
        fun invoke(method: String, payload: JSONObject = JSONObject()) = JSONObject(LibXray.invoke(JSONObject()
            .put("apiVersion", 3).put("method", method).put("payload", payload).toString()))
        fun lookup(name: String): ByteArray = DatagramSocket().use { socket ->
            socket.soTimeout = 3000
            val bytes = byteArrayOf(0, 42, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0) +
                name.split('.').flatMap { label -> listOf(label.length.toByte()) + label.toByteArray().toList() }.toByteArray() +
                byteArrayOf(0, 0, 1, 0, 1)
            socket.send(DatagramPacket(bytes, bytes.size, InetAddress.getByName("127.0.0.1"), dnsPort))
            val reply = DatagramPacket(ByteArray(2048), 2048); socket.receive(reply)
            assertTrue(reply.length > bytes.size)
            reply.data.copyOfRange(reply.length - 4, reply.length)
        }
        try {
            val version = invoke("xrayVersion").getJSONObject("data").getString("version")
            PinnedRuFakeDnsState.requireCompatibleCore(version)
            assertTrue(invoke("runXray", JSONObject().put("xrayJson", config.toString())).getBoolean("success"))
            val original = lookup("ozon.ru")
            assertEquals(198, original[0].toInt() and 255)
            assertTrue(invoke("stopXray").getBoolean("success"))
            assertTrue(invoke("runXray", JSONObject().put("xrayJson", config.toString())).getBoolean("success"))
            val second = lookup("unrelated.example")
            assertFalse("Fake IP must not be reassigned after restart", original.contentEquals(second))
            assertArrayEquals(original, lookup("ozon.ru"))
            assertTrue(invoke("stopXray").getBoolean("success"))
            val journal = allocator.listFiles()!!.single { it.extension == "journal" }
            journal.appendText("corrupt-state\n")
            assertFalse("Corrupt state must refuse native startup",
                invoke("runXray", JSONObject().put("xrayJson", config.toString())).getBoolean("success"))
        } finally { invoke("stopXray"); allocator.deleteRecursively() }
    }
    @Test fun packagedCoreLoadsAndReportsVersionWithoutOpeningATunnel() {
        val version = JSONObject(LibXray.invoke("""{"apiVersion":3,"method":"xrayVersion","payload":{}}"""))
        assertTrue(version.getBoolean("success"))
        assertTrue(version.getJSONObject("data").getString("version").contains("26.10.31"))
        val state = JSONObject(LibXray.invoke("""{"apiVersion":3,"method":"getXrayState","payload":{}}"""))
        assertTrue(state.getBoolean("success"))
        assertFalse(state.getJSONObject("data").getBoolean("running"))
    }
}
