package app.teavpn.android.ui.screens

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.teavpn.android.BuildConfig
import app.teavpn.android.TeaViewModel
import app.teavpn.android.data.*
import app.teavpn.android.ui.components.*
import app.teavpn.android.ui.i18n.*
import app.teavpn.android.ui.theme.tea
import app.teavpn.core.*

@Composable fun ProfileScreen(vm:TeaViewModel,navigate:(String)->Unit,support:()->Unit,logout:()->Unit) {
    val t=translator();val devices by vm.devices.collectAsStateWithLifecycle()
    var confirm by remember{mutableStateOf(false)}
    TeaScreen(t("Профиль","Profile"),t("Ваш аккаунт, настройки и помощь","Your account, settings and help")) {
        Row(Modifier.fillMaxWidth().background(tea.surface,RoundedCornerShape(18.dp)).padding(16.dp),verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(14.dp)) {
            Box(Modifier.size(42.dp).background(tea.elevated,CircleShape),contentAlignment=Alignment.Center){TeaIcon("user")}
            Column(Modifier.weight(1f),verticalArrangement=Arrangement.spacedBy(4.dp)) {
                Text("demo@example.com",fontSize=17.sp,fontWeight=FontWeight.SemiBold,color=tea.text)
                Text(t("Демо-аккаунт · без авторизации","Demo account · not signed in"),fontSize=12.sp,color=tea.muted)
            }
        }
        Gap(16)
        TeaRow(t("Мой роутер","My router"),t("Настоящий VPN на домашней сети","Live VPN on your home network"),icon="monitor",onClick={navigate("router")});Gap(8)
        TeaRow(t("Настройки","Settings"),t("Тема, язык и подключение","Appearance, language and connection"),icon="settings",onClick={navigate("settings")});Gap(8)
        TeaRow(t("Мои устройства","My devices"),t("${devices.size} демонстрационных сеанса","${devices.size} demo sessions"),icon="phone",onClick={navigate("devices")});Gap(8)
        TeaRow(t("Техническая поддержка","Technical support"),t("Открыть чат в Telegram","Open Telegram chat"),icon="support_telegram",external=true,onClick=support);Gap(8)
        TeaRow(t("Помощь и инструкции","Help and guides"),t("Ответы на частые вопросы","Frequently asked questions"),icon="help",onClick={navigate("help")});Gap(8)
        TeaRow(t("О приложении","About"),t("Версия, документы и обновления","Version, documents and updates"),icon="info",onClick={navigate("about")});Gap(16)
        TeaTextButton(t("Выйти из аккаунта","Sign out"),danger=true,onClick={confirm=true})
    }
    if(confirm)ConfirmDialog(t("Выйти из демоверсии?","Leave the demo?"),t("Демо-сеанс остановится. Настройки темы и языка сохранятся.","The demo session will stop. Appearance and language preferences will be kept."),
        t("Выйти","Sign out"),onConfirm={confirm=false;logout()},onDismiss={confirm=false})
}

@Composable fun DevicesScreen(vm:TeaViewModel) {
    val t=translator();val devices by vm.devices.collectAsStateWithLifecycle();var confirm by remember{mutableStateOf(false)}
    TeaScreen(t("Мои устройства","My devices"),t("Использовано ${devices.size} из 5 доступных","Using ${devices.size} of 5 slots")) {
        devices.forEach { device->
            TeaRow(device.label,if(device.current)t("Это устройство · Демо","This device · Demo") else t("Демонстрационный сеанс","Example session"),icon=if(device.current)"phone" else "monitor")
            Gap(12)
        }
        Gap(12)
        InfoCard(t("Тестовый список","Demo list"),t("Это не список устройств вашего аккаунта. Здесь можно проверить интерфейс завершения других сеансов.","These are not devices from your real account. You can test the session removal interface here."))
        Gap(24)
        TeaButton(t("Отключить другие устройства","Disconnect other devices"),secondary=true,enabled=devices.any{!it.current},onClick={confirm=true})
    }
    if(confirm)ConfirmDialog(t("Завершить другие сеансы?","End other sessions?"),t("Из локального демо-списка исчезнут другие устройства. Настоящие подключения не изменятся.","Other devices will be removed from the local demo list. Real connections will not be changed."),
        t("Отключить","Disconnect"),onConfirm={vm.revokeOtherDevices();confirm=false},onDismiss={confirm=false})
}

