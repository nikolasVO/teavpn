import SwiftUI

struct ProfileScreen: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var account: NativeAccountModel
    @EnvironmentObject private var brew: BrewModel
    @Environment(\.tea) private var c
    @State private var confirmLogout = false
    @State private var confirmDelete = false
    @State private var deleting = false
    @State private var deleteIssue:String?
    @State private var confirmGuestDelete = false
    @State private var deletionMessage: String?
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Профиль", "Profile"), subtitle: model.t("Аккаунт TeaVPN", "TeaVPN account"))
            if let user = account.snapshot?.user {
                VStack(alignment: .leading, spacing: 10) {
                    TeaText(user.name, size: 20, weight: .semibold).foregroundStyle(c.text)
                    if let email = user.email { TeaText(email, size: 13).foregroundStyle(c.muted).textSelection(.enabled) }
                    if let username = user.username { TeaText("@" + username, size: 13).foregroundStyle(c.muted) }
                }.padding(16).frame(maxWidth: .infinity, alignment: .leading).terminalBorder(dashed: false)
                MenuRow(title: model.t("Доступ аккаунта", "Account access"), subtitle: model.t("Статус и срок доступа", "Access status and period"), icon: "shield") { model.navigate(.subscription) }
                MenuRow(title: model.t("Мои устройства", "My devices"), subtitle: model.t("Сеансы аккаунта", "Account sessions"), icon: "phone") { model.navigate(.devices) }
                MenuRow(title:model.t("Привязать Apple ID", "Link Apple ID"),subtitle:model.t("Вход в этот же аккаунт", "Sign in to this account"),icon:"apple.logo") { model.navigate(.linkApple) }
            } else if !account.authenticated {
                if brew.guestDeleted {
                    InfoCard(title: model.t("Доступ отозван", "Access revoked"), message: deletionMessage ?? deletionSummary(nil))
                    TeaButton(title: model.t("СОЗДАТЬ НОВОГО ГОСТЯ", "CREATE A NEW GUEST"), kind: .secondary, busy: brew.loading) {
                        Task { await brew.startNewGuest() }
                    }.accessibilityIdentifier("profile.guest.new")
                } else if brew.hasGuestIdentity {
                    InfoCard(title: model.t("Гостевой аккаунт TEA BREW", "TEA BREW guest account"), message: model.t("Удалите гостевой аккаунт и прогресс без регистрации.", "Delete this guest account and progress without registering."))
                    TeaButton(title: model.t("УДАЛИТЬ ГОСТЕВОЙ АККАУНТ", "DELETE GUEST ACCOUNT"), kind: .destructive, busy: brew.deleting) { confirmGuestDelete = true }
                        .disabled(brew.loading).accessibilityIdentifier("profile.guest.delete")
                } else {
                    TeaText(model.t("На этом устройстве нет активного гостевого аккаунта.", "There is no active guest account on this device."), size: 13).foregroundStyle(c.muted)
                }
                TeaButton(title: model.t("ВОЙТИ", "SIGN IN")) { model.navigate(.authentication) }
            } else if account.loading {
                ProgressView().tint(c.accentText).frame(maxWidth: .infinity)
            }
            if let issue = account.issue { InfoCard(title: model.t("Не удалось обновить аккаунт", "Account refresh failed"), message: issue, warning: true) }
            if let deletionMessage, !brew.guestDeleted { InfoCard(title: model.t("Результат удаления", "Deletion result"), message: deletionMessage) }
            if let deleteIssue { InfoCard(title:model.t("Удаление аккаунта", "Account deletion"),message:deleteIssue,warning:true) }
            if account.authenticated {
                TeaButton(title: model.t("ОБНОВИТЬ", "REFRESH"), kind: .secondary, busy: account.loading) { Task { await account.refresh() } }
                TeaButton(title: model.t("ВЫЙТИ", "SIGN OUT"), kind: .destructive) { confirmLogout = true }
                    .accessibilityIdentifier("profile.logout")
                TeaButton(title:model.t("УДАЛИТЬ АККАУНТ", "DELETE ACCOUNT"),kind:.destructive,busy:deleting) { confirmDelete=true }
                    .accessibilityIdentifier("profile.delete")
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
                Text(model.t("Будут отозваны сеансы и VPN-доступ, удалены основные данные входа и подробный игровой прогресс, запрошена отмена продлений. Старые сетевые записи, часть учётных данных и резервные копии пока сохраняются без подтверждённого конечного срока. Отзыв Apple и синхронизация узлов выполняются в очереди. Действие необратимо; может потребоваться повторный вход.", "Sessions and VPN access will be revoked, primary login details and granular game progress erased, and renewal cancellation requested. Old network records, some accounting data and backups currently remain without a confirmed final deadline. Apple revocation and node reconciliation are queued. This cannot be undone; a recent sign-in may be required."))
            }
            .alert(model.t("Удалить гостевой аккаунт?", "Delete this guest account?"), isPresented: $confirmGuestDelete) {
                Button(model.t("Удалить гостя и прогресс", "Delete guest and progress"), role: .destructive) { Task { await deleteGuest() } }
                    .accessibilityIdentifier("profile.guest.confirm")
                Button(model.t("Отмена", "Cancel"), role: .cancel) {}.accessibilityIdentifier("profile.guest.cancel")
            } message: {
                Text(model.t("Гостевой VPN-доступ и подтверждённое бесплатное время будут отозваны, подробный игровой прогресс удалён. Исторические сетевые записи, часть учётных данных и резервные копии пока сохраняются без подтверждённого конечного срока. Это действие необратимо. Новый гость создаётся только по отдельному вашему действию.", "Guest VPN access and confirmed free time will be revoked, and granular game progress erased. Historical network records, some accounting data and backups currently remain without a confirmed final deadline. This cannot be undone. Creating a new guest requires a separate action from you."))
            }
    }
    private func deletionSummary(_ reply: BrewDeletionReply?) -> String {
        if let deadline = reply?.completionDeadline.flatMap(NativeAccountHTTPClient.date) {
            return model.t("Доступ отозван. Плановый срок обработки оставшегося удаления: ", "Access revoked. Scheduled remaining deletion deadline: ") + accountDate(ISO8601DateFormatter().string(from: deadline))
        }
        return model.t("Доступ отозван, основные данные входа и подробные игровые записи удалены. Старые сетевые записи, часть учётных данных и резервные копии пока остаются. Конечный срок полного удаления ещё не установлен. Поддержка по вопросам удаления: teavpn.cc/help.", "Access revoked; primary login details and granular game records erased. Old network records, some accounting data and backups remain. A final deadline for complete deletion has not yet been established. Deletion support: teavpn.cc/help.")
    }
    private func deleteGuest() async {
        deleteIssue = nil
        do {
            let reply = try await brew.deleteGuest()
            model.phoneVPN.disconnect(clearSession: true)
            deletionMessage = deletionSummary(reply)
        } catch { deleteIssue = error.localizedDescription }
    }
    private func deleteAccount() async {
        guard let token=model.routerAccount.credential?.token else { return }
        deleting=true; defer { deleting=false }
        do {
            let result = try await BrewHTTPClient.shared.deleteAccount(token: token)
            try? brew.rememberDeletion()
            account.logout(); model.phoneVPN.disconnect(clearSession:true)
            deletionMessage = deletionSummary(result)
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
