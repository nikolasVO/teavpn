package app.teavpn.android.ui.components

import android.graphics.Bitmap
import android.graphics.Canvas
import android.util.LruCache
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.caverock.androidsvg.SVG
import app.teavpn.android.ui.theme.tea

private val bitmapCache = object : LruCache<String, Bitmap>(4 * 1024 * 1024) {
    override fun sizeOf(key: String, value: Bitmap): Int = value.byteCount
}
/** Renders the entire original Figma SVG. No remote URLs or path reconstruction. */
@Composable fun TeaAsset(name: String, width: Dp = 24.dp, height: Dp = width,
    tint: Color? = null, description: String? = null) {
    val context = LocalContext.current
    val density = LocalDensity.current
    val w = with(density) { width.roundToPx().coerceAtLeast(1) }
    val h = with(density) { height.roundToPx().coerceAtLeast(1) }
    val bitmap = remember(name, w, h) {
        val key = "$name:$w:$h"
        bitmapCache.get(key) ?: Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888).also {
            val svg = SVG.getFromAsset(context.assets, "figma/$name.svg")
            svg.setDocumentWidth(w.toFloat())
            svg.setDocumentHeight(h.toFloat())
            val canvas = Canvas(it)
            canvas.drawPicture(svg.renderToPicture(w, h))
            bitmapCache.put(key, it)
        }
    }
    Image(bitmap.asImageBitmap(), contentDescription=description,
        modifier=Modifier.size(width, height), colorFilter=tint?.let { ColorFilter.tint(it) })
}
@Composable fun TeaIcon(name: String, size: Dp = 24.dp, tint: Color = tea.accentText,
    description: String? = null) = TeaAsset(name, size, size, tint, description)