@Composable fun HelpScreen(support:()->Unit) {
    val t=translator();var expanded by remember{mutableStateOf(-1)}
    val questions=listOf(
        t("Почему VPN не меняет IP?","Why does the VPN not change my IP?") to t("Сейчас это демоверсия интерфейса. Туннель не создаётся. Для настоящего подключения нужны VPN-движок, конфигурация сервера и API.","This is a UI demo. It does not create a tunnel. A VPN engine, server configuration and API are required for real connectivity."),
        t("Где моя оплаченная подписка?","Where is my paid subscription?") to t("Демо-статус не связан с сайтом. Он не подтверждает покупку. В рабочей версии статус будет приходить с сервера для вашего аккаунта.","The demo status is not linked to the website and does not confirm a purchase. The production app will fetch your account's status from the server."),
        t("Как выбрать другую страну?","How can I choose another country?") to t("Откройте вкладку «Серверы» и выберите страну с флагом. Ваш выбор сохранится. Сейчас список серверов демонстрационный.","Open the Servers tab and choose a country by its flag. Your selection will be saved. The server list is currently a demo."),
        t("Как переключить тему?","How do I change the theme?") to t("Профиль → Настройки → Тема оформления. Выберите светлую, тёмную или тему устройства. Изменение применяется сразу.","Profile → Settings → Appearance. Choose light, dark or system. The change applies immediately."),
        t("Google и Telegram пока не работают?","Are Google and Telegram sign-in available?") to t("Пока это кнопки-заглушки. Они не открывают форму ввода пароля провайдера и не создают фиктивный аккаунт. Подключение OAuth выполняется отдельно.","They are placeholders for now. They do not ask for a provider password or create a fake account. OAuth integration will be added separately.")
    )
    TeaScreen(t("Помощь и инструкции","Help and guides"),t("Ответы на частые вопросы","Frequently asked questions")) {
        questions.forEachIndexed { i,(question,answer)->
            TeaRow(question,"",icon="help",onClick={expanded=if(expanded==i)-1 else i})
            if(expanded==i){Gap(6);InfoCard(t("Ответ","Answer"),answer)}
            Gap(10)
        }
        Gap(12);TeaRow(t("Техническая поддержка","Technical support"),t("Открыть чат в Telegram","Open Telegram chat"),icon="support_telegram",external=true,onClick=support)
    }
}

@Composable fun AboutScreen(navigate:(String)->Unit,notify:(String)->Unit) {
    val t=translator();val context=LocalContext.current
    fun document(url:String,label:String) {
        if(url.isBlank())notify(t("$label: ссылка ещё не указана","$label: no URL configured"))
        else if(!ExternalLinks.open(context,url))notify(t("Не удалось открыть ссылку","Could not open the link"))
    }
    TeaScreen(t("О приложении","About"),"TEA VPN · ${BuildConfig.VERSION_NAME}") {
        Box(Modifier.fillMaxWidth().height(140.dp),contentAlignment=Alignment.Center) {
            Box(Modifier.size(112.dp).background(tea.accent,RoundedCornerShape(30.dp)),contentAlignment=Alignment.Center) {
                Text("T",fontSize=64.sp,color=tea.onAccent,fontWeight=FontWeight.Bold)
            }
        }
        Gap(20)
        Text(t("Канал сборки: ","Build channel: ")+BuildConfig.DISTRIBUTION_NAME,color=tea.muted,fontSize=13.sp)
        Gap(20)
        TeaRow(t("Политика конфиденциальности","Privacy policy"),t("Ссылка будет настроена отдельно","URL pending configuration"),icon="external",external=true,
            onClick={document(BuildConfig.PRIVACY_URL,t("Политика конфиденциальности","Privacy policy"))});Gap(8)
        TeaRow(t("Условия использования","Terms of use"),t("Ссылка будет настроена отдельно","URL pending configuration"),icon="external",external=true,
            onClick={document(BuildConfig.TERMS_URL,t("Условия использования","Terms of use"))});Gap(8)
        TeaRow(t("Проверить обновления","Check for updates"),t("Версия ${BuildConfig.VERSION_NAME}","Version ${BuildConfig.VERSION_NAME}"),icon="info",
            onClick={notify(t("Обновления не подключены: приложение ещё не опубликовано","Updates are not configured: the app has not been published"))});Gap(8)
        TeaRow(t("Тестовые состояния","Demo scenarios"),t("Подписка, ошибки и отсутствие сети","Access, errors and offline mode"),icon="settings",onClick={navigate("demo-lab")})
        Gap(24);DemoNote()
    }
}

