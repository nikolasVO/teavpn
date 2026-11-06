package app.teavpn.android.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.teavpn.android.data.RouterController
import app.teavpn.android.ui.components.*
import app.teavpn.android.ui.i18n.Translator
import app.teavpn.android.ui.i18n.translator
import app.teavpn.android.ui.theme.tea

@Composable fun RouterScreen(vm: RouterController, onLogout: () -> Unit = { vm.logout() }) {
    val state by vm.state.collectAsStateWithLifecycle()
    val t = translator()
    var email by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") } // Never saveable, logged, or persisted.
    var domain by remember(state.selectedId) { mutableStateOf("") }
    var removeDomain by remember { mutableStateOf<String?>(null) }
    var logoutConfirm by remember { mutableStateOf(false) }
    var unknownConfirm by remember { mutableStateOf(false) }
    LaunchedEffect(state.email) { if (state.email != null) password = "" }
    TeaScreen(t("Роутер", "Router"), t("Управляйте домашним VPN из любой сети", "Manage your home VPN from any network")) {
        InfoCard(t("VPN на роутере", "Router VPN"), t(
            "Эти настройки меняют соединение всех устройств за роутером. VPN на самом телефоне управляется отдельно.",
            "These settings affect all devices connected to your router. The phone VPN is controlled separately."))
        Gap(20)
        if (state.initializing) {
            CircularProgressIndicator(color = tea.accentText)
        } else if (state.email == null) {
            Text(t("Войти в аккаунт TeaVPN", "Sign in to your TeaVPN account"), color = tea.text, style = MaterialTheme.typography.titleLarge)
            Gap(8)
            Text(t("Используйте аккаунт, к которому привязан роутер. Это настоящий вход на vpntea.store.",
                "Use the account linked to your router. This is real sign-in at vpntea.store."), color = tea.muted)
            Gap(16)
            TeaField("Email", email, { email = it }, "you@example.com")
            Gap(12)
            TeaField(t("Пароль аккаунта", "Account password"), password, { password = it }, password = true)
            Gap(16)
            TeaButton(t("Войти и показать роутеры", "Sign in and show routers"), busy = state.busy,
                enabled = email.isNotBlank() && password.isNotEmpty(), onClick = {
                    vm.login(email, password)
                    password = ""
                })
        } else {
            Text(state.email!!, color = tea.muted)
            Gap(12)
            TeaButton(t("Обновить состояние", "Refresh status"), outlined = true, busy = state.busy, onClick = vm::refresh)
            Gap(16)
            if (state.routers.isEmpty() && !state.busy) {
                InfoCard(t("Роутеров пока нет", "No routers yet"), t(
                    "Привяжите роутер к этому аккаунту в его локальной панели TeaVPN. Если он уже привязан, проверьте email аккаунта.",
                    "Link your router to this account in its local TeaVPN panel. If already linked, check the account email."))
            }
            state.routers.forEach { router ->
                TeaRow(router.name, "${router.model} · ${if (router.online) t("В сети", "Online") else t("Не в сети", "Offline")}",
                    icon = "monitor", selected = state.selectedId == router.id,
                    onClick = if (!state.busy && state.pending == null) ({ vm.select(router.id) }) else null)
                Gap(8)
            }
            state.selected?.let { router ->
                Gap(12)
                if (!router.managementAvailable) {
                    InfoCard(t("Удалённое управление недоступно", "Remote management unavailable"), t(
                        "Роутер привязан к аккаунту, но его агент управления ещё не подключён. Обратитесь в поддержку для настройки.",
                        "This router is linked, but its management agent has not been connected. Contact support to enable it."), warning = true)
                    Gap(12)
                } else if (!router.online) {
                    InfoCard(t("Роутер не в сети", "Router is offline"), t(
                        "Проверьте питание и интернет на роутере. Изменения станут доступны после его подключения.",
                        "Check the router's power and internet connection. Controls become available once it reconnects."), warning = true)
                    Gap(12)
                }
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(t("VPN на роутере", "VPN on router"), color = tea.text, style = MaterialTheme.typography.titleMedium)
                        val reported = when {
                            router.observedAt == null -> t("Ещё нет данных от роутера", "No data from the router yet")
                            !router.enabled -> t("Выключен", "Disabled")
                            router.connected -> t("Подключён", "Connected") + (router.country?.let { " · ${it.uppercase()}" } ?: "")
                            else -> t("Включён, соединение ещё не подтверждено", "Enabled; connection not confirmed yet")
                        }
                        Text(if (!router.online && router.observedAt != null) t("Последнее состояние: ", "Last known state: ") + reported else reported,
                            color = tea.muted)
                    }
                    Switch(checked = router.enabled, enabled = state.canChange,
                        onCheckedChange = { vm.change(if (it) "vpn_enable" else "vpn_disable") },
                        modifier = Modifier.semantics { contentDescription = t("Включить VPN на роутере", "Enable router VPN") })
                }
                router.observedAt?.let {
                    Gap(8)
                    Text(t("Состояние от ", "Observed at ") + it, color = tea.muted, style = MaterialTheme.typography.bodySmall)
                }
                Gap(24)
                Text(t("Сайты без VPN", "Sites without VPN"), color = tea.text, style = MaterialTheme.typography.titleLarge)
                Gap(8)
                Text(t("Указанный домен и все его поддомены будут открываться напрямую через провайдера на всех устройствах. Пути страниц не учитываются.",
                    "The domain and all its subdomains use your ISP directly on every connected device. Individual page paths are not supported."), color = tea.muted)
                Gap(16)
                TeaField(t("Домен сайта", "Website domain"), domain, { domain = it }, "example.com")
                Gap(12)
                TeaButton(t("Добавить исключение", "Add exception"), outlined = true, enabled = state.canChange && domain.isNotBlank(),
                    onClick = { vm.change("bypass_add", domain); domain = "" })
                Gap(12)
                if (router.observedAt == null) {
                    Text(t("Список появится после подключения роутера", "The list will appear after the router connects"), color = tea.muted)
                } else if (router.bypassDomains.isEmpty()) Text(t("Исключений пока нет", "No exceptions yet"), color = tea.muted)
                router.bypassDomains.takeIf { router.observedAt != null }.orEmpty().forEach { item ->
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Text(item, Modifier.weight(1f), color = tea.text)
                        TextButton(enabled = state.canChange, onClick = { removeDomain = item }) {
                            Text(t("Удалить", "Remove"), color = if (state.canChange) tea.danger else tea.muted)
                        }
                    }
                }
                Gap(8)
                Text(t("Если сайт загружает содержимое с других доменов, добавьте их отдельно. После изменения переподключите сайт или приложение.",
                    "If a website loads content from other domains, add those separately. Reconnect the site or app after changing a rule."),
                    color = tea.muted, style = MaterialTheme.typography.bodySmall)
            }
            if (state.pending != null) {
                Gap(16)
                InfoCard(t("Команда роутеру", "Router command"), when (state.commandStatus) {
                    "unknown", "expired", "cancelled" -> t("Результат не подтверждён. Сначала проверьте фактическое состояние; команда автоматически не повторяется.",
                        "The outcome is unconfirmed. Check the actual state first; this command is not retried automatically.")
                    else -> t("Ожидаем подтверждения от роутера. Обычно это занимает до минуты. Другие изменения временно недоступны.",
                        "Waiting for the router to confirm. This normally takes up to a minute. Other changes are temporarily disabled.")
                }, warning = true)
                if (state.commandStatus in setOf("unknown", "expired", "cancelled") && !state.busy) {
                    TeaTextButton(t("Проверить состояние и продолжить", "Check state and continue"), onClick = { unknownConfirm = true })
                }
            }
            Gap(12)
            TeaTextButton(t("Выйти из аккаунта TeaVPN", "Sign out of TeaVPN"), onClick = { logoutConfirm = true })
        }
        state.message?.let { message ->
            Gap(16)
            InfoCard(t("Состояние", "Status"), routerMessage(message, t), warning = message !in setOf("COMMAND_SUCCEEDED", "OBSERVED_REFRESHED"))
        }
    }
    removeDomain?.let { item ->
        ConfirmDialog(t("Удалить исключение?", "Remove exception?"), t(
            "$item и его поддомены снова будут использовать VPN, когда он включён.",
            "$item and its subdomains will use the VPN again while it is enabled."), t("Удалить", "Remove"),
            onConfirm = { removeDomain = null; vm.change("bypass_remove", item) }, onDismiss = { removeDomain = null })
    }
    if (logoutConfirm) ConfirmDialog(t("Выйти из аккаунта?", "Sign out?"), t(
        "VPN телефона будет остановлен. Роутер продолжит работать с текущими настройками. Уже отправленная команда может выполниться после выхода.",
        "The phone VPN will stop. The router will keep its current settings. A command already sent may still complete after sign-out."), t("Выйти", "Sign out"),
        onConfirm = { logoutConfirm = false; onLogout() }, onDismiss = { logoutConfirm = false })
    if (unknownConfirm) ConfirmDialog(t("Проверить состояние?", "Check state?"), t(
        "Загрузим последние данные роутера и разрешим новые изменения. Предыдущая команда не будет отправлена повторно.",
        "We will load the latest router state and unlock controls. The previous command will not be sent again."), t("Продолжить", "Continue"),
        onConfirm = { unknownConfirm = false; vm.acknowledgeUnknown() }, onDismiss = { unknownConfirm = false })
}

