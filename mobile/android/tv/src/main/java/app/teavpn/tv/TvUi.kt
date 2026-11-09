package app.teavpn.tv

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.gestures.BringIntoViewSpec
import androidx.compose.foundation.gestures.LocalBringIntoViewSpec
import androidx.compose.foundation.background
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import app.teavpn.core.AccessStatus
import app.teavpn.core.AppLanguage
import app.teavpn.core.ConnectionState
import app.teavpn.core.ConnectionStatus
import app.teavpn.core.DemoData
import app.teavpn.core.DemoScenario
import app.teavpn.core.ThemeMode
import app.teavpn.core.Validation
import kotlinx.coroutines.delay

/** Reveal remote targets without moving already visible content under the page header. */
@OptIn(ExperimentalFoundationApi::class)
private val MinimalFocusScroll = object : BringIntoViewSpec {
    override fun calculateScrollDistance(offset: Float, size: Float, containerSize: Float): Float = when {
        offset < 0f -> offset
        offset + size > containerSize -> offset + size - containerSize
        else -> 0f
    }
}

internal class TvText(val russian: Boolean) {
    fun tr(ru: String, en: String) = if (russian) ru else en
    fun country(id: String) = DemoData.server(id).let { if (russian) it.countryRu else it.countryEn }
    fun city(id: String) = DemoData.server(id).let { if (russian) it.cityRu else it.cityEn }
    fun access(status: AccessStatus) = when (status) {
        AccessStatus.ACTIVE -> tr("Активен · пример", "Active · sample")
        AccessStatus.EXPIRED -> tr("Истёк · пример", "Expired · sample")
        AccessStatus.NONE -> tr("Без подписки · пример", "No plan · sample")
    }
}

