package app.teavpn.android.vpn

import org.json.JSONArray
import org.json.JSONObject

/** Local compiler: the service supplies transports and domains, never executable routing. */
internal object ResilientVpnConfig {
    const val RU_PROBE_PORT = 17689
    const val CAPABILITY = "ru-foreign-fallback-v1"

    fun apply(runtime: JSONObject, source: JSONObject, tunFd: Int): JSONObject {
        val spec = source.optJSONObject("teavpn")?.optJSONObject("resilience") ?: return runtime
        require(source.optJSONObject("teavpn")?.has("pinned_ru") != true) { "incompatible_fallback_policy" }
        require(spec.getInt("version") == 1) { "unsupported_fallback_policy" }
        fun routes(key: String, prefix: String): List<JSONObject> {
            val rows = spec.getJSONArray(key)
            require(rows.length() in 1..8) { "invalid_fallback_routes" }
            return (0 until rows.length()).map { index ->
                // Reuse all ordinary transport checks, stripping unsafe source options.
                val single = JSONObject().put("outbounds", JSONArray().put(rows.getJSONObject(index)))
                JSONObject(PhoneVpnConfig.prepare(single.toString(), tunFd))
                    .getJSONArray("outbounds").getJSONObject(0).put("tag", prefix + index)
            }
        }
        val ru = routes("ru_routes", "tea-ru-")
        val foreign = routes("foreign_routes", "tea-foreign-")
        val rawDomains = spec.getJSONArray("blocked_domains")
        require(rawDomains.length() in 1..512) { "invalid_fallback_domains" }
        val domains = (0 until rawDomains.length()).map {
            rawDomains.getString(it).also { name ->
                require(name.length <= 253 && name.matches(Regex("(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z][a-z0-9-]{1,62}"))) {
                    "invalid_fallback_domain"
                }
            }
        }
        val ruTags = ru.map { it.getString("tag") }
        val foreignTags = foreign.map { it.getString("tag") }
        fun rule() = JSONObject().put("type", "field")
        fun balancer(tag: String, tags: List<String>, fallback: String) = JSONObject()
            .put("tag", tag).put("selector", JSONArray(tags)).put("fallbackTag", fallback)
            .put("strategy", JSONObject().put("type", "leastPing"))
        runtime.put("outbounds", JSONArray().put(JSONObject().put("tag", "block").put("protocol", "blackhole")).apply {
            (ru + foreign).forEach { put(it) }
            put(JSONObject().put("tag", "tea-emergency").put("protocol", "loopback")
                .put("settings", JSONObject().put("inboundTag", "tea-emergency")))
        })
        runtime.put("routing", JSONObject().put("domainStrategy", "IPOnDemand")
            .put("balancers", JSONArray()
                .put(balancer("tea-ru-only", ruTags, "block"))
                .put(balancer("tea-primary", ruTags, "tea-emergency"))
                .put(balancer("tea-foreign", foreignTags, "block")))
            .put("rules", JSONArray()
                .put(rule().put("inboundTag", JSONArray().put("tea-resilience-dns")).put("balancerTag", "tea-primary"))
                .put(rule().put("inboundTag", JSONArray().put("tea-ru-health")).put("balancerTag", "tea-ru-only"))
                .put(rule().put("ip", JSONArray(listOf("0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8",
                    "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16", "224.0.0.0/3", "::/128", "::1/128", "fc00::/7", "fe80::/10", "ff00::/8"))).put("outboundTag", "block"))
                .put(rule().put("domain", JSONArray(domains.map { "domain:$it" })).put("balancerTag", "tea-ru-only"))
                .put(rule().put("inboundTag", JSONArray().put("tea-emergency")).put("balancerTag", "tea-foreign"))
                .put(rule().put("network", "tcp,udp").put("balancerTag", "tea-primary"))))
        runtime.put("dns", JSONObject().put("queryStrategy", "UseIPv4").put("tag", "tea-resilience-dns")
            .put("servers", JSONArray().put("https://1.1.1.1/dns-query")))
        runtime.put("observatory", JSONObject().put("subjectSelector", JSONArray(ruTags + foreignTags))
            .put("probeURL", "https://www.gstatic.com/generate_204").put("probeInterval", "10s").put("enableConcurrency", true))
        runtime.getJSONArray("inbounds").put(JSONObject().put("tag", "tea-ru-health")
            .put("listen", "127.0.0.1").put("port", RU_PROBE_PORT).put("protocol", "socks")
            .put("settings", JSONObject().put("auth", "noauth").put("udp", false)))
        return runtime
    }
}
