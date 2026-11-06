package app.teavpn.android.ui.screens

import android.app.Activity
import android.os.SystemClock
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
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
import app.teavpn.android.LiveAccountViewModel
import app.teavpn.android.TeaViewModel
import app.teavpn.android.data.*
import app.teavpn.android.ui.components.*
import app.teavpn.android.ui.i18n.*
import app.teavpn.android.ui.theme.tea
import app.teavpn.android.vpn.PhoneVpnManager
import app.teavpn.android.vpn.PhoneVpnStatus
import app.teavpn.core.Validation
import kotlinx.coroutines.delay
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

@Composable fun LiveLoginScreen(vm: LiveAccountViewModel, navigate: (String)->Unit, telegramFirst: Boolean = false) {
    val state by vm.state.collectAsStateWithLifecycle(); val session by vm.session.collectAsStateWithLifecycle()
    val t = translator(); val context = LocalContext.current
    var email by remember { mutableStateOf("") }; var password by remember { mutableStateOf("") }
    var invalid by remember { mutableStateOf(false) }
    LaunchedEffect(telegramFirst) { if (telegramFirst && !state.telegramPending) vm.account.startTelegram() }
    LaunchedEffect(state.browserUrl) { state.browserUrl?.let { vm.account.browserConsumed(ExternalLinks.open(context, it)) } }
    LaunchedEffect(session.email) { if (session.email != null) password = "" }
    TeaScreen(t("Войти в TeaVPN", "Sign in to TeaVPN"), t("Один аккаунт для телефона и роутеров", "One account for your phone and routers")) {
        if (state.telegramPending) {
            InfoCard(t("Подтвердите вход в Telegram", "Approve sign-in in Telegram"), t(
                "Откройте страницу входа и подтвердите свой Telegram-аккаунт. Затем вернитесь в приложение — вход завершится автоматически.",
                "Open the sign-in page and confirm your Telegram account. Return to the app; sign-in will finish automatically."))
            state.userCode?.let { Gap(12); Text(t("Код запроса: ", "Request code: ") + it, color = tea.text, fontWeight = FontWeight.SemiBold) }
            Gap(16); TeaButton(t("Открыть Telegram / страницу входа", "Open Telegram / sign-in page"), onClick = vm.account::reopenTelegram)
            Gap(8); TeaButton(t("Проверить подтверждение", "Check approval"), outlined = true, onClick = vm.account::resumeTelegram)
            TeaTextButton(t("Отменить вход", "Cancel sign-in"), onClick = vm.account::cancelTelegram)
        } else {
            TeaButton(t("Войти через Telegram", "Continue with Telegram"), outlined = true, icon = "brand_telegram", busy = state.signingIn,
                enabled = !session.initializing, onClick = vm.account::startTelegram)
            Gap(20)
            TeaField("Email", email, { email = it; invalid = false }, "you@example.com", error = invalid)
            Gap(12); TeaField(t("Пароль", "Password"), password, { password = it; invalid = false }, password = true)
            if (invalid) { Gap(8); Text(t("Проверьте email и пароль", "Check the email and password"), color = tea.danger) }
            Gap(20)
            TeaButton(t("Войти по email", "Sign in with email"), busy = state.signingIn || (session.busy && session.email == null),
                enabled = !session.initializing, onClick = {
                    invalid = !Validation.email(email) || password.isEmpty() || password.length > 128
                    if (!invalid) { vm.account.login(email.trim(), password); password = "" }
                })
            Gap(12)
            Text(t("Вход проверяется сервером TeaVPN. Пароль не сохраняется; сессия защищена Android Keystore.",
                "TeaVPN verifies your sign-in. Passwords are never saved; your session is protected by Android Keystore."), color = tea.muted, fontSize = 12.sp)
            Gap(16)
            TeaTextButton(t("Регистрация и восстановление доступа на сайте", "Registration and account recovery on the website"),
                onClick = { ExternalLinks.open(context, "https://vpntea.store") })
        }
        state.issue?.let { Gap(16); LiveErrorCard(it) }
        session.message?.let { Gap(16); LiveErrorCard(it) }
    }
}

