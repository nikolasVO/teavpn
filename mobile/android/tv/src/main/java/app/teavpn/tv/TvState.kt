package app.teavpn.tv

import android.app.Application
import android.content.Context
import androidx.core.content.edit
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import app.teavpn.core.AccessStatus
import app.teavpn.core.AppLanguage
import app.teavpn.core.DemoData
import app.teavpn.core.DemoVpnEngine
import app.teavpn.core.ThemeMode

private class TvStore(context: Context) : TvStorage {
    private val settings = context.getSharedPreferences("tea_tv_preferences", Context.MODE_PRIVATE)
    private val demo = context.getSharedPreferences("tea_tv_local_demo", Context.MODE_PRIVATE)

    override fun loadPreferences() = TvPreferences(
        theme = enumValue(settings.getString("theme", null), ThemeMode.DARK),
        language = enumValue(settings.getString("language", null), AppLanguage.RU),
        selectedServerId = DemoData.server(settings.getString("server", "nl") ?: "nl").id,
        connectOnEntry = settings.getBoolean("connectOnEntry", false)
    )

    override fun save(preferences: TvPreferences) {
        settings.edit {
            putString("theme", preferences.theme.name)
            putString("language", preferences.language.name)
            putString("server", preferences.selectedServerId)
            putBoolean("connectOnEntry", preferences.connectOnEntry)
        }
    }

    override var access: AccessStatus
        get() = enumValue(demo.getString("access", null), AccessStatus.ACTIVE)
        set(value) { demo.edit { putString("access", value.name) } }
    override var explanationAccepted: Boolean
        get() = demo.getBoolean("explanationAccepted", false)
        set(value) { demo.edit { putBoolean("explanationAccepted", value) } }

    override fun clearDemo() { demo.edit { clear() } }

    private inline fun <reified T : Enum<T>> enumValue(value: String?, fallback: T): T =
        enumValues<T>().firstOrNull { it.name == value } ?: fallback
}

class TvViewModel(application: Application) : AndroidViewModel(application) {
    val session = TvSession(DemoVpnEngine(viewModelScope), TvStore(application))

    override fun onCleared() {
        session.stopConnection()
        super.onCleared()
    }
}
