package app.teavpn.android.ui.navigation

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.navigation.compose.*
import androidx.navigation.NavHostController
import app.teavpn.android.TeaViewModel
import app.teavpn.android.LiveAccountViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import app.teavpn.android.data.*
import app.teavpn.android.ui.components.*
import app.teavpn.android.ui.i18n.translator
import app.teavpn.android.ui.screens.*
import app.teavpn.android.ui.theme.tea
import kotlinx.coroutines.launch

@Composable fun TeaApp(vm:TeaViewModel, nav: NavHostController = rememberNavController()) {
    val entry by nav.currentBackStackEntryAsState()
    val route=entry?.destination?.route ?: "welcome"
    val authRoutes=setOf("welcome","login","register","forgot","telegram-login")
    val tabs=setOf("home","router","settings")
    val live: LiveAccountViewModel = viewModel()
    val session by live.session.collectAsStateWithLifecycle()
    val demoMode by vm.demoMode.collectAsStateWithLifecycle()
    val accountState by live.state.collectAsStateWithLifecycle()
    val showTabs=route !in authRoutes && (demoMode || session.email != null)
    LaunchedEffect(session.email, session.initializing, demoMode, route) {
        if (!session.initializing && !demoMode) {
            if (session.email != null && route in authRoutes) nav.navigate("home") { popUpTo(nav.graph.id) { inclusive=true }; launchSingleTop=true }
            else if (session.email == null && route !in authRoutes) nav.navigate("login") { popUpTo(nav.graph.id) { inclusive=true }; launchSingleTop=true }
        }
    }
    var parentTab by rememberSaveable { mutableStateOf("home") }
    LaunchedEffect(route) {
        parentTab = when(route) {
            "home", "servers", "permission" -> "home"
            "router", "router-regions", "router-exceptions" -> "router"
            else -> if(route !in authRoutes) "settings" else parentTab
        }
    }
    val selected=if(route in tabs)route else if(route=="permission")"home" else parentTab
    val context=LocalContext.current
    val t=translator()
    val snackbars=remember{SnackbarHostState()}
    val scope=rememberCoroutineScope()
    var supportMissing by remember{mutableStateOf(false)}
    val notify:(String)->Unit={message->scope.launch{snackbars.showSnackbar(message)}}
    val goTab:(String)->Unit={target->
        if(target!=route)nav.navigate(target){
            popUpTo("home"){inclusive=false}
            launchSingleTop=true
        }
    }
    val navigate:(String)->Unit={target->
        when {
            target in tabs -> goTab(target)
            (target == "login" || target == "register") -> if(target!=route)nav.navigate(target){
                popUpTo("welcome"){inclusive=false}
                launchSingleTop=true
            }
            target!=route -> nav.navigate(target){launchSingleTop=true}
        }
    }
    val back:()->Unit={if(!nav.popBackStack())nav.navigate("home"){launchSingleTop=true}}
    val enterDemo:()->Unit={
        live.disconnect()
        vm.enterDemo()
        nav.navigate("home"){popUpTo(nav.graph.id){inclusive=true};launchSingleTop=true}
        if (vm.settings.value.connectOnLaunch) {
            when {
                vm.access.value != app.teavpn.core.AccessStatus.ACTIVE -> goTab("subscription")
                !vm.demoPermissionAccepted -> nav.navigate("permission"){launchSingleTop=true}
            }
        }
    }
    val logout:()->Unit={
        vm.logout()
        nav.navigate("welcome"){popUpTo(nav.graph.id){inclusive=true};launchSingleTop=true}
    }
    val realLogout:()->Unit={live.logout();nav.navigate("welcome"){popUpTo(nav.graph.id){inclusive=true};launchSingleTop=true}}
    val support:()->Unit={
        if(IntegrationConfig.support==null)supportMissing=true
        else if(!ExternalLinks.open(context,IntegrationConfig.support))notify(t("Не удалось открыть Telegram","Could not open Telegram"))
    }
    Box(Modifier.fillMaxSize().background(tea.background).windowInsetsPadding(WindowInsets.safeDrawing),contentAlignment=Alignment.TopCenter) {
        Scaffold(modifier=Modifier.widthIn(max=480.dp).fillMaxSize(),containerColor=tea.background,
            contentWindowInsets=WindowInsets(0,0,0,0),
            topBar={if(route !in setOf("router","settings")) BrandHeader(if(route !in tabs && route !in authRoutes)back else null, demoMode=demoMode, plan=accountState.snapshot?.subscription?.planName)},
            bottomBar={if(showTabs)BottomTabs(selected,goTab)},
            snackbarHost={SnackbarHost(snackbars)}) { padding ->
            NavHost(navController=nav,startDestination="welcome",modifier=Modifier.padding(padding).imePadding()) {
                composable("welcome"){WelcomeScreen(navigate,enterDemo)}
                composable("login"){LiveLoginScreen(live,navigate)}
                composable("telegram-login"){LiveLoginScreen(live,navigate,telegramFirst=true)}
                composable("register"){LiveLoginScreen(live,navigate)}
                composable("forgot"){LiveLoginScreen(live,navigate)}
                composable("home"){if(demoMode)HomeScreen(vm,navigate) else LiveHomeScreen(live,navigate)}
                composable("servers"){if(demoMode)ServersScreen(vm,back) else LiveServersScreen(live,back)}
                composable("subscription"){if(demoMode)SubscriptionScreen(vm,navigate,notify) else LiveSubscriptionScreen(live,navigate)}
                composable("profile"){if(demoMode)ProfileScreen(vm,navigate,support,logout) else LiveProfileScreen(live,navigate,realLogout)}
                composable("router"){if(demoMode)DemoRouterScreen(navigate) else RouterScreen(live.router,navigate)}
                composable("router-regions"){RouterRegionsScreen(live.router,back)}
                composable("router-exceptions"){RouterExceptionsScreen(live.router)}
                composable("settings"){if(demoMode)SettingsScreen(vm,navigate,notify) else LiveSettingsScreen(vm,live,navigate)}
                composable("appearance"){AppearanceScreen(vm,back)}
                composable("language"){LanguageScreen(vm)}
                composable("vpn-settings"){VpnSettingsScreen(vm)}
                composable("notifications"){NotificationsScreen(vm)}
                composable("devices"){if(demoMode)DevicesScreen(vm) else LiveDevicesScreen(live)}
                composable("help"){if(demoMode)HelpScreen(support) else LiveHelpScreen()}
                composable("about"){if(demoMode)AboutScreen(navigate,notify) else LiveAboutScreen(enterDemo)}
                composable("demo-lab"){DemoLabScreen(vm,navigate)}
                composable("permission"){PermissionScreen{vm.acceptDemoPermission();goTab("home")}}
                composable("activated"){ActivatedScreen(goTab)}
            }
        }
    }
    if(supportMissing)ConfirmDialog(t("Поддержка будет в Telegram","Support will open in Telegram"),
        t("Адрес чата ещё не указан. Кнопка готова; после добавления username она будет открывать ваш чат напрямую. Сейчас сообщения никуда не отправляются.",
            "A support username has not been configured. Once supplied, this button will open your chat directly. No messages are sent now."),
        t("Понятно","Got it"),onConfirm={supportMissing=false},onDismiss={supportMissing=false})
}
