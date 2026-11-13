package app.teavpn.android.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.IDN
import java.net.URI
import java.net.URL
import java.util.UUID

data class RouterAccount(val token: String, val email: String)
data class PendingRouterCommand(val routerId: String, val action: String, val domain: String?, val key: String, val id: String? = null, val country: String? = null)
data class SavedRouterSession(val account: RouterAccount, val pending: PendingRouterCommand?)
data class RouterCountry(val id: String, val name: String)
data class RouterNetworks(val splitConfigured: Boolean, val ssid2g: String, val ssid5g: String, val ssidVpn: String, val lanVpn: Boolean?)
data class AccountRouter(
    val id: String, val name: String, val model: String, val online: Boolean,
    val managementAvailable: Boolean, val enabled: Boolean, val connected: Boolean,
    val country: String?, val bypassDomains: List<String>, val observedAt: String?,
    val canSetCountry: Boolean = false, val countries: List<RouterCountry> = emptyList(),
    val networks: RouterNetworks? = null, val canSetLanVpn: Boolean = false
)
data class RouterCommand(val id: String, val action: String, val status: String, val errorCode: String?) {
    val terminal: Boolean get() = status in setOf("succeeded", "failed", "unknown", "expired", "cancelled")
}
class RouterApiException(val code: String) : Exception(code)

/** DNS exceptions include this hostname and its subdomains; never URLs, wildcards or IP literals. */
object RouterDomain {
    fun normalize(value: String): String {
        var input = value.trim()
        require(input.length in 1..2048)
        if (input.contains("://")) {
            val uri = URI(input)
            require(uri.scheme.lowercase() in setOf("http", "https") && uri.rawUserInfo == null && uri.port == -1)
            input = uri.host ?: throw IllegalArgumentException("DOMAIN_INVALID")
        }
        val result = IDN.toASCII(input.trimEnd('.'), IDN.USE_STD3_ASCII_RULES).lowercase()
        require(result.length in 4..253 && result.contains('.') && !result.matches(Regex("[0-9.]+")))
        require(result.split('.').all { it.length in 1..63 && it.matches(Regex("[a-z0-9](?:[a-z0-9-]*[a-z0-9])?")) })
        return result
    }
}

/** Fixed public account API, independent of the phone's offline VPN demo. No fleet/admin credentials. */
interface RouterAccountApi {
    suspend fun login(email: String, password: String): RouterAccount
    suspend fun routers(token: String): List<AccountRouter>
    suspend fun router(token: String, id: String): AccountRouter
    suspend fun command(token: String, id: String, action: String, domain: String?, key: String): RouterCommand
    suspend fun setCountry(token: String, id: String, country: String, key: String): RouterCommand = throw RouterApiException("UNSUPPORTED")
    suspend fun commandStatus(token: String, id: String, commandId: String): RouterCommand
}
class RouterApi(private val transport: RouterTransport = HttpsRouterTransport()) : RouterAccountApi {
    override suspend fun login(email: String, password: String): RouterAccount {
        val response = transport.request("POST", "/api/auth/login-email", null,
            JSONObject().put("email", email.trim()).put("password", password))
        val token = response.getString("token")
        if (token.length !in 16..16384 || token.any { it.isWhitespace() || it.code < 32 }) throw RouterApiException("INVALID_RESPONSE")
        return RouterAccount(token, response.getJSONObject("user").getString("email"))
    }
    override suspend fun routers(token: String): List<AccountRouter> {
        val list = transport.request("GET", "/api/router/v1/account/routers", token).getJSONArray("routers")
        require(list.length() <= 500)
        return (0 until list.length()).map { parseRouter(list.getJSONObject(it)) }
    }
    override suspend fun router(token: String, id: String): AccountRouter = parseRouter(
        transport.request("GET", "/api/router/v1/account/routers/${safeId(id)}", token).getJSONObject("router"))
    override suspend fun command(token: String, id: String, action: String, domain: String?, key: String): RouterCommand {
        require(action in setOf("vpn_enable", "vpn_disable", "bypass_add", "bypass_remove", "lan_vpn_enable", "lan_vpn_disable"))
        UUID.fromString(key)
        val params = JSONObject()
        if (action.startsWith("bypass_")) params.put("domain", RouterDomain.normalize(requireNotNull(domain)))
        return parseCommand(transport.request("POST", "/api/router/v1/account/routers/${safeId(id)}/commands", token,
            JSONObject().put("action", action).put("parameters", params).put("idempotency_key", key)).getJSONObject("command"))
    }
    override suspend fun setCountry(token: String, id: String, country: String, key: String): RouterCommand {
        require(country.matches(Regex("[A-Z]{2}")))
        UUID.fromString(key)
        return parseCommand(transport.request("POST", "/api/router/v1/account/routers/${safeId(id)}/commands", token,
            JSONObject().put("action", "set_country").put("parameters", JSONObject().put("country", country)).put("idempotency_key", key)).getJSONObject("command"))
    }
    override suspend fun commandStatus(token: String, id: String, commandId: String): RouterCommand = parseCommand(
        transport.request("GET", "/api/router/v1/account/routers/${safeId(id)}/commands/${safeId(commandId)}", token).getJSONObject("command"))
    private fun safeId(value: String): String {
        require(value.matches(Regex("[A-Za-z0-9_-]{1,128}")))
        return value
    }
    companion object {
        internal fun parseRouter(json: JSONObject): AccountRouter {
            val domains = json.getJSONArray("bypass_domains")
            require(domains.length() <= 500)
            return AccountRouter(json.getString("id"), json.getString("name"), json.getString("model"),
                json.getBoolean("online"), json.getBoolean("management_available"), json.getBoolean("enabled"),
                json.getBoolean("connected"), json.optionalString("country"),
                (0 until domains.length()).map { domains.getString(it) }, json.optionalString("observed_at"),
                json.optBoolean("can_set_country", false), json.optJSONArray("countries")?.let { values ->
                    require(values.length() <= 250)
                    (0 until values.length()).map { index ->
                        val item=values.getJSONObject(index);val code=item.getString("id")
                        require(code.matches(Regex("[A-Z]{2}")))
                        RouterCountry(code, item.getString("name"))
                    }.distinctBy { it.id }
                }.orEmpty(), json.optJSONObject("networks")?.let { network ->
                    RouterNetworks(network.getBoolean("split_configured"), network.getString("ssid_2g"),
                        network.getString("ssid_5g"), network.getString("ssid_vpn"),
                        if (network.isNull("lan_vpn")) null else network.getBoolean("lan_vpn"))
                }, json.optBoolean("can_set_lan_vpn", false))
        }
        internal fun parseCommand(json: JSONObject): RouterCommand {
            val status = json.getString("status")
            require(status in setOf("queued", "leased", "running", "awaiting_reconnect", "succeeded", "failed", "unknown", "expired", "cancelled"))
            return RouterCommand(json.getString("id"), json.getString("action"), status, json.optionalString("error_code"))
        }
    }
}
private fun JSONObject.optionalString(key: String): String? = if (isNull(key)) null else optString(key).takeIf { it.isNotBlank() }

