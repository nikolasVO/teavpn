package app.teavpn.android.ui.components

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.teavpn.android.ui.i18n.tr
import app.teavpn.android.ui.theme.tea

@Composable fun BrandHeader(onBack: (() -> Unit)? = null, routerMode: Boolean = false, demoMode: Boolean = true) {
    Row(Modifier.fillMaxWidth().padding(horizontal=26.dp).height(64.dp),verticalAlignment=Alignment.CenterVertically) {
        Box(Modifier.size(31.dp).background(tea.accent,RoundedCornerShape(10.dp)),contentAlignment=Alignment.Center) {
            Text("T",color=tea.onAccent,fontSize=20.sp,fontWeight=FontWeight.Bold)
        }
        Spacer(Modifier.width(12.dp))
        Text("TEA VPN",color=tea.text,fontSize=18.sp,fontWeight=FontWeight.Bold)
        Spacer(Modifier.weight(1f))
        if (routerMode || demoMode) Text(if(routerMode)tr("РОУТЕР","ROUTER") else tr("ДЕМО","DEMO"),color=tea.warning,fontSize=10.sp,fontWeight=FontWeight.SemiBold,
            modifier=Modifier.background(tea.surface,RoundedCornerShape(8.dp)).padding(horizontal=8.dp,vertical=5.dp))
        if(onBack!=null) IconButton(onClick=onBack) {TeaIcon("back",22.dp,tea.muted,tr("Назад","Back"))}
    }
}
@Composable fun BottomTabs(selected: String, navigate: (String)->Unit) {
    val tabs=listOf(Triple("home","home",tr("Главная","Home")),Triple("servers","globe",tr("Серверы","Servers")),
        Triple("subscription","card",tr("Подписка","Access")),Triple("router","monitor",tr("Роутер","Router")),Triple("profile","user",tr("Профиль","Profile")))
    Row(Modifier.padding(horizontal=16.dp).padding(top=8.dp,bottom=12.dp).fillMaxWidth()
        .background(tea.surface,RoundedCornerShape(22.dp)).padding(8.dp),verticalAlignment=Alignment.CenterVertically) {
        tabs.forEach { (route,icon,label)->
            val active=route==selected
            Column(Modifier.weight(1f).heightIn(min=50.dp).selectable(active,role=Role.Tab,onClick={navigate(route)}).padding(vertical=5.dp),
                horizontalAlignment=Alignment.CenterHorizontally,verticalArrangement=Arrangement.spacedBy(4.dp)) {
                TeaIcon(icon,22.dp,if(active)tea.accentText else tea.muted)
                Text(label,color=if(active)tea.text else tea.muted,fontSize=10.sp,lineHeight=14.sp)
            }
        }
    }
}
