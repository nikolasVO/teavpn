import SwiftUI

struct ServersScreen: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Выбор сервера", "Choose a server"), subtitle: model.t("Выберите страну или доверьтесь автоматике", "Choose a country or let us choose"))
            VStack(spacing: 12) {
                SelectionRow(title: model.t("Автоматически", "Automatic"), subtitle: model.t("Рекомендуемый сервер · Демо", "Recommended server · Demo"), selected: model.settings.automaticServer, icon: "spark") { model.chooseServer(nil) }
                    .accessibilityIdentifier("server.auto")
                ForEach(DemoData.servers) { server in
                    ServerCard(server: server, subtitle: server.city(model.language),
                        selected: !model.settings.automaticServer && model.settings.selectedServerID == server.id) { model.chooseServer(server.id) }
                        .accessibilityIdentifier("server." + server.id)
                }
            }
            TeaText(model.t("Это пример каталога. Наличие серверов и задержка ещё не проверяются.", "This is a sample catalog. Server availability and latency are not measured yet."), size: 12).foregroundStyle(c.muted)
        }
    }
}
struct ServerCard: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    let server: VPNServer
    let subtitle: String
    let selected: Bool
    var showArrow = false
    let action: () -> Void
    var body: some View {
        Button(action: action) {
            HStack(spacing: 12) {
                AssetIcon(name: server.flagAsset).frame(width: 44, height: 44)
                    .background(c.elevated, in: RoundedRectangle(cornerRadius: 13))
                VStack(alignment: .leading, spacing: 4) {
                    TeaText(server.country(model.language), weight: .semibold).foregroundStyle(c.text)
                    TeaText(subtitle, size: 12).foregroundStyle(c.muted)
                }.frame(maxWidth: .infinity, alignment: .leading)
                if showArrow { AssetIcon(name: "chevron", tint: c.muted) }
                else { RadioMark(selected: selected) }
            }.padding(12).frame(minHeight: 72)
                .background(c.surface, in: RoundedRectangle(cornerRadius: 16))
                .overlay(RoundedRectangle(cornerRadius: 16).strokeBorder(selected ? c.accentText : Color.clear, lineWidth: 1))
        }.buttonStyle(.plain).accessibilityAddTraits(selected ? .isSelected : [])
    }
}
