package app.teavpn.android

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.*
import androidx.compose.ui.platform.LocalView
import androidx.core.view.WindowCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import app.teavpn.android.ui.i18n.LanguageProvider
import app.teavpn.android.ui.navigation.TeaApp
import app.teavpn.android.ui.theme.TeaTheme
import app.teavpn.android.ui.theme.tea

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val vm: TeaViewModel = viewModel()
            val settings by vm.settings.collectAsStateWithLifecycle()
            TeaTheme(settings.theme) {
                val dark = tea.dark
                val view = LocalView.current
                SideEffect {
                    WindowCompat.getInsetsController(window, view).apply {
                        isAppearanceLightStatusBars = !dark
                        isAppearanceLightNavigationBars = !dark
                    }
                }
                LanguageProvider(settings.language) { TeaApp(vm) }
            }
        }
    }
}
