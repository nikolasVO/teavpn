package app.teavpn.android.vpn

import androidx.test.ext.junit.runners.AndroidJUnit4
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

/** Runs the packaged ABI, not a host stub; intentionally needs no VPN credentials. */
@RunWith(AndroidJUnit4::class)
class NativeCoreLoadTest {
    @Test fun strictFakeDnsRunsInsidePackagedNativeCoreWithoutWan() {
        val dnsPort = ServerSocket(0).use { it.localPort }
        val config = JSONObject().put("log", JSONObject().put("loglevel", "none"))
            .put("fakedns", JSONArray().put(JSONObject().put("ipPool", "198.18.0.0/15").put("poolSize", 65535)))
            .put("dns", JSONObject().put("queryStrategy", "UseIPv4").put("servers", JSONArray().put("fakedns")))
            .put("inbounds", JSONArray().put(JSONObject().put("tag", "dns").put("listen", "127.0.0.1").put("port", dnsPort)
                .put("protocol", "dokodemo-door").put("settings", JSONObject().put("address", "1.1.1.1").put("port", 53).put("network", "udp"))))
            .put("outbounds", JSONArray().put(JSONObject().put("tag", "dns-out").put("protocol", "dns")
                .put("settings", JSONObject().put("nonIPQuery", "drop"))).put(JSONObject().put("tag", "block").put("protocol", "blackhole")))
        fun invoke(method: String, payload: JSONObject = JSONObject()) = JSONObject(LibXray.invoke(JSONObject()
            .put("apiVersion", 3).put("method", method).put("payload", payload).toString()))
        try {
            assertTrue(invoke("runXray", JSONObject().put("xrayJson", config.toString())).getBoolean("success"))
            DatagramSocket().use { socket ->
                socket.soTimeout = 3000
                val bytes = byteArrayOf(0, 42, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 4, 111, 122, 111, 110, 2, 114, 117, 0, 0, 1, 0, 1)
                socket.send(DatagramPacket(bytes, bytes.size, InetAddress.getByName("127.0.0.1"), dnsPort))
                val reply = DatagramPacket(ByteArray(2048), 2048); socket.receive(reply)
                assertTrue(reply.length > bytes.size)
                assertEquals(198, reply.data[reply.length - 4].toInt() and 255)
                assertTrue((reply.data[reply.length - 3].toInt() and 255) in 18..19)
            }
        } finally { invoke("stopXray") }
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
