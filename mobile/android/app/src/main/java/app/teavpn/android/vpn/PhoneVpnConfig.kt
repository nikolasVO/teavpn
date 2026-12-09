package app.teavpn.android.vpn

import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID
import java.security.MessageDigest

/** The account API supplies one selected node. Never execute listeners, file paths or env from it. */
internal object PhoneVpnConfig {
    const val MTU = 1400
    const val DNS = "1.1.1.1"
    const val MAX_CONFIG_BYTES = 256 * 1024

    /** Local packet sink: no endpoint, resolver, direct outbound or credentials. */
    fun blocking(tunFd: Int): String {
        require(tunFd >= 0) { "invalid_tun_fd" }
        return JSONObject().apply {
            put("log", JSONObject().put("loglevel", "none").put("access", "none").put("error", "none"))
            put("env", JSONObject().put("xray.tun.fd", tunFd.toString()))
            put("inbounds", JSONArray().put(JSONObject().put("protocol", "tun").put("tag", "tea-tun")
                .put("settings", JSONObject().put("name", "teavpn").put("mtu", MTU))))
            put("outbounds", JSONArray().put(JSONObject().put("tag", "block").put("protocol", "blackhole")))
            put("routing", JSONObject().put("domainStrategy", "AsIs").put("rules", JSONArray()))
        }.toString()
    }

    fun fingerprint(source: String): String {
        val guarded = JSONObject(source).optJSONObject("teavpn")?.optBoolean("kill_switch", false) == true
        // Enforcement changes restart through the safe path even for an
        // identical transport. Unrelated cloud metadata never enters native code.
        val metadata = JSONObject(source).optJSONObject("teavpn")
        val strict = metadata?.has("pinned_ru") == true
        // The placeholder is used only to compare configurations before the
        // service supplies its private local allocator directory.
        val gost = GostProfile.parseAll(source)
        val value = prepare(source, 0, strictVerified = strict,
            persistentFakeDnsStateDir = if (strict) "/teavpn-local-fingerprint" else null,
            gostLocalPorts = gost.mapIndexed { index, profile -> profile.host to index + 1 }.toMap()) + "\u0000kill_switch=" + guarded +
            "\u0000gost=" + gost.joinToString("\u0000") { it.fingerprint } +
            // A changed key/signature must also return through verification;
            // lease renewal cannot reuse a core just because payload matches.
            (metadata?.optJSONObject("pinned_ru")?.toString() ?: "")
        return MessageDigest.getInstance("SHA-256").digest(value.toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }
    }

