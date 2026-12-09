package app.teavpn.android.ui.screens

import android.app.Activity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.teavpn.android.LiveAccountViewModel
import app.teavpn.android.ui.components.*
import app.teavpn.android.ui.i18n.translator
import app.teavpn.android.ui.theme.tea
import app.teavpn.android.vpn.PhoneVpnManager
import app.teavpn.android.vpn.PhoneVpnStatus

@Composable fun LiveHomeScreen(vm: LiveAccountViewModel, navigate: (String)->Unit) {
    val state by vm.state.collectAsStateWithLifecycle();val phone by vm.phone.collectAsStateWithLifecycle()
    val preparing by vm.preparing.collectAsStateWithLifecycle();val phoneError by vm.phoneError.collectAsStateWithLifecycle()
    val context=LocalContext.current;val t=translator()
    var permissionDenied by remember { mutableStateOf(false) }
    val permission=rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        if(it.resultCode==Activity.RESULT_OK) {permissionDenied=false;vm.connect()} else permissionDenied=true
    }
    val active=phone.status==PhoneVpnStatus.CONNECTED
    val connecting=preparing || phone.status==PhoneVpnStatus.CONNECTING
    val stopping=phone.status==PhoneVpnStatus.DISCONNECTING
    val error=phone.status==PhoneVpnStatus.ERROR || phoneError!=null
    val canConnect=state.snapshot?.subscription?.status=="active" && state.selectedCountry!=null && state.snapshot?.requiresSessionUpgrade==false
    TeaScreen("") {
        AsciiGlobe(Modifier.padding(top=8.dp))
        Gap(12)
        Text(when {
            active->t("■ VPN ВКЛЮЧЕН","■ VPN CONNECTED")
            stopping->t("□ ОТКЛЮЧЕНИЕ…","□ DISCONNECTING…")
            connecting->t("□ ПОДКЛЮЧЕНИЕ…","□ CONNECTING…")
            error->t("□ ОШИБКА VPN","□ VPN ERROR")
            else->t("□ VPN ВЫКЛЮЧЕН","□ VPN DISCONNECTED")
        },modifier=Modifier.fillMaxWidth(),color=if(error)tea.danger else if(active)tea.accentText else tea.text,
            textAlign=TextAlign.Center,fontSize=23.sp,fontWeight=FontWeight.SemiBold,lineHeight=30.sp)
        Gap(5)
        Text(when {
            active->t("Подключение защищено","Connection protected")
            stopping->t("Завершаем VPN-сеанс","Ending the VPN session")
            connecting->t("Проверяем защищённый туннель","Verifying the secure tunnel")
            else->t("Подключение не защищено","Connection is not protected")
        },Modifier.fillMaxWidth(),color=tea.muted,textAlign=TextAlign.Center,fontSize=13.sp)
        Gap(22)
        if (active && phone.directFallbackActive) {
            InfoCard(t("Резервный VPN", "Backup VPN"),
                t("Российские серверы недоступны. Сайты из списка «без VPN» временно недоступны. Остальные сайты работают через зарубежные серверы. Обычный режим восстановится автоматически.",
                    "Russian servers are unavailable. Sites in the no-VPN list are temporarily unavailable. Other sites use foreign servers. Normal routing will resume automatically."), warning = true)
            Gap(12)
        }
        if (phone.strictMode) {
            val routingDescription = if (phone.routingScope == "pinned_ru_split") t(
                "Обязательные российские сервисы используют российский выход или блокируются. Другие распознанные домены используют выбранную страну при однозначном HTTP/1 или TLS; зарубежные HTTP/2, HTTP/3, ECH и UDP блокируются. Неизвестные назначения — российский выход или блокировка. Системная блокировка без VPN: ",
                "Required Russian services use a Russian exit or are blocked. Other recognized domains use the selected country for unambiguous HTTP/1 or TLS; foreign HTTP/2, HTTP/3, ECH and UDP are blocked. Unknown destinations use a Russian exit or are blocked. System VPN lockdown: ") else t(
                "В текущем тестовом режиме весь публичный трафик использует российский выход или блокируется. Разделение по зарубежной стране пока недоступно. Системная блокировка без VPN: ",
                "In this test mode all public traffic uses a Russian exit or is blocked. Foreign split routing is unavailable. System VPN lockdown: ")
            InfoCard(t("Строгий российский маршрут", "Strict Russian routing"), routingDescription +
                if (phone.systemLockdown) t("включена", "enabled") else t("не подтверждена", "not confirmed"))
            Gap(12)
        }
        if (phone.errorCode == "pinned_lockdown_required") {
            InfoCard(t("Включите защиту Android", "Enable Android protection"), t(
                "В системных настройках VPN включите «Постоянная VPN» и «Блокировать соединения без VPN» для TeaVPN. Строгий режим требует Android 10 или новее.",
                "Enable Always-on VPN and Block connections without VPN for TeaVPN in system settings. Strict mode requires Android 10 or newer."), warning = true)
            Gap(12)
        }
        if (phone.errorCode == "pinned_policy_rejected") {
            InfoCard(t("Политика маршрута отклонена", "Routing policy rejected"), t(
                "Не удалось проверить обязательный российский маршрут. Подключение заблокировано; обновите TeaVPN или обратитесь в поддержку.",
                "The mandatory Russian routing policy could not be verified. Connection is blocked; update TeaVPN or contact support."), warning = true)
            Gap(12)
        }
        if (phone.errorCode in setOf("pinned_core_upgrade_required", "pinned_allocator_unavailable")) {
            InfoCard(t("Подключение заблокировано", "Connection blocked"),
                if (phone.errorCode == "pinned_core_upgrade_required") t(
                    "Для строгого режима требуется обновлённое ядро TeaVPN. Установите актуальную версию приложения.",
                    "Strict mode requires the updated TeaVPN core. Install the current application version.") else t(
                    "Локальное состояние защищённого DNS недоступно. Автоматический сброс запрещён; обратитесь в поддержку.",
                    "Protected DNS state is unavailable. Automatic reset is disabled; contact support."), warning = true)
            Gap(12)
        }
        val server=state.snapshot?.servers?.firstOrNull{it.countryCode==state.selectedCountry}
        TeaRow(server?.countryName ?: t("Выберите регион","Choose a region"),"",flag=server?.countryCode?.lowercase()?.let{"flag_$it"},onClick={navigate("servers")})
        Gap(14)
        Row(Modifier.fillMaxWidth().terminalBorder().padding(vertical=13.dp),horizontalArrangement=Arrangement.Center) {
            Text("↓ —  |  ↑ —",color=tea.muted,fontSize=14.sp)
        }
        Gap(5)
        Text(t("Измерения скорости недоступны","Speed measurements unavailable"),Modifier.fillMaxWidth(),textAlign=TextAlign.Center,color=tea.muted,fontSize=10.sp)
        Gap(18)
        TeaButton(when {
            active->t("ОТКЛЮЧИТЬ","DISCONNECT")
            stopping->t("ОТКЛЮЧЕНИЕ…","DISCONNECTING…")
            connecting->t("ОТМЕНИТЬ ПОДКЛЮЧЕНИЕ","CANCEL CONNECTION")
            else->t("ПОДКЛЮЧИТЬ","CONNECT")
        },modifier=Modifier.semantics { contentDescription="phone-vpn-control" },enabled=!stopping && (active || connecting || canConnect),onClick={
            if(active || connecting)vm.disconnect() else {
                val intent=PhoneVpnManager.permissionIntent(context)
                if(intent==null)vm.connect() else permission.launch(intent)
            }
        })
        if(state.loading && state.snapshot==null) {Gap(16);LinearProgressIndicator(Modifier.fillMaxWidth(),color=tea.accentText,trackColor=tea.border)}
        if(state.snapshot?.requiresSessionUpgrade==true) {
            Gap(16);InfoCard(t("Нужен новый вход","Sign in again"),t("Войдите заново, чтобы зарегистрировать защищённый сеанс этого телефона.","Sign in again to register this phone's secure session."))
            TeaTextButton(t("Войти заново","Sign in again"),onClick={vm.logout();navigate("login")})
        } else if(state.snapshot!=null && state.snapshot?.subscription?.status!="active") {
            Gap(16);InfoCard(t("Нет действующей подписки","No active subscription"),t("Проверьте тариф и срок доступа в аккаунте.","Check your plan and access expiry in your account."))
            TeaTextButton(t("Моя подписка","My subscription"),onClick={navigate("subscription")})
        }
        if(permissionDenied) {Gap(12);InfoCard(t("Нужно разрешение Android","Android permission required"),t("Нажмите «Подключить» и подтвердите системный запрос.","Tap Connect and approve the system request."),warning=true)}
        if(error) {Gap(12);LiveErrorCard(phoneError ?: "VPN_CONNECTION_FAILED")}
        state.issue?.let {Gap(12);LiveErrorCard(it)}
        if(state.snapshot==null || error || state.issue!=null) {Gap(12);TeaButton(t("ОБНОВИТЬ","REFRESH"),outlined=true,busy=state.loading,onClick=vm.account::refresh)}
    }
}