@Composable fun LiveHomeScreen(vm: LiveAccountViewModel, navigate: (String)->Unit) {
    val state by vm.state.collectAsStateWithLifecycle(); val phone by vm.phone.collectAsStateWithLifecycle()
    val preparing by vm.preparing.collectAsStateWithLifecycle(); val phoneError by vm.phoneError.collectAsStateWithLifecycle()
    val context = LocalContext.current; val t = translator()
    var permissionDenied by remember { mutableStateOf(false) }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        if (it.resultCode == Activity.RESULT_OK) { permissionDenied = false; vm.connect() } else permissionDenied = true
    }
    val active = phone.status == PhoneVpnStatus.CONNECTED
    val connecting = preparing || phone.status == PhoneVpnStatus.CONNECTING
    val canConnect = state.snapshot?.subscription?.status == "active" && state.selectedCountry != null && state.snapshot?.requiresSessionUpgrade == false
    var elapsed by remember { mutableStateOf(0L) }
    LaunchedEffect(phone.status, phone.startedAtMillis) {
        while (phone.status == PhoneVpnStatus.CONNECTED) {
            elapsed = ((SystemClock.elapsedRealtime() - (phone.startedAtMillis ?: SystemClock.elapsedRealtime())) / 1000).coerceAtLeast(0)
            delay(1000)
        }
    }
    TeaScreen(t("Ваше соединение", "Your connection"), t("VPN на этом телефоне", "VPN on this phone")) {
        Text(when {
            active -> t("VPN подключён", "VPN connected")
            connecting -> t("Подключаемся…", "Connecting…")
            phone.status == PhoneVpnStatus.ERROR -> t("Ошибка подключения", "Connection failed")
            else -> t("Не подключено", "Not connected")
        }, color = if (active) tea.accentText else tea.text, style = MaterialTheme.typography.headlineLarge)
        Gap(24)
        Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
            Button(enabled = active || connecting || canConnect, onClick = {
                if (active || connecting) vm.disconnect() else {
                    val intent = PhoneVpnManager.permissionIntent(context)
                    if (intent == null) vm.connect() else permission.launch(intent)
                }
            }, modifier = Modifier.size(170.dp), shape = CircleShape, colors = ButtonDefaults.buttonColors(containerColor = tea.accent)) {
                if (connecting) CircularProgressIndicator(Modifier.size(44.dp), color = tea.onAccent)
                else TeaIcon(if (active) "check" else "power", 58.dp, tea.onAccent)
            }
        }
        Gap(16)
        Text(if (active) t("Подключено ", "Connected ") + Validation.duration(elapsed)
            else if (connecting) t("Нажмите ещё раз, чтобы отменить", "Tap again to cancel")
            else t("Нажмите, чтобы включить VPN", "Tap to enable VPN"), color = tea.muted)
        Gap(24)
        state.snapshot?.servers?.firstOrNull { it.countryCode == state.selectedCountry }?.let {
            TeaRow(it.countryName, it.name, icon = "globe", onClick = { navigate("servers") }); Gap(12)
        }
        if (state.loading && state.snapshot == null) CircularProgressIndicator(color = tea.accentText)
        if (state.snapshot?.requiresSessionUpgrade == true) {
            InfoCard(t("Обновите вход на телефоне", "Update phone sign-in"), t(
                "Ваш прежний вход продолжает работать для роутера. Для VPN на телефоне войдите заново: это зарегистрирует защищённый сеанс приложения.",
                "Your previous sign-in still works for router controls. Sign in again to register a secure phone session."))
            TeaButton(t("Войти заново", "Sign in again"), onClick = { vm.logout(); navigate("login") })
        } else if (state.snapshot?.subscription?.status != "active" && state.snapshot != null) {
            InfoCard(t("Нужна действующая подписка", "An active subscription is required"), t(
                "Статус и срок доступа приходят с сервера. Откройте подписку для подробностей.", "Access status and expiry come from the server. Open your subscription for details."))
            Gap(12); TeaButton(t("Моя подписка", "My subscription"), outlined = true, onClick = { navigate("subscription") })
        }
        if (permissionDenied) { Gap(12); InfoCard(t("Нужно разрешение Android", "Android permission required"),
            t("VPN не включён. Нажмите кнопку подключения и подтвердите системный запрос.", "VPN is off. Tap connect and approve the system request."), warning = true) }
        if (phone.status == PhoneVpnStatus.ERROR || phoneError != null) { Gap(12); LiveErrorCard(phoneError ?: "VPN_CONNECTION_FAILED") }
        state.issue?.let { Gap(12); LiveErrorCard(it) }
        Gap(16); TeaButton(t("Обновить данные", "Refresh account"), outlined = true, busy = state.loading, onClick = vm.account::refresh)
    }
}

