import SwiftUI

struct RouterScreen: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var account: RouterAccountModel
    @Environment(\.tea) private var c
    @Environment(\.scenePhase) private var scenePhase
    @State private var email = ""
    @State private var password = ""
    @State private var domain = ""
    @State private var formError = false
    @State private var confirmLogout = false
    @State private var loginTask: Task<Void, Never>?
    private var monitorKey: String { account.sessionID.uuidString + (scenePhase == .active ? ":active" : ":paused") }
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Роутер", "Router"), subtitle: model.t("Управляйте домашним VPN откуда угодно", "Control your home VPN from anywhere"))
            if let issue = account.issue { issueCard(issue) }
            if account.authenticated { controls } else { login }
        }
        .refreshable { await account.refresh() }
        .task(id: monitorKey) { if scenePhase == .active { await account.monitor() } }
        .onDisappear { password = ""; domain = ""; loginTask?.cancel(); loginTask = nil; account.cancelSignIn() }
        .onChange(of: account.authenticated) { _, value in if value { password = ""; email = "" } }
        .confirmationDialog(model.t("Выйти из управления роутерами?", "Sign out of router management?"), isPresented: $confirmLogout, titleVisibility: .visible) {
            Button(model.t("Выйти", "Sign out"), role: .destructive) { account.logout() }
            Button(model.t("Отмена", "Cancel"), role: .cancel) {}
        } message: {
            Text(model.t("VPN на роутере продолжит работать. Уже отправленная команда может завершиться после выхода.", "The router VPN will keep working. A command already sent may finish after sign-out."))
        }
    }
    private var login: some View {
        VStack(alignment: .leading, spacing: 18) {
            InfoCard(title: model.t("Ваш настоящий аккаунт TeaVPN", "Your real TeaVPN account"), message: model.t("Войдите с email и паролем аккаунта, к которому привязан роутер. Интернет должен работать и на телефоне, и на роутере.", "Use the email and password of the account linked to your router. Both the phone and router need internet access."))
            AuthField(title: "Email", placeholder: "you@example.com", value: $email)
            AuthField(title: model.t("Пароль", "Password"), placeholder: "••••••••", value: $password, secure: true)
            if formError {
                TeaText(model.t("Введите корректный email и пароль.", "Enter a valid email and password."), size: 13).foregroundStyle(c.danger)
            }
            TeaButton(title: model.t("Войти и показать роутеры", "Sign in and show routers"), busy: account.signingIn) {
                formError = !Validation.email(email) || password.isEmpty || password.count > 128
                guard !formError else { return }
                let enteredPassword = password; let enteredEmail = email
                password = ""
                loginTask = Task { await account.login(email: enteredEmail, password: enteredPassword) }
            }.accessibilityIdentifier("router.login")
            TeaText(model.t("Пароль передаётся по HTTPS на vpntea.store и не сохраняется. Вход хранится в защищённой Связке ключей iPhone.", "Your password is sent over HTTPS to vpntea.store and is never saved. The session is stored in the iPhone Keychain."), size: 12).foregroundStyle(c.muted)
        }
    }
    @ViewBuilder private var controls: some View {
        HStack(spacing: 12) {
            TeaText(account.credential?.email ?? "", size: 13).foregroundStyle(c.muted).lineLimit(2)
            Spacer(minLength: 0)
            Button(model.t("Выйти", "Sign out")) { confirmLogout = true }
                .font(.system(size: 13, weight: .semibold)).foregroundStyle(c.accentText).frame(minHeight: 44)
                .accessibilityIdentifier("router.logout")
        }
        if account.refreshing && account.routers.isEmpty {
            ProgressView(model.t("Загружаем роутеры…", "Loading routers…")).frame(maxWidth: .infinity).tint(c.accentText)
        } else if account.routers.isEmpty && !account.hasLoaded {
            InfoCard(title: model.t("Список роутеров ещё не получен", "Router list has not loaded"), message: model.t("Обновите состояние, чтобы запросить устройства аккаунта.", "Refresh the status to load your account’s devices."))
        } else if account.routers.isEmpty {
            InfoCard(title: model.t("Роутеров пока нет", "No routers yet"), message: model.t("К этому аккаунту ещё не привязан роутер. Обратитесь в поддержку TeaVPN для привязки устройства.", "No router is linked to this account. Contact TeaVPN support to link your device."))
        } else {
            if account.routers.count > 1 {
                VStack(spacing: 8) {
                    ForEach(account.routers) { router in
                        SelectionRow(title: router.name, subtitle: router.online ? model.t("В сети", "Online") : model.t("Не в сети", "Offline"), selected: account.selectedID == router.id, icon: "monitor") { account.select(router.id); domain = "" }
                            .disabled(account.busy || account.hasPendingCommand).accessibilityIdentifier("router.select." + router.id)
                    }
                }
            }
            if let router = account.selected { routerControls(router) }
        }
        TeaButton(title: model.t("Обновить состояние", "Refresh status"), kind: .secondary, busy: account.refreshing) { Task { await account.refresh() } }
            .disabled(account.busy).accessibilityIdentifier("router.refresh")
    }
    @ViewBuilder private func routerControls(_ router: AccountRouter) -> some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Image(systemName: "wifi.router.fill").font(.system(size: 28)).foregroundStyle(c.accentText).accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 5) {
                    TeaText(router.name, size: 18, weight: .semibold).foregroundStyle(c.text)
                    TeaText(router.model, size: 12).foregroundStyle(c.muted)
                }
                Spacer(minLength: 0)
                Circle().fill(router.online ? c.accent : c.muted).frame(width: 9, height: 9).accessibilityHidden(true)
            }
            TeaText(router.online ? model.t("Роутер в сети", "Router online") : model.t("Роутер не в сети · показано последнее состояние", "Router offline · last known state"), size: 13).foregroundStyle(router.online ? c.accentText : c.warning)
            if let stamp = router.observedAt {
                TeaText(model.t("Обновлено: ", "Updated: ") + displayDate(stamp), size: 11).foregroundStyle(c.muted)
            }
            if let country = router.country {
                TeaText(model.t("Страна: ", "Country: ") + (router.countries.first { $0.id == country }?.name ?? country.uppercased()), size: 13).foregroundStyle(c.muted)
            }
        }.padding(16).frame(maxWidth: .infinity, alignment: .leading).background(c.surface, in: RoundedRectangle(cornerRadius: 18))
        if !router.managementAvailable {
            InfoCard(title: model.t("Удалённое управление недоступно", "Remote control unavailable"), message: model.t("Для управления нужно подключить роутер к сервису TeaVPN. Обратитесь в поддержку.", "The router must be enrolled in TeaVPN remote management. Contact support."), warning: true)
        }
        if router.observedAt != nil {
            PreferenceToggle(title: model.t("VPN на роутере", "Router VPN"), subtitle: vpnSubtitle(router), isOn: Binding(get: { router.enabled }, set: { value in account.submit(value ? .vpnEnable : .vpnDisable) }))
                .disabled(!account.canMutate).accessibilityIdentifier("router.vpn")
        } else {
            InfoCard(title: model.t("Ещё нет данных от роутера", "No router state received yet"), message: model.t("Статус VPN и настройки появятся после подключения роутера к сервису.", "VPN status and settings will appear after the router connects to the service."))
        }
        VStack(alignment: .leading, spacing: 12) {
            TeaText(model.t("Страна VPN роутера", "Router VPN country"), size: 18, weight: .semibold).foregroundStyle(c.text)
            Picker(model.t("Страна VPN роутера", "Router VPN country"), selection: Binding(get: { router.country ?? "" }, set: { value in account.submit(.setCountry, country: value) })) {
                if router.country == nil || !account.availableCountries.contains(where: { $0.id == router.country }) {
                    Text(model.t("Выберите страну", "Choose a country")).tag(router.country ?? "")
                }
                ForEach(account.availableCountries, id: \.id) { country in Text(country.name).tag(country.id) }
            }.pickerStyle(.menu).disabled(!account.canSelectCountry).accessibilityIdentifier("router.country")
            TeaText(router.canSetCountry == true
                    ? model.t("Выбор применяется к роутеру после подтверждения команды. VPN останется включённым или выключенным как сейчас.", "The router country changes after command confirmation. Its VPN stays on or off as it is now.")
                    : model.t("Удалённая смена страны недоступна для этой версии роутера. Обновите состояние или обратитесь в поддержку.", "Remote country selection is unavailable for this router version. Refresh its status or contact support."), size: 12).foregroundStyle(c.muted)
        }.padding(16).frame(maxWidth: .infinity, alignment: .leading).background(c.surface, in: RoundedRectangle(cornerRadius: 18))
        if let command = account.lastCommand { commandCard(command) }
        if account.hasPendingCommand && !account.busy {
            TeaButton(title: model.t("Проверить отправленную команду", "Check pending command"), kind: .secondary) { account.resumePending() }
                .accessibilityIdentifier("router.command.resume")
            if account.lastCommand?.state == .unknown {
                TeaButton(title: model.t("Сверить состояние и продолжить", "Reconcile status and continue"), kind: .secondary) { Task { await account.reconcileUnknown() } }
                    .accessibilityIdentifier("router.command.reconcile")
            }
        }
        VStack(alignment: .leading, spacing: 16) {
            TeaText(model.t("Сайты без VPN", "Sites without VPN"), size: 18, weight: .semibold).foregroundStyle(c.text).accessibilityAddTraits(.isHeader)
            TeaText(model.t("Эти домены и их поддомены будут открываться напрямую через провайдера. VPN для остальных сайтов останется включён. Правило действует на устройства, подключённые к этому роутеру.", "These domains and their subdomains connect directly through your provider. Other sites keep using VPN. Rules apply to devices connected to this router."), size: 13).foregroundStyle(c.muted)
            HStack(spacing: 10) {
                TextField("example.com", text: $domain).textInputAutocapitalization(.never).autocorrectionDisabled()
                    .keyboardType(.URL).textContentType(.URL).foregroundStyle(c.text).tint(c.accentText)
                    .accessibilityLabel(model.t("Домен сайта", "Site domain")).accessibilityIdentifier("router.domain")
                    .padding(14).background(c.elevated, in: RoundedRectangle(cornerRadius: 12))
            }
            TeaText(model.t("Только домен: example.com, без https:// и пути. Можно вводить кириллические домены.", "Use a domain only: example.com, without https:// or a path. International domains are supported."), size: 11).foregroundStyle(c.muted)
            TeaButton(title: model.t("Добавить исключение", "Add exclusion"), kind: .secondary, busy: account.busy) {
                account.submit(.bypassAdd, domain: domain)
                if (try? RouterDomain.normalize(domain)) != nil { domain = "" }
            }.disabled(!account.canMutate || domain.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty).accessibilityIdentifier("router.domain.add")
            if router.bypassDomains.isEmpty {
                TeaText(router.observedAt == nil ? model.t("Список появится после подключения роутера", "The list will appear after the router connects") : model.t("Исключений пока нет", "No exclusions yet"), size: 13).foregroundStyle(c.muted)
            }
            ForEach(router.bypassDomains, id: \.self) { item in
                HStack(spacing: 12) {
                    TeaText(item, size: 14).foregroundStyle(c.text).textSelection(.enabled)
                    Spacer(minLength: 0)
                    Button { account.submit(.bypassRemove, domain: item) } label: {
                        Image(systemName: "trash").foregroundStyle(c.danger).frame(width: 44, height: 44)
                    }.disabled(!account.canMutate).accessibilityLabel(model.t("Убрать исключение ", "Remove exclusion ") + item)
                }
            }
        }.padding(16).frame(maxWidth: .infinity, alignment: .leading).background(c.surface, in: RoundedRectangle(cornerRadius: 18))
        TeaText(model.t("Эти настройки управляют роутером. Они не включают VPN на самом iPhone при использовании мобильного интернета.", "These settings control the router. They do not enable a VPN on the iPhone when using mobile data."), size: 12).foregroundStyle(c.muted)
    }
    private func vpnSubtitle(_ router: AccountRouter) -> String {
        if account.busy { return model.t("Ожидаем подтверждение от роутера…", "Waiting for router confirmation…") }
        if !router.online { return model.t("Последнее известное состояние; изменения недоступны", "Last known state; changes unavailable") }
        if router.enabled && router.connected { return model.t("Подключён · для устройств в домашней сети", "Connected · for devices on your home network") }
        if router.enabled { return model.t("Включён, соединение ещё не подтверждено", "Enabled, connection not confirmed yet") }
        return model.t("Выключен · интернет через провайдера", "Off · internet through your provider")
    }
    private func commandCard(_ command: RouterCommand) -> some View {
        let state = account.commandUnconfirmed ? RouterCommandState.unknown : command.state
        let title: String
        let message: String
        switch state {
        case .pending:
            title = model.t("Команда отправлена", "Command sent")
            message = model.t("Ждём выполнения. Пока команда ожидает подтверждения, новые изменения недоступны.", "Waiting for execution. New changes stay locked until the command is resolved.")
        case .succeeded:
            title = model.t("Команда выполнена", "Command completed")
            message = model.t("Ниже показано состояние, полученное от сервера.", "The status shown is the state reported by the server.")
        case .failed:
            title = model.t("Команда не выполнена", "Command failed")
            message = model.t("Обновите состояние. Если ошибка повторяется, обратитесь в поддержку.", "Refresh the status. Contact support if the issue continues.")
        case .unknown:
            title = model.t("Результат пока не подтверждён", "Outcome is unconfirmed")
            message = model.t("Роутер мог получить команду. Новые изменения заблокированы до проверки команды и свежего состояния.", "The router may have received the command. New changes stay locked until its receipt and current state are reconciled.")
        }
        return InfoCard(title: title, message: message, warning: state == .failed || state == .unknown)
            .accessibilityIdentifier("router.command")
    }
    private func issueCard(_ issue: RouterIssue) -> some View {
        let message: String
        switch issue {
        case .invalidDomain: message = model.t("Введите домен, например example.com. Ссылки, IP-адреса и пути не подходят.", "Enter a domain such as example.com. URLs, IP addresses and paths are not supported.")
        case .invalidCountry: message = model.t("Выберите доступную страну из списка роутера. Обновите состояние, если список изменился.", "Choose an available country from the router list. Refresh its status if the list changed.")
        case .invalidCredentials: message = model.t("Не удалось войти. Проверьте email и пароль.", "Sign-in failed. Check your email and password.")
        case .unauthenticated: message = model.t("Сеанс завершён. Войдите снова.", "Your session expired. Sign in again.")
        case .forbidden: message = model.t("У аккаунта нет доступа к этому действию. Проверьте подписку или обратитесь в поддержку.", "This account cannot perform the action. Check your subscription or contact support.")
        case .offline: message = model.t("Роутер не в сети. Проверьте его питание и интернет.", "The router is offline. Check its power and internet.")
        case .conflict: message = model.t("Команда пока недоступна. Обновите состояние роутера.", "The action is currently unavailable. Refresh the router status.")
        case .storage: message = model.t("Не удалось открыть защищённое хранилище входа. Разблокируйте iPhone и попробуйте снова.", "Secure session storage is unavailable. Unlock your iPhone and try again.")
        case .uncertain: message = model.t("Не удалось подтвердить результат команды. Проверьте отправленную команду; повторной новой команды не будет.", "The command outcome is unconfirmed. Check the pending command; a new command will not be submitted.")
        case .network: message = model.t("Не удалось связаться с TeaVPN. Проверьте интернет и обновите состояние.", "Cannot reach TeaVPN. Check your internet and refresh the status.")
        case .rateLimited: message = model.t("Слишком много запросов. Подождите немного и проверьте отправленную команду.", "Too many requests. Wait briefly, then check the pending command.")
        case .notFound, .unavailable, .invalidResponse: message = model.t("Сервис управления временно недоступен. Попробуйте обновить состояние позже.", "The management service is temporarily unavailable. Try refreshing later.")
        }
        return InfoCard(title: model.t("Проверьте подключение", "Check the connection"), message: message, warning: true)
    }
    private func displayDate(_ value: String) -> String {
        let parser = ISO8601DateFormatter()
        parser.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        let date = parser.date(from: value) ?? ISO8601DateFormatter().date(from: value)
        guard let date else { return model.t("время неизвестно", "time unavailable") }
        return date.formatted(date: .abbreviated, time: .shortened)
    }
}
