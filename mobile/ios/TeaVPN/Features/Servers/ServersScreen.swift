import SwiftUI

struct ServersScreen: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var account: NativeAccountModel
    @EnvironmentObject private var vpn: PhoneVPNModel
    @Environment(\.tea) private var c
    private var servers: [NativeAccountServer] {
        var countries = Set<String>()
        return (account.snapshot?.servers ?? []).filter { $0.available && countries.insert($0.countryCode).inserted }
    }
    var body: some View {
        ScreenBody {
            PageHeading(title:model.t("Регион", "Region"),subtitle:model.t("Выберите сервер", "Choose a server"))
            if account.loading { ProgressView().tint(c.accentText).frame(maxWidth:.infinity).padding(24) }
            if let issue = account.issue { InfoCard(title:model.t("Не удалось получить серверы", "Cannot load servers"),message:issue,warning:true) }
            if !account.authenticated {
                InfoCard(title:model.t("Войдите в аккаунт", "Sign in"),message:model.t("Доступные страны поступают из вашего аккаунта TeaVPN.", "Available countries come from your TeaVPN account."))
                TeaButton(title:model.t("ВОЙТИ", "SIGN IN")) { model.navigate(.authentication) }
            } else if servers.isEmpty && !account.loading {
                InfoCard(title:model.t("Нет доступных регионов", "No available regions"),message:model.t("Проверьте доступ аккаунта и обновите список серверов.", "Check your account access and refresh the server list."))
            }
            VStack(spacing:12) {
                ForEach(servers) { server in
                    Button {
                        if account.selectedCountry != server.countryCode { vpn.disconnect() }
                        account.selectCountry(server.countryCode)
                        model.goBack()
                    } label: {
                        HStack(spacing:15) {
                            CountryTag(code:server.countryCode,selected:account.selectedCountry == server.countryCode)
                            TeaText(server.countryName,size:15).foregroundStyle(c.text).frame(maxWidth:.infinity,alignment:.leading)
                            TeaText(account.selectedCountry == server.countryCode ? "[×]" : "›",size:17).foregroundStyle(c.accentText)
                        }.padding(15).frame(minHeight:61).terminalBorder(selected:account.selectedCountry == server.countryCode)
                    }.buttonStyle(.plain).accessibilityIdentifier("server."+server.countryCode.lowercased())
                        .accessibilityAddTraits(account.selectedCountry == server.countryCode ? .isSelected : [])
                }
            }
            if account.authenticated {
                TeaButton(title:model.t("ОБНОВИТЬ", "REFRESH"),kind:.secondary,busy:account.loading) { Task { await account.refresh() } }
            }
        }.task { if account.authenticated && account.snapshot == nil { await account.refresh() } }
    }
}
