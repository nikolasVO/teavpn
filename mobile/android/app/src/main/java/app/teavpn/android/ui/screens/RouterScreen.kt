package app.teavpn.android.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.teavpn.android.data.RouterController
import app.teavpn.android.ui.components.*
import app.teavpn.android.ui.i18n.translator
import app.teavpn.android.ui.theme.tea

@Composable fun RouterScreen(vm:RouterController, navigate:(String)->Unit = {}) {
    val state by vm.state.collectAsStateWithLifecycle();val t=translator();val router=state.selected
    TeaScreen("") {
        Row(Modifier.fillMaxWidth().padding(top=18.dp),verticalAlignment=Alignment.CenterVertically) {
            Text(t("Роутер","Router"),Modifier.weight(1f),color=tea.text,fontSize=26.sp)
            Text(if(router?.online==true)t("[ В СЕТИ ]","[ ONLINE ]")else t("[ НЕ В СЕТИ ]","[ OFFLINE ]"),color=if(router?.online==true)tea.accentText else tea.muted,fontSize=12.sp)
        }
        AsciiRouter(Modifier.padding(top=8.dp,bottom=12.dp))
        if(state.initializing)LinearProgressIndicator(Modifier.fillMaxWidth(),color=tea.accentText)
        if(router==null && !state.initializing) {
            InfoCard(t("Роутер не привязан","No linked router"),t("Привяжите устройство к этому аккаунту в локальной панели TeaVPN.","Link your device to this account in the local TeaVPN panel."))
        } else if(router!=null) {
            RouterToggle(t("VPN на роутере","VPN on router"),when {
                router.observedAt==null->t("Нет данных от устройства","No device report yet")
                state.pending?.action in setOf("vpn_enable","vpn_disable")->t("Ожидаем подтверждения…","Waiting for confirmation…")
                !router.online->t("Последнее полученное состояние","Last reported state")
                router.enabled && !router.connected->t("Туннель ещё не подтверждён","Tunnel not confirmed yet")
                else->t("Для VPN Wi-Fi и LAN в режиме VPN","For VPN Wi-Fi and LAN in VPN mode")
            },router.enabled,state.canChange){vm.change(if(it)"vpn_enable" else "vpn_disable")}
            Gap(12)
            val countryName=router.countries.firstOrNull{it.id==router.country}?.name ?: router.country?.uppercase()
            TeaRow(t("Страна (роутер)","Country (router)"),countryName ?: t("Не выбрана","Not selected"),icon="globe",onClick={navigate("router-regions")})
            Gap(10)
            TeaRow(t("Исключения","Exceptions"),t("Сайты без VPN","Sites without VPN"),icon="code",onClick={navigate("router-exceptions")})
            Gap(18)
            SectionLabel(t("СЕТИ РОУТЕРА","ROUTER NETWORKS"))
            val networks = router.networks
            if(networks?.splitConfigured == true) {
                TeaRow(networks.ssidVpn,t("5 ГГц · через VPN","5 GHz · via VPN"),icon="wifi");Gap(8)
                TeaRow(networks.ssid5g,t("5 ГГц · без VPN","5 GHz · direct"),icon="wifi");Gap(8)
                TeaRow(networks.ssid2g,t("2,4 ГГц · без VPN","2.4 GHz · direct"),icon="wifi");Gap(12)
                Text(t("Две обычные сети работают независимо от VPN и подписки.","The two direct networks work independently of VPN and subscription."),color=tea.muted,fontSize=12.sp)
            } else InfoCard(t("Нет данных о сетях","Network data unavailable"),t("Обновите прошивку и состояние роутера, чтобы увидеть три сети.","Update the firmware and refresh router status to see all three networks."))
            Gap(12)
            if(networks?.lanVpn != null) {
                RouterToggle(t("LAN через VPN","LAN via VPN"),
                    if(state.pending?.action in setOf("lan_vpn_enable","lan_vpn_disable"))t("Ожидаем подтверждения…","Waiting for confirmation…")
                    else t("Все проводные LAN-порты","All wired LAN ports"),
                    networks.lanVpn,state.canChange && router.canSetLanVpn){vm.change(if(it)"lan_vpn_enable" else "lan_vpn_disable")}
                Gap(8)
                Text(t("После переключения переподключите LAN-устройства для получения нового IP. Режим VPN использует состояние и подписку VPN роутера.","After switching, reconnect wired devices to obtain a new IP. VPN mode follows the router VPN state and subscription."),color=tea.muted,fontSize=12.sp)
            } else TeaRow(t("Проводной LAN","Wired LAN"),t("Режим пока недоступен","Mode unavailable"))
            if(!router.managementAvailable || !router.online) {
                Gap(14);InfoCard(if(!router.online)t("Роутер не в сети","Router is offline")else t("Управление недоступно","Management unavailable"),
                    if(!router.online)t("Проверьте питание и интернет. Команды доступны после подключения устройства.","Check power and internet. Controls become available when the router reconnects.")
                    else t("Агент управления не подключён. Обратитесь в поддержку.","The management agent is not connected. Contact support."),warning=true)
            }
            if(state.routers.size>1) {
                Gap(20);SectionLabel(t("ПРИВЯЗАННЫЕ РОУТЕРЫ","LINKED ROUTERS"))
                state.routers.forEach {item->TeaRow(item.name,item.model,selected=item.id==state.selectedId,onClick=if(!state.busy && state.pending==null)({vm.select(item.id)})else null);Gap(8)}
            }
        }
        RouterFeedback(vm)
        Gap(14);TeaTextButton(t("Обновить состояние","Refresh status"),onClick=vm::refresh)
    }
}

