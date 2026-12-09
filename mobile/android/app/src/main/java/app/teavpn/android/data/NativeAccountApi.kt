package app.teavpn.android.data

import org.json.JSONObject
import java.net.URI
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64
import java.util.UUID

data class NativeUser(val id: String, val name: String, val email: String?, val username: String?)
data class NativeSubscription(val status: String, val planName: String, val expiresAt: String?, val lifetime: Boolean,
    val deviceLimit: Int, val trafficUsedBytes: Long, val trafficLimitBytes: Long?)
data class NativeProfile(val id: String, val name: String, val status: String, val expiresAt: String?)
data class NativeServer(val id: String, val name: String, val countryCode: String, val countryName: String, val city: String, val available: Boolean)
data class NativeDevice(val id: String, val name: String, val platform: String, val lastSeenAt: String?, val current: Boolean, val canRevoke: Boolean)
data class NativeSnapshot(val user: NativeUser, val subscription: NativeSubscription, val profiles: List<NativeProfile>,
    val servers: List<NativeServer>, val devices: List<NativeDevice>, val observedAt: String?, val requiresSessionUpgrade: Boolean)
data class NativeLogin(val account: RouterAccount, val deviceId: String)
data class NativeVpnLease(val configJson: String, val expiresAt: String, val refreshAfterSeconds: Int, val country: String, val profileId: String)
enum class NativeLoginProvider { TELEGRAM, GOOGLE }
data class NativeAuthProviders(val google: Boolean = false)
data class NativePendingTelegram(val requestId: String, val deviceCode: String, val verifier: String,
    val verificationUrl: String, val expiresAt: String, val intervalSeconds: Int, val userCode: String,
    val provider: NativeLoginProvider = NativeLoginProvider.TELEGRAM)
sealed interface NativeTelegramPoll {
    data class Pending(val intervalSeconds: Int) : NativeTelegramPoll
    data class Approved(val login: NativeLogin) : NativeTelegramPoll
}

