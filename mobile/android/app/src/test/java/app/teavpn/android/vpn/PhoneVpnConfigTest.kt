package app.teavpn.android.vpn

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class PhoneVpnConfigTest {
    private fun gostSource(): JSONObject = source().apply {
        getJSONArray("outbounds").getJSONObject(0).getJSONObject("settings").getJSONArray("vnext")
            .getJSONObject(0).put("address", "195.38.165.81")
        put("teavpn", JSONObject().put("gost_tls", JSONObject().put("version", 1).put("host", "195.38.165.81")
            .put("port", 24443).put("server_name", "gost.teavpn.cc")
            .put("server_certificate_pem", "-----BEGIN CERTIFICATE-----\n" + "A".repeat(100) + "\n-----END CERTIFICATE-----\n")))
    }
    @Test fun gostRequiresOwnedBridgeAndPreservesRealityAndIdentity() {
        val source = gostSource()
        assertThrows(IllegalArgumentException::class.java) { PhoneVpnConfig.prepare(source.toString(), 42) }
        val output = JSONObject(PhoneVpnConfig.prepare(source.toString(), 42, gostLocalPort = 12345))
        val node = output.getJSONArray("outbounds").getJSONObject(0)
        val peer = node.getJSONObject("settings").getJSONArray("vnext").getJSONObject(0)
        assertEquals("127.0.0.1", peer.getString("address")); assertEquals(12345, peer.getInt("port"))
        assertEquals("0a647770-b831-43ab-82f4-a0d99728ab14", peer.getJSONArray("users").getJSONObject(0).getString("id"))
        assertEquals("reality", node.getJSONObject("streamSettings").getString("security"))
        assertEquals("195.38.165.81", source.getJSONArray("outbounds").getJSONObject(0)
            .getJSONObject("settings").getJSONArray("vnext").getJSONObject(0).getString("address"))
    }
    @Test fun gostCannotRedirectEndpointsOrDowngradeSignedPolicies() {
        val value = gostSource()
        value.getJSONObject("teavpn").getJSONObject("gost_tls").put("host", "8.8.8.8")
        assertThrows(IllegalArgumentException::class.java) { GostProfile.parse(value.toString()) }
        for (marker in listOf("pinned_ru", "resilience")) {
            val guarded = gostSource(); guarded.getJSONObject("teavpn").put(marker, JSONObject())
            assertThrows(IllegalArgumentException::class.java) { GostProfile.parse(guarded.toString()) }
        }
    }
    @Test fun gostCertificateRotationChangesLeaseFingerprint() {
        val source = gostSource(); val first = PhoneVpnConfig.fingerprint(source.toString())
        source.getJSONObject("teavpn").getJSONObject("gost_tls").put("server_certificate_pem",
            "-----BEGIN CERTIFICATE-----\n" + "B".repeat(100) + "\n-----END CERTIFICATE-----\n")
        assertNotEquals(first, PhoneVpnConfig.fingerprint(source.toString()))
    }
    @Test fun gostV2WrapsEveryRussianRouteAndPreservesForeignFallbackIsolation() {
        val config = gostSource()
        val first = config.getJSONArray("outbounds").getJSONObject(0)
        val second = JSONObject(first.toString())
        second.getJSONObject("settings").getJSONArray("vnext").getJSONObject(0).put("address", "193.106.175.39")
        val foreign = JSONObject(first.toString())
        foreign.getJSONObject("settings").getJSONArray("vnext").getJSONObject(0).put("address", "166.88.4.145")
        val metadata = config.getJSONObject("teavpn")
        val descriptor = metadata.getJSONObject("gost_tls")
        val alternate = JSONObject(descriptor.toString()).put("host", "193.106.175.39")
        metadata.put("gost_tls", JSONObject().put("version", 2).put("entries", JSONArray().put(descriptor).put(alternate)))
        metadata.put("resilience", JSONObject().put("version", 1).put("ru_routes", JSONArray().put(first).put(second))
            .put("foreign_routes", JSONArray().put(foreign)).put("blocked_domains", JSONArray().put("ozon.ru")))
        val text = config.toString()
        assertEquals(2, GostProfile.parseAll(text).size)
        assertThrows(IllegalArgumentException::class.java) { PhoneVpnConfig.prepare(text, 42) }
        val runtime = JSONObject(PhoneVpnConfig.prepare(text, 42, gostLocalPorts = mapOf("195.38.165.81" to 12345, "193.106.175.39" to 12346)))
        val nodes = runtime.getJSONArray("outbounds")
        val vless = (0 until nodes.length()).map { nodes.getJSONObject(it) }.filter { it.optString("protocol") == "vless" }
        val peers = vless.map { it.getJSONObject("settings").getJSONArray("vnext").getJSONObject(0) }
        assertEquals(listOf(12345, 12346, 443), peers.map { it.getInt("port") })
        assertEquals(listOf("127.0.0.1", "127.0.0.1", "166.88.4.145"), peers.map { it.getString("address") })
        val balancers = runtime.getJSONObject("routing").getJSONArray("balancers")
        assertEquals("block", balancers.getJSONObject(0).getString("fallbackTag"))
        assertEquals("tea-emergency", balancers.getJSONObject(1).getString("fallbackTag"))
        assertEquals(text, config.toString())
        alternate.put("host", "8.8.8.8")
        assertThrows(IllegalArgumentException::class.java) { GostProfile.parseAll(config.toString()) }
    }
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
    @Test fun foreignFallbackCannotCarryRussianOnlyDomainsOrCreateWanBypass() {
        val source = source()
        val transport = source.getJSONArray("outbounds").getJSONObject(0)
        source.put("teavpn", JSONObject().put("kill_switch", true).put("resilience", JSONObject()
            .put("version", 1).put("ru_routes", JSONArray().put(transport))
            .put("foreign_routes", JSONArray().put(JSONObject(transport.toString())))
            .put("blocked_domains", JSONArray().put("ozon.ru"))))
        val runtime = JSONObject(PhoneVpnConfig.prepare(source.toString(), 42))
        val balancers = runtime.getJSONObject("routing").getJSONArray("balancers")
        assertEquals("block", balancers.getJSONObject(0).getString("fallbackTag"))
        assertEquals("tea-emergency", balancers.getJSONObject(1).getString("fallbackTag"))
        assertEquals("block", balancers.getJSONObject(2).getString("fallbackTag"))
        val rules = runtime.getJSONObject("routing").getJSONArray("rules")
        val mandatory = (0 until rules.length()).map { rules.getJSONObject(it) }.first { it.has("domain") }
        assertEquals("tea-ru-only", mandatory.getString("balancerTag"))
        val outbounds = runtime.getJSONArray("outbounds")
        assertFalse((0 until outbounds.length()).any { outbounds.getJSONObject(it).getString("protocol") == "freedom" })
        val changed = JSONObject(source.toString())
        changed.getJSONObject("teavpn").getJSONObject("resilience").getJSONArray("blocked_domains").put("vk.ru")
        assertNotEquals(PhoneVpnConfig.fingerprint(source.toString()), PhoneVpnConfig.fingerprint(changed.toString()))
        transport.getJSONObject("streamSettings").put("security", "none")
        try { PhoneVpnConfig.prepare(source.toString(), 42); fail("unsafe fallback accepted") } catch (_: IllegalArgumentException) { }
    }
    private fun rejects(mutate: (JSONObject) -> Unit) {
        val source = source().also(mutate)
        try { PhoneVpnConfig.prepare(source.toString(), 42); fail("unsafe config accepted") } catch (_: IllegalArgumentException) { }
    }
}
