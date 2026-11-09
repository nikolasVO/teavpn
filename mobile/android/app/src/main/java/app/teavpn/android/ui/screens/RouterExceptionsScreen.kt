package app.teavpn.android.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.sp
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.teavpn.android.data.RouterController
import app.teavpn.android.data.RouterDomain
import app.teavpn.android.data.RouterExceptionStore
import app.teavpn.android.ui.components.*
import app.teavpn.android.ui.i18n.translator
import app.teavpn.android.ui.theme.tea

@Composable fun RouterExceptionsScreen(vm:RouterController) {
    val state by vm.state.collectAsStateWithLifecycle();val t=translator();val router=state.selected
    val context=LocalContext.current;val store=remember(context){RouterExceptionStore(context)}
    val owner=state.email;val routerId=router?.id
    var remembered by remember(owner,routerId){mutableStateOf(if(owner!=null && routerId!=null)store.read(owner,routerId) else emptySet())}
    var domain by remember(owner,routerId){mutableStateOf("")};var invalid by remember{mutableStateOf(false)}
    var localError by remember{mutableStateOf(false)};var remove by remember{mutableStateOf<String?>(null)}
    fun save(domains:Set<String>):Boolean = try {
        if(owner==null || routerId==null)false else {store.write(owner,routerId,domains);remembered=domains;localError=false;true}
    } catch(_:Exception){localError=true;false}
    val active=router?.bypassDomains?.takeIf{router.observedAt!=null}.orEmpty().toSet()
    val domains=(active+remembered).sorted()
    TeaScreen(t("Без VPN","Without VPN"),t("// Исключения для роутера","// Router exceptions")) {
        SectionLabel("> BYPASS LIST")
        if(router?.observedAt==null)InfoCard(t("Нет данных от роутера","No router report yet"),t("Обновите состояние устройства.","Refresh the device status."))
        else if(domains.isEmpty())Text(t("// Список пуст","// The list is empty"),color=tea.muted)
        domains.forEach {item->
            Row(Modifier.fillMaxWidth().terminalBorder().padding(horizontal=12.dp,vertical=4.dp),verticalAlignment=Alignment.CenterVertically) {
                Text(item,Modifier.weight(1f),color=tea.text,fontSize=13.sp)
                TextButton(modifier=Modifier.semantics{contentDescription=t("Удалить $item","Delete $item")},enabled=!state.busy && state.pending==null && (item !in active || state.canChange),onClick={remove=item}) {
                    Text("[ − ]",color=tea.muted,fontSize=12.sp)
                }
                TextButton(modifier=Modifier.semantics{contentDescription=t("Переключить $item","Toggle $item")},enabled=state.canChange,onClick={
                    if(save(remembered+item))vm.change(if(item in active)"bypass_remove" else "bypass_add",item)
                }) {Text(if(item in active)"[ ON ]" else "[ OFF ]",color=if(item in active)tea.accentText else tea.muted,fontSize=12.sp)}
            };Gap(10)
        }
        Gap(20)
        TeaField(t("Домен сайта","Website domain"),domain,{domain=it;invalid=false},"example.com",error=invalid)
        if(invalid){Gap(8);Text(t("Введите домен без порта, IP и маски","Enter a domain without a port, IP or wildcard"),color=tea.danger,fontSize=12.sp)}
        Gap(14)
        TeaButton(t("+ ДОБАВИТЬ САЙТ","+ ADD WEBSITE"),outlined=true,enabled=state.canChange && domain.isNotBlank(),onClick={
            val normalized=try{RouterDomain.normalize(domain)}catch(_:Exception){null}
            invalid=normalized==null
            if(normalized!=null && save(remembered+normalized)){vm.change("bypass_add",normalized);domain=""}
        })
        Gap(16)
        Text(t("ON — правило подтверждено роутером. OFF — выключено; домен сохранён только на этом телефоне.",
            "ON means the router confirmed the saved rule. OFF means disabled; the domain is kept only on this phone."),color=tea.muted,fontSize=11.sp,lineHeight=17.sp)
        Gap(12)
        Text(t("Маршрут не проверен. DNS, IPv4/IPv6, поддомены и сторонние домены сайта влияют на обход. После изменения откройте сайт заново.",
            "The traffic route is unverified. DNS, IPv4/IPv6, subdomains and third-party website domains affect bypass. Reopen the website after a change."),color=tea.muted,fontSize=11.sp,lineHeight=17.sp)
        if(localError){Gap(12);InfoCard(t("Не удалось сохранить домен","Could not save domain"),t("Проверьте хранилище телефона и повторите.","Check phone storage and try again."),warning=true)}
        RouterFeedback(vm)
        Gap(12);TeaTextButton(t("Обновить список","Refresh list"),onClick=vm::refresh)
    }
    remove?.let {item->ConfirmDialog(t("Удалить исключение?","Delete exception?"),t("Домен $item будет удалён. Для активного правила дождитесь подтверждения роутера.","The $item domain will be removed. Wait for the router to confirm removal of an active rule."),t("Удалить","Delete"),onConfirm={
        remove=null
        if(save(remembered-item) && item in active && state.canChange)vm.change("bypass_remove",item)
    },onDismiss={remove=null})}
}