private fun routerMessage(code: String, t: Translator): String = when (code) {
    "DOMAIN_INVALID", "INVALID_REQUEST" -> t("Введите домен, например example.com. IP-адреса, порты и маски не поддерживаются.", "Enter a domain such as example.com. IP addresses, ports and wildcards are not supported.")
    "UNAUTHORIZED" -> t("Проверьте email и пароль аккаунта.", "Check your account email and password.")
    "SESSION_EXPIRED" -> t("Сеанс истёк. Войдите снова.", "Your session expired. Please sign in again.")
    "FORBIDDEN" -> t("Недостаточно прав для этого роутера. Проверьте аккаунт и подписку.", "This account cannot change this router. Check the account and subscription.")
    "NOT_FOUND" -> t("Роутер или команда больше не доступны этому аккаунту.", "This router or command is no longer available to this account.")
    "CONFLICT" -> t("Роутер сейчас не готов к изменению. Обновите его состояние.", "The router is not ready for this change. Refresh its status.")
    "RATE_LIMITED" -> t("Слишком много запросов. Подождите и обновите состояние.", "Too many requests. Wait before refreshing.")
    "COMMAND_SUCCEEDED" -> t("Роутер подтвердил выполнение. Показаны последние полученные настройки.", "The router confirmed completion. The latest observed settings are shown.")
    "COMMAND_FAILED" -> t("Роутер не смог выполнить команду. Настройки не считаются изменёнными.", "The router could not complete the command. The change is not confirmed.")
    "COMMAND_PENDING" -> t("Ожидание приостановлено. Нажмите «Обновить состояние», чтобы проверить ту же команду.", "Waiting paused. Tap Refresh status to check the same command.")
    "OUTCOME_UNKNOWN" -> t("Подтверждения нет. Проверьте фактическое состояние перед следующим изменением.", "No confirmation received. Check the actual state before changing it again.")
    "OBSERVED_REFRESHED" -> t("Последнее состояние загружено. Новые изменения доступны.", "The latest state was loaded. Controls are available again.")
    "SESSION_STORAGE_FAILED" -> t("Не удалось открыть защищённое хранилище аккаунта. Повторите вход.", "Secure account storage is unavailable. Please sign in again.")
    else -> t("Не удалось связаться с сервером. Проверьте интернет и обновите состояние. Уже отправленная команда могла выполниться.", "Could not reach the server. Check your connection and refresh. A command already sent may still complete.")
}