@Composable fun LiveServersScreen(vm: LiveAccountViewModel, back: ()->Unit) {
    val state by vm.state.collectAsStateWithLifecycle(); val t = translator()
    TeaScreen(t("Выбор сервера", "Choose a server"), t("Доступные страны вашего аккаунта", "Countries available to your account")) {
        if (state.snapshot == null) InfoCard(t("Список ещё не получен", "Server list has not loaded"), t("Обновите данные аккаунта.", "Refresh your account data."))
        state.snapshot?.servers?.forEach {
            TeaRow(it.countryName, it.name + if (!it.available) t(" · недоступен", " · unavailable") else "", icon = "globe",
                selected = state.selectedCountry == it.countryCode, onClick = if (it.available) ({ vm.selectCountry(it.countryCode); back() }) else null)
            Gap(12)
        }
        state.issue?.let { LiveErrorCard(it); Gap(12) }
        TeaButton(t("Обновить список", "Refresh list"), outlined = true, busy = state.loading, onClick = vm.account::refresh)
    }
}

@Composable fun LiveSubscriptionScreen(vm: LiveAccountViewModel, navigate: (String)->Unit) {
    val state by vm.state.collectAsStateWithLifecycle(); val t = translator(); val context = LocalContext.current
    TeaScreen(t("Моя подписка", "My subscription"), t("Актуальные данные TeaVPN", "Live TeaVPN account data")) {
        state.snapshot?.let { snapshot ->
            val sub = snapshot.subscription
            InfoCard(sub.planName.ifBlank { t("Подписка TeaVPN", "TeaVPN subscription") }, when (sub.status) {
                "active" -> t("Активна", "Active"); "expired" -> t("Истекла", "Expired"); else -> t("Нет подписки", "No subscription")
            })
            Gap(12)
            Text(if (sub.lifetime) t("Бессрочный доступ", "Lifetime access") else sub.expiresAt?.let { t("Действует до ", "Valid until ") + liveDate(it) }
                ?: t("Срок доступа не указан", "No expiry provided"), color = tea.text)
            Gap(8)
            Text(t("Активных профилей: ", "Active profiles: ") + sub.deviceLimit, color = tea.muted)
            if (snapshot.profiles.isNotEmpty()) Text(t("Трафик: ", "Traffic: ") + liveBytes(sub.trafficUsedBytes) + " / " + (sub.trafficLimitBytes?.let(::liveBytes) ?: t("без лимита", "unlimited")), color = tea.muted)
            Gap(20)
            snapshot.profiles.forEach { profile ->
                TeaRow(profile.name, profile.status + (profile.expiresAt?.let { " · " + liveDate(it) } ?: ""), icon = "shield",
                    selected = state.selectedProfile == profile.id, onClick = if (profile.status == "active") ({ vm.selectProfile(profile.id) }) else null)
                Gap(8)
            }
            TeaRow(t("Сеансы приложения", "App sessions"), t("Устройства с выполненным входом", "Devices signed into the app"), icon = "phone", onClick = { navigate("devices") })
        } ?: InfoCard(t("Данные ещё не получены", "Account data has not loaded"), t("Обновите состояние подписки.", "Refresh the subscription status."))
        Gap(16); TeaButton(t("Обновить статус", "Refresh status"), outlined = true, busy = state.loading, onClick = vm.account::refresh)
        if (IntegrationConfig.externalPurchaseAllowed) {
            Gap(12); TeaButton(t("Личный кабинет на сайте", "Account on the website"), onClick = { ExternalLinks.open(context, "https://vpntea.store") })
        }
        state.issue?.let { Gap(12); LiveErrorCard(it) }
    }
}