    fun prepare(source: String, tunFd: Int, strictVerified: Boolean = false,
                persistentFakeDnsStateDir: String? = null, mandatoryDomains: Set<String> = emptySet(),
                safeRuOnly: Boolean = false, gostLocalPort: Int? = null,
                gostLocalPorts: Map<String, Int> = emptyMap()): String {
        require(tunFd >= 0) { "invalid_tun_fd" }
        require(source.toByteArray(Charsets.UTF_8).size in 1..MAX_CONFIG_BYTES) { "invalid_config_size" }
        val sourceConfig = JSONObject(source)
        val gost = GostProfile.parseAll(source)
        val localPorts = if (gostLocalPort != null) {
            require(gost.size == 1 && gostLocalPorts.isEmpty()) { "gost_bridge_required" }
            mapOf(gost.single().host to gostLocalPort)
        } else gostLocalPorts
        require(localPorts.keys == gost.map { it.host }.toSet()) { "gost_bridge_required" }
        require(localPorts.values.all { it in 1..65535 }) { "gost_invalid_local_port" }
        val strict = sourceConfig.optJSONObject("teavpn")?.has("pinned_ru") == true
        require(!strict || strictVerified) { "pinned_policy_not_verified" }
        require(!strict || persistentFakeDnsStateDir?.let { java.io.File(it).isAbsolute } == true) { "pinned_allocator_unavailable" }
        val candidates = sourceConfig.getJSONArray("outbounds")
        require(candidates.length() in 1..3) { "expected_selected_node" }
        val transports = (0 until candidates.length()).map { candidates.getJSONObject(it) }
        require(transports.all { it.optString("protocol") in setOf("vless", "freedom", "blackhole") }) { "unsupported_protocol" }
        val selected = transports.filter { it.optString("protocol") == "vless" }
        require(selected.size == 1) { "expected_selected_node" }
        val proxy = JSONObject(selected.single().toString())
        require(proxy.optString("protocol") == "vless") { "unsupported_protocol" }
        val endpoints = proxy.getJSONObject("settings").getJSONArray("vnext")
        require(endpoints.length() == 1) { "invalid_endpoint" }
        val endpoint = endpoints.getJSONObject(0)
        require(endpoint.getString("address").let { it.isNotBlank() && it.length <= 253 && !it.any(Char::isWhitespace) }) { "invalid_endpoint" }
        require(endpoint.getInt("port") in 1..65535) { "invalid_endpoint" }
        val users = endpoint.getJSONArray("users")
        require(users.length() == 1) { "invalid_credentials" }
        val user = users.getJSONObject(0)
        UUID.fromString(user.getString("id"))
        require(user.optString("encryption", "none") == "none") { "unsupported_encryption" }
        val stream = proxy.getJSONObject("streamSettings")
        require(stream.optString("network") in setOf("tcp", "xhttp")) { "unsupported_transport" }
        require(stream.optString("security") in setOf("tls", "reality")) { "unencrypted_transport" }
        if (stream.optString("security") == "tls") {
            val tls = stream.getJSONObject("tlsSettings")
            require(!tls.optBoolean("allowInsecure", false)) { "insecure_tls" }
            require(!tls.optBoolean("allowInsecureIfPinnedPeerCertificate", false)) { "insecure_tls" }
        }
        // Proxy source owns only its transport and credentials. Never carry API/metrics/file env,
        // arbitrary dialerProxy chains, interface bindings or native local listeners into Android.
        proxy.remove("proxySettings")
        proxy.remove("sendThrough")
        stream.remove("sockopt")
        // Compile and validate all server policies before applying owned local endpoints.
        // Resilience rebuilds its transports below, so rewrite after that projection.
        proxy.put("tag", "tea-proxy")
        val runtime = JSONObject().apply {
            put("log", JSONObject().put("loglevel", "none").put("access", "none").put("error", "none"))
            put("env", JSONObject().put("xray.tun.fd", tunFd.toString()))
            put("inbounds", JSONArray().put(JSONObject().apply {
                put("protocol", "tun")
                put("tag", "tea-tun")
                put("settings", JSONObject().put("name", "teavpn").put("mtu", MTU))
                put("sniffing", JSONObject().put("enabled", true).put("routeOnly", true)
                    .put("destOverride", JSONArray(listOf("http", "tls", "quic"))))
            }))
            put("outbounds", JSONArray().put(proxy))
            // No direct fallback: IPv4, IPv6 and DNS from the Android TUN use this same node.
            put("routing", JSONObject().put("domainStrategy", "AsIs").put("rules", JSONArray()))
        }
        if (strict) {
            runtime.getJSONObject("env").put("TEAVPN_FAKEDNS_STATE_DIR", persistentFakeDnsStateDir)
                .put("TEAVPN_FAKEDNS_MANDATORY_DOMAINS", JSONArray(mandatoryDomains.sorted()).toString())
                .put("TEAVPN_FAKEDNS_SAFE_RU_ONLY", if (safeRuOnly) "1" else "0")
            runtime.put("fakedns", JSONArray().put(JSONObject().put("ipPool", "198.18.0.0/15").put("poolSize", 65535)))
            runtime.put("dns", JSONObject().put("queryStrategy", "UseIPv4").put("servers", JSONArray().put("fakedns")))
            runtime.getJSONArray("inbounds").getJSONObject(0).put("sniffing", JSONObject().put("enabled", true)
                .put("destOverride", JSONArray().put("fakedns")).put("metadataOnly", true).put("routeOnly", false))
            runtime.getJSONArray("outbounds").put(JSONObject().put("tag", "block").put("protocol", "blackhole"))
                .put(JSONObject().put("tag", "dns-out").put("protocol", "dns").put("settings", JSONObject().put("nonIPQuery", "drop")))
            runtime.getJSONObject("routing").put("rules", JSONArray()
                .put(JSONObject().put("type", "field").put("port", "53").put("outboundTag", "dns-out"))
                .put(JSONObject().put("type", "field").put("ip", JSONArray(listOf("198.18.0.0/15", "fc00::/18", "::/0"))).put("outboundTag", "block"))
                .put(JSONObject().put("type", "field").put("network", "tcp,udp").put("outboundTag", "tea-proxy")))
        }
        val result = ResilientVpnConfig.apply(runtime, sourceConfig, tunFd)
        val finalNodes = result.getJSONArray("outbounds")
        for (index in 0 until finalNodes.length()) {
            val node = finalNodes.getJSONObject(index)
            if (node.optString("protocol") != "vless") continue
            val peer = node.getJSONObject("settings").getJSONArray("vnext").getJSONObject(0)
            localPorts[peer.getString("address")]?.let { port ->
                peer.put("address", "127.0.0.1").put("port", port)
            }
        }
        return result.toString()
    }
}
