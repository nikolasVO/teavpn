package app.teavpn.android.data

import android.content.Context
import java.security.MessageDigest

/** Stores only country/profile identifiers, independently for each authenticated account. */
interface NativeSelectionPersistence {
    fun read(account: String): Pair<String?,String?>
    fun write(account: String, country: String?, profile: String?)
}
class NativeSelectionStore(context: Context): NativeSelectionPersistence {
    private val prefs=context.getSharedPreferences("native_selection_v1",Context.MODE_PRIVATE)
    private fun key(account:String)=MessageDigest.getInstance("SHA-256").digest(account.toByteArray()).joinToString(""){"%02x".format(it)}
    override fun read(account: String):Pair<String?,String?> {val id=key(account);return prefs.getString("$id.country",null) to prefs.getString("$id.profile",null)}
    override fun write(account: String,country:String?,profile:String?) {val id=key(account);prefs.edit().putString("$id.country",country).putString("$id.profile",profile).apply()}
}
