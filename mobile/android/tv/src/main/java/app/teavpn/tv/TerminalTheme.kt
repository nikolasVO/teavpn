package app.teavpn.tv

import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily

/** Shared terminal tokens for TV. Sage replaces the former fluorescent accent. */
internal val DarkColors = darkColorScheme(
    primary = Color(0xFF9FB98B), onPrimary = Color(0xFF19271D),
    background = Color(0xFF050807), onBackground = Color(0xFFE8ECE8),
    surface = Color(0xFF0B100D), onSurface = Color(0xFFE8ECE8),
    surfaceVariant = Color(0xFF162019), onSurfaceVariant = Color(0xFF919B94),
    outline = Color(0xFF35453B), secondary = Color(0xFFB0C99D)
)
internal val LightColors = lightColorScheme(
    primary = Color(0xFF46643A), onPrimary = Color(0xFFFAFCF6),
    background = Color(0xFFF3F5EF), onBackground = Color(0xFF19271D),
    surface = Color(0xFFFAFCF6), onSurface = Color(0xFF19271D),
    surfaceVariant = Color(0xFFE6ECDF), onSurfaceVariant = Color(0xFF5D6D61),
    outline = Color(0xFFB5C2AF), secondary = Color(0xFF46643A)
)
internal val TerminalTypography = Typography().run {
    copy(
        displayLarge = displayLarge.copy(fontFamily = FontFamily.Monospace),
        displayMedium = displayMedium.copy(fontFamily = FontFamily.Monospace),
        displaySmall = displaySmall.copy(fontFamily = FontFamily.Monospace),
        headlineLarge = headlineLarge.copy(fontFamily = FontFamily.Monospace),
        headlineMedium = headlineMedium.copy(fontFamily = FontFamily.Monospace),
        headlineSmall = headlineSmall.copy(fontFamily = FontFamily.Monospace),
        titleLarge = titleLarge.copy(fontFamily = FontFamily.Monospace),
        titleMedium = titleMedium.copy(fontFamily = FontFamily.Monospace),
        titleSmall = titleSmall.copy(fontFamily = FontFamily.Monospace),
        bodyLarge = bodyLarge.copy(fontFamily = FontFamily.Monospace),
        bodyMedium = bodyMedium.copy(fontFamily = FontFamily.Monospace),
        bodySmall = bodySmall.copy(fontFamily = FontFamily.Monospace),
        labelLarge = labelLarge.copy(fontFamily = FontFamily.Monospace),
        labelMedium = labelMedium.copy(fontFamily = FontFamily.Monospace),
        labelSmall = labelSmall.copy(fontFamily = FontFamily.Monospace)
    )
}
