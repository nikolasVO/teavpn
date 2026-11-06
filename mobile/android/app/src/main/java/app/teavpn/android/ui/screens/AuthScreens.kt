package app.teavpn.android.ui.screens

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.teavpn.android.TeaViewModel
import app.teavpn.android.ui.components.*
import app.teavpn.android.ui.i18n.*
import app.teavpn.android.ui.theme.tea
import app.teavpn.core.*
import kotlinx.coroutines.launch

@Composable fun WelcomeScreen(navigate: (String)->Unit, enterDemo: ()->Unit) {
    TeaScreen("", "") {
        Box(Modifier.fillMaxWidth().height(250.dp).background(tea.surface,androidx.compose.foundation.shape.RoundedCornerShape(30.dp)),contentAlignment=Alignment.Center) {
            Box(Modifier.size(169.dp).background(tea.elevated,CircleShape),contentAlignment=Alignment.Center) {
                Box(Modifier.size(127.dp).background(tea.accent,CircleShape),contentAlignment=Alignment.Center) {
                    Text("T",fontSize=78.sp,fontWeight=FontWeight.Bold,color=tea.onAccent)
                }
            }
        }
        Gap(32)
        Text(tr("Интернет без границ","Internet without borders"),style=MaterialTheme.typography.headlineLarge,color=tea.text)
        Gap(10)
        Text(tr("Ваш VPN. Ваши устройства.\nНикаких сложных настроек.","Your VPN. Your devices.\nNo complicated setup."),color=tea.muted,fontSize=15.sp,lineHeight=23.sp)
        Gap(24)
        TeaButton(tr("Войти в аккаунт","Sign in"),onClick={navigate("login")})
        Gap(8)
        TeaTextButton(tr("Войти через Telegram","Continue with Telegram"),onClick={navigate("telegram-login")})
        TeaTextButton(tr("Посмотреть демоверсию","Explore demo"),onClick=enterDemo)
        Gap(12)
        TeaButton(tr("Управлять роутером","Manage router"),outlined=true,onClick={navigate("router")})
    }
}

@Composable fun AuthScreen(register: Boolean, vm: TeaViewModel, navigate: (String)->Unit, enterDemo: ()->Unit) {
    val t=translator()
    var email by remember { mutableStateOf("") }
    // Passwords are deliberately not saveable, persisted, logged or sent in demo mode.
    var password by remember { mutableStateOf("") }
    var repeat by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<AuthIssue?>(null) }
    var integration by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    val scope=rememberCoroutineScope()
    TeaScreen(t(if(register)"Создать аккаунт" else "С возвращением",if(register)"Create account" else "Welcome back"),
        t("Один аккаунт для всех устройств","One account for all your devices")) {
        TeaButton(t("Продолжить с Telegram","Continue with Telegram"),outlined=true,icon="brand_telegram",onClick={integration="Telegram"})
        Gap(12)
        TeaButton(t("Продолжить с Google","Continue with Google"),outlined=true,icon="brand_google",onClick={integration="Google"})
        Gap(24)
        Row(verticalAlignment=Alignment.CenterVertically,horizontalArrangement=Arrangement.spacedBy(12.dp)) {
            HorizontalDivider(Modifier.weight(1f),color=tea.border)
            Text(t("или через email","or use email"),fontSize=12.sp,color=tea.muted)
            HorizontalDivider(Modifier.weight(1f),color=tea.border)
        }
        Gap(24)
        TeaField("Email",email,{email=it;error=null},"you@example.com",error=error==AuthIssue.INVALID_EMAIL)
        Gap(12)
        TeaField(t("Пароль","Password"),password,{password=it;error=null},t("От 8 до 128 символов","8 to 128 characters"),password=true,error=error==AuthIssue.SHORT_PASSWORD || error==AuthIssue.LONG_PASSWORD)
        if(register) { Gap(12); TeaField(t("Повторите пароль","Confirm password"),repeat,{repeat=it;error=null},"••••••••",password=true,error=error==AuthIssue.PASSWORD_MISMATCH) }
        else TeaTextButton(t("Забыли пароль?","Forgot password?"),onClick={navigate("forgot")})
        if(error!=null) {
            Gap(8)
            Text(when(error){
                AuthIssue.INVALID_EMAIL->t("Введите корректный email","Enter a valid email address")
                AuthIssue.SHORT_PASSWORD->t("Пароль должен содержать не менее 8 символов","Password must contain at least 8 characters")
                AuthIssue.LONG_PASSWORD->t("Пароль должен содержать не более 128 символов","Password must contain at most 128 characters")
                else->t("Пароли не совпадают","Passwords do not match")
            },color=tea.danger,fontSize=12.sp)
        }
        Gap(24)
        TeaButton(t(if(register)"Создать аккаунт" else "Войти",if(register)"Create account" else "Sign in"),busy=busy,onClick={
            error=Validation.auth(email,password,if(register)repeat else null)
            if(error==null) scope.launch {
                busy=true
                try {
                    if(register)vm.accounts.register(email.trim(),password) else vm.accounts.login(email.trim(),password)
                    integration="Email"
                } finally { password="";repeat="";busy=false }
            }
        })
        Gap(12)
        Text(t("Демо-сборка: аккаунты не создаются. Не вводите свой настоящий пароль.","Demo build: no accounts are created. Do not enter your real password."),
            fontSize=12.sp,lineHeight=18.sp,color=tea.warning,textAlign=TextAlign.Center,modifier=Modifier.fillMaxWidth())
        TeaTextButton(t(if(register)"Уже есть аккаунт? Войти" else "Нет аккаунта? Зарегистрироваться",if(register)"Already have an account? Sign in" else "No account? Sign up"),
            onClick={navigate(if(register)"login" else "register")})
        TeaTextButton(t("Посмотреть демоверсию","Explore demo"),onClick=enterDemo)
    }
    integration?.let { provider ->
        ConfirmDialog(t("Вход пока не подключён","Sign-in is not configured"),
            t("$provider: нужны настройки авторизации и API. Сейчас можно открыть демоверсию без аккаунта.",
                "$provider requires authentication configuration and an API. You can explore the demo without an account."),
            t("Открыть демо","Open demo"),onConfirm={integration=null;enterDemo()},onDismiss={integration=null})
    }
}

