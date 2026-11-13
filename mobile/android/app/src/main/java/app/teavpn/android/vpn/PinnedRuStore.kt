package app.teavpn.android.vpn

import android.content.Context
import android.util.AtomicFile
import app.teavpn.android.BuildConfig
import org.json.JSONObject
import java.io.File

/** Private durable floor; policy has no offline TTL, VPN entitlement lease does. */
internal class PinnedRuStore(private val context: Context,
    private val keysProvider: () -> JSONObject = {
        JSONObject(context.assets.open("pinned-ru-keys.json").bufferedReader().use { it.readText() })
    },
    private val seedProvider: () -> Set<String> = {
        val seed = JSONObject(context.assets.open("pinned-ru-seed.json").bufferedReader().use { it.readText() }).getJSONArray("services")
        (0 until seed.length()).flatMap { index ->
            val names = seed.getJSONObject(index).getJSONArray("domains")
            (0 until names.length()).map { names.getString(it) }
        }.toSet()
    }) {
    private val file = AtomicFile(File(context.noBackupFilesDir, "pinned-ru-policy.json"))
    private val allocator = File(context.noBackupFilesDir, PinnedRuFakeDnsState.DIRECTORY_NAME)
    private fun read(): JSONObject = if (file.baseFile.exists()) JSONObject(String(file.readFully(), Charsets.UTF_8)) else JSONObject()
    fun enrolled(): Boolean = runCatching { read().optBoolean("enrolled", false) || allocator.exists() }.getOrDefault(true)
    private fun write(value: JSONObject) {
        val stream = file.startWrite()
        try { stream.write(value.toString().toByteArray(Charsets.UTF_8)); file.finishWrite(stream) }
        catch (error: Throwable) { file.failWrite(stream); throw error }
    }
    fun verify(source: String): PinnedRuPolicy.Verified? = synchronized(lock) {
        val value = JSONObject(source)
        val metadata = value.optJSONObject("teavpn")
        val strict = metadata?.has("pinned_ru") == true
        val state = read()
        if (!strict) {
            require(!state.optBoolean("enrolled", false) && !allocator.exists()) { "pinned_policy_missing" }
            return@synchronized null
        }
        state.put("enrolled", true); write(state)
        val domains = seedProvider()
        val transports = value.getJSONArray("outbounds")
        val proxy = (0 until transports.length()).map { transports.getJSONObject(it) }.single { it.optString("protocol") == "vless" }
        val keys = keysProvider()
        val verified = PinnedRuPolicy.verify(metadata!!.getJSONObject("pinned_ru"), keys, domains, proxy,
            metadata.getString("selected_country"), metadata.getString("routing_scope"), BuildConfig.VERSION_CODE,
            state.optLong("verified_version", 0), state.optString("policy_sha256").takeIf { it.isNotEmpty() })
        state.put("verified_version", verified.version).put("policy_sha256", verified.digest)
            .put("envelope", verified.envelope).put("policy_application_status", "verified_not_applied")
        write(state)
        verified
    }
    /** Persist the one-time initialization intent before allocating any IPs.
     * A crash, missing directory or damaged native journal requires recovery;
     * none can silently reset the namespace of addresses cached by browsers.
     */
    fun fakeDnsDirectory(): File = synchronized(lock) {
        val state = read()
        require(state.optBoolean("enrolled", false) && state.optLong("verified_version", 0) > 0) { "pinned_policy_missing" }
        if (!state.optBoolean("fake_dns_initialized", false)) {
            write(state.put("fake_dns_initialized", true))
            PinnedRuFakeDnsState.provision(allocator)
        }
        PinnedRuFakeDnsState.requirePresent(allocator)
        allocator
    }
    fun applied(value: PinnedRuPolicy.Verified) = synchronized(lock) {
        val state = read()
        require(state.getLong("verified_version") == value.version && state.getString("policy_sha256") == value.digest)
        write(state.put("applied_policy_version", value.version).put("policy_application_status", "applied")
            .put("old_connections_reset_at", System.currentTimeMillis()))
    }
    companion object { private val lock = Any() }
}
