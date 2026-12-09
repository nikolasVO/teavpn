import SwiftUI

struct ProfileScreen: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var account: NativeAccountModel
    @Environment(\.tea) private var c
    @State private var confirmLogout = false
    @State private var confirmDelete = false
    @State private var deleting = false
    @State private var deleteIssue:String?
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
                MenuRow(title:model.t("Привязать Apple ID", "Link Apple ID"),subtitle:model.t("Вход в этот же аккаунт", "Sign in to this account"),icon:"apple.logo") { model.navigate(.linkApple) }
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
                TeaButton(title:model.t("УДАЛИТЬ АККАУНТ", "DELETE ACCOUNT"),kind:.destructive,busy:deleting) { confirmDelete=true }
                    .accessibilityIdentifier("profile.delete")
                if let deleteIssue { InfoCard(title:model.t("Удаление аккаунта", "Account deletion"),message:deleteIssue,warning:true) }
            }
        }.refreshable { await account.refresh() }
            .task { if account.authenticated && account.snapshot == nil { await account.refresh() } }
            .confirmationDialog(model.t("Выйти из аккаунта?", "Sign out?"), isPresented: $confirmLogout, titleVisibility: .visible) {
                Button(model.t("Выйти", "Sign out"), role: .destructive) { account.logout(); model.selectTab(.settings) }
                Button(model.t("Отмена", "Cancel"), role: .cancel) {}
            } message: {
                Text(model.t("VPN на роутере продолжит работать. Уже отправленная команда может завершиться после выхода.", "The router VPN will keep working. A command already sent may finish after sign-out."))
            }
            .confirmationDialog(model.t("Удалить аккаунт TeaVPN?", "Delete your TeaVPN account?"),isPresented:$confirmDelete,titleVisibility:.visible) {
                Button(model.t("Удалить аккаунт и прогресс", "Delete account and progress"),role:.destructive) { Task { await deleteAccount() } }
                Button(model.t("Отмена", "Cancel"),role:.cancel) {}
            } message: {
                Text(model.t("Вход и VPN-доступ будут отозваны, данные входа удалены, автопродление отменено. История операций, которую необходимо хранить, сохраняется. Это действие необратимо; для подтверждения может потребоваться повторный вход.", "Sign-in and VPN access will be revoked, login data deleted and auto-renewal cancelled. Required transaction records are retained. This cannot be undone; you may need to sign in again to confirm."))
            }
    }
    private func deleteAccount() async {
        guard let token=model.routerAccount.credential?.token else { return }
        deleting=true; defer { deleting=false }
        do {
            struct Reply:Decodable { let deleted:Bool }
            let result:Reply=try await BrewHTTPClient.shared.request("/auth/account",token:token,method:"DELETE",body:["confirmation":"DELETE"])
            guard result.deleted else { throw BrewIssue.invalidResponse }
            account.logout(); model.phoneVPN.disconnect(clearSession:true); model.selectTab(.brew)
        } catch { deleteIssue=error.localizedDescription }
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