@Composable
@OptIn(ExperimentalFoundationApi::class)
fun TeaTvApp(model: TvSession, onExit: () -> Unit) {
    val ui by model.ui.collectAsStateWithLifecycle()
    val connection by model.connection.collectAsStateWithLifecycle()
    val configuration = LocalConfiguration.current
    val text = TvText(when (ui.preferences.language) {
        AppLanguage.RU -> true
        AppLanguage.EN -> false
        AppLanguage.SYSTEM -> configuration.locales[0]?.language == "ru"
    })
    val dark = when (ui.preferences.theme) {
        ThemeMode.SYSTEM -> isSystemInDarkTheme()
        ThemeMode.DARK -> true
        ThemeMode.LIGHT -> false
    }
    val initialFocus = remember(ui.page) { FocusRequester() }
    val lifecycleOwner = LocalLifecycleOwner.current
    DisposableEffect(model, lifecycleOwner) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_STOP) model.stopConnection()
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
    }
    BackHandler(enabled = ui.page != TvPage.WELCOME || ui.dialog != TvDialog.NONE) { model.back() }
    LaunchedEffect(ui.page, ui.dialog) {
        if (ui.dialog == TvDialog.NONE) {
            withFrameNanos { }
            initialFocus.requestFocus()
        }
    }
    MaterialTheme(colorScheme = if (dark) DarkColors else LightColors, typography = TerminalTypography) {
        CompositionLocalProvider(LocalBringIntoViewSpec provides MinimalFocusScroll) {
            Surface(modifier = Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
                if (ui.page == TvPage.WELCOME) {
                    Welcome(text, initialFocus, model::enterDemo, { model.open(TvPage.PAIRING) })
                } else if (ui.page == TvPage.PAIRING && !ui.inDemo) {
                    Box(Modifier.fillMaxSize().padding(40.dp), contentAlignment = Alignment.Center) {
                        Pairing(text, initialFocus, model::back)
                    }
                } else {
                    Row(Modifier.fillMaxSize().padding(horizontal = 30.dp, vertical = 24.dp)) {
                        Sidebar(ui.page, text, model::open)
                        Spacer(Modifier.width(24.dp))
                        Column(Modifier.weight(1f).fillMaxHeight()) {
                            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                                Text(text.tr("[ ЛОКАЛЬНОЕ ДЕМО ]", "[ LOCAL DEMO ]"),
                                    color = MaterialTheme.colorScheme.primary, fontSize = 12.sp,
                                    fontWeight = FontWeight.SemiBold, letterSpacing = 1.sp)
                                Text("TV / PROJECTOR", fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            }
                            Spacer(Modifier.height(14.dp))
                            // Each page owns a separate scroll state and receives focus on its first action.
                            Column(
                                Modifier.weight(1f).fillMaxWidth().testTag("content_scroll")
                                    .verticalScroll(rememberScrollState(key = ui.page)),
                                verticalArrangement = Arrangement.spacedBy(14.dp)
                            ) {
                                when (ui.page) {
                                    TvPage.HOME -> Home(ui, connection, text, initialFocus, model)
                                    TvPage.ROUTER -> Router(text, initialFocus, { model.open(TvPage.HOME) })
                                    TvPage.LOCATIONS -> Locations(ui, text, initialFocus, model::selectServer)
                                    TvPage.ACCESS -> Access(ui, text, initialFocus, model::setAccess)
                                    TvPage.SETTINGS -> Settings(ui, text, initialFocus, model)
                                    TvPage.PROFILE -> Profile(ui, text, initialFocus, model)
                                    TvPage.PAIRING -> Pairing(text, initialFocus, model::back)
                                    TvPage.WELCOME -> Unit
                                }
                                Spacer(Modifier.height(6.dp))
                            }
                            Spacer(Modifier.height(10.dp))
                            Text(text.tr("↑ ↓ ← → выбор    OK действие    Назад возврат", "↑ ↓ ← → navigate    OK select    Back return"),
                                fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }
                if (ui.dialog != TvDialog.NONE) {
                    Confirmation(ui.dialog, text, model::dismissDialog, onConfirm = {
                        when (ui.dialog) {
                            TvDialog.CONNECTION_EXPLANATION -> model.acceptExplanation()
                            TvDialog.LOGOUT -> model.logout()
                            TvDialog.EXIT -> { model.stopConnection(); model.dismissDialog(); onExit() }
                            TvDialog.NONE -> Unit
                        }
                    })
                }
            }
        }
    }
}

@Composable
private fun rememberScrollState(key: TvPage): androidx.compose.foundation.ScrollState {
    // A new page/session starts at the top; a saved offset must not hide its heading.
    return remember(key) { ScrollState(0) }
}

@Composable
private fun Brand() {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
        TeaMark()
        Text("TeaVPN", fontSize = 25.sp, fontWeight = FontWeight.Medium)
    }
}

@Composable
private fun Sidebar(page: TvPage, text: TvText, navigate: (TvPage) -> Unit) {
    Column(Modifier.width(172.dp).fillMaxHeight(), verticalArrangement = Arrangement.spacedBy(7.dp)) {
        Brand()
        Text(text.tr("Для большого экрана", "For the big screen"), fontSize = 12.sp,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(18.dp))
        listOf(
            TvPage.HOME to "VPN",
            TvPage.ROUTER to text.tr("Роутер", "Router"),
            TvPage.SETTINGS to text.tr("Настройки", "Settings")
        ).forEach { (target, title) ->
            TvButton(title, { navigate(target) }, Modifier.fillMaxWidth(),
                selected = page == target || (target == TvPage.HOME && page == TvPage.LOCATIONS) || (target == TvPage.SETTINGS && page in listOf(TvPage.ACCESS, TvPage.PROFILE, TvPage.PAIRING)),
                tag = "nav_${target.name.lowercase()}")
        }
        Spacer(Modifier.weight(1f))
        Text(text.tr("DEMO · трафик не защищён", "DEMO · traffic is unprotected"), fontSize = 12.sp,
            color = MaterialTheme.colorScheme.secondary)
    }
}

@Composable
private fun Welcome(text: TvText, focus: FocusRequester, enter: () -> Unit, pairing: () -> Unit) {
    Row(Modifier.fillMaxSize().padding(horizontal = 48.dp, vertical = 32.dp),
        horizontalArrangement = Arrangement.spacedBy(40.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(18.dp)) {
            Brand()
            Text(text.tr("Ваш TEA VPN.\nТеперь на большом экране.", "Your TEA VPN.\nNow on the big screen."),
                fontSize = 34.sp, lineHeight = 42.sp, fontWeight = FontWeight.Bold)
            Body(text.tr("Телевизор, приставка или проектор на Android. Управляйте приложением обычным пультом.",
                "An Android TV, streaming device or projector. Navigate with your remote control."))
            Text(text.tr("Автономный пример интерфейса. VPN и вход в аккаунт пока не подключены.",
                "An offline interface demo. VPN and account sign-in are not connected yet."),
                color = MaterialTheme.colorScheme.secondary, fontSize = 16.sp)
            TvButton(text.tr("Открыть локальную демонстрацию", "Open local demonstration"), enter,
                Modifier.fillMaxWidth().focusRequester(focus), primary = true, tag = "enter_demo")
            TvButton(text.tr("Вход с телефона", "Sign in with your phone"), pairing,
                Modifier.fillMaxWidth(), tag = "welcome_pairing")
            Text(text.tr("Используйте стрелки и OK на пульте", "Use the arrow keys and OK on your remote"),
                fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        TeaPanel(Modifier.weight(0.75f)) {
            Box(Modifier.fillMaxWidth().padding(24.dp), contentAlignment = Alignment.Center) { AsciiGlobe(150.dp) }
            Text(text.tr("Спокойно. Просто. TEA.", "Calm. Simple. TEA."), fontSize = 24.sp, fontWeight = FontWeight.SemiBold)
            Body(text.tr("Пять демонстрационных локаций, настройки и сценарии работы без сервера.",
                "Five sample locations, preferences and connection scenarios without a server."))
            Text(text.tr("Трафик остаётся без VPN-защиты", "Traffic remains without VPN protection"),
                color = MaterialTheme.colorScheme.secondary, fontSize = 15.sp)
        }
    }
}

@Composable
private fun Home(ui: TvUiState, connection: ConnectionState, text: TvText, focus: FocusRequester, model: TvSession) {
    var elapsedSeconds by remember { mutableLongStateOf(0L) }
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(connection.status, connection.startedAtMillis, lifecycle) {
        elapsedSeconds = 0
        if (connection.status == ConnectionStatus.DEMO_CONNECTED) {
            lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
                while (true) {
                    elapsedSeconds = ((System.nanoTime() / 1_000_000 - (connection.startedAtMillis ?: 0L)) / 1000).coerceAtLeast(0)
                    delay(1_000)
                }
            }
        }
    }
    PageTitle("VPN", text.tr("// Локальный сценарий", "// Local scenario"))
    TeaPanel {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(20.dp),
            verticalAlignment = Alignment.CenterVertically) {
            AsciiGlobe(134.dp)
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(when (connection.status) {
                    ConnectionStatus.DISCONNECTED -> text.tr("Демо отключено", "Demo disconnected")
                    ConnectionStatus.CONNECTING -> text.tr("Запуск демонстрации…", "Starting demonstration…")
                    ConnectionStatus.DEMO_CONNECTED -> text.tr("Демонстрация запущена", "Demonstration running")
                    ConnectionStatus.ERROR -> text.tr("Пример ошибки подключения", "Sample connection error")
                    ConnectionStatus.OFFLINE -> text.tr("Пример отсутствия сети", "Sample offline state")
                }, fontSize = 23.sp, fontWeight = FontWeight.SemiBold)
                Text(text.tr("Трафик не защищён. Настоящий VPN не запущен.", "Traffic is unprotected. A real VPN is not running."),
                    color = MaterialTheme.colorScheme.secondary, fontSize = 15.sp)
                if (connection.status == ConnectionStatus.DEMO_CONNECTED) {
                    Text(text.tr("Время демонстрации: ", "Demo time: ") + Validation.duration(elapsedSeconds),
                        fontSize = 15.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
        TvButton(when {
            connection.status == ConnectionStatus.CONNECTING -> text.tr("Отменить запуск", "Cancel start")
            connection.status == ConnectionStatus.DEMO_CONNECTED -> text.tr("Остановить демонстрацию", "Stop demonstration")
            ui.access != AccessStatus.ACTIVE -> text.tr("Открыть пример подписки", "Open sample subscription")
            connection.status == ConnectionStatus.ERROR || connection.status == ConnectionStatus.OFFLINE -> text.tr("Повторить сценарий", "Retry scenario")
            else -> text.tr("Запустить демонстрацию", "Start demonstration")
        }, model::requestConnection, Modifier.fillMaxWidth().focusRequester(focus), primary = true, tag = "connect")
    }
    TvButton("[ " + ui.preferences.selectedServerId.uppercase() + " ]  " + text.country(ui.preferences.selectedServerId) + " · " + text.city(ui.preferences.selectedServerId),
        { model.open(TvPage.LOCATIONS) }, Modifier.fillMaxWidth(), tag = "home_location")
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        TeaPanel(Modifier.weight(1f)) {
            SmallLabel(text.tr("ДЕМО-ДОСТУП", "DEMO ACCESS"))
            Text(text.access(ui.access), fontSize = 17.sp)
        }
        TeaPanel(Modifier.weight(1f)) {
            SmallLabel(text.tr("РЕЖИМ", "MODE"))
            Text(scenarioTitle(ui.scenario, text), fontSize = 17.sp)
        }
    }
    if (connection.status == ConnectionStatus.ERROR || connection.status == ConnectionStatus.OFFLINE) {
        Body(text.tr("Это выбранный тестовый сценарий. Для обычной демонстрации откройте «Настройки» и выберите «Обычный».",
            "This is the selected test scenario. For the normal demonstration, open Settings and choose Normal."))
        TvButton(text.tr("Изменить сценарий", "Change scenario"), { model.open(TvPage.SETTINGS) }, tag = "change_scenario")
    }
}

@Composable
private fun Locations(ui: TvUiState, text: TvText, focus: FocusRequester, select: (String) -> Unit) {
    PageTitle(text.tr("Регион", "Region"), text.tr("Примеры серверов. Смена локации останавливает демонстрацию.",
        "Sample servers. Changing location stops the demonstration."))
    DemoData.servers.forEachIndexed { index, server ->
        TvButton(
            "[ " + server.id.uppercase() + " ]  " + text.country(server.id) + "  ·  " + text.city(server.id) +
                if (server.id == ui.preferences.selectedServerId) text.tr("  ·  выбрано", "  ·  selected") else "",
            { select(server.id) },
            Modifier.fillMaxWidth().then(if (index == 0) Modifier.focusRequester(focus) else Modifier),
            selected = server.id == ui.preferences.selectedServerId, tag = "location_${server.id}"
        )
    }
    Body(text.tr("Пинг, IP-адреса и скорость не выдумываются: настоящего сетевого подключения здесь нет.",
        "No ping, IP address or speed is fabricated: there is no real network connection here."))
}

@Composable
private fun Access(ui: TvUiState, text: TvText, focus: FocusRequester, select: (AccessStatus) -> Unit) {
    PageTitle(text.tr("Подписка", "Subscription"), text.tr("Локальные состояния доступа для проверки интерфейса", "Local access states for checking the interface"))
    TeaPanel {
        SmallLabel("TEA VPN · DEMO")
        Text(text.access(ui.access), fontSize = 26.sp, fontWeight = FontWeight.Bold)
        Body(text.tr("Это пример подписки. Деньги не списываются; покупки и восстановление покупок требуют подключения сервера и магазина.",
            "This is a sample subscription. No money is charged; purchases and restoring purchases require a server and store integration."))
    }
    listOf(
        AccessStatus.ACTIVE to text.tr("Установить активный демо-доступ", "Set active demo access"),
        AccessStatus.EXPIRED to text.tr("Показать истёкший доступ", "Show expired access"),
        AccessStatus.NONE to text.tr("Показать отсутствие подписки", "Show no subscription")
    ).forEachIndexed { index, (access, label) ->
        TvButton(label, { select(access) },
            Modifier.fillMaxWidth().then(if (index == 0) Modifier.focusRequester(focus) else Modifier),
            selected = ui.access == access, tag = "access_${access.name.lowercase()}")
    }
    Body(text.tr("При отключении доступа демонстрация немедленно останавливается. Активируйте пример и вернитесь на главную для запуска.",
        "Revoking access immediately stops the demonstration. Activate the sample and return Home to start it."))
}

@Composable
private fun Settings(ui: TvUiState, text: TvText, focus: FocusRequester, model: TvSession) {
    PageTitle(text.tr("Настройки", "Settings"), text.tr("Сохраняются на этом устройстве", "Saved on this device"))
    TeaPanel {
        SectionTitle(text.tr("Аккаунт и доступ", "Account and access"))
        TvButton(text.tr("Профиль", "Profile"), { model.open(TvPage.PROFILE) }, Modifier.fillMaxWidth(), tag = "nav_profile")
        TvButton(text.tr("Пример подписки", "Sample subscription"), { model.open(TvPage.ACCESS) }, Modifier.fillMaxWidth(), tag = "nav_access")
    }
    TeaPanel {
        SectionTitle(text.tr("Оформление", "Appearance"))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf(ThemeMode.DARK, ThemeMode.LIGHT, ThemeMode.SYSTEM).forEachIndexed { index, theme ->
                TvButton(when (theme) {
                    ThemeMode.DARK -> text.tr("Тёмное", "Dark")
                    ThemeMode.LIGHT -> text.tr("Светлое", "Light")
                    ThemeMode.SYSTEM -> text.tr("Система", "System")
                }, { model.setTheme(theme) },
                    Modifier.weight(1f).then(if (index == 0) Modifier.focusRequester(focus) else Modifier),
                    selected = ui.preferences.theme == theme, tag = "theme_${theme.name.lowercase()}")
            }
        }
        SectionTitle(text.tr("Язык", "Language"))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            AppLanguage.entries.forEach { language ->
                TvButton(when (language) {
                    AppLanguage.SYSTEM -> text.tr("Система", "System")
                    AppLanguage.RU -> "Русский"
                    AppLanguage.EN -> "English"
                }, { model.setLanguage(language) }, Modifier.weight(1f),
                    selected = ui.preferences.language == language, tag = "language_${language.name.lowercase()}")
            }
        }
    }
    TeaPanel {
        SectionTitle(text.tr("Поведение демонстрации", "Demo behavior"))
        TvButton(text.tr("Запускать при входе в демо: ", "Start when entering demo: ") +
            if (ui.preferences.connectOnEntry) text.tr("да", "on") else text.tr("нет", "off"),
            model::toggleConnectOnEntry, Modifier.fillMaxWidth(), selected = ui.preferences.connectOnEntry, tag = "auto_demo")
        Body(text.tr("Автозапуск работает только после входа в локальную демонстрацию и подтверждения пояснения. При уходе из приложения демонстрация останавливается.",
            "Automatic start works only after entering the local demonstration and accepting its explanation. Leaving the app stops the demonstration."))
    }
    TeaPanel {
        SectionTitle(text.tr("Тестовый сценарий", "Test scenario"))
        Body(text.tr("Смена сценария останавливает текущую демонстрацию. Следующий запуск использует выбранный сценарий.",
            "Changing the scenario stops the current demonstration. The next start uses your selection."))
        DemoScenario.entries.forEach { scenario ->
            TvButton(scenarioTitle(scenario, text), { model.setScenario(scenario) }, Modifier.fillMaxWidth(),
                selected = ui.scenario == scenario, tag = "scenario_${scenario.name.lowercase()}")
        }
    }
}

private fun scenarioTitle(scenario: DemoScenario, text: TvText) = when (scenario) {
    DemoScenario.NORMAL -> text.tr("Обычный", "Normal")
    DemoScenario.CONNECTION_ERROR -> text.tr("Ошибка подключения", "Connection error")
    DemoScenario.OFFLINE -> text.tr("Нет сети", "Offline")
}

@Composable
private fun Profile(ui: TvUiState, text: TvText, focus: FocusRequester, model: TvSession) {
    PageTitle(text.tr("Профиль", "Profile"), text.tr("Локальная демонстрация без аккаунта", "Local demonstration without an account"))
    TeaPanel {
        Text(text.tr("Гость на большом экране", "Guest on the big screen"), fontSize = 24.sp, fontWeight = FontWeight.SemiBold)
        Body(text.tr("Вход в TEA VPN ещё не выполнен. Настройки и пример доступа хранятся только на этом устройстве.",
            "You have not signed in to TEA VPN. Preferences and sample access are stored only on this device."))
        Text(text.tr("Устройство: телевизор / проектор Android", "Device: Android TV / projector"), fontSize = 16.sp)
        Text(text.tr("Доступ: ", "Access: ") + text.access(ui.access), fontSize = 16.sp)
    }
    TvButton(text.tr("Вход с телефона", "Sign in with your phone"), { model.open(TvPage.PAIRING) },
        Modifier.fillMaxWidth().focusRequester(focus), tag = "profile_pairing")
    TvButton(text.tr("Завершить локальную демонстрацию", "End local demonstration"), { model.showDialog(TvDialog.LOGOUT) },
        Modifier.fillMaxWidth(), tag = "logout")
    Body(text.tr("Выход удаляет демо-доступ, согласие и тестовый сценарий. Язык, оформление и выбранная локация сохраняются.",
        "Ending the demo resets sample access, consent and the test scenario. Language, appearance and location preferences are retained."))
}

@Composable
private fun Pairing(text: TvText, focus: FocusRequester, back: () -> Unit) {
    Column(Modifier.widthIn(max = 620.dp), verticalArrangement = Arrangement.spacedBy(18.dp)) {
        PageTitle(text.tr("Вход с телефона", "Sign in with your phone"), text.tr("Будет доступен после подключения сервера", "Available after server integration"))
        TeaPanel {
            Text(text.tr("Сопряжение пока недоступно", "Pairing is not available yet"), fontSize = 24.sp, fontWeight = FontWeight.SemiBold)
            Body(text.tr("Для безопасного входа телевизор должен получить одноразовый код от сервера, а телефон — подтвердить привязку к аккаунту.",
                "Secure sign-in requires the TV to receive a one-time code from the server and your phone to confirm linking it to your account."))
            Body(text.tr("В этой автономной версии код и QR не создаются. Никакие данные аккаунта не запрашиваются.",
                "This offline version does not generate a code or QR. No account details are requested."))
        }
        TvButton(text.tr("Вернуться", "Go back"), back, Modifier.fillMaxWidth().focusRequester(focus), primary = true, tag = "pairing_back")
    }
}

@Composable
private fun Confirmation(dialog: TvDialog, text: TvText, dismiss: () -> Unit, onConfirm: () -> Unit) {
    val cancelFocus = remember(dialog) { FocusRequester() }
    Dialog(onDismissRequest = dismiss, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        // Dialog owns a separate composition/window; request only after its content attaches.
        LaunchedEffect(dialog) { withFrameNanos { }; cancelFocus.requestFocus() }
        Surface(Modifier.widthIn(max = 610.dp).padding(24.dp), shape = RoundedCornerShape(8.dp),
            color = MaterialTheme.colorScheme.surface, border = BorderStroke(1.dp, MaterialTheme.colorScheme.outline)) {
            Column(Modifier.padding(24.dp).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(18.dp)) {
                Text(when (dialog) {
                    TvDialog.CONNECTION_EXPLANATION -> text.tr("Перед демонстрацией", "Before the demonstration")
                    TvDialog.LOGOUT -> text.tr("Завершить демонстрацию?", "End the demonstration?")
                    TvDialog.EXIT -> text.tr("Закрыть TEA VPN?", "Close TEA VPN?")
                    TvDialog.NONE -> ""
                }, fontSize = 25.sp, fontWeight = FontWeight.Bold)
                Body(when (dialog) {
                    TvDialog.CONNECTION_EXPLANATION -> text.tr(
                        "Вы увидите только пример работы приложения. VPN-туннель не создаётся, IP-адрес не меняется, трафик не защищён. Это пояснение приложения, а не системное разрешение VPN.",
                        "You will see a demonstration of the app only. No VPN tunnel is created, your IP address does not change and traffic is unprotected. This is an app explanation, not a system VPN permission.")
                    TvDialog.LOGOUT -> text.tr(
                        "Текущий запуск остановится. Демо-доступ, согласие и сценарий сбросятся; настройки устройства сохранятся.",
                        "The current run will stop. Sample access, consent and scenario will reset; device preferences will be kept.")
                    TvDialog.EXIT -> text.tr("Локальная демонстрация остановится. Настройки сохранятся на устройстве.",
                        "The local demonstration will stop. Preferences will be saved on this device.")
                    TvDialog.NONE -> ""
                })
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    TvButton(text.tr("Отмена", "Cancel"), dismiss,
                        Modifier.weight(1f).focusRequester(cancelFocus), tag = "dialog_cancel")
                    TvButton(when (dialog) {
                        TvDialog.CONNECTION_EXPLANATION -> text.tr("Понятно, запустить", "Understood, start")
                        TvDialog.LOGOUT -> text.tr("Завершить", "End demo")
                        TvDialog.EXIT -> text.tr("Закрыть", "Close")
                        TvDialog.NONE -> ""
                    }, onConfirm, Modifier.weight(1f), primary = true, tag = "dialog_confirm")
                }
            }
        }
    }
}

