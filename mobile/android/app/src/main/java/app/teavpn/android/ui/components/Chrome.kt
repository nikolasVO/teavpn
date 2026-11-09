package app.teavpn.android.ui.components

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.teavpn.android.ui.i18n.tr
import app.teavpn.android.ui.theme.tea

@Composable fun BrandHeader(onBack: (() -> Unit)? = null, routerMode: Boolean = false, demoMode: Boolean = true, plan:String?=null) {
    Column(Modifier.fillMaxWidth().padding(horizontal=26.dp)) {
        Row(Modifier.height(64.dp),verticalAlignment=Alignment.CenterVertically) {
            if(onBack!=null) {
                IconButton(onClick=onBack, modifier=Modifier.size(44.dp)) { TeaIcon("back",24.dp,tea.accentText,tr("Назад","Back")) }
            } else {
                val accent=tea.accentText
                Canvas(Modifier.size(32.dp)) {
                    val s=size.width/32
                    val cup=Path().apply { moveTo(4*s,13*s);lineTo(25*s,13*s);lineTo(24*s,23*s);quadraticTo(15*s,33*s,5*s,23*s);close() }
                    drawPath(cup,accent,style=Stroke(1.2f*s));drawLine(accent,Offset(2*s,29*s),Offset(28*s,29*s),1.2f*s)
                    val steam=Path().apply {moveTo(13*s,10*s);cubicTo(6*s,5*s,19*s,4*s,13*s,0f)}
                    drawPath(steam,accent,style=Stroke(1.1f*s))
                    val handle=Path().apply {moveTo(25*s,15*s);cubicTo(36*s,12*s,32*s,25*s,24*s,23*s)}
                    drawPath(handle,accent,style=Stroke(1.2f*s))
                }
                Spacer(Modifier.width(12.dp));Text("TeaVPN",color=tea.text,fontSize=25.sp)
                Spacer(Modifier.weight(1f))
                val badge=if(demoMode)tr("ДЕМО","DEMO") else plan?.takeIf{it.isNotBlank()}
                if(badge!=null)Text("[ ${badge.uppercase()} ]",color=tea.accentText,fontSize=14.sp)
            }
        }
        if(onBack==null)TerminalRule()
    }
}

@Composable fun BottomTabs(selected: String, navigate: (String)->Unit) {
    val tabs=listOf(Triple("home","home","VPN"),Triple("router","router",tr("Роутер","Router")),Triple("settings","settings",tr("Настройки","Settings")))
    Column(Modifier.padding(horizontal=22.dp).padding(top=6.dp,bottom=8.dp)) {
        TerminalRule()
        BoxWithConstraints(Modifier.fillMaxWidth()) {
            val textMeasurer=rememberTextMeasurer()
            val labelStyle=LocalTextStyle.current.copy(fontSize=11.sp,lineHeight=16.sp)
            val labelMaxWidth=with(LocalDensity.current) { (maxWidth / 3).toPx() }
            Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
                tabs.forEach { (route,icon,label)->
                    val active=route==selected;val color=if(active)tea.accentText else tea.muted
                    Column(Modifier.weight(1f).heightIn(min=64.dp).selectable(active,role=Role.Tab,onClick={navigate(route)}).padding(top=7.dp,bottom=3.dp),
                        horizontalAlignment=Alignment.CenterHorizontally,verticalArrangement=Arrangement.spacedBy(5.dp)) {
                        if(icon=="router") {
                            Canvas(Modifier.size(25.dp)) {
                                val s=size.width/25
                                drawRoundRect(color,Offset(2*s,13*s),androidx.compose.ui.geometry.Size(21*s,9*s),androidx.compose.ui.geometry.CornerRadius(2*s),style=Stroke(1.5f*s))
                                drawLine(color,Offset(7*s,13*s),Offset(7*s,1*s),1.5f*s);drawLine(color,Offset(17*s,13*s),Offset(17*s,1*s),1.5f*s)
                                drawCircle(color,1*s,Offset(18*s,17*s))
                            }
                        } else TeaIcon(icon,25.dp,color)
                        val labelWidth=textMeasurer.measure(label,style=labelStyle,maxLines=1,softWrap=false).size.width
                        val labelSize=(11f * (labelMaxWidth / (labelWidth + 2f)).coerceAtMost(1f)).sp
                        Text(label,color=color,fontSize=labelSize,lineHeight=16.sp,maxLines=1,softWrap=false)
                    }
                }
            }
        }
    }
}