@Composable fun RouterRegionsScreen(vm:RouterController,back:()->Unit) {
    val state by vm.state.collectAsStateWithLifecycle();val t=translator();val router=state.selected
    TeaScreen(t("Регион роутера","Router region"),t("// Независимо от VPN телефона","// Independent of the phone VPN")) {
        router?.countries.orEmpty().forEach {country->
            TeaRow(country.name,"",flag="flag_${country.id.lowercase()}",selected=country.id==router?.country,
                onClick=if(state.canChange && router?.canSetCountry==true)({vm.changeCountry(country.id);back()})else null)
            Gap(10)
        }
        if(router?.canSetCountry!=true || router.countries.isEmpty())InfoCard(t("Выбор пока недоступен","Region selection unavailable"),t("Устройство не сообщило список поддерживаемых регионов.","The device has not reported supported regions."))
        RouterFeedback(vm)
    }
}

@Composable private fun RouterToggle(title:String,subtitle:String,checked:Boolean,enabled:Boolean,onChange:(Boolean)->Unit) {
    Row(Modifier.fillMaxWidth().terminalBorder(selected=true,dashed=false).padding(16.dp),verticalAlignment=Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {Text(title,color=tea.text,fontSize=16.sp);Gap(4);Text(subtitle,color=tea.muted,fontSize=12.sp)}
        Switch(checked=checked,onCheckedChange=onChange,enabled=enabled,colors=SwitchDefaults.colors(
            checkedThumbColor=tea.accentText,checkedTrackColor=tea.elevated,checkedBorderColor=tea.accentText,
            uncheckedThumbColor=tea.muted,uncheckedTrackColor=tea.background,uncheckedBorderColor=tea.border,
            disabledCheckedThumbColor=tea.accentText.copy(alpha=.6f),disabledCheckedTrackColor=tea.elevated))
    }
}

/** The offline preview never invents a linked device or sends router commands. */
@Composable fun DemoRouterScreen(navigate:(String)->Unit) {
    val t=translator()
    TeaScreen("") {
        Row(Modifier.fillMaxWidth().padding(top=18.dp),verticalAlignment=Alignment.CenterVertically) {
            Text(t("Роутер","Router"),Modifier.weight(1f),color=tea.text,fontSize=26.sp)
            Text(t("[ ДЕМО ]","[ DEMO ]"),color=tea.muted,fontSize=12.sp)
        }
        AsciiRouter(Modifier.padding(top=8.dp,bottom=12.dp))
        TeaRow(t("VPN на роутере","VPN on router"),t("Устройство не подключено","No device connected"))
        Gap(12)
        TeaRow(t("Страна (роутер)","Country (router)"),t("Нет данных","No data"),icon="globe")
        Gap(10)
        TeaRow(t("Исключения","Exceptions"),t("Нужен вход в аккаунт","Sign-in required"),icon="code")
        Gap(18)
        TeaRow("Wi-Fi",t("Удалённое управление недоступно","Remote control unavailable"),icon="wifi")
        Gap(16)
        Text(t("// ДЕМО · управление доступно после входа","// DEMO · sign in to manage a router"),color=tea.muted,fontSize=11.sp,lineHeight=18.sp)
    }
}

@Composable internal fun RouterFeedback(vm:RouterController) {
    val state by vm.state.collectAsStateWithLifecycle();val t=translator()
    if(state.pending!=null) {
        Gap(14)
        InfoCard(t("Команда устройству","Device command"),when(state.commandStatus){
            "unknown","expired","cancelled"->t("Результат не подтверждён. Обновите состояние перед следующей командой.","The result is unconfirmed. Refresh the device status before another command.")
            else->t("Ожидаем подтверждения роутера…","Waiting for the router to confirm…")
        })
        if(state.commandStatus in setOf("unknown","expired","cancelled"))TeaTextButton(t("Проверить состояние","Check status"),onClick=vm::acknowledgeUnknown)
    }
    state.message?.let {code->
        Gap(12)
        when(code) {
            "COMMAND_SUCCEEDED"->Text(t("// Изменение подтверждено устройством","// Change confirmed by the device"),color=tea.accentText,fontSize=12.sp)
            "OBSERVED_REFRESHED"->Text(t("// Получено последнее состояние","// Latest device state received"),color=tea.muted,fontSize=12.sp)
            "COMMAND_PENDING","OUTCOME_UNKNOWN"->Unit
            "DOMAIN_INVALID"->InfoCard(t("Проверьте домен","Check the domain"),t("Введите домен без IP-адреса, порта или маски.","Enter a domain without an IP address, port or wildcard."),warning=true)
            else->LiveErrorCard(code)
        }
    }
}
