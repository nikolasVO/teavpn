import SwiftUI

struct SubscriptionScreen: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    @Environment(\.openURL) private var openURL
    @Environment(\.scenePhase) private var scenePhase
    @State private var waitingForWebsite = false
    private var status: String {
        switch model.access {
        case .active: return model.t("Активна · Демо", "Active · Demo")
        case .none: return model.t("Нет подписки", "No subscription")
        case .expired: return model.t("Срок доступа истёк", "Access expired")
        }
    }
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Моя подписка", "My subscription"), subtitle: model.t("Информация о вашем доступе", "Your access information"))
            VStack(alignment: .leading, spacing: 18) {
                TeaText("TEA PLUS", weight: .bold).foregroundStyle(c.accentText)
                TeaText(status, size: 28, weight: .bold).foregroundStyle(c.text)
                    .accessibilityIdentifier("access.status")
                if model.access == .active {
                    HStack(spacing: 4) {
                        TeaText(model.t("Пример срока до", "Example end date"), size: 13)
                        Text(model.exampleExpiry, style: .date).font(.system(size: 13))
                    }.foregroundStyle(c.muted)
                    Divider().overlay(c.border)
                    TeaText(model.t("Устройств: ", "Devices: ") + "\(model.devices.count) / 5", size: 13).foregroundStyle(c.text)
                } else {
                    TeaText(model.t("В рабочей версии доступ проверяется по вашему аккаунту.", "In production, access is verified using your account."), size: 14).foregroundStyle(c.muted)
                }
            }.frame(maxWidth: .infinity, alignment: .leading).padding(20)
                .background(c.surface, in: RoundedRectangle(cornerRadius: 22))
            InfoCard(title: model.t("Это не реальная подписка", "Not a real subscription"),
                message: model.t("Статус показан для проверки интерфейса. Оплату и срок доступа должен подтвердить backend.", "This state is for UI testing. Payment and access expiry must be verified by the backend."), warning: true)
            MenuRow(title: model.t("Мои устройства", "My devices"), subtitle: model.t("Просмотр демонстрационных сеансов", "View sample device sessions"), icon: "phone") { model.navigate(.devices) }
            if let url = model.configuration.purchaseURL {
                TeaButton(title: model.t("Открыть сайт TEA VPN ↗", "Open TEA VPN website ↗")) {
                    waitingForWebsite = true
                    model.open(url, using: openURL, feature: model.t("Сайт", "Website"))
                }.accessibilityIdentifier("access.website")
                TeaText(model.t("Точная страница оплаты пока не указана — откроется главная сайта.", "A checkout URL is not configured yet — this opens the website home page."), size: 12).foregroundStyle(c.muted)
            }
            TeaButton(title: model.t("Тестовые состояния подписки", "Try access scenarios"), kind: .secondary) {
                model.navigate(.demoLab)
            }.accessibilityIdentifier("access.scenarios")
            TeaText(model.t("Выбранный тестовый статус сохраняется на устройстве до выхода из демоверсии.", "Your sample access status is saved on this device until you leave the demo."), size: 12).foregroundStyle(c.muted)
            TeaButton(title: model.t("Проверить статус доступа", "Check access status"), kind: .secondary, busy: model.refreshing) {
                Task { await model.refresh(true) }
            }.accessibilityIdentifier("access.refresh")
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active && waitingForWebsite {
                waitingForWebsite = false
                Task { await model.refresh(true) }
            }
        }
    }
}
struct ActivatedScreen: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Пример активации", "Activation example"), subtitle: model.t("Тестовое состояние интерфейса", "A test UI state"))
            AssetIcon(name: "check", tint: c.onAccent).frame(width: 112, height: 112).background(c.accent, in: Circle()).frame(maxWidth: .infinity).padding(.vertical, 28)
            InfoCard(title: model.t("Всё готово для демо", "Ready for the demo"), message: model.t("Реальная покупка не выполнялась. Здесь показано, как будет выглядеть подтверждение доступа.", "No real purchase was made. This demonstrates the access confirmation screen."), warning: true)
            TeaButton(title: model.t("Перейти к подключению", "Go to connection")) { model.selectTab(.home) }
        }
    }
}
