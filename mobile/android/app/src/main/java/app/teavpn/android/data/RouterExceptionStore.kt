package app.teavpn.android.data

import android.content.Context
import java.security.MessageDigest

/** Nonsecret domain names only. OFF rules are local bookmarks, never simulated router state. */
class RouterExceptionStore(context: Context) {
    private val prefs = context.getSharedPreferences("router_paused_domains_v1", Context.MODE_PRIVATE)
    private fun key(account: String, router: String) = MessageDigest.getInstance("SHA-256")
        .digest((account + "\u0000" + router).toByteArray(Charsets.UTF_8)).joinToString("") { "%02x".format(it) }
    fun read(account: String, router: String): Set<String> = prefs.getStringSet(key(account, router), emptySet()).orEmpty()
        .take(500).mapNotNull { runCatching { RouterDomain.normalize(it) }.getOrNull() }.toSet()
    fun write(account: String, router: String, domains: Set<String>) {
        require(domains.size <= 500)
        val normalized = domains.map { RouterDomain.normalize(it) }.toSet()
        check(prefs.edit().putStringSet(key(account, router), normalized).commit()) { "LOCAL_STORAGE_FAILED" }
    }
}
