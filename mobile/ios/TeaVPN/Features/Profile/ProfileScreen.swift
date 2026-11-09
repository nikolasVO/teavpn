import SwiftUI

struct ProfileScreen: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var account: NativeAccountModel
    @Environment(\.tea) private var c
    @State private var confirmLogout = false
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Профиль", "Profile"), subtitle: model.t("Аккаунт TeaVPN", "TeaVPN account"))
            if let user = account.snapshot?.user {
                VStack(alignment: .leading, spacing: 10) {
                    TeaText(user.name, size: 20, weight: .semibold).foregroundStyle(c.text)
                    if let email = user.email { TeaText(email, size: 13).foregroundStyle(c.muted).textSelection(.enabled) }
                    if let username = user.username { TeaText("@" + username, size: 13).foregroundStyle(c.muted) }
                }.padding(16).frame(maxWidth: .infinity, alignment: .leading).terminalBorder(dashed: false)
                MenuRow(title: model.t("Подписка", "Subscription"), subtitle: account.snapshot?.subscription.planName ?? "", icon: "shield") { model.navigate(.subscription) }
                MenuRow(title: model.t("Мои устройства", "My devices"), subtitle: model.t("Сеансы аккаунта", "Account sessions"), icon: "phone") { model.navigate(.devices) }
            } else if !account.authenticated {
                TeaButton(title: model.t("ВОЙТИ", "SIGN IN")) { model.navigate(.authentication) }
            } else if account.loading {
                ProgressView().tint(c.accentText).frame(maxWidth: .infinity)
            }
            if let issue = account.issue { InfoCard(title: model.t("Не удалось обновить аккаунт", "Account refresh failed"), message: issue, warning: true) }
            if account.authenticated {
                TeaButton(title: model.t("ОБНОВИТЬ", "REFRESH"), kind: .secondary, busy: account.loading) { Task { await account.refresh() } }
                TeaButton(title: model.t("ВЫЙТИ", "SIGN OUT"), kind: .destructive) { confirmLogout = true }
                    .accessibilityIdentifier("profile.logout")
            }
        }.refreshable { await account.refresh() }
            .task { if account.authenticated && account.snapshot == nil { await account.refresh() } }
            .confirmationDialog(model.t("Выйти из аккаунта?", "Sign out?"), isPresented: $confirmLogout, titleVisibility: .visible) {
                Button(model.t("Выйти", "Sign out"), role: .destructive) { account.logout(); model.selectTab(.settings) }
                Button(model.t("Отмена", "Cancel"), role: .cancel) {}
            } message: {
                Text(model.t("VPN на роутере продолжит работать. Уже отправленная команда может завершиться после выхода.", "The router VPN will keep working. A command already sent may finish after sign-out."))
            }
    }
}

struct DevicesScreen: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var account: NativeAccountModel
    @Environment(\.tea) private var c
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Мои устройства", "My devices"), subtitle: model.t("Сеансы аккаунта", "Account sessions"))
            ForEach(account.snapshot?.devices ?? []) { device in
                VStack(alignment: .leading, spacing: 7) {
                    TeaText(device.name, size: 15).foregroundStyle(c.text)
                    TeaText(device.platform + (device.current ? model.t(" · Это устройство", " · This device") : ""), size: 12).foregroundStyle(c.muted)
                    if let seen = device.lastSeenAt { TeaText(accountDate(seen), size: 11).foregroundStyle(c.muted) }
                }.padding(16).frame(maxWidth: .infinity, alignment: .leading).terminalBorder()
            }
            if account.snapshot?.requiresSessionUpgrade == true {
                InfoCard(title: model.t("Повторите вход", "Sign in again"), message: model.t("Войдите заново для получения списка сеансов этого аккаунта.", "Sign in again to load this account’s sessions."))
                TeaButton(title: model.t("ВОЙТИ", "SIGN IN")) { model.navigate(.authentication) }
            } else if account.snapshot?.devices.isEmpty == true {
                TeaText(model.t("Нет сеансов для отображения", "No sessions to display"), size: 13).foregroundStyle(c.muted)
            }
            if let issue = account.issue { InfoCard(title: model.t("Не удалось обновить", "Refresh failed"), message: issue, warning: true) }
            TeaButton(title: model.t("ОБНОВИТЬ", "REFRESH"), kind: .secondary, busy: account.loading) { Task { await account.refresh() } }
        }.refreshable { await account.refresh() }
    }
}
