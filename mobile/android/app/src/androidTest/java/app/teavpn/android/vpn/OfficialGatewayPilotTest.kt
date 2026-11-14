package app.teavpn.android.vpn

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.Network
import android.os.Bundle
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.ByteArrayOutputStream
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import java.security.MessageDigest
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLSocket
import javax.net.ssl.SSLSocketFactory

/**
 * Explicit operator fixture: new bounded account only, production API/signature,
 * unchanged official APK, actual TUN/core and independently inspected accounting.
 * Secrets arrive in memory over adb reverse, never test arguments/shared storage.
 * The coordinator enables actual OS always-on/lockdown after API_CONFIG_READY.
 */
@RunWith(AndroidJUnit4::class)
class OfficialGatewayPilotTest {
    @Test fun productionApiDefaultAndroidTlsReachability() {
        assumeTrue(InstrumentationRegistry.getArguments().getString("officialGatewayConnectivity") == "true")
        assertEquals("app.teavpn.android", InstrumentationRegistry.getInstrumentation().targetContext.packageName)
        val response = https("teavpn.cc", "/api/health", "GET", null, null)
        assertEquals("Default Android TLS and production API health", 200, response.first)
        report("API_TLS_HEALTH", JSONObject().put("production_api_https", true).put("hostname_verified", true)
            .put("default_trust", true).put("http_status", response.first))
    }

