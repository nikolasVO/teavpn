package app.teavpn.android.data

import android.content.Context
import app.teavpn.core.*
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow

/** Only UI preferences; never passwords, VPN credentials, OAuth tokens or payment details. */
class PreferencesStore(context: Context, storageName: String = "tea_ui_settings") {
    private val prefs = context.getSharedPreferences(storageName, Context.MODE_PRIVATE)
    private inline fun <reified T : Enum<T>> readEnum(key: String, fallback: T): T =
        enumValues<T>().firstOrNull { it.name == prefs.getString(key, null) } ?: fallback
    private val mutable = MutableStateFlow(UserSettings(
        theme = readEnum("theme", ThemeMode.DARK),
        language = readEnum("language", AppLanguage.RU),
        connectOnLaunch = prefs.getBoolean("connectOnLaunch", false),
        reconnect = prefs.getBoolean("reconnect", true),
        autoServer = prefs.getBoolean("autoServer", true),
        notifyExpiry = prefs.getBoolean("notifyExpiry", true),
        notifyErrors = prefs.getBoolean("notifyErrors", true),
        notifyStatus = prefs.getBoolean("notifyStatus", false),
        selectedServerId = DemoData.server(prefs.getString("server", "nl") ?: "nl").id
    ))
    val state = mutable.asStateFlow()
    @Synchronized fun update(block: (UserSettings) -> UserSettings) {
        val requested = block(mutable.value)
        val value = requested.copy(selectedServerId = DemoData.server(requested.selectedServerId).id)
        prefs.edit().putString("theme", value.theme.name).putString("language", value.language.name)
            .putBoolean("connectOnLaunch", value.connectOnLaunch).putBoolean("reconnect", value.reconnect)
            .putBoolean("autoServer", value.autoServer).putBoolean("notifyExpiry", value.notifyExpiry)
            .putBoolean("notifyErrors", value.notifyErrors).putBoolean("notifyStatus", value.notifyStatus)
            .putString("server", value.selectedServerId).apply()
        mutable.value = value
    }
    fun reset() = update { UserSettings() }
}

/** Local demo state only. No network session or connected state is persisted. */
class OfflineDemoStore(
    context: Context,
    storageName: String = "tea_offline_demo",
    private val now: () -> Long = System::currentTimeMillis
) {
    private val prefs = context.getSharedPreferences(storageName, Context.MODE_PRIVATE)
    val exampleExpiryMillis: Long
        get() {
            val existing = prefs.getLong("exampleExpiryMillis", 0L)
            if (existing > 0L) return existing
            val created = now() + 30L * 24 * 60 * 60 * 1000
            prefs.edit().putLong("exampleExpiryMillis", created).apply()
            return created
        }
    var access: AccessStatus
        get() = AccessStatus.values().firstOrNull { it.name == prefs.getString("access", null) } ?: AccessStatus.ACTIVE
        set(value) { prefs.edit().putString("access", value.name).apply() }
    var otherDevicesRemoved: Boolean
        get() = prefs.getBoolean("otherDevicesRemoved", false)
        set(value) { prefs.edit().putBoolean("otherDevicesRemoved", value).apply() }
    var explanationAccepted: Boolean
        get() = prefs.getBoolean("explanationAccepted", false)
        set(value) { prefs.edit().putBoolean("explanationAccepted", value).apply() }
    fun reset() { prefs.edit().clear().apply() }
}