@Composable fun LiveProfileScreen(vm: LiveAccountViewModel, navigate: (String)->Unit, logout: ()->Unit) {
    val state by vm.state.collectAsStateWithLifecycle(); val session by vm.session.collectAsStateWithLifecycle(); val t = translator()
    var confirm by remember { mutableStateOf(false) }
    TeaScreen(t("Профиль", "Profile"), t("Ваш аккаунт TeaVPN", "Your TeaVPN account")) {
        val user = state.snapshot?.user
        Text(user?.name ?: session.email.orEmpty(), color = tea.text, style = MaterialTheme.typography.titleLarge)
        user?.email?.let { Gap(6); Text(it, color = tea.muted) }
        user?.username?.let { Gap(6); Text("@$it", color = tea.muted) }
        Gap(24)
        TeaRow(t("Мой роутер", "My router"), t("VPN для домашней сети", "VPN for your home network"), icon = "monitor", onClick = { navigate("router") }); Gap(8)
        TeaRow(t("Сеансы приложения", "App sessions"), t("Просмотр и завершение входов", "View and revoke sign-ins"), icon = "phone", onClick = { navigate("devices") }); Gap(8)
        TeaRow(t("Подписка", "Subscription"), t("Срок и профили доступа", "Expiry and access profiles"), icon = "card", onClick = { navigate("subscription") }); Gap(8)
        TeaRow(t("Настройки", "Settings"), t("Тема и язык приложения", "Appearance and language"), icon = "settings", onClick = { navigate("settings") }); Gap(8)
        TeaRow(t("Помощь", "Help"), t("Подключение и управление", "Connection and controls"), icon = "help", onClick = { navigate("help") }); Gap(8)
        TeaRow(t("О приложении", "About"), BuildConfig.VERSION_NAME, icon = "info", onClick = { navigate("about") }); Gap(16)
        TeaTextButton(t("Выйти из аккаунта", "Sign out"), danger = true, onClick = { confirm = true })
        state.issue?.let { Gap(12); LiveErrorCard(it) }
    }
    if (confirm) ConfirmDialog(t("Выйти из аккаунта?", "Sign out?"), t(
        "VPN телефона будет остановлен. Роутер продолжит работать со своими текущими настройками.",
        "The phone VPN will stop. Your router will keep its current settings."), t("Выйти", "Sign out"),
        onConfirm = { confirm = false; logout() }, onDismiss = { confirm = false })
}

@Composable fun LiveDevicesScreen(vm: LiveAccountViewModel) {
    val state by vm.state.collectAsStateWithLifecycle(); val t = translator()
    var revoke by remember { mutableStateOf<NativeDevice?>(null) }
    TeaScreen(t("Сеансы приложения", "App sessions"), t("Настоящие входы в аккаунт, а не список Wi-Fi устройств", "Real account sign-ins, rather than Wi-Fi clients")) {
        state.snapshot?.devices?.forEach { device ->
            TeaRow(device.name, device.platform + if (device.current) t(" · это устройство", " · this device") else "", icon = "phone")
            device.lastSeenAt?.let { Gap(4); Text(t("Последняя активность: ", "Last active: ") + liveDate(it), color = tea.muted, fontSize = 12.sp) }
            if (device.canRevoke) TextButton(enabled = !state.loading, onClick = { revoke = device }) { Text(t("Завершить сеанс", "Revoke session"), color = tea.danger) }
            Gap(12)
        }
        if (state.snapshot?.devices?.isEmpty() == true) InfoCard(t("Сеансов пока нет", "No app sessions yet"),
            t("Войдите заново в приложении, чтобы зарегистрировать этот телефон.", "Sign in again to register this phone."))
        TeaButton(t("Обновить список", "Refresh sessions"), outlined = true, busy = state.loading, onClick = vm.account::refresh)
        state.issue?.let { Gap(12); LiveErrorCard(it) }
    }
    revoke?.let { device -> ConfirmDialog(t("Завершить этот вход?", "Revoke this sign-in?"), device.name + ". " + t(
        "Этот сеанс больше не сможет получать данные аккаунта и настройки VPN. Для повторного входа потребуется авторизация.",
        "This session will no longer access account data or fetch VPN configurations. Signing in again requires authorization."),
        t("Завершить", "Revoke"), onConfirm = { revoke = null; vm.account.revoke(device.id) }, onDismiss = { revoke = null }) }
}

@Composable fun LiveSettingsScreen(vm: TeaViewModel, account: LiveAccountViewModel, navigate: (String)->Unit) {
    val t = translator()
    TeaScreen(t("Настройки", "Settings"), t("Приложение и аккаунт", "App and account")) {
        TeaRow(t("Тема оформления", "Appearance"), t("Светлая, тёмная или системная", "Light, dark or system"), icon = "moon", onClick = { navigate("appearance") }); Gap(12)
        TeaRow(t("Язык приложения", "Language"), t("Русский / English", "Russian / English"), icon = "globe", onClick = { navigate("language") }); Gap(12)
        TeaButton(t("Обновить данные аккаунта", "Refresh account data"), outlined = true, onClick = account.account::refresh)
        Gap(20)
        InfoCard(t("Подключение VPN", "VPN connection"), t("Страна выбирается в разделе «Серверы». Включение и выключение выполняется на главной. Ключи приходят с сервера после проверки доступа.",
            "Choose a country under Servers. Connect or disconnect from Home. Configuration is fetched after server-side access checks."))
    }
}

