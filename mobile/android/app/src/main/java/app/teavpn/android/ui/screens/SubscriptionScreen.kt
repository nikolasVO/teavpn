package app.teavpn.android.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.teavpn.android.TeaViewModel
import app.teavpn.android.data.*
import app.teavpn.android.ui.components.*
import app.teavpn.android.ui.i18n.*
import app.teavpn.android.ui.theme.tea
import app.teavpn.core.*
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

@Composable fun SubscriptionScreen(vm:TeaViewModel,navigate:(String)->Unit,notify:(String)->Unit) {
    val t=translator();val context=LocalContext.current;val status by vm.access.collectAsStateWithLifecycle()
    val devices by vm.devices.collectAsStateWithLifecycle();val refreshing by vm.refreshing.collectAsStateWithLifecycle()
    val expiry = Instant.ofEpochMilli(vm.exampleExpiryMillis).atZone(ZoneId.systemDefault())
        .format(DateTimeFormatter.ofPattern("dd.MM.yyyy"))
    TeaScreen(t("Моя подписка","My subscription"),t("Информация о вашем доступе","Your access details")) {
        Column(Modifier.fillMaxWidth().background(tea.surface,RoundedCornerShape(22.dp)).padding(20.dp),verticalArrangement=Arrangement.spacedBy(16.dp)) {
            Text("TEA PLUS · DEMO",color=tea.accentText,fontWeight=FontWeight.Bold,fontSize=14.sp)
            Text(when(status){AccessStatus.ACTIVE->t("Активна","Active");AccessStatus.EXPIRED->t("Срок истёк","Expired");AccessStatus.NONE->t("Нет подписки","No subscription")},
                fontSize=28.sp,fontWeight=FontWeight.Bold,color=tea.text)
            Text(if(status==AccessStatus.ACTIVE)t("Пример срока до $expiry","Example end date: $expiry") else t("Выбранное демонстрационное состояние","Selected demo state"),color=tea.muted,fontSize=14.sp)
            HorizontalDivider(color=tea.border)
            Text(t("Устройств: ${devices.size} из 5","Devices: ${devices.size} of 5"),fontSize=13.sp,color=tea.text)
        }
        Gap(16)
        TeaRow(t("Мои устройства","My devices"),t("Управление демонстрационными сеансами","Manage demo sessions"),icon="monitor",onClick={navigate("devices")})
        Gap(16)
        InfoCard(t("Данные для демонстрации","Demonstration data"),
            t("Тестовый статус сохраняется на устройстве до выхода из демоверсии. Покупки на сайте на него не влияют.","The test status is saved on this device until you leave the demo. Website purchases do not change it."))
        Gap(12)
        TeaButton(t("Тестовые состояния доступа","Test access scenarios"),secondary=true,onClick={navigate("demo-lab")})
        Gap(24)
        if(IntegrationConfig.externalPurchaseAllowed) {
            TeaButton(t("Открыть сайт TEA VPN","Open TEA VPN website"),onClick={
                if(!ExternalLinks.open(context,IntegrationConfig.checkout))notify(t("Не удалось открыть сайт","Could not open the website"))
            })
            Gap(8)
            Text(t("Покупка — в браузере. Точная страница оплаты пока не указана.","Purchases are made in your browser. A checkout page has not been configured yet."),color=tea.muted,fontSize=12.sp,lineHeight=18.sp)
        } else {
            InfoCard(t("Доступ для существующего аккаунта","Access for an existing account"),
                t("В этой версии нет встроенной оплаты и ссылок на покупку. После подключения API здесь отобразится доступ вашего аккаунта.","This version contains no purchase flow or purchase links. Your existing account's access will appear after API integration."))
        }
        Gap(12)
        TeaButton(t("Обновить статус","Refresh status"),secondary=true,busy=refreshing,onClick={
            vm.refreshServers();notify(t("Заглушка: реальная подписка не проверялась","Placeholder: no live subscription check was performed"))
        })
    }
}
