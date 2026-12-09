package app.teavpn.android.vpn

import android.net.VpnService
import app.teavpn.android.BuildConfig
import org.json.JSONObject

internal data class GostProfile(val host: String, val port: Int, val certificate: String) {
    val fingerprint: String get() = "$host\u0000$port\u0000$certificate"
    companion object {
        fun parse(source: String): GostProfile? = parseAll(source).singleOrNull()
        fun parseAll(source: String): List<GostProfile> {
            require(source.toByteArray(Charsets.UTF_8).size in 1..PhoneVpnConfig.MAX_CONFIG_BYTES)
            val root = JSONObject(source)
            val metadata = root.optJSONObject("teavpn") ?: return emptyList()
            if (!metadata.has("gost_tls")) return emptyList()
            require(!metadata.has("pinned_ru")) { "gost_policy_unsupported" }
            val envelope = metadata.getJSONObject("gost_tls")
            val values = when (envelope.opt("version")) {
                1 -> { require(!metadata.has("resilience")); listOf(envelope) }
                2 -> {
                    require(envelope.keys().asSequence().toSet() == setOf("version", "entries"))
                    val rows = envelope.getJSONArray("entries"); require(rows.length() in 1..8)
                    (0 until rows.length()).map { rows.getJSONObject(it) }
                }
                else -> error("unsupported_gost_version")
            }
            val nodes = root.getJSONArray("outbounds")
            val transports = (0 until nodes.length()).map { nodes.getJSONObject(it) }.toMutableList()
            metadata.optJSONObject("resilience")?.let { spec ->
                for (key in listOf("ru_routes", "foreign_routes")) {
                    val routes = spec.getJSONArray(key); require(routes.length() in 1..8)
                    transports += (0 until routes.length()).map { routes.getJSONObject(it) }
                }
            }
            val authorized = transports.filter { it.optString("protocol") == "vless" }.mapNotNull { node ->
                val peers = node.getJSONObject("settings").getJSONArray("vnext")
                val stream = node.getJSONObject("streamSettings")
                if (peers.length() != 1 || peers.getJSONObject(0).getInt("port") != 443 ||
                    !(stream.optString("network") == "tcp" && stream.optString("security") == "reality" ||
                      stream.optString("network") == "xhttp" && stream.optString("security") == "tls")) null
                else peers.getJSONObject(0).getString("address")
            }.toSet()
            val result = values.map { value ->
                require(value.keys().asSequence().toSet() == setOf("version", "host", "port", "server_name", "server_certificate_pem"))
                require(value.opt("version") == 1 && value.getString("server_name") == "gost.teavpn.cc")
                val host = value.getString("host")
                val parts = host.split('.')
                require(parts.size == 4 && parts.all { it.toIntOrNull()?.let { n -> n in 0..255 && n.toString() == it } == true })
                val first = parts[0].toInt(); val second = parts[1].toInt()
                require(first in 1..223 && first != 10 && first != 127 &&
                    !(first == 172 && second in 16..31) && !(first == 192 && second == 168) &&
                    !(first == 169 && second == 254) && !(first == 100 && second in 64..127))
                require(value.opt("port") is Int)
                val port = value.getInt("port"); require(port == 443 || port in 1024..65535)
                val certificate = value.getString("server_certificate_pem")
                require(certificate.length in 100..8192 && certificate.startsWith("-----BEGIN CERTIFICATE-----\n") &&
                    certificate.trimEnd().endsWith("-----END CERTIFICATE-----"))
                require(host in authorized) { "gost_endpoint_mismatch" }
                GostProfile(host, port, certificate)
            }
            require(result.map { it.host }.distinct().size == result.size) { "duplicate_gost_endpoint" }
            return result.sortedBy { it.host }
        }
    }
}

/** Owns all native workers. A local listener becoming ready is not VPN readiness. */
internal class GostBridge(service: VpnService, profile: GostProfile) : AutoCloseable {
    private var handle: Long
    val port: Int
    init {
        check(GostNative.available) { "gost_core_upgrade_required" }
        val result = GostNative.start(profile.host, profile.port, profile.certificate, service)
        check(result.size == 2 && result[0] != 0L && result[1] in 1..65535) { "gost_start_failed" }
        handle = result[0]; port = result[1].toInt()
    }
    @Synchronized override fun close() {
        if (handle != 0L) { GostNative.stop(handle); handle = 0 }
    }
}

/** All wrapped routes belong to the same VPN lifetime, including failed startup. */
internal class GostBridges(service: VpnService, profiles: List<GostProfile>) : AutoCloseable {
    private val bridges = mutableListOf<GostBridge>()
    val ports: Map<String, Int>
    init {
        try {
            ports = profiles.associate { profile ->
                val bridge = GostBridge(service, profile); bridges += bridge
                profile.host to bridge.port
            }
        } catch (failure: Throwable) { close(); throw failure }
    }
    override fun close() { bridges.asReversed().forEach { it.close() }; bridges.clear() }
}

internal object GostNative {
    val available: Boolean = BuildConfig.GOST_TRANSPORT && runCatching { System.loadLibrary("tea_gost_jni"); true }.getOrDefault(false)
    external fun start(host: String, port: Int, certificate: String, service: VpnService): LongArray
    external fun stop(handle: Long)
}
