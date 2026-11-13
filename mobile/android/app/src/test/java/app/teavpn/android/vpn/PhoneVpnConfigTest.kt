package app.teavpn.android.vpn

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class PhoneVpnConfigTest {
    @Test fun guardRuntimeHasOnlyLocalPacketSink() {
        val value = JSONObject(PhoneVpnConfig.blocking(42))
        assertEquals("42", value.getJSONObject("env").getString("xray.tun.fd"))
        assertEquals("tun", value.getJSONArray("inbounds").getJSONObject(0).getString("protocol"))
        val outbounds = value.getJSONArray("outbounds")
        assertEquals(1, outbounds.length())
        assertEquals("blackhole", outbounds.getJSONObject(0).getString("protocol"))
        assertFalse(value.has("dns"))
    }
    @Test fun enforcementChangeRequiresRenewalRestartEvenForSameNode() {
        val legacy = source()
        val managed = JSONObject(legacy.toString()).put("teavpn", JSONObject().put("kill_switch", true))
        assertEquals(PhoneVpnConfig.prepare(legacy.toString(), 42), PhoneVpnConfig.prepare(managed.toString(), 42))
        assertNotEquals(PhoneVpnConfig.fingerprint(legacy.toString()), PhoneVpnConfig.fingerprint(managed.toString()))
        managed.getJSONObject("teavpn").put("kill_switch", false)
        assertEquals(PhoneVpnConfig.fingerprint(legacy.toString()), PhoneVpnConfig.fingerprint(managed.toString()))
    }
    private fun source(): JSONObject = JSONObject().put("outbounds", JSONArray().put(JSONObject()
        .put("tag", "proxy").put("protocol", "vless")
        .put("settings", JSONObject().put("vnext", JSONArray().put(JSONObject()
            .put("address", "example.com").put("port", 443)
            .put("users", JSONArray().put(JSONObject().put("id", "0a647770-b831-43ab-82f4-a0d99728ab14").put("encryption", "none"))))))
        .put("streamSettings", JSONObject().put("network", "tcp").put("security", "reality")
            .put("realitySettings", JSONObject().put("serverName", "example.com").put("publicKey", "example")))))

    @Test fun onlyTheSelectedTransportEntersRuntime() {
        val source = source().apply {
            put("env", JSONObject().put("xray.location.asset", "/unsafe"))
            put("log", JSONObject().put("access", "/unsafe"))
            put("inbounds", JSONArray().put(JSONObject().put("listen", "0.0.0.0").put("port", 8080)))
            put("metrics", JSONObject().put("listen", "0.0.0.0:8081"))
            put("routing", JSONObject().put("rules", JSONArray().put(JSONObject().put("outboundTag", "direct"))))
            getJSONArray("outbounds").put(JSONObject().put("protocol", "freedom").put("tag", "direct"))
            getJSONArray("outbounds").put(JSONObject().put("protocol", "blackhole").put("tag", "block"))
        }
        val runtime = JSONObject(PhoneVpnConfig.prepare(source.toString(), 42))
        assertEquals("42", runtime.getJSONObject("env").getString("xray.tun.fd"))
        assertEquals(1, runtime.getJSONObject("env").length())
        assertEquals("none", runtime.getJSONObject("log").getString("loglevel"))
        assertFalse(runtime.has("metrics"))
        assertEquals(1, runtime.getJSONArray("outbounds").length())
        assertEquals("tea-proxy", runtime.getJSONArray("outbounds").getJSONObject(0).getString("tag"))
        assertEquals("tun", runtime.getJSONArray("inbounds").getJSONObject(0).getString("protocol"))
        assertEquals(0, runtime.getJSONObject("routing").getJSONArray("rules").length())
    }

    @Test fun removesNativeInterfaceAndProxyChains() {
        val source = source()
        val outbound = source.getJSONArray("outbounds").getJSONObject(0)
        outbound.put("sendThrough", "127.0.0.1")
        outbound.put("proxySettings", JSONObject().put("tag", "direct"))
        outbound.getJSONObject("streamSettings").put("sockopt", JSONObject().put("interface", "wlan0"))
        val runtime = JSONObject(PhoneVpnConfig.prepare(source.toString(), 42)).getJSONArray("outbounds").getJSONObject(0)
        assertFalse(runtime.has("sendThrough"))
        assertFalse(runtime.has("proxySettings"))
        assertFalse(runtime.getJSONObject("streamSettings").has("sockopt"))
    }

    @Test fun supportsXhttpTlsWithoutDisablingCertificateValidation() {
        val source = source()
        source.getJSONArray("outbounds").getJSONObject(0).getJSONObject("streamSettings").apply {
            put("network", "xhttp"); put("security", "tls")
            put("tlsSettings", JSONObject().put("serverName", "example.com"))
            put("xhttpSettings", JSONObject().put("path", "/example").put("mode", "auto"))
        }
        assertEquals("xhttp", JSONObject(PhoneVpnConfig.prepare(source.toString(), 42))
            .getJSONArray("outbounds").getJSONObject(0).getJSONObject("streamSettings").getString("network"))
    }

    @Test fun rejectsUnencryptedTransport() = rejects {
        it.getJSONArray("outbounds").getJSONObject(0).getJSONObject("streamSettings").put("security", "none")
    }
    @Test fun rejectsInsecureTls() = rejects {
        it.getJSONArray("outbounds").getJSONObject(0).getJSONObject("streamSettings").apply {
            put("security", "tls"); put("tlsSettings", JSONObject().put("allowInsecure", true))
        }
    }
    @Test fun rejectsMultipleCredentials() = rejects {
        it.getJSONArray("outbounds").put(JSONObject(it.getJSONArray("outbounds").getJSONObject(0).toString()))
    }
    @Test fun rejectsArbitraryProtocol() = rejects {
        it.getJSONArray("outbounds").put(JSONObject().put("protocol", "socks"))
    }
    @Test fun rejectsInvalidPort() = rejects {
        it.getJSONArray("outbounds").getJSONObject(0).getJSONObject("settings").getJSONArray("vnext").getJSONObject(0).put("port", 70000)
    }
    @Test fun rejectsInvalidUuid() = rejects {
        it.getJSONArray("outbounds").getJSONObject(0).getJSONObject("settings").getJSONArray("vnext").getJSONObject(0)
            .getJSONArray("users").getJSONObject(0).put("id", "not-a-uuid")
    }
    @Test fun rejectsInvalidFdAndOversizedInput() {
        for ((config, fd) in listOf(source().toString() to -1, " ".repeat(PhoneVpnConfig.MAX_CONFIG_BYTES + 1) to 42)) {
            try { PhoneVpnConfig.prepare(config, fd); fail("invalid input accepted") } catch (_: IllegalArgumentException) { }
        }
    }
    private fun rejects(mutate: (JSONObject) -> Unit) {
        val source = source().also(mutate)
        try { PhoneVpnConfig.prepare(source.toString(), 42); fail("unsafe config accepted") } catch (_: IllegalArgumentException) { }
    }
}
