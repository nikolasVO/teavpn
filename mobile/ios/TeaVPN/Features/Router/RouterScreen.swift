import SwiftUI

struct RouterScreen: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var account: RouterAccountModel
    @Environment(\.tea) private var c
    var body: some View {
        ScreenBody {
            ViewThatFits(in: .horizontal) {
                HStack(alignment: .firstTextBaseline) { heading; Spacer(minLength: 8); status }
                VStack(alignment: .leading, spacing: 10) { heading; status }
            }
            AsciiRouter().frame(maxWidth: 330).frame(maxWidth: .infinity)
            if !account.authenticated {
                InfoCard(title: model.t("Ваш домашний VPN", "Your home VPN"), message: model.t("Войдите в аккаунт, к которому привязан роутер.", "Sign in to the account linked to your router."))
                TeaButton(title: model.t("ВОЙТИ", "SIGN IN")) { model.navigate(.authentication) }
                    .accessibilityIdentifier("router.login")
            } else {
                controls
            }
            RouterFeedback()
        }
        .refreshable { await account.refresh() }
        .modifier(RouterMonitoring())
    }
    private var heading: some View { TeaText(model.t("Роутер", "Router"), size: 27, weight: .semibold).foregroundStyle(c.text).accessibilityAddTraits(.isHeader) }
    private var status: some View {
        TeaText(account.selected.map { $0.online ? model.t("[ В СЕТИ ]", "[ ONLINE ]") : model.t("[ НЕ В СЕТИ ]", "[ OFFLINE ]") } ?? "[ — ]", size: 12)
            .foregroundStyle(account.selected?.online == true ? c.accentText : c.muted).accessibilityIdentifier("router.status")
    }
    @ViewBuilder private var controls: some View {
        if account.refreshing && account.routers.isEmpty {
            ProgressView(model.t("Загрузка…", "Loading…")).tint(c.accentText).frame(maxWidth: .infinity)
        } else if account.routers.isEmpty {
            InfoCard(title: model.t(account.hasLoaded ? "Роутеров пока нет" : "Список ещё не получен", account.hasLoaded ? "No routers yet" : "Router list has not loaded"), message: model.t(account.hasLoaded ? "Обратитесь в поддержку для привязки устройства." : "Обновите состояние устройств аккаунта.", account.hasLoaded ? "Contact support to link your device." : "Refresh your account’s device status."))
        }
        if account.routers.count > 1 {
            ForEach(account.routers) { router in
                SelectionRow(title: router.name, subtitle: router.online ? model.t("В сети", "Online") : model.t("Не в сети", "Offline"), selected: router.id == account.selectedID) { account.select(router.id) }
                    .disabled(account.busy || account.hasPendingCommand).accessibilityIdentifier("router.select." + router.id)
            }
        }
        if let router = account.selected {
            if router.observedAt != nil {
                PreferenceToggle(title: model.t("VPN на роутере", "Router VPN"), subtitle: vpnSubtitle(router), isOn: Binding(get: { router.enabled }, set: { account.submit($0 ? .vpnEnable : .vpnDisable) }))
                    .disabled(!account.canMutate).accessibilityIdentifier("router.vpn")
            } else {
                InfoCard(title: model.t("Ожидаем данные роутера", "Waiting for router data"), message: model.t("VPN и список исключений появятся после связи с устройством.", "VPN state and exclusions appear after the device reports its status."))
            }
            MenuRow(title: model.t("Страна (роутер)", "Country (router)"), subtitle: router.countries.first { $0.id == router.country }?.name ?? router.country ?? model.t("Не выбрана", "Not selected"), icon: "globe") { model.navigate(.routerRegions) }
                .accessibilityIdentifier("router.country")
            MenuRow(title: model.t("Исключения", "Exclusions"), subtitle: model.t("Сайты без VPN", "Sites without VPN"), icon: "external") { model.navigate(.routerExceptions) }
                .accessibilityIdentifier("router.exceptions")
            HStack(spacing: 14) {
                Image(systemName: "wifi").font(.system(size: 23, weight: .light)).foregroundStyle(c.muted).frame(width: 27)
                VStack(alignment: .leading, spacing: 5) {
                    TeaText("Wi-Fi", size: 15).foregroundStyle(c.text)
                    TeaText(model.t("Управление недоступно", "Control unavailable"), size: 12).foregroundStyle(c.muted)
                }.frame(maxWidth: .infinity, alignment: .leading)
                TeaText("[ — ]", size: 13).foregroundStyle(c.muted)
            }.padding(16).terminalBorder().accessibilityElement(children: .combine).accessibilityIdentifier("router.wifi.unavailable")
            if !router.managementAvailable {
                InfoCard(title: model.t("Управление недоступно", "Control unavailable"), message: model.t("Роутер нужно подключить к сервису TeaVPN. Обратитесь в поддержку.", "Enroll this router in TeaVPN remote management. Contact support."), warning: true)
            }
            TeaText(router.name + " · " + router.model, size: 11).foregroundStyle(c.muted)
            if let stamp = router.observedAt { TeaText(model.t("Обновлено: ", "Updated: ") + accountDate(stamp), size: 11).foregroundStyle(c.muted) }
        }
        TeaButton(title: model.t("ОБНОВИТЬ", "REFRESH"), kind: .secondary, busy: account.refreshing) { Task { await account.refresh() } }
            .disabled(account.busy).accessibilityIdentifier("router.refresh")
    }
    private func vpnSubtitle(_ router: AccountRouter) -> String {
        if account.busy || account.hasPendingCommand { return model.t("Ожидаем подтверждение…", "Waiting for confirmation…") }
        if !router.online { return model.t("Последнее известное состояние", "Last known state") }
        if router.enabled && router.connected { return model.t("Трафик всей сети · подключён", "Whole network · connected") }
        if router.enabled { return model.t("Соединение ещё не подтверждено", "Connection not confirmed yet") }
        return model.t("Трафик всей сети · выключен", "Whole network · off")
    }
}
