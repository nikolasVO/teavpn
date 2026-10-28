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
import app.teavpn.android.data.*
import app.teavpn.android.ui.components.*
import app.teavpn.android.ui.i18n.translator
import app.teavpn.android.ui.screens.*
import app.teavpn.android.ui.theme.tea
import kotlinx.coroutines.launch

@Composable fun TeaApp(vm:TeaViewModel, nav: NavHostController = rememberNavController()) {
    val entry by nav.currentBackStackEntryAsState()
    val route=entry?.destination?.route ?: "welcome"
    val authRoutes=setOf("welcome","login","register","forgot")
    val tabs=setOf("home","servers","subscription","profile")
    val showTabs=route !in authRoutes
    var parentTab by rememberSaveable { mutableStateOf("home") }
    LaunchedEffect(route) { if (route in tabs) parentTab = route }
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
    val support:()->Unit={
        if(IntegrationConfig.support==null)supportMissing=true
        else if(!ExternalLinks.open(context,IntegrationConfig.support))notify(t("Не удалось открыть Telegram","Could not open Telegram"))
    }
    Box(Modifier.fillMaxSize().background(tea.background).windowInsetsPadding(WindowInsets.safeDrawing),contentAlignment=Alignment.TopCenter) {
        Scaffold(modifier=Modifier.widthIn(max=480.dp).fillMaxSize(),containerColor=tea.background,
            contentWindowInsets=WindowInsets(0,0,0,0),
            topBar={BrandHeader(if(route !in tabs && route!="welcome")back else null)},
            bottomBar={if(showTabs)BottomTabs(selected,goTab)},
            snackbarHost={SnackbarHost(snackbars)}) { padding ->
            NavHost(navController=nav,startDestination="welcome",modifier=Modifier.padding(padding).imePadding()) {
                composable("welcome"){WelcomeScreen(navigate,enterDemo)}
                composable("login"){AuthScreen(false,vm,navigate,enterDemo)}
                composable("register"){AuthScreen(true,vm,navigate,enterDemo)}
                composable("forgot"){ForgotScreen(vm,back)}
                composable("home"){HomeScreen(vm,navigate)}
                composable("servers"){ServersScreen(vm){goTab("home")}}
                composable("subscription"){SubscriptionScreen(vm,navigate,notify)}
                composable("profile"){ProfileScreen(vm,navigate,support,logout)}
                composable("settings"){SettingsScreen(vm,navigate,notify)}
                composable("appearance"){AppearanceScreen(vm,back)}
                composable("language"){LanguageScreen(vm)}
                composable("vpn-settings"){VpnSettingsScreen(vm)}
                composable("notifications"){NotificationsScreen(vm)}
                composable("devices"){DevicesScreen(vm)}
                composable("help"){HelpScreen(support)}
                composable("about"){AboutScreen(navigate,notify)}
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
