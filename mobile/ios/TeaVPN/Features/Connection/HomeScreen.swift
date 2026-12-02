import SwiftUI

struct HomeScreen: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var account: NativeAccountModel
    @EnvironmentObject private var vpn: PhoneVPNModel
    @Environment(\.scenePhase) private var scenePhase
    @State private var consent = false
    @AppStorage("phoneVPN.dataDisclosureAccepted.v1") private var acceptedDisclosure = false
    @State private var connectionTask: Task<Void, Never>?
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
            Button { model.navigate(.regions) } label: {
                HStack(spacing:15) {
                    CountryTag(code:account.chosenServer?.countryCode ?? "--")
                    VStack(alignment:.leading,spacing:5) {
                        TeaText(account.chosenServer?.countryName ?? model.t("Выберите регион", "Choose a region"),size:15).foregroundStyle(c.text)
                        TeaText(account.loading ? model.t("Загрузка…", "Loading…") : (account.chosenServer?.city ?? model.t("Серверы вашего аккаунта", "Your account’s servers")),size:12).foregroundStyle(c.muted)
                    }.frame(maxWidth:.infinity,alignment:.leading)
                    TeaText("›",size:27).foregroundStyle(c.accentText)
                }.padding(16).frame(minHeight:72).terminalBorder(dashed:false)
            }.buttonStyle(.plain).accessibilityIdentifier("connection.region")
            if let issue = vpn.issue { InfoCard(title: model.t("Подключение", "Connection"), message: issue, warning: true) }
            if !account.authenticated {
                TeaButton(title: model.t("ВОЙТИ В АККАУНТ", "SIGN IN"), kind: .secondary) { model.navigate(.authentication) }
                    .accessibilityIdentifier("connection.login")
            } else if account.snapshot?.subscription.status != "active" && !account.loading {
                InfoCard(title: model.t("Нет активного доступа", "No active access"), message: model.t("Обновите статус подписки в настройках или обратитесь в поддержку.", "Refresh subscription status in Settings or contact support."))
            }
            TeaButton(title: vpn.active ? model.t("ОТКЛЮЧИТЬ", "DISCONNECT") : model.t("ПОДКЛЮЧИТЬ", "CONNECT"), busy: vpn.busy) {
                if vpn.active { connectionTask?.cancel(); vpn.disconnect() }
                else if !account.authenticated { model.navigate(.authentication) }
                else if !acceptedDisclosure { consent = true }
                else { connect() }
            }.disabled(vpn.busy || vpn.status == .disconnecting || (!vpn.active && !canConnect))
                .accessibilityIdentifier("connection.power")
            if vpn.busy {
                TeaButton(title: model.t("ОТМЕНИТЬ", "CANCEL"), kind: .secondary) {
                    connectionTask?.cancel(); vpn.disconnect(clearSession: true)
                }.accessibilityIdentifier("connection.cancel")
            }
            TeaText(model.t("VPN телефона и VPN домашнего роутера управляются отдельно. При смене страны подключите VPN заново.", "Phone VPN and home router VPN are controlled separately. Reconnect after changing country."),size:12)
                .foregroundStyle(c.muted).multilineTextAlignment(.center).frame(maxWidth:.infinity)
        }.refreshable { await account.refresh() }
            .onChange(of: account.selectedCountry) { _, _ in connectionTask?.cancel(); vpn.disconnect() }
            .onChange(of: scenePhase) { _, phase in
                if phase == .active { Task { await account.refresh(); await vpn.restore() } }
            }
            .alert(model.t("Данные при использовании VPN", "VPN data disclosure"), isPresented: $consent) {
                Button(model.t("Продолжить", "Continue")) { acceptedDisclosure = true; connect() }
                Button(model.t("Отмена", "Cancel"), role: .cancel) {}
            } message: {
                Text(model.t("TeaVPN использует идентификатор аккаунта, сведения о подписке, устройстве и выбранной стране для выдачи доступа и работы VPN. Ваш интернет-трафик проходит через сервер TeaVPN. Пароль не сохраняется. Подробнее — в политике конфиденциальности в разделе «О приложении».", "TeaVPN uses your account identifier, subscription, device and selected country to authorize and operate VPN. Your internet traffic passes through a TeaVPN server. Your password is never saved. See Privacy Policy in About for details."))
            }
    }
    private var canConnect: Bool { account.authenticated && account.snapshot?.subscription.status == "active" && account.chosenServer != nil }
    private var statusTitle: String {
        switch vpn.status {
        case .connected: return model.t("■ VPN ПОДКЛЮЧЁН", "■ VPN CONNECTED")
        case .connecting: return model.t("□ ПОДКЛЮЧЕНИЕ…", "□ CONNECTING…")
        case .reconnecting: return model.t("□ ВОССТАНОВЛЕНИЕ…", "□ RECONNECTING…")
        case .disconnecting: return model.t("□ ОТКЛЮЧЕНИЕ…", "□ DISCONNECTING…")
        case .disconnected: return model.t("□ VPN ВЫКЛЮЧЕН", "□ VPN IS OFF")
        }
    }
    private func connect() {
        guard canConnect, let token = model.routerAccount.credential?.token, let country = account.selectedCountry else { return }
        connectionTask = Task { await vpn.connect(token: token, country: country) }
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
