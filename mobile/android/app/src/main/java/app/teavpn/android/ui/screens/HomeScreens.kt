package app.teavpn.android.ui.screens

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.teavpn.android.TeaViewModel
import app.teavpn.android.ui.components.*
import app.teavpn.android.ui.i18n.*
import app.teavpn.android.ui.theme.tea
import app.teavpn.core.*

@Composable fun HomeScreen(vm:TeaViewModel,navigate:(String)->Unit) {
    val t=translator();val state by vm.connection.collectAsStateWithLifecycle()
    val settings by vm.settings.collectAsStateWithLifecycle();val access by vm.access.collectAsStateWithLifecycle()
    val elapsed by vm.elapsed.collectAsStateWithLifecycle()
    val server=DemoData.server(if(settings.autoServer)"nl" else settings.selectedServerId)
    val active=state.status==ConnectionStatus.DEMO_CONNECTED
    val connecting=state.status==ConnectionStatus.CONNECTING
    val error=state.status==ConnectionStatus.ERROR || state.status==ConnectionStatus.OFFLINE
    val status=when(state.status){
        ConnectionStatus.DEMO_CONNECTED->t("Демо включено","Demo is running")
        ConnectionStatus.CONNECTING->t("Подключаем…","Connecting…")
        ConnectionStatus.ERROR->t("Ошибка подключения","Connection failed")
        ConnectionStatus.OFFLINE->t("Нет интернета","No internet")
        else->t("Не подключено","Not connected")
    }
    val action:()->Unit = {
        when {
            connecting || active -> vm.disconnect()
            access!=AccessStatus.ACTIVE -> navigate("subscription")
            !vm.demoPermissionAccepted -> navigate("permission")
            else -> vm.connect()
        }
    }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal=26.dp).padding(top=16.dp,bottom=20.dp)) {
        Text(t("Ваше соединение","Your connection"),fontSize=14.sp,color=tea.muted)
        Gap(6)
        Text(status,fontSize=28.sp,lineHeight=36.sp,fontWeight=FontWeight.Bold,color=if(active)tea.accentText else if(error)tea.danger else tea.text)
        Gap(36)
        Box(Modifier.fillMaxWidth(),contentAlignment=Alignment.Center) {
            Box(Modifier.size(249.dp).background(tea.surface,CircleShape),contentAlignment=Alignment.Center) {
                Box(Modifier.size(217.dp).background(tea.elevated,CircleShape),contentAlignment=Alignment.Center) {
                    Box(Modifier.size(175.dp).clip(CircleShape).background(if(connecting)tea.warning else tea.accent)
                        .clickable(role=Role.Button,onClick=action)
                        .semantics {contentDescription=if(active||connecting)t("Остановить демо-подключение","Stop demo connection") else t("Запустить демо-подключение","Start demo connection")},contentAlignment=Alignment.Center) {
                        if(connecting)CircularProgressIndicator(Modifier.size(56.dp),color=tea.onAccent,strokeWidth=4.dp)
                        else TeaIcon(if(active)"check" else "power",64.dp,tea.onAccent)
                    }
                }
            }
        }
        Gap(20)
        Text(if(active)t("Демо-сеанс","Demo session")+" • "+Validation.duration(elapsed)
            else if(connecting)t("Нажмите ещё раз, чтобы отменить","Tap again to cancel")
            else t("Нажмите для проверки интерфейса","Tap to test the interface"),
            Modifier.fillMaxWidth(),color=tea.text,fontSize=14.sp,lineHeight=20.sp,textAlign=TextAlign.Center)
        Gap(12)
        Text(t("VPN-туннель не создан. Трафик не защищён.","No VPN tunnel. Your traffic is not protected."),
            Modifier.fillMaxWidth(),color=tea.warning,fontSize=12.sp,lineHeight=18.sp,textAlign=TextAlign.Center)
        if(error){
            Gap(16)
            InfoCard(t("Тестовое состояние","Simulated state"),if(state.status==ConnectionStatus.OFFLINE)
                t("Выбран сценарий «Нет интернета». Изменить его можно в разделе «О приложении → Тестовые состояния».","The offline scenario is selected. Change it in About → Demo scenarios.")
                else t("Выбран сценарий ошибки сервера. Это не результат проверки настоящего VPN.","The server error scenario is selected. This is not a real VPN test result."))
            Gap(12);TeaButton(t("Повторить попытку","Try again"),onClick=action)
        }
        Gap(30)
        TeaRow(t(server.countryRu,server.countryEn),t(server.cityRu,server.cityEn)+" · "+t("Демо","Demo"),flag=server.flagAsset,onClick={navigate("servers")})
        Gap(12)
        Row(Modifier.fillMaxWidth().background(tea.surface,RoundedCornerShape(16.dp)).padding(20.dp),horizontalArrangement=Arrangement.SpaceEvenly) {
            Text("↓  —",color=tea.text,fontWeight=FontWeight.SemiBold,fontSize=16.sp)
            Text("↑  —",color=tea.text,fontWeight=FontWeight.SemiBold,fontSize=16.sp)
        }
        Gap(8)
        Text(t("Реальная статистика появится после подключения VPN","Live statistics will appear after VPN integration"),fontSize=11.sp,color=tea.muted,textAlign=TextAlign.Center,modifier=Modifier.fillMaxWidth())
    }
}

@Composable fun ServersScreen(vm:TeaViewModel,back:()->Unit) {
    val t=translator();val settings by vm.settings.collectAsStateWithLifecycle()
    TeaScreen(t("Выбор сервера","Choose a server"),t("Выберите страну или доверьтесь автоматике","Choose a country or let the app decide")) {
        TeaRow(t("Автоматически","Automatic"),t("Рекомендуемый сервер","Recommended server"),icon="spark",selected=settings.autoServer,
            onClick={vm.selectServer(null);back()})
        Gap(12)
        DemoData.servers.forEach{ server ->
            TeaRow(t(server.countryRu,server.countryEn),t(server.cityRu,server.cityEn),flag=server.flagAsset,
                selected=!settings.autoServer && settings.selectedServerId==server.id,onClick={vm.selectServer(server.id);back()})
            Gap(12)
        }
        Text(t("Демонстрационный список. Адреса серверов ещё не подключены.","Demo list. Real server addresses have not been configured."),fontSize=12.sp,lineHeight=18.sp,color=tea.muted)
    }
}
