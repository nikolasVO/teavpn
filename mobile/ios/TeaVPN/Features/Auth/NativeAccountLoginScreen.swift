import SwiftUI

struct NativeAccountLoginScreen: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var account: NativeAccountModel
    @Environment(\.tea) private var c
    @Environment(\.openURL) private var openURL
    @State private var email = ""
    @State private var password = ""
    @State private var invalid = false
    @State private var submitted = false
    @State private var loginTask: Task<Void,Never>?
    var body: some View {
        ScreenBody {
            PageHeading(title:model.t("Аккаунт", "Account"),subtitle:model.t("Вход в TeaVPN", "Sign in to TeaVPN"))
            InfoCard(title: model.t("Данные аккаунта", "Account data"), message: model.t("Для входа и выдачи VPN-доступа TeaVPN обрабатывает идентификатор аккаунта, сведения о подписке, устройстве и выбранной стране. Пароль не сохраняется. Приложение предназначено для существующих аккаунтов.", "To sign you in and authorize VPN access, TeaVPN processes your account identifier, subscription, device and selected country. Your password is never saved. The app is for existing accounts."))
            HStack {
                Button(model.t("Конфиденциальность", "Privacy")) { model.open(Validation.httpsURL(model.configuration.privacyURL), using: openURL, feature: "Privacy") }
                Spacer()
                Button(model.t("Условия", "Terms")) { model.open(Validation.httpsURL(model.configuration.termsURL), using: openURL, feature: "Terms") }
            }.font(.footnote)
            #if DEBUG && !APP_STORE_PREVIEW
            TeaButton(title:model.t("ВОЙТИ ЧЕРЕЗ TELEGRAM", "CONTINUE WITH TELEGRAM"),kind:.secondary,busy:account.waitingForTelegram && account.loginProvider == .telegram) {
                submitted = true
                loginTask=Task { await account.startTelegram() }
            }.disabled(account.signingIn).accessibilityIdentifier("account.telegram")
            TeaButton(title:model.t("ВОЙТИ ЧЕРЕЗ GOOGLE", "CONTINUE WITH GOOGLE"),kind:.secondary,busy:account.waitingForTelegram && account.loginProvider == .google) {
                submitted = true
                loginTask=Task { await account.startGoogle() }
            }.disabled(!account.googleAvailable || account.signingIn).accessibilityIdentifier("account.google")
            if !account.googleAvailable {
                TeaText(account.providersLoaded ? model.t("Google пока недоступен", "Google is not available yet") : model.t("Проверяем способы входа…", "Checking sign-in methods…"),size:12).foregroundStyle(c.muted)
            }
            if let code = account.telegramCode {
                InfoCard(title:account.loginProvider == .google ? model.t("Подтвердите Google в браузере", "Confirm Google in your browser") : model.t("Подтвердите вход в Telegram", "Confirm sign-in in Telegram"),message:model.t("Введите код на странице входа, затем вернитесь в приложение.", "Enter this code on the sign-in page, then return to the app."))
                TeaText(model.t("Код подтверждения: ", "Confirmation code: ")+code,size:14).foregroundStyle(c.accentText)
                if let url = account.telegramURL { TeaButton(title:model.t("ОТКРЫТЬ СТРАНИЦУ ВХОДА", "OPEN SIGN-IN PAGE"),kind:.secondary) { model.open(url,using:openURL,feature:account.loginProvider.rawValue) } }
                TeaButton(title:model.t("ОТМЕНИТЬ ВХОД", "CANCEL SIGN-IN"),kind:.secondary) { account.cancelTelegram() }
            }
            #endif
            AuthField(title:"Email",placeholder:"you@example.com",value:$email)
            AuthField(title:model.t("Пароль", "Password"),placeholder:"••••••••",value:$password,secure:true)
            if invalid { TeaText(model.t("Проверьте email и пароль", "Check email and password"),size:12).foregroundStyle(c.danger) }
            if let issue = account.issue { InfoCard(title:model.t("Вход не завершён", "Sign-in incomplete"),message:issue,warning:true) }
            TeaButton(title:model.t("ВОЙТИ", "SIGN IN"),busy:account.signingIn) {
                invalid = !Validation.email(email) || password.isEmpty || password.count > 128
                guard !invalid else { return }
                submitted = true
                let enteredEmail=email, enteredPassword=password
                password=""
                loginTask=Task { await account.login(email:enteredEmail,password:enteredPassword) }
            }.accessibilityIdentifier("account.login")
            TeaText(model.t("Войдите в существующий аккаунт. Сеанс хранится в Связке ключей iPhone; пароль не сохраняется.", "Use your existing account. Your session is stored in iPhone Keychain; your password is not saved."),size:12).foregroundStyle(c.muted)
        }
        .onChange(of:account.snapshot?.user.id) { _, value in if submitted && value != nil { password=""; email=""; model.goBack() } }
        .onChange(of:account.telegramURL) { _, url in if let url, account.loginProvider == .telegram { model.open(url,using:openURL,feature:"Telegram") } }
        .task {
            if model.configuration.channel == .development && !ProcessInfo.processInfo.arguments.contains("-ui-testing") { await account.refreshProviders() }
        }
        .onDisappear {
            password = ""
            if !account.authenticated { loginTask?.cancel(); account.cancelTelegram() }
        }
    }
}