interface RouterTransport {
    suspend fun request(method: String, path: String, token: String?, body: JSONObject? = null): JSONObject
}

class HttpsRouterTransport internal constructor(
    private val open: (URL) -> HttpURLConnection = { app.teavpn.android.vpn.TeaVpnService.openControlConnection(it) }
) : RouterTransport {
    override suspend fun request(method: String, path: String, token: String?, body: JSONObject?): JSONObject = try {
      withTimeout(30_000) { withContext(Dispatchers.IO) {
        require(path.startsWith("/api/") && !path.contains("..") && !path.contains('?') && !path.contains('#'))
        val endpoint = URL("https://teavpn.cc$path")
        val connection = open(endpoint)
        val deadline = System.nanoTime() + 30_000_000_000L
        val context = currentCoroutineContext()
        try {
            connection.instanceFollowRedirects = false
            connection.connectTimeout = 10_000
            connection.readTimeout = 15_000
            connection.requestMethod = method
            connection.useCaches = false
            connection.setRequestProperty("Accept", "application/json")
            connection.setRequestProperty("Cache-Control", "no-store")
            if (path == "/api/mobile/v1/vpn/config") connection.setRequestProperty("Connection", "close")
            token?.let { connection.setRequestProperty("Authorization", "Bearer $it") }
            if (body != null) {
                val bytes = body.toString().toByteArray(Charsets.UTF_8)
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                connection.setFixedLengthStreamingMode(bytes.size)
                connection.outputStream.use { it.write(bytes) }
            }
            val status = connection.responseCode
            if (status !in 200..299) throw RouterApiException(when (status) {
                401 -> "UNAUTHORIZED"; 403 -> "FORBIDDEN"; 404 -> "NOT_FOUND"
                409 -> "CONFLICT"; 410 -> "AUTH_EXPIRED"; 422 -> "INVALID_REQUEST"; 429 -> "RATE_LIMITED"; else -> "SERVER_UNAVAILABLE"
            })
            if (connection.contentLengthLong > 1_048_576L) throw RouterApiException("INVALID_RESPONSE")
            val bytes = connection.inputStream.use { input ->
                val output = java.io.ByteArrayOutputStream()
                val buffer = ByteArray(8192)
                while (output.size() <= 1_048_576) {
                    context.ensureActive()
                    if (System.nanoTime() >= deadline) throw RouterApiException("TIMEOUT")
                    val count = input.read(buffer, 0, minOf(buffer.size, 1_048_577 - output.size()))
                    if (count < 0) break
                    output.write(buffer, 0, count)
                }
                output.toByteArray()
            }
            if (bytes.size > 1_048_576) throw RouterApiException("INVALID_RESPONSE")
            JSONObject(bytes.toString(Charsets.UTF_8))
        } finally { connection.disconnect() }
      } }
    } catch (_: TimeoutCancellationException) {
        currentCoroutineContext().ensureActive()
        throw RouterApiException("TIMEOUT")
    }
}
