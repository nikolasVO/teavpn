package app.teavpn.android.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import app.teavpn.core.ThemeMode

@Immutable
data class TeaColors(val background: Color, val surface: Color, val elevated: Color, val text: Color,
    val muted: Color, val border: Color, val accent: Color, val accentText: Color, val onAccent: Color,
    val warning: Color, val danger: Color, val dark: Boolean)
val DarkColors = TeaColors(Color(0xFF0A111B), Color(0xFF131F2C), Color(0xFF1A2A39), Color(0xFFF1F6F7),
    Color(0xFF91A4AE), Color(0xFF294050), Color(0xFFBAF57B), Color(0xFFBAF57B), Color(0xFF0A111B),
    Color(0xFFF5C985), Color(0xFFF3A6A6), true)
val LightColors = TeaColors(Color(0xFFF4F7F2), Color.White, Color(0xFFE9EFE5), Color(0xFF1B2A20),
    Color(0xFF617168), Color(0xFFD4DECF), Color(0xFFBAF57B), Color(0xFF386C24), Color(0xFF172512),
    Color(0xFF8A5D10), Color(0xFFB43C3C), false)
val LocalTeaColors = staticCompositionLocalOf { DarkColors }
val tea: TeaColors @Composable @ReadOnlyComposable get() = LocalTeaColors.current

@Composable fun TeaTheme(mode: ThemeMode, content: @Composable () -> Unit) {
    val dark = when (mode) { ThemeMode.DARK -> true; ThemeMode.LIGHT -> false; ThemeMode.SYSTEM -> isSystemInDarkTheme() }
    val c = if (dark) DarkColors else LightColors
    val scheme = if (dark) darkColorScheme(primary=c.accent, onPrimary=c.onAccent, background=c.background,
        onBackground=c.text, surface=c.surface, onSurface=c.text, surfaceVariant=c.elevated, onSurfaceVariant=c.muted,
        outline=c.border, error=c.danger) else lightColorScheme(primary=c.accentText, onPrimary=Color.White,
        background=c.background, onBackground=c.text, surface=c.surface, onSurface=c.text,
        surfaceVariant=c.elevated, onSurfaceVariant=c.muted, outline=c.border, error=c.danger)
    CompositionLocalProvider(LocalTeaColors provides c) {
        MaterialTheme(colorScheme=scheme, typography=Typography(
            headlineLarge=TextStyle(fontFamily=FontFamily.SansSerif,fontWeight=FontWeight.Bold,fontSize=28.sp,lineHeight=36.sp),
            titleMedium=TextStyle(fontFamily=FontFamily.SansSerif,fontWeight=FontWeight.SemiBold,fontSize=15.sp,lineHeight=22.sp),
            bodyMedium=TextStyle(fontFamily=FontFamily.SansSerif,fontSize=13.sp,lineHeight=20.sp),
            bodySmall=TextStyle(fontFamily=FontFamily.SansSerif,fontSize=12.sp,lineHeight=18.sp),
            labelLarge=TextStyle(fontFamily=FontFamily.SansSerif,fontWeight=FontWeight.SemiBold,fontSize=15.sp,lineHeight=22.sp)
        ), content=content)
    }
}
