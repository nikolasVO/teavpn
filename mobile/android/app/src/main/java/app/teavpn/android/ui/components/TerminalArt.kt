package app.teavpn.android.ui.components

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import app.teavpn.android.ui.theme.tea
import kotlin.math.*

/** Static dot geometry is cached and needs no animation clock, bitmap or network asset. */
@Composable fun AsciiGlobe(modifier: Modifier = Modifier) {
    val color = tea.accentText
    val dots = remember {
        val continents = listOf(
            listOf(-168f to 68f,-132f to 73f,-103f to 80f,-58f to 53f,-60f to 42f,-82f to 24f,-101f to 16f,-113f to 31f,-129f to 48f,-158f to 59f),
            listOf(-81f to 12f,-61f to 11f,-35f to -7f,-41f to -22f,-54f to -55f,-70f to -48f,-77f to -15f),
            listOf(-52f to 82f,-22f to 75f,-36f to 59f,-48f to 61f,-61f to 73f),
            listOf(-11f to 36f,-10f to 58f,9f to 72f,28f to 71f,40f to 57f,27f to 41f,47f to 30f,42f to 12f,26f to -34f,13f to -35f,7f to -13f,-16f to 12f),
            listOf(28f to 72f,80f to 77f,158f to 62f,178f to 50f,145f to 32f,122f to 21f,108f to 0f,79f to 9f,61f to 27f,35f to 34f),
            listOf(113f to -12f,151f to -10f,154f to -38f,130f to -44f,114f to -31f)
        )
        fun inside(x:Float,y:Float,p:List<Pair<Float,Float>>):Boolean {
            var result=false; var j=p.lastIndex
            for(i in p.indices) { val a=p[i];val b=p[j]
                if((a.second>y)!=(b.second>y) && x<(b.first-a.first)*(y-a.second)/(b.second-a.second)+a.first)result=!result
                j=i
            };return result
        }
        buildList {
            for(row in -44..44) for(col in -50..50) {
                val x=col/50f;val y=row/44f; val r=x*x+y*y
                if(r>1)continue
                val lon=(atan2(x,sqrt(1-r))*180/PI-28).toFloat();val lat=(asin(-y)*180/PI).toFloat()
                if(continents.any { inside(lon,lat,it) } || r>.967f || (row%8==0 && abs(x)>.76f))add(Offset(x,y))
            }
        }
    }
    Canvas(modifier.fillMaxWidth().aspectRatio(1.48f).semantics { contentDescription="ASCII · глобус" }) {
        val r=min(size.width/2.25f,size.height/2.05f);val center=Offset(size.width/2,size.height/2)
        dots.forEach { drawCircle(color, max(.7f,r/145),center+Offset(it.x*r,it.y*r)) }
        for(row in -5..5) for(col in -44..44) if(abs(col)>32 && abs(col)<43-abs(row)) {
            drawCircle(color.copy(alpha=.45f),max(.6f,r/160), center+Offset(col*r/35f,row*r/6f))
        }
    }
}

@Composable fun AsciiRouter(modifier: Modifier = Modifier) {
    val color=tea.accentText
    Canvas(modifier.fillMaxWidth().aspectRatio(1.65f).semantics { contentDescription="ASCII · роутер с четырьмя антеннами" }) {
        val scale=size.width/360f
        fun pt(x:Float,y:Float)=Offset(x*scale,y*scale)
        fun line(x:Float,y:Float,xx:Float,yy:Float) {
            val start=pt(x,y);val end=pt(xx,yy);val distance=(end-start).getDistance();val count=max(1,(distance/(4.3f*scale)).toInt())
            for(i in 0..count)drawCircle(color,1.05f*scale,start+(end-start)*(i.toFloat()/count))
        }
        // Four independent antenna stems, with a small perspective offset on their back edge.
        listOf(104f to 38f,159f to 28f,218f to 28f,274f to 34f).forEach { (x,y) ->
            line(x,y,x,y+99);line(x+5,y-4,x+5,y+95);line(x,y,x+5,y-4)
        }
        line(53f,154f,109f,122f);line(109f,122f,285f,137f);line(285f,137f,286f,162f)
        line(53f,154f,232f,172f);line(232f,172f,286f,143f);line(232f,172f,232f,198f)
        line(53f,154f,53f,180f);line(53f,180f,232f,198f);line(232f,198f,286f,166f)
        for(i in 1..6)line(68f+i*23,146f-i*2,110f+i*23,129f+i*2)
        for(i in 1..4)line(70f,151f-i*5,254f,167f-i*6)
        for(i in 0..3)drawCircle(color,2.2f*scale,pt(135f+i*10,178f+i))
    }
}

@Composable fun TerminalRule(modifier: Modifier = Modifier) {
    val color=tea.border
    Canvas(modifier.fillMaxWidth().height(10.dp)) {
        val p=Path().apply { moveTo(0f,size.height);lineTo(8.dp.toPx(),1f);lineTo(size.width-8.dp.toPx(),1f);lineTo(size.width,size.height) }
        drawPath(p,color,style=Stroke(1.dp.toPx()))
    }
}

@Composable fun Modifier.terminalBorder(selected:Boolean=false, dashed:Boolean=true):Modifier {
    val color=if(selected)tea.accentText else tea.border
    return drawBehind { drawRoundRect(color,cornerRadius=CornerRadius(14.dp.toPx()),style=Stroke(if(selected)1.4.dp.toPx() else 1.dp.toPx(),pathEffect=if(dashed && !selected)PathEffect.dashPathEffect(floatArrayOf(2.dp.toPx(),3.dp.toPx())) else null)) }
}
