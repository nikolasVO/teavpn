import SwiftUI

struct RouterExceptionsScreen: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var account: RouterAccountModel
    @Environment(\.tea) private var c
    @State private var domain = ""
    @State private var rememberedDomains: [String] = []
    private var storageKey: String {
        "router.pausedBypass." + Data((account.credential?.email ?? "").utf8).base64EncodedString() + "." + (account.selectedID ?? "")
    }
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Без VPN", "Without VPN"), subtitle: model.t("Исключения для роутера", "Router exclusions"))
            if let router = account.selected {
                TeaText("> BYPASS LIST", size: 13).foregroundStyle(c.accentText).padding(15).frame(maxWidth: .infinity, alignment: .leading).terminalBorder(dashed: false)
                if router.observedAt == nil {
                    InfoCard(title: model.t("Ожидаем список", "Waiting for the list"), message: model.t("Роутер ещё не сообщил состояние.", "The router has not reported its status."))
                } else if router.bypassDomains.isEmpty && rememberedDomains.isEmpty {
                    TeaText(model.t("Исключений пока нет", "No exclusions yet"), size: 13).foregroundStyle(c.muted)
                }
                ForEach(Array(Set(router.bypassDomains + rememberedDomains)).sorted(), id: \.self) { item in
                    exceptionRow(item, active: router.bypassDomains.contains(item))
                }
                TextField("example.com", text: $domain).textInputAutocapitalization(.never).autocorrectionDisabled()
                    .keyboardType(.URL).textContentType(.URL).foregroundStyle(c.text).tint(c.accentText)
                    .font(.system(size: 15, design: .monospaced)).padding(16).terminalBorder(dashed: false)
                    .accessibilityLabel(model.t("Домен сайта", "Site domain")).accessibilityIdentifier("router.domain")
                TeaButton(title: model.t("+ ДОБАВИТЬ САЙТ", "+ ADD WEBSITE"), kind: .secondary, busy: account.busy) {
                    account.submit(.bypassAdd, domain: domain)
                    if (try? RouterDomain.normalize(domain)) != nil { domain = "" }
                }.disabled(!account.canMutate || domain.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty).accessibilityIdentifier("router.domain.add")
                TeaText(model.t("Только домен, без https:// и пути. Кириллические домены поддерживаются. При выключении правило удаляется с роутера; его имя сохраняется на этом телефоне.", "Use a domain without https:// or a path. International domains are supported. Switching off removes the router rule; its name stays on this phone."), size: 12).foregroundStyle(c.muted)
                InfoCard(title: model.t("Список от устройства", "Device-reported list"), message: model.t("Переключатель меняется только после ответа роутера. Фактический обход VPN отдельно не проверен и зависит от DNS, IPv4/IPv6 и прошивки.", "Switches follow device-reported state. Actual VPN bypass is not independently verified and depends on DNS, IPv4/IPv6 and firmware."))
            } else {
                InfoCard(title: model.t("Роутер не выбран", "No router selected"), message: model.t("Выберите устройство в разделе «Роутер».", "Select a device in Router."))
            }
            RouterFeedback()
        }.refreshable { await account.refresh() }.modifier(RouterMonitoring())
            .onChange(of: storageKey, initial: true) { _, key in
                rememberedDomains = (UserDefaults.standard.stringArray(forKey: key) ?? []).compactMap { try? RouterDomain.normalize($0) }
            }.onDisappear { domain = "" }
    }
    private func exceptionRow(_ item: String, active: Bool) -> some View {
        HStack(spacing: 8) {
            Toggle(isOn: Binding(get: { active }, set: { value in
                guard account.canMutate else { return }
                remember(item)
                account.submit(value ? .bypassAdd : .bypassRemove, domain: item)
            })) {
                TeaText(item, size: 14).foregroundStyle(c.text)
            }.toggleStyle(TerminalToggleStyle()).disabled(!account.canMutate)
                .accessibilityIdentifier("router.domain.toggle." + item)
            Button {
                guard account.canMutate else { return }
                rememberedDomains.removeAll { $0 == item }; persistRemembered()
                if active { account.submit(.bypassRemove, domain: item) }
            } label: { TeaText("[−]", size: 17).foregroundStyle(c.muted).frame(minWidth: 44, minHeight: 44) }
                .buttonStyle(.plain).disabled(!account.canMutate).accessibilityLabel(model.t("Удалить ", "Delete ") + item)
        }.padding(.horizontal, 14).padding(.vertical, 8).terminalBorder()
    }
    private func remember(_ item: String) {
        if !rememberedDomains.contains(item) { rememberedDomains.append(item); persistRemembered() }
    }
    private func persistRemembered() { UserDefaults.standard.set(rememberedDomains, forKey: storageKey) }
}