@Composable
private fun TvButton(
    label: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    selected: Boolean = false,
    primary: Boolean = false,
    tag: String = ""
) {
    var focused by remember { mutableStateOf(false) }
    val colors = MaterialTheme.colorScheme
    Button(
        onClick = onClick,
        modifier = modifier.onFocusChanged { focused = it.isFocused }.testTag(tag)
            .then(if (!focused && !selected && !primary) Modifier.terminalBorder(colors.outline) else Modifier),
        shape = RoundedCornerShape(7.dp),
        border = BorderStroke(if (focused) 3.dp else 1.dp, when {
            focused -> if (primary) colors.onBackground else colors.primary
            selected -> colors.primary
            else -> Color.Transparent
        }),
        colors = ButtonDefaults.buttonColors(
            containerColor = when { primary -> colors.primary; selected -> colors.surfaceVariant; else -> colors.surface },
            contentColor = if (primary) colors.onPrimary else colors.onSurface
        ),
        contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 16.dp, vertical = 13.dp)
    ) {
        Text(if (primary) "[ " + label.uppercase() + " ]" else label, fontSize = 16.sp, lineHeight = 21.sp,
            fontWeight = if (focused || selected || primary) FontWeight.SemiBold else FontWeight.Normal)
    }
}

@Composable
private fun TeaPanel(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Surface(modifier.fillMaxWidth().terminalBorder(MaterialTheme.colorScheme.outline), shape = RoundedCornerShape(8.dp), color = MaterialTheme.colorScheme.surface) {
        Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp), content = content)
    }
}

