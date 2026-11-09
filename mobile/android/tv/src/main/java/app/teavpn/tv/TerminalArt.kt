package app.teavpn.tv

import androidx.compose.foundation.Canvas
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.foundation.layout.size
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlin.math.asin
import kotlin.math.atan2
import kotlin.math.pow
import kotlin.math.sqrt

/** Static point art keeps TV GPUs idle and works with reduced-motion preferences. */
@Composable
internal fun AsciiGlobe(diameter: Dp = 150.dp) {
    val color = MaterialTheme.colorScheme.primary
    Canvas(Modifier.size(diameter)) {
        val radius = size.minDimension * .46f
        for (row in -22..22) for (col in -22..22) {
            val x = col / 22.0; val y = row / 22.0; val r = x*x+y*y
            if (r > 1.0) continue
            val lat = asin(-y); val lon = atan2(x, sqrt(1-r))-.45
            val land = terminalLand(lon * 180 / Math.PI, lat * 180 / Math.PI)
            if (land || r > .94) drawCircle(color.copy(alpha = if (r > .94) .55f else .9f),
                radius = radius * .008f, center = center + Offset((x*radius).toFloat(), (y*radius).toFloat()))
        }
    }
}

@Composable
internal fun AsciiRouter(modifier: Modifier = Modifier.size(260.dp, 158.dp)) {
    val color = MaterialTheme.colorScheme.primary
    Canvas(modifier) {
        val points = listOf(
            listOf(72f to 138f,72f to 43f,79f to 33f,86f to 43f,86f to 130f),
            listOf(137f to 127f,137f to 30f,144f to 20f,151f to 30f,151f to 122f),
            listOf(210f to 127f,210f to 30f,217f to 20f,224f to 30f,224f to 133f),
            listOf(278f to 137f,278f to 42f,285f to 32f,292f to 42f,292f to 144f),
            listOf(40f to 158f,93f to 127f,318f to 144f,273f to 183f,40f to 172f,40f to 158f,273f to 170f,318f to 144f,318f to 183f,273f to 215f,40f to 197f,40f to 172f),
            listOf(273f to 170f,273f to 215f), listOf(64f to 151f,274f to 164f), listOf(81f to 140f,288f to 155f)
        )
        points.forEach { line -> line.zipWithNext().forEach { (a,b) ->
            val start = Offset(a.first/360*size.width,a.second/230*size.height)
            val end = Offset(b.first/360*size.width,b.second/230*size.height)
            val count = ((end-start).getDistance() / (size.width/110)).toInt().coerceAtLeast(1)
            for (i in 0..count) drawCircle(color, size.width/400, start+(end-start)*(i.toFloat()/count))
        } }
        repeat(4) { drawCircle(color, size.width/180, Offset((139f+it*16)/360*size.width,(187f+it)/230*size.height)) }
    }
}

@Composable
internal fun TeaMark() {
    val color = MaterialTheme.colorScheme.primary
    Canvas(Modifier.size(29.dp)) {
        val s = size.width/48
        fun line(a: Pair<Float,Float>, b: Pair<Float,Float>) = drawLine(color, Offset(a.first*s,a.second*s),Offset(b.first*s,b.second*s),s*1.5f)
        listOf(8f to 24f,35f to 24f,35f to 34f,30f to 42f,14f to 42f,8f to 34f,8f to 24f).zipWithNext().forEach { (a,b)->line(a,b) }
        listOf(35f to 27f,42f to 27f,42f to 34f,35f to 38f).zipWithNext().forEach { (a,b)->line(a,b) }
        line(3f to 46f,40f to 46f)
        listOf(22f to 19f,18f to 13f,23f to 8f,21f to 3f).zipWithNext().forEach { (a,b)->line(a,b) }
    }
}

internal fun Modifier.terminalBorder(color: Color) = drawWithContent {
    drawContent()
    drawRoundRect(color, cornerRadius = androidx.compose.ui.geometry.CornerRadius(7.dp.toPx()),
        style = Stroke(1.dp.toPx(), pathEffect = PathEffect.dashPathEffect(floatArrayOf(3.dp.toPx(),4.dp.toPx()))))
}

private val terminalContinents = listOf(
    listOf(-168.0 to 72.0,-132.0 to 70.0,-126.0 to 50.0,-119.0 to 48.0,-112.0 to 32.0,-98.0 to 18.0,-87.0 to 15.0,-80.0 to 25.0,-81.0 to 30.0,-64.0 to 45.0,-52.0 to 50.0,-60.0 to 60.0,-83.0 to 60.0,-95.0 to 72.0,-120.0 to 72.0,-150.0 to 62.0),
    listOf(-55.0 to 83.0,-20.0 to 80.0,-20.0 to 65.0,-42.0 to 59.0,-60.0 to 70.0),
    listOf(-82.0 to 12.0,-72.0 to 11.0,-60.0 to 5.0,-50.0 to -2.0,-35.0 to -6.0,-40.0 to -22.0,-52.0 to -35.0,-68.0 to -55.0,-73.0 to -44.0,-70.0 to -25.0,-80.0 to -5.0),
    listOf(-18.0 to 35.0,-2.0 to 37.0,14.0 to 33.0,31.0 to 31.0,35.0 to 17.0,51.0 to 11.0,44.0 to -12.0,33.0 to -32.0,20.0 to -35.0,13.0 to -18.0,10.0 to 0.0,-5.0 to 5.0,-18.0 to 15.0),
    listOf(-10.0 to 36.0,-10.0 to 44.0,2.0 to 50.0,8.0 to 55.0,0.0 to 58.0,10.0 to 71.0,29.0 to 70.0,40.0 to 55.0,60.0 to 55.0,80.0 to 73.0,130.0 to 70.0,170.0 to 60.0,155.0 to 45.0,130.0 to 35.0,120.0 to 20.0,105.0 to 2.0,90.0 to 20.0,75.0 to 5.0,67.0 to 25.0,50.0 to 30.0,35.0 to 30.0,30.0 to 40.0,15.0 to 40.0,10.0 to 36.0),
    listOf(-8.0 to 50.0,2.0 to 51.0,-2.0 to 59.0,-7.0 to 58.0),
    listOf(44.0 to -12.0,50.0 to -15.0,47.0 to -25.0,44.0 to -23.0),
    listOf(112.0 to -11.0,136.0 to -12.0,154.0 to -25.0,146.0 to -39.0,116.0 to -34.0)
)
private fun terminalLand(x: Double, y: Double) = terminalContinents.any { polygon ->
    var inside = false
    var j = polygon.lastIndex
    polygon.indices.forEach { i ->
        val a = polygon[i]; val b = polygon[j]
        if ((a.second > y) != (b.second > y) && x < (b.first-a.first)*(y-a.second)/(b.second-a.second)+a.first) inside = !inside
        j = i
    }
    inside
}
