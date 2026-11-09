import SwiftUI

struct SubscriptionScreen: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var account: NativeAccountModel
    @Environment(\.tea) private var c
    @Environment(\.openURL) private var openURL
    @Environment(\.scenePhase) private var scenePhase
    @State private var waitingForWebsite = false
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Подписка", "Subscription"), subtitle: model.t("Ваш доступ TeaVPN", "Your TeaVPN access"))
            if let subscription = account.snapshot?.subscription {
                VStack(alignment: .leading, spacing: 14) {
                    TeaText(subscription.planName, size: 21, weight: .semibold).foregroundStyle(c.accentText)
                    TeaText(subscriptionStatus(subscription.status), size: 17).foregroundStyle(c.text).accessibilityIdentifier("access.status")
                    TeaText(subscription.lifetime ? model.t("Бессрочный доступ", "Lifetime access") : subscription.expiresAt.map { model.t("До ", "Until ") + accountDate($0) } ?? model.t("Срок не указан сервером", "No expiry reported"), size: 13).foregroundStyle(c.muted)
                    TeaText(model.t("Лимит VPN-профилей: ", "VPN profile limit: ") + String(subscription.deviceLimit), size: 12).foregroundStyle(c.muted)
                }.padding(18).frame(maxWidth: .infinity, alignment: .leading).terminalBorder(dashed: false)
            } else if !account.authenticated {
                InfoCard(title: model.t("Войдите в аккаунт", "Sign in"), message: model.t("Тариф и срок доступа поступают из TeaVPN.", "Your plan and access period come from TeaVPN."))
                TeaButton(title: model.t("ВОЙТИ", "SIGN IN")) { model.navigate(.authentication) }
            } else if account.loading {
                ProgressView().tint(c.accentText).frame(maxWidth: .infinity)
            }
            if let issue = account.issue { InfoCard(title: model.t("Не удалось обновить подписку", "Subscription refresh failed"), message: issue, warning: true) }
            if account.authenticated {
                TeaButton(title: model.t("ОБНОВИТЬ СТАТУС", "REFRESH STATUS"), kind: .secondary, busy: account.loading) { Task { await account.refresh() } }
                    .accessibilityIdentifier("access.refresh")
            }
            if let url = model.configuration.purchaseURL {
                TeaButton(title: model.t("САЙТ TEAVPN ↗", "TEAVPN WEBSITE ↗"), kind: .secondary) {
                    waitingForWebsite = true
                    model.open(url, using: openURL, feature: model.t("Сайт", "Website"))
                }.accessibilityIdentifier("access.website")
            }
        }.refreshable { await account.refresh() }
            .task { if account.authenticated && account.snapshot == nil { await account.refresh() } }
            .onChange(of: scenePhase) { _, phase in
                if phase == .active && waitingForWebsite { waitingForWebsite = false; Task { await account.refresh() } }
            }
    }
    private func subscriptionStatus(_ status: String) -> String {
        switch status {
        case "active": return model.t("Подписка активна", "Subscription active")
        case "expired": return model.t("Срок доступа истёк", "Access expired")
        case "none": return model.t("Нет подписки", "No subscription")
        default: return status
        }
    }
}

/// Retained for isolated legacy demo-model verification; unreachable from the main account UI.
struct ActivatedScreen: View {
    @EnvironmentObject private var model: AppModel
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Пример активации", "Activation example"), subtitle: model.t("Тестовое состояние", "Test state"))
            InfoCard(title: model.t("Демонстрация", "Demo"), message: model.t("Реальная покупка не выполнялась.", "No real purchase was made."))
            TeaButton(title: model.t("ГОТОВО", "DONE")) { model.selectTab(.home) }
        }
    }
}
