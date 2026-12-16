import SwiftUI

struct SubscriptionScreen: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var account: NativeAccountModel
    @Environment(\.tea) private var c
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Доступ аккаунта", "Account access"), subtitle: model.t("Ваш доступ TeaVPN", "Your TeaVPN access"))
            if let access = account.snapshot?.subscription {
                VStack(alignment: .leading, spacing: 14) {
                    TeaText(accessStatus(access.status), size: 17).foregroundStyle(c.text).accessibilityIdentifier("access.status")
                    TeaText(access.lifetime ? model.t("Бессрочный доступ", "Lifetime access") : access.expiresAt.map { model.t("До ", "Until ") + accountDate($0) } ?? model.t("Срок не указан сервером", "No expiry reported"), size: 13).foregroundStyle(c.muted)
                    TeaText(model.t("Лимит VPN-профилей: ", "VPN profile limit: ") + String(access.deviceLimit), size: 12).foregroundStyle(c.muted)
                }.padding(18).frame(maxWidth: .infinity, alignment: .leading).terminalBorder(dashed: false)
            } else if !account.authenticated {
                InfoCard(title: model.t("Войдите в аккаунт", "Sign in"), message: model.t("Статус и срок доступа поступают из TeaVPN.", "Your access status and period come from TeaVPN."))
                TeaButton(title: model.t("ВОЙТИ", "SIGN IN")) { model.navigate(.authentication) }
            } else if account.loading {
                ProgressView().tint(c.accentText).frame(maxWidth: .infinity)
            }
            if let issue = account.issue { InfoCard(title: model.t("Не удалось обновить доступ", "Access refresh failed"), message: issue, warning: true) }
            if account.authenticated {
                TeaButton(title: model.t("ОБНОВИТЬ СТАТУС", "REFRESH STATUS"), kind: .secondary, busy: account.loading) { Task { await account.refresh() } }
                    .accessibilityIdentifier("access.refresh")
            }
        }.refreshable { await account.refresh() }
            .task { if account.authenticated && account.snapshot == nil { await account.refresh() } }
    }
    private func accessStatus(_ status: String) -> String {
        switch status {
        case "active": return model.t("Доступ аккаунта активен", "Account access active")
        case "expired": return model.t("Срок доступа истёк", "Access expired")
        case "none": return model.t("Нет доступа", "No access")
        default: return status
        }
    }
}
