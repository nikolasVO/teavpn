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

interface NativeLoginPersistence {
    fun load(): NativePendingTelegram?
    fun save(pending: NativePendingTelegram)
    fun clear()
}
/** PKCE verifier and polling credential survive process death only as authenticated device-bound ciphertext. */
class NativePendingStore(context: Context) : NativeLoginPersistence {
    private val prefs = context.getSharedPreferences("native_telegram_encrypted_v1", Context.MODE_PRIVATE)
    private val alias = "app.teavpn.native.telegram.v1"
    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(alias, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").run {
            init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
            generateKey()
        }
    }
    @Synchronized override fun load(): NativePendingTelegram? {
        val text = prefs.getString("pending", null) ?: return null
        return try {
            require(text.length <= 16000)
            val parts = text.split(':'); require(parts.size == 2)
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, Base64.decode(parts[0], Base64.NO_WRAP)))
            val value = JSONObject(cipher.doFinal(Base64.decode(parts[1], Base64.NO_WRAP)).toString(Charsets.UTF_8))
            val provider = NativeLoginProvider.valueOf(value.optString("provider", "TELEGRAM"))
            val url = if (provider == NativeLoginProvider.GOOGLE) NativePkce.googleBrowserUrl(value.getString("verification_url"), value.getString("request_id"))
                else NativePkce.browserUrl(value.getString("verification_url"))
            NativePendingTelegram(value.getString("request_id"), value.getString("device_code"), value.getString("verifier"),
                url, value.getString("expires_at"), value.getInt("interval"), value.getString("user_code"), provider)
        } catch (_: Exception) { clear(); null }
    }
    @Synchronized override fun save(pending: NativePendingTelegram) {
        val plain = JSONObject().put("request_id", pending.requestId).put("device_code", pending.deviceCode).put("verifier", pending.verifier)
            .put("verification_url", pending.verificationUrl).put("expires_at", pending.expiresAt).put("interval", pending.intervalSeconds)
            .put("user_code", pending.userCode).put("provider", pending.provider.name).toString().toByteArray(Charsets.UTF_8)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding"); cipher.init(Cipher.ENCRYPT_MODE, key())
        val encrypted = cipher.doFinal(plain); plain.fill(0)
        check(prefs.edit().putString("pending", Base64.encodeToString(cipher.iv, Base64.NO_WRAP) + ":" + Base64.encodeToString(encrypted, Base64.NO_WRAP)).commit())
    }
    @Synchronized override fun clear() {
        val removed = prefs.edit().clear().commit()
        val keys = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        if (keys.containsAlias(alias)) keys.deleteEntry(alias)
        check(removed)
    }
}