@Composable fun LiveServersScreen(vm: LiveAccountViewModel, back:()->Unit) {
    val state by vm.state.collectAsStateWithLifecycle();val t=translator()
    TeaScreen(t("Регион","Region"),t("// Выберите сервер","// Choose a server")) {
        if(state.loading && state.snapshot==null)LinearProgressIndicator(Modifier.fillMaxWidth(),color=tea.accentText)
        val servers=state.snapshot?.servers.orEmpty().distinctBy{it.countryCode}
        servers.forEach {server->
            TeaRow(server.countryName,if(server.available)"" else t("Недоступен","Unavailable"),flag="flag_${server.countryCode.lowercase()}",
                selected=state.selectedCountry==server.countryCode,onClick=if(server.available)({vm.selectCountry(server.countryCode);back()})else null)
            Gap(10)
        }
        if(servers.isEmpty() && !state.loading)InfoCard(t("Нет доступных серверов","No available servers"),t("Обновите список. Страны поступают из вашего аккаунта.","Refresh the list. Countries come from your account."))
        Gap(12);TeaButton(t("ОБНОВИТЬ СПИСОК","REFRESH LIST"),outlined=true,busy=state.loading,onClick=vm.account::refresh)
        state.issue?.let {Gap(12);LiveErrorCard(it)}
    }
}
