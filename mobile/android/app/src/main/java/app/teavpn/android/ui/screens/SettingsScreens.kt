package app.teavpn.android.ui.screens

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.teavpn.android.TeaViewModel
import app.teavpn.android.ui.components.*
import app.teavpn.android.ui.i18n.*
import app.teavpn.android.ui.theme.*
import app.teavpn.core.*

@Composable fun SettingsScreen(vm:TeaViewModel,navigate:(String)->Unit,notify:(String)->Unit) {
    val t=translator();val settings by vm.settings.collectAsStateWithLifecycle()
    val refreshing by vm.refreshing.collectAsStateWithLifecycle()
    var reset by remember {mutableStateOf(false)}
    TeaScreen(t("Настройки","Settings"),t("Сделайте TEA VPN удобным для себя","Make TEA VPN feel right for you")) {
        SectionLabel(t("ПРИЛОЖЕНИЕ","APPLICATION"))
        TeaRow(t("Тема оформления","Appearance"),when(settings.theme) {
            ThemeMode.LIGHT->t("Светлая","Light");ThemeMode.DARK->t("Тёмная","Dark");ThemeMode.SYSTEM->t("Как в системе","System")
        },icon="moon",onClick={navigate("appearance")})
        Gap(8)
        TeaRow(t("Язык приложения","App language"),when(settings.language) {
            AppLanguage.RU->"Русский";AppLanguage.EN->"English";AppLanguage.SYSTEM->t("Язык устройства","Device language")
        },icon="globe",onClick={navigate("language")})
        Gap(8)
        TeaRow(t("Уведомления","Notifications"),t("Подписка и состояние VPN","Subscription and VPN status"),icon="bell",onClick={navigate("notifications")})
        Gap(24);SectionLabel(t("ПОДКЛЮЧЕНИЕ","CONNECTION"))
        TeaRow(t("Настройки VPN","VPN settings"),t("Подключение и восстановление связи","Connection and reconnection"),icon="shield",onClick={navigate("vpn-settings")})
        Gap(24)
        TeaButton(t("Обновить список серверов","Refresh server list"),secondary=true,busy=refreshing,onClick={
            vm.refreshServers();notify(t("Демо-список обновлён. Запрос к API не отправлялся.","Demo list refreshed. No API request was sent."))
        })
        Gap(12)
        TeaTextButton(t("Сбросить настройки","Reset settings"),danger=true,onClick={reset=true})
    }
    if(reset)ConfirmDialog(t("Сбросить настройки?","Reset settings?"),
        t("Тема, язык и параметры подключения вернутся к значениям по умолчанию. Демо-сеанс остановится. Настройки настоящего аккаунта и подписки не меняются.",
            "Appearance, language and connection preferences will return to defaults. The demo session will stop. No real account or subscription is changed."),
        t("Сбросить","Reset"),onConfirm={vm.resetSettings();reset=false},onDismiss={reset=false})
}

@Composable fun AppearanceScreen(vm:TeaViewModel,back:()->Unit) {
    val t=translator();val settings by vm.settings.collectAsStateWithLifecycle()
    TeaScreen(t("Тема оформления","Appearance"),t("Выберите удобный вид приложения","Choose your preferred appearance")) {
        TeaRow(t("Как в системе","System"),t("Следовать настройкам устройства","Follow device settings"),icon="monitor",selected=settings.theme==ThemeMode.SYSTEM,
            onClick={vm.updateSettings{it.copy(theme=ThemeMode.SYSTEM)}})
        Gap(20)
        Row(Modifier.fillMaxWidth(),horizontalArrangement=Arrangement.spacedBy(13.dp)) {
            ThemeOption(ThemeMode.LIGHT,t("Светлая","Light"),settings.theme==ThemeMode.LIGHT,Modifier.weight(1f)) {
                vm.updateSettings{it.copy(theme=ThemeMode.LIGHT)}
            }
            ThemeOption(ThemeMode.DARK,t("Тёмная","Dark"),settings.theme==ThemeMode.DARK,Modifier.weight(1f)) {
                vm.updateSettings{it.copy(theme=ThemeMode.DARK)}
            }
        }
        Gap(24)
        InfoCard(t("Без перезапуска","No restart needed"),t("Тема меняется сразу и сохраняется на устройстве. Демонстрационный сеанс не прерывается.",
            "Appearance updates immediately and is saved on your device. The demo session is not interrupted."))
        Gap(24);TeaButton(t("Готово","Done"),onClick=back)
    }
}