object NativePkce {
    fun verifier(): String = Base64.getUrlEncoder().withoutPadding().encodeToString(ByteArray(32).also { SecureRandom().nextBytes(it) })
    fun challenge(verifier: String): String {
        require(verifier.matches(Regex("[A-Za-z0-9_-]{43,128}")))
        return Base64.getUrlEncoder().withoutPadding().encodeToString(MessageDigest.getInstance("SHA-256").digest(verifier.toByteArray(Charsets.US_ASCII)))
    }
    fun browserUrl(value: String): String {
        val uri = URI(value)
        require(uri.scheme == "https" && uri.host in setOf("teavpn.cc", "t.me") && uri.port == -1 && uri.rawUserInfo == null && uri.fragment == null)
        if (uri.host == "t.me") {
            require(uri.path.matches(Regex("/[A-Za-z0-9_]{5,32}")))
            require(uri.rawQuery?.matches(Regex("startapp=mobile_mra_[A-Za-z0-9_-]{24}")) == true)
        }
        require(value.length <= 2048)
        return value
    }
    fun googleBrowserUrl(value: String, requestId: String): String {
        require(requestId.matches(Regex("mga_[A-Za-z0-9_-]{24}")))
        require(value == "https://teavpn.cc/app-login/$requestId")
        return value
    }
}
interface NativeAccountApi {
    suspend fun providers(): NativeAuthProviders = NativeAuthProviders()
    suspend fun startGoogle(verifier: String): NativePendingTelegram = throw RouterApiException("SERVICE_UNAVAILABLE")
    suspend fun pollGoogle(pending: NativePendingTelegram): NativeTelegramPoll = throw RouterApiException("SERVICE_UNAVAILABLE")
    suspend fun login(email: String, password: String): NativeLogin
    suspend fun snapshot(token: String): NativeSnapshot
    suspend fun revoke(token: String, id: String)
    suspend fun config(token: String, country: String, profileId: String?): NativeVpnLease
    suspend fun startTelegram(verifier: String): NativePendingTelegram
    suspend fun pollTelegram(pending: NativePendingTelegram): NativeTelegramPoll
    suspend fun heartbeat(token: String, connected: Boolean)
}
class HttpNativeAccountApi(
    private val installationId: String,
    private val deviceName: String,
    private val transport: RouterTransport = HttpsRouterTransport()
) : NativeAccountApi {
    init { UUID.fromString(installationId); require(deviceName.length in 1..120) }
    private val base = "/api/mobile/v1"
    private fun identity() = JSONObject().put("platform", "android").put("device_name", deviceName).put("installation_id", installationId)
    override suspend fun providers(): NativeAuthProviders = NativeAuthProviders(
        transport.request("GET", "$base/auth/providers", null).getJSONObject("google").getBoolean("enabled"))
    override suspend fun startGoogle(verifier: String): NativePendingTelegram {
        val result = transport.request("POST", "$base/auth/google/start", null, identity().put("code_challenge", NativePkce.challenge(verifier)))
        val id = result.getString("request_id"); val deviceCode = result.getString("device_code")
        val code = result.getString("user_code"); val expiry = result.getString("expires_at")
        require(result.getString("provider") == "google" && deviceCode.matches(Regex("mdd_[A-Za-z0-9_-]{43}")))
        require(code.matches(Regex("[A-F0-9]{4}-[A-F0-9]{4}")) && java.time.Instant.parse(expiry).isAfter(java.time.Instant.now()))
        require(result.getInt("interval") in 3..15)
        return NativePendingTelegram(id, deviceCode, verifier, NativePkce.googleBrowserUrl(result.getString("verification_url"), id),
            expiry, result.getInt("interval"), code, NativeLoginProvider.GOOGLE)
    }
    override suspend fun pollGoogle(pending: NativePendingTelegram): NativeTelegramPoll {
        require(pending.provider == NativeLoginProvider.GOOGLE)
        NativePkce.googleBrowserUrl(pending.verificationUrl, pending.requestId)
        return poll(pending, "google")
    }
    override suspend fun login(email: String, password: String): NativeLogin = parseLogin(
        transport.request("POST", "$base/auth/email", null, identity().put("email", email.trim()).put("password", password)))
    override suspend fun snapshot(token: String): NativeSnapshot = parseSnapshot(transport.request("GET", "$base/account", token))
    override suspend fun revoke(token: String, id: String) {
        require(id.matches(Regex("[A-Za-z0-9_-]{1,128}")))
        require(transport.request("DELETE", "$base/devices/$id", token).getBoolean("revoked"))
    }
    override suspend fun config(token: String, country: String, profileId: String?): NativeVpnLease {
        require(country.matches(Regex("[A-Z]{2}")))
        val body = JSONObject().put("country", country).put("client_version", app.teavpn.android.BuildConfig.VERSION_CODE)
            .put("capabilities", org.json.JSONArray(app.teavpn.android.vpn.PinnedRuPolicy.capabilities + "ru-foreign-fallback-v1" +
                if (app.teavpn.android.vpn.GostNative.available) listOf("gost-tls-v1", "gost-tls-v2") else emptyList<String>()))
        profileId?.let { body.put("profile_id", it) }
        val response = transport.request("POST", "$base/vpn/config", token, body)
        require(response.getString("country") == country)
        val expires = response.getString("expires_at")
        java.time.Instant.parse(expires)
        return NativeVpnLease(response.getJSONObject("config").toString(), expires,
            response.getInt("refresh_after").coerceIn(15, 300), country, response.getString("profile_id"))
    }
    override suspend fun startTelegram(verifier: String): NativePendingTelegram {
        val result = transport.request("POST", "$base/auth/telegram/start", null, identity().put("code_challenge", NativePkce.challenge(verifier)))
        return NativePendingTelegram(result.getString("request_id"), result.getString("device_code"), verifier,
            NativePkce.browserUrl(result.getString("verification_url")), result.getString("expires_at"),
            result.getInt("interval").coerceIn(3, 15), result.getString("user_code"))
    }
    override suspend fun pollTelegram(pending: NativePendingTelegram): NativeTelegramPoll {
        require(pending.provider == NativeLoginProvider.TELEGRAM)
        return poll(pending, "telegram")
    }
    private suspend fun poll(pending: NativePendingTelegram, provider: String): NativeTelegramPoll {
        val result = transport.request("POST", "$base/auth/$provider/poll", null,
            JSONObject().put("request_id", pending.requestId).put("device_code", pending.deviceCode).put("code_verifier", pending.verifier))
        return when (result.getString("status")) {
            "pending" -> NativeTelegramPoll.Pending(result.getInt("interval").coerceIn(3, 15))
            "approved" -> NativeTelegramPoll.Approved(parseLogin(result))
            else -> throw RouterApiException("INVALID_RESPONSE")
        }
    }
    override suspend fun heartbeat(token: String, connected: Boolean) {
        transport.request("POST", "$base/devices/heartbeat", token,
            heartbeatBody(connected, app.teavpn.android.vpn.PhoneVpnManager.state.value))
    }
    companion object {
        internal fun heartbeatBody(connected: Boolean, state: app.teavpn.android.vpn.PhoneVpnState): JSONObject =
            JSONObject().put("vpn_connected", connected).apply {
                if (state.strictMode) put("policy_application", JSONObject()
                    .put("received_policy_version", state.receivedPolicyVersion ?: JSONObject.NULL)
                    .put("applied_policy_version", state.appliedPolicyVersion ?: JSONObject.NULL)
                    .put("old_connections_reset_at", state.oldConnectionsResetAtMillis?.let { it / 1000.0 } ?: JSONObject.NULL)
                    .put("policy_application_status", state.policyApplicationStatus ?: "rejected"))
            }
        private fun user(value: JSONObject) = NativeUser(value.getString("id"), value.getString("name"), value.nullable("email"), value.nullable("username"))
        internal fun parseLogin(json: JSONObject): NativeLogin {
            val user = user(json.getJSONObject("user")); val token = json.getString("token")
            require(token.length in 16..16384 && token.none { it.isWhitespace() || it.code < 32 })
            return NativeLogin(RouterAccount(token, user.email ?: user.username?.let { "@$it" } ?: user.name), json.getString("device_id"))
        }
        internal fun parseSnapshot(json: JSONObject): NativeSnapshot {
            val value = json.getJSONObject("subscription")
            val status = value.getString("status"); require(status in setOf("active", "expired", "none"))
            val subscription = NativeSubscription(status, value.getString("plan_name"), value.nullable("expires_at"),
                value.getBoolean("lifetime"), value.getInt("device_limit"), value.getLong("traffic_used_bytes"), value.nullableLong("traffic_limit_bytes"))
            fun <T> list(name: String, parse: (JSONObject) -> T): List<T> {
                val values = json.getJSONArray(name); require(values.length() <= 500)
                return (0 until values.length()).map { parse(values.getJSONObject(it)) }
            }
            return NativeSnapshot(user(json.getJSONObject("user")), subscription,
                list("profiles") { NativeProfile(it.getString("id"), it.getString("name"), it.getString("status"), it.nullable("expires_at")) },
                list("servers") {
                    val country = it.getString("country_code"); require(country.matches(Regex("[A-Z]{2}")))
                    NativeServer(it.getString("id"), it.getString("name"), country, it.getString("country_name"), it.getString("city"), it.getBoolean("available"))
                },
                list("devices") { NativeDevice(it.getString("id"), it.getString("name"), it.getString("platform"), it.nullable("last_seen_at"), it.getBoolean("current"), it.getBoolean("can_revoke")) },
                json.nullable("observed_at"), json.optBoolean("requires_session_upgrade", false))
        }
    }
}
internal fun JSONObject.nullable(key: String): String? = if (isNull(key)) null else getString(key).takeIf { it.isNotBlank() }
internal fun JSONObject.nullableLong(key: String): Long? = if (isNull(key)) null else getLong(key)
