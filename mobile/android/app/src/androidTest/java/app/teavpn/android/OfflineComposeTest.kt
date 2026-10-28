package app.teavpn.android

import android.app.Application
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.ViewModelStore
import androidx.navigation.NavHostController
import androidx.navigation.compose.rememberNavController
import androidx.test.platform.app.InstrumentationRegistry
import app.teavpn.android.data.OfflineDemoStore
import app.teavpn.android.data.PreferencesStore
import app.teavpn.android.ui.i18n.LanguageProvider
import app.teavpn.android.ui.navigation.TeaApp
import app.teavpn.android.ui.theme.TeaTheme
import org.junit.After
import org.junit.Before
import org.junit.Rule
import java.util.UUID

/** The real app UI with isolated storage; installed-app preferences are untouched. */
abstract class OfflineComposeTest {
    @get:Rule val compose = createComposeRule()
    protected lateinit var model: TeaViewModel
    protected lateinit var nav: NavHostController
    private lateinit var application: Application
    private lateinit var storageName: String
    private lateinit var store: ViewModelStore

    @Before fun prepareOfflineApp() {
        application = InstrumentationRegistry.getInstrumentation().targetContext.applicationContext as Application
        storageName = "tea.navigation.test." + UUID.randomUUID()
        store = ViewModelStore()
        model = ViewModelProvider(store, object : ViewModelProvider.Factory {
            @Suppress("UNCHECKED_CAST")
            override fun <T : ViewModel> create(modelClass: Class<T>): T =
                TeaViewModel(application, PreferencesStore(application, storageName + ".ui"),
                    OfflineDemoStore(application, storageName + ".demo")) as T
        })[TeaViewModel::class.java]
        compose.setContent {
            val settings by model.settings.collectAsState()
            val controller = rememberNavController()
            SideEffect { nav = controller }
            TeaTheme(settings.theme) { LanguageProvider(settings.language) { TeaApp(model, controller) } }
        }
    }

    @After fun cleanupOfflineApp() {
        compose.runOnIdle { store.clear() }
        application.deleteSharedPreferences(storageName + ".ui")
        application.deleteSharedPreferences(storageName + ".demo")
    }
}
