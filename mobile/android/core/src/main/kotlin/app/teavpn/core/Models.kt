package app.teavpn.core

enum class ThemeMode { SYSTEM, LIGHT, DARK }
enum class AppLanguage { SYSTEM, RU, EN }
enum class AccessStatus { ACTIVE, EXPIRED, NONE }
enum class DemoScenario { NORMAL, CONNECTION_ERROR, OFFLINE }
enum class ConnectionStatus { DISCONNECTED, CONNECTING, DEMO_CONNECTED, ERROR, OFFLINE }

data class UserSettings(
    val theme: ThemeMode = ThemeMode.DARK,
    val language: AppLanguage = AppLanguage.RU,
    val connectOnLaunch: Boolean = false,
    val reconnect: Boolean = true,
    val autoServer: Boolean = true,
    val notifyExpiry: Boolean = true,
    val notifyErrors: Boolean = true,
    val notifyStatus: Boolean = false,
    val selectedServerId: String = "nl"
)

data class Server(val id: String, val countryRu: String, val countryEn: String,
                  val cityRu: String, val cityEn: String, val flagAsset: String)

data class ConnectionState(
    val status: ConnectionStatus = ConnectionStatus.DISCONNECTED,
    val serverId: String? = null,
    val startedAtMillis: Long? = null
)

data class Device(val id: String, val label: String, val current: Boolean)

object DemoData {
    val servers = listOf(
        Server("nl", "Нидерланды", "Netherlands", "Амстердам", "Amsterdam", "flag_nl"),
        Server("de", "Германия", "Germany", "Франкфурт", "Frankfurt", "flag_de"),
        Server("fi", "Финляндия", "Finland", "Хельсинки", "Helsinki", "flag_fi"),
        Server("pl", "Польша", "Poland", "Варшава", "Warsaw", "flag_pl"),
        Server("fr", "Франция", "France", "Париж", "Paris", "flag_fr")
    )
    val devices = listOf(Device("current", "Android", true), Device("desktop", "MacBook Pro", false))
    fun server(id: String) = servers.firstOrNull { it.id == id } ?: servers.first()
}