@Composable
private fun PageTitle(title: String, description: String) {
    Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
        Text(title, Modifier.testTag("page_title"), fontSize = 29.sp, fontWeight = FontWeight.Bold)
        Body(if (description.startsWith("//")) description else "// $description")
    }
}

@Composable
private fun SectionTitle(value: String) { Text(value, fontSize = 19.sp, fontWeight = FontWeight.SemiBold) }

@Composable
private fun Body(value: String) {
    Text(value, fontSize = 16.sp, lineHeight = 23.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
private fun SmallLabel(value: String) {
    Text(value, fontSize = 12.sp, letterSpacing = 1.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
}


@Composable
private fun Router(text: TvText, focus: FocusRequester, back: () -> Unit) {
    PageTitle(text.tr("Роутер", "Router"), text.tr("Управление с телефона или компьютера", "Manage with your phone or computer"))
    TeaPanel {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(24.dp)) {
            AsciiRouter(Modifier.size(220.dp, 145.dp))
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                SmallLabel(text.tr("[ НЕ ПОДКЛЮЧЁН ]", "[ NOT LINKED ]"))
                Text(text.tr("Домашняя сеть", "Home network"), fontSize = 23.sp)
                Body(text.tr("Это локальное демо. Телевизор не обнаруживает роутер и не меняет VPN, Wi-Fi или правила сайтов.",
                    "This is a local demo. The TV does not discover a router or change its VPN, Wi-Fi or website rules."))
            }
        }
    }
    Body(text.tr("01  Проверьте совместимость модели и прошивки.\n02  Откройте TeaVPN на телефоне или компьютере.\n03  Привяжите роутер и проверьте его подключение.",
        "01  Check the model and firmware compatibility.\n02  Open TeaVPN on your phone or computer.\n03  Link the router and verify its connection."))
    TvButton(text.tr("На экран VPN", "Back to VPN"), back, Modifier.fillMaxWidth().focusRequester(focus), tag = "router_back")
}
