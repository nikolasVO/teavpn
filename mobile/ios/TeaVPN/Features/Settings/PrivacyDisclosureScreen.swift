import SwiftUI

struct PrivacyDisclosureScreen: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    @Environment(\.openURL) private var openURL
    var reviewOnly = false
    @State private var acknowledged = false
    @State private var declined = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 22) {
                HStack {
                    TeaText("TeaVPN / PRIVACY", size: 12).foregroundStyle(c.accentText)
                    Spacer()
                    Button("RU") { model.settings.language = .ru }.accessibilityIdentifier("privacy.language.ru")
                    Button("EN") { model.settings.language = .en }.accessibilityIdentifier("privacy.language.en")
                }.buttonStyle(.plain)
                TeaText(model.t("Данные и VPN", "Data and VPN"), size: 28, weight: .semibold)
                    .accessibilityIdentifier("privacy.title")
                TeaText(model.t("Прочитайте до входа, игры или подключения. Пока вы не согласились, сервисы TeaVPN не запускаются.", "Read before signing in, playing or connecting. TeaVPN services do not start until you agree."), size: 14)
                    .foregroundStyle(c.muted)
                ForEach(PrivacyDisclosure.sections) { section in
                    VStack(alignment: .leading, spacing: 10) {
                        TeaText(section.title(model.language), size: 18, weight: .semibold).foregroundStyle(c.accentText)
                        TeaText(section.body(model.language), size: 14).fixedSize(horizontal: false, vertical: true)
                    }.accessibilityIdentifier("privacy.section." + section.id)
                }
                TeaText(model.t("Версия раскрытия: ", "Disclosure version: ") + PrivacyConsentStore.currentVersion, size: 11)
                    .foregroundStyle(c.muted)
                Button(model.t("Политика конфиденциальности на сайте ↗", "Website privacy policy ↗")) {
                    model.open(Validation.httpsURL(model.configuration.privacyURL), using: openURL, feature: "Privacy")
                }.accessibilityIdentifier("privacy.policy")
                if reviewOnly {
                    TeaButton(title: model.t("ГОТОВО", "DONE")) { model.goBack() }
                } else {
                    if declined {
                        TeaText(model.t("Вы отказались. Вход, игра, управление роутером и VPN остаются недоступны. Вы можете ознакомиться с текстом и изменить решение.", "You declined. Sign-in, play, router controls and VPN remain unavailable. You can read the disclosure and change your decision."), size: 14)
                            .foregroundStyle(c.warning).accessibilityIdentifier("privacy.declined")
                    }
                    Toggle(isOn: $acknowledged) {
                        TeaText(model.t("Я ознакомился с данными, целями их обработки и политикой конфиденциальности и согласен продолжить.", "I have read the data disclosure, purposes and privacy policy and agree to continue."), size: 13)
                    }.tint(c.accentText).accessibilityIdentifier("privacy.acknowledge")
                    TeaButton(title: model.t("ПРИНИМАЮ И ПРОДОЛЖАЮ", "AGREE AND CONTINUE")) {
                        guard acknowledged else { return }
                        model.acceptPrivacyConsent()
                    }.disabled(!acknowledged).accessibilityIdentifier("privacy.accept")
                    TeaButton(title: model.t("НЕ СОГЛАСЕН", "DECLINE"), kind: .secondary) {
                        model.declinePrivacyConsent(); acknowledged = false; declined = true
                    }.accessibilityIdentifier("privacy.decline")
                }
            }.padding(24).frame(maxWidth: 620).frame(maxWidth: .infinity)
        }.accessibilityIdentifier("privacy.scroll")
            .background(c.background.ignoresSafeArea()).foregroundStyle(c.text)
            .buttonStyle(.plain)
    }
}
