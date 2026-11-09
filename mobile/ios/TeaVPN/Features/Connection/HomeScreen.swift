import SwiftUI

struct HomeScreen: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var account: NativeAccountModel
    @Environment(\.tea) private var c
    var body: some View {
        ScreenBody {
            AsciiGlobe().frame(maxWidth:240, maxHeight:240).frame(maxWidth:.infinity).padding(.top,2)
            VStack(spacing:8) {
                TeaText(model.t("□ VPN ВЫКЛЮЧЕН", "□ VPN IS OFF"),size:23,weight:.semibold)
                    .foregroundStyle(c.accentText).accessibilityIdentifier("connection.status")
                TeaText(model.t("Трафик телефона не защищён", "Phone traffic is not protected"),size:13)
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
            HStack {
                TeaText("↓ —",size:15).frame(maxWidth:.infinity)
                TeaText("│",size:15).foregroundStyle(c.border)
                TeaText("↑ —",size:15).frame(maxWidth:.infinity)
            }.foregroundStyle(c.muted).padding(13).terminalBorder()
                .accessibilityLabel(model.t("Измерения скорости недоступны", "Speed measurements unavailable"))
            TeaButton(title:model.t("VPN НЕДОСТУПЕН", "VPN UNAVAILABLE")) {}.disabled(true)
                .accessibilityIdentifier("connection.power")
            TeaText(model.t("VPN на iPhone пока недоступен в этой сборке. Управление домашним VPN работает во вкладке «Роутер».", "Phone VPN is not available in this build. Manage your home VPN in the Router tab."),size:12)
                .foregroundStyle(c.muted).multilineTextAlignment(.center).frame(maxWidth:.infinity)
        }.refreshable { await account.refresh() }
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