    @Test fun freshAccountReceivesAndAppliesProductionSignedGatewayPolicy() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        assumeTrue(InstrumentationRegistry.getArguments().getString("officialGatewayPilot") == "true")
        val context = instrumentation.targetContext
        assertEquals("app.teavpn.android", context.packageName)
        val installed = context.packageManager.getPackageInfo(context.packageName, PackageManager.GET_SIGNING_CERTIFICATES)
        val certificates = installed.signingInfo!!.apkContentsSigners
        assertEquals(1, certificates.size)
        assertEquals("2f10e06c88a0c2aeeb56930c65ed22e96c7bfd5330afe9716a569e3705dfb16b",
            MessageDigest.getInstance("SHA-256").digest(certificates.single().toByteArray()).joinToString("") { "%02x".format(it) })
        assertEquals(6L, installed.longVersionCode)
        val fixture = memoryFixture()
        val nonce = fixture.getString("nonce")
        require(nonce.matches(Regex("[0-9a-f]{24}")))
        val country = fixture.getString("country")
        require(country == "DE")
        val login = api("/auth/email", JSONObject().put("platform", "android")
            .put("device_name", "Owned official release pilot " + nonce)
            .put("installation_id", fixture.getString("installation_id"))
            .put("email", fixture.getString("email")).put("password", fixture.getString("password")))
        assertEquals(fixture.getString("user_id"), login.getJSONObject("user").getString("id"))
        val token = login.getString("token")
        val lease = api("/vpn/config", JSONObject().put("country", country)
            .put("profile_id", fixture.getString("profile_id")).put("client_version", 6)
            .put("capabilities", JSONArray(PinnedRuPolicy.capabilities)), token)
        assertEquals(fixture.getString("profile_id"), lease.getString("profile_id"))
        assertEquals(country, lease.getString("country"))
        val config = lease.getJSONObject("config")
        val metadata = config.getJSONObject("teavpn")
        assertEquals("PINNED_RU_STRICT", metadata.getString("mode"))
        assertEquals("pinned_ru_split", metadata.getString("routing_scope"))
        assertTrue(metadata.getBoolean("kill_switch"))
        assertEquals(country, metadata.getString("selected_country"))
        assertEquals("teavpn-policy-20261113", metadata.getJSONObject("pinned_ru").getString("key_id"))
        val version = metadata.getLong("published_policy_version")
        val continuation = CountDownLatch(1)
        val action = "app.teavpn.android.PILOT_CONTINUE_" + nonce
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(context: Context?, intent: Intent?) {
                if (intent?.action == action) continuation.countDown()
            }
        }
        context.registerReceiver(receiver, IntentFilter(action), Context.RECEIVER_EXPORTED)
        try {
            val activity = instrumentation.startActivitySync(Intent(Intent.ACTION_MAIN).setClassName(context.packageName,
                "app.teavpn.android.MainActivity").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            val permission = PhoneVpnManager.permissionIntent(context)
            permission?.let { instrumentation.runOnMainSync { activity.startActivityForResult(it, 18443) } }
            report("API_CONFIG_READY", JSONObject().put("nonce", nonce).put("device_id", login.getString("device_id"))
                .put("profile_id", lease.getString("profile_id")).put("policy_version", version)
                .put("vpn_consent_needed", permission != null))
            assertTrue("Coordinator must enable real OS always-on/lockdown before continuing this owned fixture",
                continuation.await(120, TimeUnit.SECONDS))
        } finally { context.unregisterReceiver(receiver) }
        try {
            assertNull("The real Android VPN permission must be granted", PhoneVpnManager.permissionIntent(context))
            assertNotNull(PhoneVpnManager.start(context, config.toString(), lease.getString("expires_at")))
            val deadline = System.nanoTime() + 80_000_000_000L
            while (System.nanoTime() < deadline && PhoneVpnManager.state.value.status == PhoneVpnStatus.CONNECTING) Thread.sleep(100)
            val state = PhoneVpnManager.state.value
            assertEquals("Actual production native tunnel failed: " + (state.errorCode ?: "none"), PhoneVpnStatus.CONNECTED, state.status)
            assertTrue(state.strictMode)
            assertTrue(state.systemLockdown)
            assertEquals(version, state.receivedPolicyVersion)
            assertEquals(version, state.appliedPolicyVersion)
            assertEquals("applied", state.policyApplicationStatus)
            assertNotNull(state.oldConnectionsResetAtMillis)
            val protection = TeaVpnService.systemProtection()
            assertTrue(protection.first && protection.second)
            val cm = context.getSystemService(ConnectivityManager::class.java)
            val vpn = cm.activeNetwork!!
            assertTrue(cm.getNetworkCapabilities(vpn)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true)
            val observation = https("teavpn.cc", "/api/pinned-ru/egress-observation", "GET", null, null, address = freshManagedDns("teavpn.cc", vpn), network = vpn, closeDelimited = true)
            assertEquals(200, observation.first)
            val observed = JSONObject(observation.second)
            assertEquals("teavpn-controlled-endpoint", observed.getString("source"))
            assertEquals(fixture.getString("expected_foreign_ip"), observed.getString("exit_ip"))
            // A trusted TLS response is evidence of a connection, not a claim
            // that this public service's catalog scenario is VERIFIED/AVAILABLE.
            val pinned = https("ozon.ru", "/", "GET", null, null, maximum = 8192, address = freshManagedDns("ozon.ru", vpn), headersOnly = true, network = vpn)
            assertTrue("Mandatory-domain TLS request must return an HTTP response", pinned.first in 100..599)
            report("MANAGED_DESTINATIONS_READY", JSONObject().put("strict", true).put("system_lockdown", true)
                .put("foreign_de_egress_verified", true).put("mandatory_http_status", pinned.first))
            val application = JSONObject().put("received_policy_version", state.receivedPolicyVersion)
                .put("applied_policy_version", state.appliedPolicyVersion).put("policy_application_status", "applied")
                .put("old_connections_reset_at", state.oldConnectionsResetAtMillis!! / 1000.0)
            api("/devices/heartbeat", JSONObject().put("vpn_connected", true).put("policy_application", application), token, address = freshManagedDns("teavpn.cc", vpn), network = vpn)
            report("NATIVE_ROUTE_READY", JSONObject().put("nonce", nonce).put("device_id", login.getString("device_id"))
                .put("policy_version", version).put("strict", true).put("system_lockdown", true)
                .put("foreign_egress_verified", true).put("mandatory_http_status", pinned.first))
            // The normal production collector/ACK is verified independently.
            // No traffic values or operator receipt are invented by this test.
            val hold = InstrumentationRegistry.getArguments().getString("officialGatewayHoldSeconds")?.toLongOrNull()?.coerceIn(0, 90) ?: 30
            Thread.sleep(hold * 1000)
        } finally {
            PhoneVpnManager.stop(context)
            val deadline = System.nanoTime() + 15_000_000_000L
            while (System.nanoTime() < deadline && PhoneVpnManager.state.value.status != PhoneVpnStatus.DISCONNECTED) Thread.sleep(50)
            assertEquals(PhoneVpnStatus.DISCONNECTED, PhoneVpnManager.state.value.status)
        }
    }

    @Test fun httpFramingStopsAtCompleteBodyAndStillRejectsBrokenBodyTls() {
        val header = "HTTP/1.1 200 OK\r\nContent-Length: 17\r\n\r\n".toByteArray()
        val body = "{\"accepted\":true}".toByteArray()
        assertEquals(17, body.size)
        fun transport(payload: ByteArray): Socket {
            val input = object : java.io.InputStream() {
                private var offset = 0
                override fun read(): Int = error("Use bounded block reads")
                override fun read(output: ByteArray, start: Int, length: Int): Int {
                    if (offset >= payload.size) throw javax.net.ssl.SSLProtocolException("Injected trailing or incomplete TLS failure")
                    val count = minOf(length, payload.size - offset)
                    payload.copyInto(output, start, offset, offset + count);offset += count;return count
                }
            }
            return object : Socket() { override fun getInputStream() = input }
        }
        val complete = header + body
        assertArrayEquals(complete, readBounded(transport(complete), 8192, JSONObject().put("scope", "framing_fixture")))
        try {
            readBounded(transport(header + body.copyOf(8)), 8192, JSONObject().put("scope", "framing_fixture"))
            fail("TLS failure before the declared response body must propagate")
        } catch (_: javax.net.ssl.SSLProtocolException) { /* Required fail-closed behavior. */ }
        val closeFrame = "HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n".toByteArray() + body
        val closedInput = java.io.ByteArrayInputStream(closeFrame)
        val closeSocket = object : Socket() { override fun getInputStream() = closedInput }
        assertArrayEquals(closeFrame, readBounded(closeSocket, 8192, JSONObject().put("allow_close_delimited", true)))
        try { readBounded(transport(closeFrame),8192,JSONObject().put("allow_close_delimited",true));fail("Close-delimited TLS error must propagate") }
        catch (_: javax.net.ssl.SSLProtocolException) { }
        val shortInput = java.io.ByteArrayInputStream(header + body.copyOf(8))
        val prematureEof = object : Socket() { override fun getInputStream() = shortInput }
        try { readBounded(prematureEof, 8192, JSONObject());fail("Premature clean EOF must fail") }
        catch (_: IllegalArgumentException) { }
        assertArrayEquals(complete, readBounded(transport("HTTP/1.1 100 Continue\r\n\r\n".toByteArray()+complete),8192,JSONObject()))
        for (extra in listOf("Content-Length: 17\r\n", "Transfer-Encoding: chunked\r\n")) {
            val ambiguous = "HTTP/1.1 200 OK\r\nContent-Length: 17\r\n" + extra + "\r\n"
            try { readBounded(transport(ambiguous.toByteArray()+body),8192,JSONObject());fail("Ambiguous framing must fail") }
            catch (_: IllegalArgumentException) { }
        }
    }

    private fun report(stage: String, value: JSONObject) {
        InstrumentationRegistry.getInstrumentation().sendStatus(0, Bundle().apply {
            putString("stream", "\nOFFICIAL_PILOT_$stage " + value.toString() + "\n")
        })
    }

    private fun api(path: String, body: JSONObject, token: String? = null, address: String? = null, network: Network? = null): JSONObject {
        require(path in setOf("/auth/email", "/vpn/config", "/devices/heartbeat"))
        val response = https("teavpn.cc", "/api/mobile/v1$path", "POST", body.toString(), token, address = address, network = network)
        assertEquals("Production API status for $path", 200, response.first)
        return JSONObject(response.second)
    }

    private fun https(host: String, path: String, method: String, body: String?, token: String?, maximum: Int = 262144, address: String? = null, headersOnly: Boolean = false, network: Network? = null, closeDelimited: Boolean = false): Pair<Int, String> {
        require(host in setOf("teavpn.cc", "ozon.ru") && path.startsWith('/') && method in setOf("GET", "POST"))
        require(!closeDelimited || (host == "teavpn.cc" && path == "/api/pinned-ru/egress-observation" && method == "GET"))
        val encoded = body?.toByteArray(Charsets.UTF_8)
        val transport = Socket()
        network?.bindSocket(transport)
        try { transport.connect(InetSocketAddress(address ?: host, 443), 8_000) }
        catch (failure: Throwable) { transport.close(); throw failure }
        val socket = try { (SSLSocketFactory.getDefault() as SSLSocketFactory).createSocket(transport, host, 443, true) as SSLSocket }
        catch (failure: Throwable) { transport.close(); throw failure }
        socket.use {
            it.soTimeout = 10_000
            it.sslParameters = it.sslParameters.apply { endpointIdentificationAlgorithm = "HTTPS" }
            it.startHandshake() // Default Android CA validation; no fixture CA/TLS bypass.
            val header = buildString {
                append("$method $path HTTP/1.0\r\nHost: $host\r\nConnection: close\r\nAccept: application/json\r\n")
                if (encoded != null) append("Content-Type: application/json\r\nContent-Length: ${encoded.size}\r\n")
                if (token != null) append("Authorization: Bearer $token\r\n")
                append("\r\n")
            }
            it.outputStream.write(header.toByteArray(Charsets.US_ASCII))
            if (encoded != null) it.outputStream.write(encoded)
            it.outputStream.flush()
            val raw = readBounded(it, maximum + 8192, JSONObject().put("host", host).put("path", path).put("method", method).put("body_limit", maximum).put("response_headers_only", headersOnly).put("allow_close_delimited", closeDelimited)).toString(Charsets.UTF_8)
            val split = raw.indexOf("\r\n\r\n")
            require(split in 1..8192) { "Invalid bounded HTTPS response headers" }
            val status = raw.substringBefore("\r\n").split(' ')[1].toInt()
            return status to raw.substring(split + 4).take(maximum)
        }
    }

    /** Bypass only the Java pre-login DNS cache; packets still cross the actual VPN TUN. */
    private fun freshManagedDns(name: String, network: Network): String = DatagramSocket().use { socket ->
        network.bindSocket(socket)
        socket.soTimeout = 5_000
        val request = byteArrayOf(0, 42, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0) +
            name.split('.').flatMap { label -> listOf(label.length.toByte()) + label.toByteArray().toList() }.toByteArray() +
            byteArrayOf(0, 0, 1, 0, 1)
        socket.send(DatagramPacket(request, request.size, InetAddress.getByName("1.1.1.1"), 53))
        val reply = DatagramPacket(ByteArray(2048), 2048);socket.receive(reply)
        assertTrue("Actual managed DNS response", reply.length > request.size)
        assertEquals(0, reply.data[3].toInt() and 15)
        assertEquals(1, ((reply.data[6].toInt() and 255) shl 8) or (reply.data[7].toInt() and 255))
        val address = reply.data.copyOfRange(reply.length - 4, reply.length)
        assertEquals("Managed DNS must issue a synthetic address", 198, address[0].toInt() and 255)
        assertTrue((address[1].toInt() and 255) in 18..19)
        InetAddress.getByAddress(address).hostAddress!!
    }

    private fun memoryFixture(): JSONObject = Socket().use {
        it.connect(InetSocketAddress("127.0.0.1", 18888), 5000);it.soTimeout = 5000
        it.outputStream.write("GET /official-pilot HTTP/1.0\r\nHost: localhost\r\n\r\n".toByteArray(Charsets.US_ASCII))
        val raw = readBounded(it, 32768).toString(Charsets.UTF_8)
        require(raw.startsWith("HTTP/1.0 200 ")) { "Private owned in-memory fixture unavailable" }
        JSONObject(raw.substringAfter("\r\n\r\n"))
    }

    private fun readBounded(socket: Socket, maximum: Int, diagnostic: JSONObject? = null): ByteArray {
        val bytes = ByteArrayOutputStream();val buffer = ByteArray(4096)
        var cleanEof = false;var closeHeaderStart: Int? = null;var closeBodyStart: Int? = null
        while (bytes.size() < maximum) {
            val count = try { socket.inputStream.read(buffer, 0, minOf(buffer.size, maximum - bytes.size())) }
            catch (failure: javax.net.ssl.SSLException) {
                if (diagnostic != null) {
                    val partial = bytes.toByteArray().toString(Charsets.ISO_8859_1)
                    val headerEnd = partial.indexOf("\r\n\r\n")
                    val headers = if (headerEnd >= 0) partial.substring(0, headerEnd) else ""
                    val length = Regex("(?im)^Content-Length: *([0-9]+)$").find(headers.replace("\r", ""))?.groupValues?.get(1)?.toLongOrNull()
                    report("TLS_READ_FAILURE", JSONObject(diagnostic.toString()).put("authenticated_bytes_before_error", bytes.size())
                        .put("complete_headers", headerEnd >= 0).put("http_status", headers.substringBefore("\r\n").take(64))
                        .put("declared_body_bytes", length).put("received_body_bytes", if (headerEnd >= 0) bytes.size()-headerEnd-4 else 0)
                        .put("exception_type", failure.javaClass.simpleName))
                }
                throw failure
            }
            if (count < 0) { cleanEof = true;break }
            bytes.write(buffer, 0, count)
            if (diagnostic != null) {
                val data = bytes.toByteArray();val text = data.toString(Charsets.ISO_8859_1)
                var headerStart = 0;var interim = 0
                while (true) {
                    val headerEnd = text.indexOf("\r\n\r\n", headerStart)
                    if (headerEnd < 0) break
                    require(headerEnd <= 8192) { "Bounded HTTP response headers required" }
                    val headers = text.substring(headerStart, headerEnd).replace("\r", "")
                    val status = Regex("^HTTP/1\\.[01] ([0-9]{3})(?: |$)").find(headers)?.groupValues?.get(1)?.toInt()
                        ?: error("Invalid HTTP response status")
                    if (status in 100..199) {
                        require(status != 101 && ++interim <= 4) { "Unsupported HTTP protocol switch or interim count" }
                        headerStart = headerEnd + 4;continue
                    }
                    require(status in 200..599) { "Invalid final HTTP response status" }
                    val lengths = headers.lineSequence().filter { it.substringBefore(':').equals("Content-Length", true) }.toList()
                    require(lengths.size <= 1) { "Ambiguous HTTP response length" }
                    val transferEncoding = headers.lineSequence().any { it.substringBefore(':').equals("Transfer-Encoding", true) }
                    require(!transferEncoding || lengths.isEmpty()) { "Ambiguous HTTP response framing" }
                    val bodyLength = lengths.singleOrNull()?.substringAfter(':')?.trim()?.let { value ->
                        require(value.matches(Regex("[0-9]+"))) { "Invalid HTTP response length" }
                        value.toLongOrNull() ?: error("Invalid HTTP response length")
                    }
                    if (diagnostic.optBoolean("response_headers_only")) return data.copyOfRange(headerStart, headerEnd + 4)
                    if (!transferEncoding && bodyLength == null && diagnostic.optBoolean("allow_close_delimited")) {
                        closeHeaderStart = headerStart;closeBodyStart = headerEnd + 4;break
                    }
                    require(!transferEncoding && bodyLength != null) { "Content-Length required for this bounded JSON endpoint" }
                    require(bodyLength <= diagnostic.optInt("body_limit", maximum)) { "HTTP response body exceeded its bound" }
                    val frameLength = headerEnd + 4 + bodyLength.toInt()
                    require(frameLength <= maximum) { "Bounded HTTP response frame required" }
                    if (data.size >= frameLength) return data.copyOfRange(headerStart, frameLength)
                    break
                }
            }
        }
        if (diagnostic != null && cleanEof && closeHeaderStart != null && closeBodyStart != null) {
            require(bytes.size()-closeBodyStart <= diagnostic.optInt("body_limit", maximum)) { "Close-delimited body exceeded its bound" }
            return bytes.toByteArray().copyOfRange(closeHeaderStart, bytes.size())
        }
        require(diagnostic == null) { "Incomplete bounded HTTP response body or headers" }
        return bytes.toByteArray()
    }
}
