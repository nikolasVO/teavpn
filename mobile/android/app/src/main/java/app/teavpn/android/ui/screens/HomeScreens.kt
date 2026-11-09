package app.teavpn.android.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.teavpn.android.TeaViewModel
import app.teavpn.android.ui.components.*
import app.teavpn.android.ui.i18n.translator
import app.teavpn.android.ui.theme.tea
import app.teavpn.core.*

/** An explicitly labelled preview; the production home uses Android VpnService. */
@Composable fun HomeScreen(vm:TeaViewModel,navigate:(String)->Unit) {
    val t=translator();val state by vm.connection.collectAsStateWithLifecycle()
    val settings by vm.settings.collectAsStateWithLifecycle();val access by vm.access.collectAsStateWithLifecycle()
    val server=DemoData.server(if(settings.autoServer)"nl" else settings.selectedServerId)
    val active=state.status==ConnectionStatus.DEMO_CONNECTED
    val connecting=state.status==ConnectionStatus.CONNECTING
    val error=state.status==ConnectionStatus.ERROR || state.status==ConnectionStatus.OFFLINE
    TeaScreen("") {
        AsciiGlobe(Modifier.padding(top=8.dp))
        Gap(12)
        Text(when {
            active->t("■ ДЕМО ВКЛЮЧЕНО","■ DEMO CONNECTED")
            connecting->t("□ ПОДКЛЮЧЕНИЕ…","□ CONNECTING…")
            error->t("□ ОШИБКА ДЕМО","□ DEMO ERROR")
            else->t("□ VPN ВЫКЛЮЧЕН","□ VPN DISCONNECTED")
        },Modifier.fillMaxWidth(),color=if(error)tea.danger else if(active)tea.accentText else tea.text,
            fontSize=23.sp,lineHeight=30.sp,fontWeight=FontWeight.SemiBold,textAlign=TextAlign.Center)
        Gap(5)
        Text(t("Демо · трафик не защищён","Demo · traffic is not protected"),Modifier.fillMaxWidth(),color=tea.muted,fontSize=13.sp,textAlign=TextAlign.Center)
        Gap(22)
        TeaRow(t(server.countryRu,server.countryEn),t("Демонстрационный регион","Demo region"),flag=server.flagAsset,onClick={navigate("servers")})
        Gap(14)
        Row(Modifier.fillMaxWidth().terminalBorder().padding(vertical=13.dp),horizontalArrangement=Arrangement.Center) {
            Text("↓ —  |  ↑ —",color=tea.muted,fontSize=14.sp)
        }
        Gap(5)
        Text(t("Измерения скорости недоступны","Speed measurements unavailable"),Modifier.fillMaxWidth(),color=tea.muted,fontSize=10.sp,textAlign=TextAlign.Center)
        Gap(18)
        TeaButton(if(active)t("ОСТАНОВИТЬ ДЕМО","STOP DEMO") else if(connecting)t("ОТМЕНИТЬ","CANCEL") else t("ПРОВЕРИТЬ ДЕМО","TRY DEMO"),onClick={
            when {
                active || connecting->vm.disconnect()
                access!=AccessStatus.ACTIVE->navigate("subscription")
                !vm.demoPermissionAccepted->navigate("permission")
                else->vm.connect()
            }
        })
        if(error) {Gap(16);InfoCard(t("Тестовое состояние","Simulated state"),t("Сценарий выбран в настройках демоверсии. Это не проверка настоящего VPN.","This scenario was selected in demo settings. It is not a real VPN test."))}
    }
}

@Composable fun ServersScreen(vm:TeaViewModel,back:()->Unit) {
    val t=translator();val settings by vm.settings.collectAsStateWithLifecycle()
    TeaScreen(t("Регион","Region"),t("// Выберите сервер","// Choose a server")) {
        DemoData.servers.forEach{server->
            TeaRow(t(server.countryRu,server.countryEn),"",flag=server.flagAsset,
                selected=server.id==if(settings.autoServer)"nl" else settings.selectedServerId,
                onClick={vm.selectServer(server.id);back()})
            Gap(10)
        }
        Gap(8)
        Text(t("// ДЕМО · список для просмотра интерфейса","// DEMO · interface preview list"),color=tea.muted,fontSize=11.sp,lineHeight=18.sp)
    }
}
