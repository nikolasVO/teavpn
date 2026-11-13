package app.teavpn.android.vpn

import android.content.Context
import android.util.AtomicFile
import app.teavpn.android.BuildConfig
import org.json.JSONObject
import java.io.File

/** Private durable floor; policy has no offline TTL, VPN entitlement lease does. */
internal class PinnedRuStore(private val context: Context) {
    private val file = AtomicFile(File(context.noBackupFilesDir, "pinned-ru-policy.json"))
    private fun read(): JSONObject = if (file.baseFile.exists()) JSONObject(String(file.readFully(), Charsets.UTF_8)) else JSONObject()
    fun enrolled(): Boolean = runCatching { read().optBoolean("enrolled", false) }.getOrDefault(true)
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
            require(!state.optBoolean("enrolled", false)) { "pinned_policy_missing" }
            return@synchronized null
        }
        state.put("enrolled", true); write(state)
        val seed = JSONObject(context.assets.open("pinned-ru-seed.json").bufferedReader().use { it.readText() }).getJSONArray("services")
        val domains = (0 until seed.length()).flatMap { index ->
            val names = seed.getJSONObject(index).getJSONArray("domains")
            (0 until names.length()).map { names.getString(it) }
        }.toSet()
        val transports = value.getJSONArray("outbounds")
        val proxy = (0 until transports.length()).map { transports.getJSONObject(it) }.single { it.optString("protocol") == "vless" }
        val keys = JSONObject(context.assets.open("pinned-ru-keys.json").bufferedReader().use { it.readText() })
        val verified = PinnedRuPolicy.verify(metadata!!.getJSONObject("pinned_ru"), keys, domains, proxy,
            metadata.getString("selected_country"), BuildConfig.VERSION_CODE,
            state.optLong("verified_version", 0), state.optString("policy_sha256").takeIf { it.isNotEmpty() })
        state.put("verified_version", verified.version).put("policy_sha256", verified.digest)
            .put("envelope", verified.envelope).put("policy_application_status", "verified_not_applied")
        write(state)
        verified
    }
    fun applied(value: PinnedRuPolicy.Verified) = synchronized(lock) {
        val state = read()
        require(state.getLong("verified_version") == value.version && state.getString("policy_sha256") == value.digest)
        write(state.put("applied_policy_version", value.version).put("policy_application_status", "applied")
            .put("old_connections_reset_at", System.currentTimeMillis()))
    }
    companion object { private val lock = Any() }
}
