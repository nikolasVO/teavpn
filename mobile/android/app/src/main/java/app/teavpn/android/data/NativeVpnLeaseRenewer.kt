package app.teavpn.android.data

import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.security.MessageDigest

/** Service-owned immutable authority: no Activity, ViewModel, app scope, or mutable selected-profile reference. */
class NativeVpnLeaseRenewer(
    private val expectedTokenHash: String,
    private val country: String,
    private val profileId: String,
    private val api: NativeAccountApi,
    private val readAccount: () -> RouterAccount?,
    private val dispatcher: CoroutineDispatcher = Dispatchers.IO
) {
    suspend fun renew(): NativeVpnLease = withContext(dispatcher) {
        val token = currentToken()
        val lease = api.config(token, country, profileId)
        currentToken()
        if (lease.country != country || lease.profileId != profileId) throw RouterApiException("SESSION_CHANGED")
        api.heartbeat(token, true) // Only the running foreground VPN service invokes renewal.
        currentToken()
        lease
    }
    private fun currentToken(): String {
        val token = readAccount()?.token ?: throw RouterApiException("SESSION_CHANGED")
        if (!MessageDigest.isEqual(fingerprint(token).toByteArray(Charsets.US_ASCII), expectedTokenHash.toByteArray(Charsets.US_ASCII))) {
            throw RouterApiException("SESSION_CHANGED")
        }
        return token
    }
    companion object {
        fun fingerprint(token: String) = MessageDigest.getInstance("SHA-256").digest(token.toByteArray(Charsets.UTF_8)).joinToString("") { "%02x".format(it) }
    }
}