@Composable private fun ThemeOption(mode:ThemeMode,label:String,selected:Boolean,modifier:Modifier,onClick:()->Unit) {
    val c=if(mode==ThemeMode.DARK)DarkColors else LightColors
    Column(modifier.clip(RoundedCornerShape(18.dp)).background(tea.surface)
        .border(if(selected)1.5.dp else 1.dp,if(selected)tea.accentText else tea.border,RoundedCornerShape(18.dp))
        .selectable(selected,role=Role.RadioButton,onClick=onClick).padding(12.dp),verticalArrangement=Arrangement.spacedBy(12.dp)) {
        Column(Modifier.fillMaxWidth().height(174.dp).clip(RoundedCornerShape(12.dp)).background(c.background).padding(12.dp)) {
            Text("TEA VPN",fontSize=10.sp,fontWeight=FontWeight.Bold,color=c.text)
            Spacer(Modifier.height(5.dp));Text(tr("Демо включено","Demo running"),fontSize=9.sp,color=c.accentText)
            Box(Modifier.weight(1f).fillMaxWidth(),contentAlignment=Alignment.Center) {
                Box(Modifier.size(70.dp).background(c.elevated,CircleShape),contentAlignment=Alignment.Center) {
                    Box(Modifier.size(56.dp).background(c.accent,CircleShape),contentAlignment=Alignment.Center) {
                        TeaIcon("check",24.dp,c.onAccent)
                    }
                }
            }
            Box(Modifier.fillMaxWidth().height(14.dp).background(c.surface,RoundedCornerShape(5.dp)))
        }
        Row(Modifier.fillMaxWidth().heightIn(min=30.dp),verticalAlignment=Alignment.CenterVertically) {
            Text(label,Modifier.weight(1f),color=tea.text,fontSize=14.sp,fontWeight=FontWeight.SemiBold)
            TeaRadio(selected)
        }
    }
}

@Composable fun LanguageScreen(vm:TeaViewModel) {
    val t=translator();val settings by vm.settings.collectAsStateWithLifecycle()
    TeaScreen(t("Язык приложения","App language"),t("Изменения применяются сразу","Changes apply immediately")) {
        listOf(Triple(AppLanguage.SYSTEM,t("Как в системе","System"),t("Язык устройства","Device language")),
            Triple(AppLanguage.RU,"Русский","Russian"),Triple(AppLanguage.EN,"English","Английский")).forEach { (mode,title,sub) ->
            TeaRow(title,sub,selected=settings.language==mode,onClick={vm.updateSettings{it.copy(language=mode)}});Gap(12)
        }
        InfoCard(t("Сохраняется на устройстве","Saved on this device"),t("Для других устройств язык выбирается отдельно.","Choose a language separately on each device."))
    }
}

@Composable fun VpnSettingsScreen(vm:TeaViewModel) {
    val t=translator();val s by vm.settings.collectAsStateWithLifecycle()
    TeaScreen(t("Настройки VPN","VPN settings"),t("Простое управление подключением","Simple connection preferences")) {
        SwitchRow(t("Подключаться при запуске","Connect on launch"),t("В демо — при входе в демоверсию","In this build: when entering the demo"),s.connectOnLaunch) { v ->vm.updateSettings{it.copy(connectOnLaunch=v)} }
        Gap(12)
        SwitchRow(t("Переподключаться","Reconnect"),t("Предпочтение для будущего VPN-движка","Preference for the future VPN engine"),s.reconnect) { v->vm.updateSettings{it.copy(reconnect=v)} }
        Gap(12)
        SwitchRow(t("Автовыбор сервера","Automatic server"),t("Демо выбирает Нидерланды","Demo selects the Netherlands"),s.autoServer) { v->vm.selectServer(if(v)null else s.selectedServerId) }
        Gap(24)
        InfoCard(t("Без ручного ввода ключей","No manual keys"),t("В рабочей версии приложение получит параметры доступа с сервера. Пока настройки сохранены локально; VPN-движок не подключён.",
            "The production app will obtain access settings from the server. These preferences are local; no VPN engine is integrated yet."))
    }
}

@Composable fun NotificationsScreen(vm:TeaViewModel) {
    val t=translator();val s by vm.settings.collectAsStateWithLifecycle()
    TeaScreen(t("Уведомления","Notifications"),t("Выберите, о чём напоминать","Choose what matters to you")) {
        SwitchRow(t("Окончание подписки","Subscription expiry"),t("Напоминать о сроке доступа","Remind me about access expiry"),s.notifyExpiry) {v->vm.updateSettings{it.copy(notifyExpiry=v)}}
        Gap(12)
        SwitchRow(t("Проблемы соединения","Connection issues"),t("Сообщать об ошибках подключения","Notify me about connection errors"),s.notifyErrors) {v->vm.updateSettings{it.copy(notifyErrors=v)}}
        Gap(12)
        SwitchRow(t("Состояние VPN","VPN status"),t("Подключение и отключение","Connection and disconnection"),s.notifyStatus) {v->vm.updateSettings{it.copy(notifyStatus=v)}}
        Gap(24)
        InfoCard(t("Пока только настройки","Preferences only for now"),t("Выбор сохраняется. Системные уведомления, расписание напоминаний и разрешение Android будут подключены вместе с реальными событиями API и VPN.",
            "Your choices are saved. System notifications, reminder scheduling and Android permission will be integrated with real API and VPN events."))
    }
}
