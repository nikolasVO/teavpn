package app.teavpn.core

/** No credentials are stored or sent by this demo. These are integration boundaries,
 *  not assertions about endpoints available on the supplied website. */
sealed interface GatewayResult<out T> {
    data class Success<T>(val value: T) : GatewayResult<T>
    data class NotConfigured(val integration: String) : GatewayResult<Nothing>
}
interface AccountGateway {
    suspend fun login(email: String, password: String): GatewayResult<String>
    suspend fun register(email: String, password: String): GatewayResult<String>
    suspend fun requestPasswordReset(email: String): GatewayResult<Unit>
    suspend fun startSocialSignIn(provider: String): GatewayResult<String>
}
class PlaceholderAccountGateway : AccountGateway {
    override suspend fun login(email: String, password: String) = GatewayResult.NotConfigured("Account API")
    override suspend fun register(email: String, password: String) = GatewayResult.NotConfigured("Account API")
    override suspend fun requestPasswordReset(email: String) = GatewayResult.NotConfigured("Password reset API")
    override suspend fun startSocialSignIn(provider: String) = GatewayResult.NotConfigured(provider)
}

object DistributionPolicy {
    fun canOpenPurchase(distribution: String) = distribution == "website" || distribution == "rustore"
}
