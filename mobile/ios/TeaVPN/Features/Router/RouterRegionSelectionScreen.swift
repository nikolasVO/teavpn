import SwiftUI

struct RouterRegionSelectionScreen: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var account: RouterAccountModel
    @Environment(\.tea) private var c
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Регион роутера", "Router region"), subtitle: model.t("Выберите сервер", "Choose a server"))
            if let router = account.selected {
                ForEach(account.availableCountries, id: \.id) { country in
                    let selected = router.country == country.id
                    Button { account.submit(.setCountry, country: country.id) } label: {
                        HStack(spacing: 15) {
                            CountryTag(code: country.id, selected: selected)
                            TeaText(country.name, size: 15).foregroundStyle(c.text).frame(maxWidth: .infinity, alignment: .leading)
                            TeaText(selected ? "[×]" : "[ ]", size: 15).foregroundStyle(c.accentText)
                        }.padding(15).frame(minHeight: 62).terminalBorder(selected: selected)
                    }.buttonStyle(.plain).disabled(!account.canSelectCountry)
                        .accessibilityIdentifier("router.country." + country.id).accessibilityAddTraits(selected ? .isSelected : [])
                }
                if !account.canSelectCountry && !account.busy && !account.hasPendingCommand {
                    InfoCard(title: model.t("Смена страны недоступна", "Country change unavailable"), message: model.t("Роутер должен быть в сети и поддерживать эту функцию. Обновите состояние или обратитесь в поддержку.", "The router must be online and support this function. Refresh its status or contact support."))
                }
                TeaText(model.t("Меняется только страна роутера. Выбор на телефоне независим. Новый регион появится после подтверждения устройства.", "Only the router country changes. Your phone selection is independent. The new region appears after device confirmation."), size: 12).foregroundStyle(c.muted)
            } else {
                InfoCard(title: model.t("Роутер не выбран", "No router selected"), message: model.t("Вернитесь в раздел «Роутер» и выберите устройство.", "Return to Router and select a device."))
            }
            RouterFeedback()
        }.refreshable { await account.refresh() }.modifier(RouterMonitoring())
    }
}