@Composable fun ForgotScreen(vm: TeaViewModel, back: ()->Unit) {
    val t=translator();var email by remember{mutableStateOf("")};var invalid by remember{mutableStateOf(false)}
    var show by remember{mutableStateOf(false)};val scope=rememberCoroutineScope()
    TeaScreen(t("Сбросить пароль","Reset password"),t("Восстановление доступа к аккаунту","Recover access to your account")) {
        TeaField("Email",email,{email=it;invalid=false},"you@example.com",error=invalid)
        if(invalid){Gap(8);Text(t("Проверьте email","Check your email address"),color=tea.danger)}
        Gap(24)
        TeaButton(t("Отправить ссылку","Send reset link"),onClick={
            invalid=!Validation.email(email)
            if(!invalid)scope.launch {vm.accounts.requestPasswordReset(email);show=true}
        })
        TeaTextButton(t("Вернуться ко входу","Back to sign in"),onClick=back)
    }
    if(show)ConfirmDialog(t("Отправка не подключена","Email delivery is not configured"),
        t("Это заглушка. Письмо не отправлено. После подключения API здесь появится настоящее восстановление пароля.",
            "This is a placeholder. No email was sent. Real password recovery will be added with the API."),
        t("Понятно","Got it"),onConfirm={show=false},onDismiss={show=false})
}

@Composable fun PermissionScreen(onContinue:()->Unit) {
    TeaScreen(tr("Разрешение VPN","VPN permission"),tr("Подготовка первого подключения","Prepare the first connection")) {
        Box(Modifier.fillMaxWidth().height(150.dp),contentAlignment=Alignment.Center){TeaIcon("shield",72.dp)}
        InfoCard(tr("В рабочей версии","In the production app"),tr(
            "Android попросит разрешить создание VPN-соединения. Это системное окно, которое появится после подключения настоящего VPN-движка.",
            "Android will ask for permission to create a VPN connection. This system dialog is used after a real VPN engine has been integrated."))
        Gap(16);DemoNote();Gap(24)
        TeaButton(tr("Продолжить в деморежиме","Continue in demo mode"),onClick=onContinue)
    }
}
