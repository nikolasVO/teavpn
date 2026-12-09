import SwiftUI

struct HomeScreen: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var account: NativeAccountModel
    @EnvironmentObject private var vpn: PhoneVPNModel
    @EnvironmentObject private var brew: BrewModel
    @Environment(\.scenePhase) private var scenePhase
    @State private var consent = false
    @AppStorage("phoneVPN.dataDisclosureAccepted.v2") private var acceptedDisclosure = false
    @State private var connectionTask: Task<Void, Never>?
    @State private var resolvingAccess = false
    @Environment(\.tea) private var c
    var body: some View {
        ScreenBody {
            AsciiGlobe().frame(maxWidth:240, maxHeight:240).frame(maxWidth:.infinity).padding(.top,2)
            VStack(spacing:8) {
                TeaText(statusTitle,size:23,weight:.semibold)
                    .foregroundStyle(c.accentText).accessibilityIdentifier("connection.status")
                TeaText(vpn.status == .connected ? model.t("Системный VPN подключён", "System VPN connected") : model.t("VPN не подключён", "VPN is not connected"),size:13)
                    .foregroundStyle(c.muted).accessibilityIdentifier("connection.disclaimer")
            }.frame(maxWidth:.infinity)
            Button {
                if paidAccess { model.navigate(.regions) }
                else { model.show(model.t("Другие страны", "Other countries"),model.t("Бесплатный VPN работает в режиме Авто через Кыргызстан. Ручной выбор страны доступен по платной подписке.", "Free VPN uses Auto through Kyrgyzstan. A paid subscription provides manual country selection.")) }
            } label: {
                HStack(spacing:15) {
                    CountryTag(code:accountPending ? "--" : paidAccess ? (account.chosenServer?.countryCode ?? "--") : "KG")
                    VStack(alignment:.leading,spacing:5) {
                        TeaText(accountPending ? model.t("Проверка подписки", "Checking subscription") : paidAccess ? (account.chosenServer?.countryName ?? model.t("Выберите регион", "Choose a region")) : model.t("Авто · Кыргызстан", "Auto · Kyrgyzstan"),size:15).foregroundStyle(c.text)
                        TeaText(account.loading ? model.t("Загрузка…", "Loading…") : (account.chosenServer?.city ?? model.t("Серверы вашего аккаунта", "Your account’s servers")),size:12).foregroundStyle(c.muted)
                    }.frame(maxWidth:.infinity,alignment:.leading)
                    TeaText("›",size:27).foregroundStyle(c.accentText)
                }.padding(16).frame(minHeight:72).terminalBorder(dashed:false)
            }.buttonStyle(.plain).accessibilityIdentifier("connection.region")
            if let issue = vpn.issue { InfoCard(title: model.t("Подключение", "Connection"), message: issue, warning: true) }
            if let issue = account.issue, account.authenticated {
                InfoCard(title: model.t("Аккаунт", "Account"), message: issue, warning: true)
            }
            if !account.authenticated {
                TeaButton(title: model.t("ВОЙТИ В АККАУНТ", "SIGN IN"), kind: .secondary) { model.navigate(.authentication) }
                    .accessibilityIdentifier("connection.login")
            }
            TeaButton(title: vpn.active ? model.t("ОТКЛЮЧИТЬ", "DISCONNECT") : model.t("ПОДКЛЮЧИТЬ", "CONNECT"), busy: vpn.busy || resolvingAccess || (account.loading && !vpn.active)) {
                if vpn.active { connectionTask?.cancel(); vpn.disconnect() }
                else { requestConnection() }
            }.disabled(vpn.busy || resolvingAccess || (account.loading && !vpn.active) || vpn.status == .disconnecting)
                .accessibilityIdentifier("connection.power")
            if vpn.busy {
                TeaButton(title: model.t("ОТМЕНИТЬ", "CANCEL"), kind: .secondary) {
                    connectionTask?.cancel(); vpn.disconnect(clearSession: true)
                }.accessibilityIdentifier("connection.cancel")
            }
            if !paidAccess && !accountPending {
                InfoCard(title:"TEA BREW_",message:model.t("Бесплатное время: ", "Free time: ")+(brew.state.map { BrewState.duration($0.balanceSeconds) } ?? "—"))
                TeaButton(title:model.t("ЗАВАРИТЬ ЧАЙ", "BREW TEA"),kind:.secondary) { model.selectTab(.brew) }
                    .accessibilityIdentifier("connection.brew")
            }
            TeaText(model.t("VPN телефона и VPN домашнего роутера управляются отдельно. При смене страны подключите VPN заново.", "Phone VPN and home router VPN are controlled separately. Reconnect after changing country."),size:12)
                .foregroundStyle(c.muted).multilineTextAlignment(.center).frame(maxWidth:.infinity)
        }.accessibilityIdentifier("connection.scroll")
            .refreshable { await account.refresh() }
            .onChange(of: scenePhase) { _, phase in
                if phase == .active { Task { await account.refresh(); await vpn.restore() } }
            }
            .alert(model.t("Данные при использовании VPN", "VPN data disclosure"), isPresented: $consent) {
                Button(model.t("Продолжить", "Continue")) { acceptedDisclosure = true; requestConnection() }
                Button(model.t("Отмена", "Cancel"), role: .cancel) {}
            } message: {
                Text(model.t("TeaVPN использует идентификатор устройства или аккаунта, сведения о подписке или бесплатном времени, выбранную страну и счётчики подключения и трафика для выдачи доступа и работы VPN. Ваш интернет-трафик проходит через сервер TeaVPN. Пароль не сохраняется. Подробнее — в политике конфиденциальности в разделе «О приложении».", "TeaVPN uses your device or account identifier, subscription or free time, selected country and connection/traffic counters to authorize and operate VPN. Your internet traffic passes through a TeaVPN server. Your password is never saved. See Privacy Policy in About for details."))
            }
    }
    private var paidAccess:Bool { account.authenticated && account.snapshot?.subscription.status == "active" }
    private var accountPending: Bool { account.authenticated && account.snapshot == nil }
    private var statusTitle: String {
        switch vpn.status {
        case .connected: return model.t("■ VPN ПОДКЛЮЧЁН", "■ VPN CONNECTED")
        case .connecting: return model.t("□ ПОДКЛЮЧЕНИЕ…", "□ CONNECTING…")
        case .reconnecting: return model.t("□ ВОССТАНОВЛЕНИЕ…", "□ RECONNECTING…")
        case .disconnecting: return model.t("□ ОТКЛЮЧЕНИЕ…", "□ DISCONNECTING…")
        case .disconnected: return model.t("□ VPN ВЫКЛЮЧЕН", "□ VPN IS OFF")
        }
    }
    private func requestConnection() {
        guard !resolvingAccess, !account.loading else { return }
        connectionTask = Task {
            resolvingAccess = true
            defer { resolvingAccess = false }
            if accountPending { await account.refresh() }
            guard !Task.isCancelled else { return }
            switch account.connectionAccess(freeTimeAvailable: brew.canConnect) {
            case .signIn:
                model.navigate(.authentication)
            case .refreshAccount:
                model.show(model.t("Не удалось загрузить аккаунт", "Could not load account"), account.issue ?? model.t("Проверьте интернет и повторите подключение.", "Check your internet connection and try again."))
            case .unavailable:
                model.show(model.t("Сервер недоступен", "Server unavailable"), model.t("Не удалось выбрать доступный сервер подписки. Обновите данные аккаунта и повторите подключение.", "No subscription server is available. Refresh your account and try again."))
            case .needsTime:
                model.show(model.t("Нет доступа к VPN", "VPN access required"), model.t("В этом аккаунте нет активной подписки и бесплатного времени. Если подписка есть, войдите в аккаунт, к которому она привязана. Бесплатное время можно накопить во вкладке «Чай».", "This account has no active subscription or free time. If you have a subscription, sign in to the account that owns it. You can earn free time in the Tea tab."))
            case .paid:
                guard acceptedDisclosure else { consent = true; return }
                guard let token = model.routerAccount.credential?.token, let country = account.chosenServer?.countryCode else { return }
                await vpn.connect(token: token, country: country)
            case .free:
                guard acceptedDisclosure else { consent = true; return }
                guard let token = brew.token else { return }
                await vpn.connectBrew(token: token)
            }
        }
    }
}

struct CountryTag: View {
    @Environment(\.tea) private var c
    let code: String
    var selected = false
    var body: some View {
        TeaText(code.uppercased(),size:16).foregroundStyle(selected ? c.accentText : c.muted)
            .frame(width:44,height:29).overlay(RoundedRectangle(cornerRadius:5).strokeBorder(selected ? c.accentText : c.border,lineWidth:1))
    }
}

/// Retained only for the isolated legacy model verification flow; the main screen never calls it.
struct PermissionScreen: View {
    @EnvironmentObject private var model: AppModel
    var body: some View {
        ScreenBody {
            PageHeading(title:model.t("VPN на iPhone", "Phone VPN"),subtitle:model.t("Движок не подключён", "Engine unavailable"))
            InfoCard(title:model.t("Туннель не создан", "No tunnel created"),message:model.t("В этой сборке нет настроенного NetworkExtension-провайдера. Интерфейс не имитирует системное подключение.", "This build has no configured NetworkExtension provider. The app does not simulate a system connection."))
        }
    }
}
