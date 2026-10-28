package app.teavpn.android.ui.i18n

import androidx.compose.runtime.*
import androidx.compose.ui.platform.LocalConfiguration
import app.teavpn.core.AppLanguage

val LocalEnglish = staticCompositionLocalOf { false }
@Composable @ReadOnlyComposable fun tr(ru: String, en: String): String = if (LocalEnglish.current) en else ru
@Composable fun LanguageProvider(language: AppLanguage, content: @Composable () -> Unit) {
    val systemEnglish = LocalConfiguration.current.locales[0].language != "ru"
    val english = when(language) { AppLanguage.EN -> true; AppLanguage.RU -> false; AppLanguage.SYSTEM -> systemEnglish }
    CompositionLocalProvider(LocalEnglish provides english, content=content)
}

class Translator(val english: Boolean) {
    operator fun invoke(ru: String, en: String): String = if (english) en else ru
}
@Composable fun translator(): Translator = LocalEnglish.current.let { english -> remember(english) { Translator(english) } }
