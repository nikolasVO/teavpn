package app.teavpn.android.data

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONObject
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** AES-GCM ciphertext only in private preferences; nonexportable key in Android Keystore. Backups disabled. */
interface RouterSessionPersistence {
    fun load(): SavedRouterSession?
    fun save(account: RouterAccount, pending: PendingRouterCommand? = null)
    fun clear()
}
class RouterSessionStore internal constructor(context: Context,
    preferenceName: String = "router_account_encrypted_v1",
    private val alias: String = "app.teavpn.router.account.v1"
) : RouterSessionPersistence {
    companion object { private val accessLock = Any() }
    private val preferences = context.getSharedPreferences(preferenceName, Context.MODE_PRIVATE)
    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(alias, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").run {
            init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setRandomizedEncryptionRequired(true).build())
            generateKey()
        }
    }
    @Synchronized override fun load(): SavedRouterSession? = synchronized(accessLock) { decode(true) }
    /** A background lease reader must never erase a newer session after a read/decryption failure. */
    fun readOnly(): SavedRouterSession? = synchronized(accessLock) { decode(false) }
    private fun decode(eraseOnFailure: Boolean): SavedRouterSession? {
        val encoded = preferences.getString("session", null) ?: return null
        return try {
            val parts = encoded.split(':')
            require(parts.size == 2 && encoded.length < 30000)
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            val decryptKey = if (eraseOnFailure) key() else {
                val keys = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
                (keys.getKey(alias, null) as? SecretKey) ?: return null
            }
            cipher.init(Cipher.DECRYPT_MODE, decryptKey, GCMParameterSpec(128, Base64.decode(parts[0], Base64.NO_WRAP)))
            val json = JSONObject(cipher.doFinal(Base64.decode(parts[1], Base64.NO_WRAP)).toString(Charsets.UTF_8))
            val pending = json.optJSONObject("pending")?.let {
                PendingRouterCommand(it.getString("routerId"), it.getString("action"),
                    if (it.isNull("domain")) null else it.getString("domain"), it.getString("key"),
                    if (it.isNull("id")) null else it.getString("id"),
                    if (it.isNull("country")) null else it.getString("country"))
            }
            SavedRouterSession(RouterAccount(json.getString("token"), json.getString("email")), pending)
        } catch (_: Exception) { if (eraseOnFailure) clear(); null }
    }
    @Synchronized override fun save(account: RouterAccount, pending: PendingRouterCommand?) {
      synchronized(accessLock) {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key())
        val json = JSONObject().put("token", account.token).put("email", account.email)
        pending?.let { json.put("pending", JSONObject().put("routerId", it.routerId).put("action", it.action)
            .put("country", it.country ?: JSONObject.NULL).put("domain", it.domain ?: JSONObject.NULL).put("key", it.key).put("id", it.id ?: JSONObject.NULL)) }
        val plain = json.toString().toByteArray(Charsets.UTF_8)
        val encrypted = cipher.doFinal(plain)
        plain.fill(0)
        val value = Base64.encodeToString(cipher.iv, Base64.NO_WRAP) + ":" + Base64.encodeToString(encrypted, Base64.NO_WRAP)
        check(preferences.edit().putString("session", value).commit()) { "SESSION_STORAGE_FAILED" }
      }
    }
    @Synchronized override fun clear() {
      synchronized(accessLock) {
        val removed = preferences.edit().clear().commit()
        // Delete the wrapping key as well: a filesystem failure cannot leave a reusable old session on restart.
        val keys = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        if (keys.containsAlias(alias)) keys.deleteEntry(alias)
        check(removed) { "SESSION_STORAGE_FAILED" }
      }
    }
}
