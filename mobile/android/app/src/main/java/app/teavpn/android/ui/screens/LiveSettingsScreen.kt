package app.teavpn.android.ui.screens

import android.content.Intent
import android.provider.Settings
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.teavpn.android.BuildConfig
import app.teavpn.android.LiveAccountViewModel
import app.teavpn.android.TeaViewModel
import app.teavpn.android.data.ExternalLinks
import app.teavpn.android.data.IntegrationConfig
import app.teavpn.android.ui.components.*
import app.teavpn.android.ui.i18n.translator
import app.teavpn.android.ui.theme.tea
import app.teavpn.android.vpn.PhoneVpnStatus
import app.teavpn.core.ThemeMode

@Composable fun LiveSettingsScreen(vm:TeaViewModel, live:LiveAccountViewModel, navigate:(String)->Unit) {
    val settings by vm.settings.collectAsStateWithLifecycle();val account by live.state.collectAsStateWithLifecycle()
    val session by live.session.collectAsStateWithLifecycle();val phone by live.phone.collectAsStateWithLifecycle()
    val t=translator();val context=LocalContext.current;val subscription=account.snapshot?.subscription
    TeaScreen(t("Настройки","Settings")) {
        SectionLabel(t("АККАУНТ","ACCOUNT"))
        TeaRow(t("Профиль","Profile"),account.snapshot?.user?.name ?: session.email.orEmpty(),onClick={navigate("profile")});Gap(8)
        TeaRow(subscription?.planName?.ifBlank{t("Подписка","Subscription")} ?: t("Подписка","Subscription"),
            subscription?.let {if(it.lifetime)t("Бессрочный доступ","Lifetime access") else it.expiresAt?.let{expiry->t("До ","Until ")+liveDate(expiry)} ?: when(it.status){"active"->t("Активна","Active");"expired"->t("Истекла","Expired");else->t("Нет подписки","No subscription")}} ?: t("Данные не получены","Data unavailable"),onClick={navigate("subscription")})
        Gap(24);SectionLabel(t("ПОДКЛЮЧЕНИЕ","CONNECTION"))
        TeaRow(t("Состояние VPN","VPN status"),when(phone.status){
            PhoneVpnStatus.CONNECTED->t("Подключено","Connected")
            PhoneVpnStatus.CONNECTING->t("Подключение…","Connecting…")
            PhoneVpnStatus.DISCONNECTING->t("Отключение…","Disconnecting…")
            PhoneVpnStatus.ERROR->t("Ошибка подключения","Connection failed")
            PhoneVpnStatus.DISCONNECTED->t("Отключено","Disconnected")
        },onClick={navigate("home")});Gap(8)
        TeaRow(t("Автоподключение","Auto-connect"),t("Не поддерживается","Unavailable"));Gap(8)
        TeaRow(t("При потере соединения","On connection loss"),t("Повторное подключение вручную","Reconnect manually"))
        Gap(24);SectionLabel(t("РОУТЕР","ROUTER"))
        TeaRow(t("Управление роутером","Router controls"),session.selected?.let{it.name+" · "+it.model} ?: t("Нет привязанного устройства","No linked device"),onClick={navigate("router")});Gap(8)
        TeaRow(t("Обновить подключение","Refresh connection"),t("Запросить состояние устройства","Request device status"),onClick=live.router::refresh)
        Gap(24);SectionLabel(t("ПРИЛОЖЕНИЕ","APPLICATION"))
        TeaRow(t("Тема","Appearance"),when(settings.theme){ThemeMode.DARK->t("Тёмная","Dark");ThemeMode.LIGHT->t("Светлая","Light");ThemeMode.SYSTEM->t("Как в системе","System")},onClick={navigate("appearance")});Gap(8)
        TeaRow(t("Язык","Language"),t("Русский / English","English / Русский"),onClick={navigate("language")});Gap(8)
        TeaRow(t("Уведомления","Notifications"),t("Системные настройки Android","Android system settings"),onClick={
            runCatching {context.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE,context.packageName))}
        });Gap(8)
        TeaRow(t("Версия","Version"),BuildConfig.VERSION_NAME,onClick={navigate("about")})
        Gap(24);SectionLabel(t("ПОДДЕРЖКА","SUPPORT"))
        TeaRow(t("Telegram-поддержка","Telegram support"),IntegrationConfig.support ?: t("Контакт не настроен","Contact unavailable"),external=IntegrationConfig.support!=null,
            onClick=IntegrationConfig.support?.let{url->{ExternalLinks.open(context,url);Unit}})
        account.issue?.let{Gap(12);LiveErrorCard(it)}
    }
}