@Composable fun LiveHelpScreen() {
    val t = translator(); val context = LocalContext.current
    TeaScreen(t("Помощь", "Help")) {
        InfoCard(t("Вход через Telegram", "Sign in with Telegram"), t(
            "Нажмите «Войти через Telegram», подтвердите свой аккаунт на открывшейся странице и вернитесь в приложение. Один username без подтверждения не даёт доступ к аккаунту.",
            "Tap Continue with Telegram, approve your account on the opened page, then return. A username alone never grants account access."))
        Gap(12); InfoCard(t("Телефон и роутер", "Phone and router"), t(
            "Главная управляет VPN этого телефона. Раздел «Роутер» управляет домашней сетью независимо от VPN телефона.",
            "Home controls this phone's VPN. Router controls your home network independently."))
        Gap(16); TeaButton(t("Инструкции на сайте", "Website instructions"), outlined = true,
            onClick = { ExternalLinks.open(context, "https://vpntea.store/instructions") })
    }
}

@Composable fun LiveAboutScreen(enterDemo: ()->Unit) {
    val t = translator()
    TeaScreen(t("О приложении", "About"), "TeaVPN · ${BuildConfig.VERSION_NAME}") {
        InfoCard(t("Настоящий аккаунт и VPN", "Live account and VPN"), t(
            "Авторизация и доступ проверяются сервером. Телефон использует системный VPN-сервис Android; роутеры управляются отдельно через защищённые команды.",
            "Authentication and access are checked by the server. This phone uses Android's VPN service; routers use separate authenticated commands."))
        Gap(20); TeaTextButton(t("Открыть демонстрацию интерфейса", "Open the interface demo"), onClick = enterDemo)
    }
}

@Composable fun LiveErrorCard(code: String) {
    val t = translator()
    InfoCard(t("Не удалось завершить действие", "Could not complete the action"), when (code) {
        "UNAUTHORIZED" -> t("Проверьте данные входа или войдите в аккаунт заново.", "Check your sign-in details or sign in again.")
        "SESSION_EXPIRED" -> t("Сеанс истёк или был отозван. Войдите снова.", "Your session expired or was revoked. Sign in again.")
        "SESSION_UPGRADE_REQUIRED" -> t("Войдите заново для регистрации этого телефона.", "Sign in again to register this phone.")
        "FORBIDDEN" -> t("Для действия нужен доступ аккаунта или действующая подписка.", "This action requires account access or an active subscription.")
        "RATE_LIMITED" -> t("Слишком много запросов. Подождите и повторите проверку.", "Too many requests. Wait before checking again.")
        "AUTH_EXPIRED" -> t("Запрос входа истёк. Начните вход через Telegram заново.", "The sign-in request expired. Start Telegram sign-in again.")
        "BROWSER_UNAVAILABLE" -> t("Не удалось открыть браузер. Проверьте браузер по умолчанию и повторите.", "Could not open the browser. Check your default browser and try again.")
        "NO_SERVER", "INVALID_REQUEST" -> t("Для выбранного профиля нет доступного сервера. Обновите данные и выберите страну.", "No server is available for the selected profile. Refresh and choose a country.")
        "SESSION_STORAGE_FAILED" -> t("Защищённое хранилище недоступно. Разблокируйте телефон и повторите.", "Secure storage is unavailable. Unlock your phone and try again.")
        "VPN_CONNECTION_FAILED" -> t("VPN не подтвердил подключение. Проверьте интернет и повторите попытку.", "The VPN connection was not confirmed. Check your internet and try again.")
        else -> t("Проверьте интернет и повторите действие. Неподтверждённое подключение не считается работающим VPN.",
            "Check your internet connection and try again. An unconfirmed connection is never shown as working VPN.")
    }, warning = true)
}
private fun liveDate(value: String): String = try {
    Instant.parse(value).atZone(ZoneId.systemDefault()).format(DateTimeFormatter.ofPattern("dd.MM.yyyy HH:mm"))
} catch (_: Exception) { value.take(32) }
private fun liveBytes(value: Long): String = when {
    value >= 1_073_741_824 -> "%.1f GB".format(value / 1_073_741_824.0)
    value >= 1_048_576 -> "%.1f MB".format(value / 1_048_576.0)
    else -> "$value B"
}