@Composable fun DemoLabScreen(vm:TeaViewModel,navigate:(String)->Unit) {
    val t=translator();val access by vm.access.collectAsStateWithLifecycle();val scenario by vm.scenario.collectAsStateWithLifecycle()
    TeaScreen(t("Тестовые состояния","Demo scenarios"),t("Только для проверки интерфейса","For interface testing only")) {
        InfoCard(t("Никаких реальных операций","No real operations"),t("Эти переключатели не меняют оплату, доступ к серверу или реальную сеть. Смена состояния остановит текущий демо-сеанс.","These controls do not change payments, server access or your network. A state change stops the current demo session."))
        Gap(24);SectionLabel(t("ПОДПИСКА","SUBSCRIPTION"))
        AccessStatus.entries.forEach { status ->
            val name=when(status){AccessStatus.ACTIVE->t("Активна","Active");AccessStatus.NONE->t("Нет подписки","No subscription");AccessStatus.EXPIRED->t("Истекла","Expired")}
            TeaRow(name,"",selected=access==status,onClick={vm.setAccess(status)});Gap(8)
        }
        Gap(16);SectionLabel(t("ПОДКЛЮЧЕНИЕ","CONNECTION"))
        DemoScenario.entries.forEach { value ->
            val name=when(value){DemoScenario.NORMAL->t("Обычный демо-сеанс","Normal demo session");DemoScenario.CONNECTION_ERROR->t("Сервер не отвечает","Server error");DemoScenario.OFFLINE->t("Нет интернета","Offline")}
            TeaRow(name,"",selected=scenario==value,onClick={vm.setScenario(value)});Gap(8)
        }
        Gap(16)
        TeaButton(t("Посмотреть главную","View home screen"),onClick={navigate("home")});Gap(12)
        TeaButton(t("Посмотреть активацию","Preview activation"),secondary=true,onClick={vm.setAccess(AccessStatus.ACTIVE);navigate("activated")})
    }
}

@Composable fun ActivatedScreen(navigate:(String)->Unit) {
    TeaScreen(tr("Доступ активирован","Access activated"),tr("Демонстрация экрана успеха","Success screen preview")) {
        Box(Modifier.fillMaxWidth().height(180.dp),contentAlignment=Alignment.Center) {
            Box(Modifier.size(108.dp).background(tea.accent,CircleShape),contentAlignment=Alignment.Center){TeaIcon("check",64.dp,tea.onAccent)}
        }
        InfoCard(tr("Пример, а не подтверждение оплаты","Example, not payment confirmation"),tr("Этот экран открыт из тестовых состояний. Покупка не выполнялась и статус настоящего аккаунта не проверялся.",
            "This screen was opened from demo scenarios. No purchase was made and no real account status was checked."))
        Gap(24);TeaButton(tr("Перейти к подключению","Go to connection"),onClick={navigate("home")})
    }
}
