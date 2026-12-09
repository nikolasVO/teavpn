import SwiftUI
#if os(iOS)
import AuthenticationServices
#endif

struct NativeAccountLoginScreen: View {
    var linkApple=false
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var account: NativeAccountModel
    @EnvironmentObject private var brew: BrewModel
    @Environment(\.tea) private var c
    @Environment(\.openURL) private var openURL
    @State private var email = ""
    @State private var password = ""
    @State private var code = ""
    @State private var usePassword = false
    @State private var showEmail = false
    @State private var submitted = false
    @State private var loginTask: Task<Void,Never>?
    @State private var providers: BrewProviders?
    @State private var apple: BrewAuthChallenge?
    @State private var emailChallenge: BrewAuthChallenge?
    @State private var appleVerifier = ""
    @State private var emailVerifier = ""
    @State private var issue: String?
    @State private var requestingCode = false
    private let api = BrewHTTPClient.shared
    var body: some View {
        ScreenBody {
            PageHeading(title:model.t("Аккаунт", "Account"),subtitle:linkApple ? model.t("Привязать Apple ID", "Link Apple ID") : model.t("Ваша подписка и заварка_", "Your subscription and brew_"))
            TeaText(model.t("Войдите в аккаунт, к которому привязана ваша подписка TeaVPN. Аккаунт также сохранит заварку на других устройствах.", "Sign in to the account that owns your TeaVPN subscription. Your account also keeps your brew across devices."),size:13).foregroundStyle(c.muted)
            VStack(spacing:12) {
            #if os(iOS)
            SignInWithAppleButton(.continue) { request in
                request.requestedScopes = [.email, .fullName]
                request.nonce = apple?.nonce
                request.state = apple?.requestId
            } onCompletion: { result in
                switch result {
                case .success(let authorization):
                    guard let credential = authorization.credential as? ASAuthorizationAppleIDCredential,
                          let pending = apple, credential.state == pending.requestId,
                          let raw = credential.identityToken, let token = String(data:raw,encoding:.utf8),
                          let rawCode = credential.authorizationCode, let authorizationCode = String(data:rawCode,encoding:.utf8) else {
                        issue = model.t("Не удалось подтвердить Apple ID", "Could not verify Apple ID"); return
                    }
                    submitted = true
                    loginTask = Task {
                        await account.completeBrewLogin(path:linkApple ? "/auth/apple/link/complete" : "/auth/apple/complete", body:["request_id":pending.requestId,
                            "code_verifier":appleVerifier, "identity_token":token, "authorization_code":authorizationCode],linking:linkApple,appleUserID:credential.user)
                        apple = nil
                        await prepareApple()
                    }
                case .failure(let error):
                    if (error as? ASAuthorizationError)?.code != .canceled { issue = model.t("Вход через Apple не завершён", "Apple sign-in was not completed") }
                }
            }.signInWithAppleButtonStyle(.white).frame(maxWidth:.infinity).frame(height:56).clipShape(RoundedRectangle(cornerRadius:16))
                .disabled(apple == nil || account.signingIn).accessibilityIdentifier("account.apple")
            #endif
            if !linkApple {
                AccountMethodButton(title:model.t("Продолжить с Telegram", "Continue with Telegram"),icon:"paperplane.fill",busy:account.waitingForTelegram && account.loginProvider == .telegram) {
                    submitted = true; loginTask=Task { await account.startTelegram() }
                }.disabled(account.signingIn || providers?.telegram.enabled == false).accessibilityIdentifier("account.telegram")
                AccountMethodButton(title:model.t("Продолжить с почтой", "Continue with email"),icon:"envelope.fill") {
                    showEmail.toggle()
                }.disabled(account.signingIn).accessibilityIdentifier("account.email")
            }
            }
            if providers?.apple.enabled == false {
                TeaText(model.t("Вход через Apple временно недоступен.", "Sign in with Apple is temporarily unavailable."),size:12).foregroundStyle(c.muted)
            }
            if !linkApple {
            if let confirmation = account.telegramCode {
                InfoCard(title:model.t("Подтвердите вход в Telegram", "Confirm sign-in in Telegram"),message:model.t("Сравните код с кодом в Telegram и подтвердите запрос, затем вернитесь в TeaVPN.", "Compare this code with the one in Telegram, approve the request, then return to TeaVPN."))
                TeaText(model.t("Код: ", "Code: ")+confirmation,size:16).foregroundStyle(c.accentText)
                if let url = account.telegramURL { TeaButton(title:model.t("ОТКРЫТЬ TELEGRAM", "OPEN TELEGRAM"),kind:.secondary) { model.open(url,using:openURL,feature:"Telegram") } }
                TeaButton(title:model.t("ОТМЕНИТЬ ВХОД", "CANCEL SIGN-IN"),kind:.secondary) { account.cancelTelegram() }
            }
            if showEmail {
            VStack(alignment:.leading,spacing:14) {
            TeaText(model.t("Вход по почте", "Email sign-in"),size:17).foregroundStyle(c.text)
            AuthField(title:"Email",placeholder:"you@example.com",value:$email)
                .disabled(emailChallenge != nil)
            if usePassword {
                AuthField(title:model.t("Пароль", "Password"),placeholder:"••••••••",value:$password,secure:true)
                TeaButton(title:model.t("ВОЙТИ", "SIGN IN"),busy:account.signingIn) {
                    guard Validation.email(email), !password.isEmpty, password.count <= 128 else { issue=model.t("Проверьте email и пароль", "Check email and password"); return }
                    submitted = true; let value=password; password=""
                    loginTask=Task { await account.login(email:email,password:value) }
                }.accessibilityIdentifier("account.login")
            } else if let pending = emailChallenge {
                AuthField(title:model.t("Код из письма", "Code from email"),placeholder:"000000",value:$code)
                TeaButton(title:model.t("ПОДТВЕРДИТЬ EMAIL", "VERIFY EMAIL"),busy:account.signingIn) {
                    guard code.range(of:"^[0-9]{6}$",options:.regularExpression) != nil else { return }
                    submitted = true; let value = code; code=""
                    loginTask=Task { await account.completeBrewLogin(path:"/auth/email/complete",body:["request_id":pending.requestId,"code_verifier":emailVerifier,"code":value]) }
                }.accessibilityIdentifier("account.email.verify")
                Button(model.t("Другой email / отправить заново", "Change email / resend")) { emailChallenge=nil; code="" }
            } else {
                TeaButton(title:model.t("ПОЛУЧИТЬ КОД НА ПОЧТУ", "EMAIL ME A CODE"),busy:requestingCode) {
                    guard Validation.email(email) else { issue=model.t("Проверьте email", "Check email"); return }
                    loginTask=Task { await requestEmailCode() }
                }.disabled(providers?.emailOtp.enabled != true || account.signingIn).accessibilityIdentifier("account.email.code")
                if providers?.emailOtp.enabled == false { TeaText(model.t("Вход по коду временно недоступен. Можно войти с паролем.", "Email codes are temporarily unavailable. You can sign in with a password."),size:12).foregroundStyle(c.muted) }
            }
            Button(usePassword ? model.t("Войти по коду из письма", "Use an email code") : model.t("У меня есть пароль", "I have a password")) { usePassword.toggle(); emailChallenge=nil; password=""; code="" }
                .disabled(account.signingIn)
            }.padding(16).terminalBorder(dashed:false)
            }
            TeaButton(title:model.t("ПРОДОЛЖИТЬ БЕЗ ВХОДА", "CONTINUE WITHOUT SIGNING IN"),kind:.secondary) { model.selectTab(.brew) }
            }
            DisclosureGroup(model.t("Какие данные использует TeaVPN", "How TeaVPN uses your data")) {
                TeaText(model.t("Для входа используются подтверждённый идентификатор Apple или Telegram либо email, сведения об устройстве и сессии. Для VPN — подписка или баланс времени и счётчики использования. Пароли и одноразовые коды на телефоне не сохраняются.", "Sign-in uses your verified Apple or Telegram identifier or email, device and session details. VPN uses your subscription or time balance and usage counters. Passwords and one-time codes are never stored on your phone."),size:11).foregroundStyle(c.muted).padding(.top,8)
            }.font(.system(size:12)).foregroundStyle(c.muted)
            HStack {
                Button(model.t("Конфиденциальность", "Privacy")) { model.open(Validation.httpsURL(model.configuration.privacyURL),using:openURL,feature:"Privacy") }
                Spacer()
                Button(model.t("Условия", "Terms")) { model.open(Validation.httpsURL(model.configuration.termsURL),using:openURL,feature:"Terms") }
            }.font(.footnote)
            if let message = issue ?? account.issue { InfoCard(title:model.t("Вход не завершён", "Sign-in incomplete"),message:message,warning:true) }

        }
        .onChange(of:account.snapshot?.user.id) { _, value in
            if submitted && value != nil { password=""; email=""; code=""; model.goBack() }
        }
        .onChange(of:account.telegramURL) { _, url in if let url { model.open(url,using:openURL,feature:"Telegram") } }
        .onChange(of:account.signingIn) { _, busy in if linkApple && submitted && !busy && account.issue == nil { model.goBack() } }
        .task {
            guard !ProcessInfo.processInfo.arguments.contains("-ui-testing") else { return }
            do { providers = try await api.request("/auth/providers"); await prepareApple() }
            catch { issue=error.localizedDescription }
        }
        .onDisappear {
            password=""; code=""
            if !account.authenticated { loginTask?.cancel(); account.cancelTelegram() }
        }
    }
    private func prepareApple() async {
        guard providers?.apple.enabled == true else { return }
        do {
            appleVerifier = try NativeAccountPKCE.verifier()
            var body = BrewHTTPClient.device(account.installationIdentifier)
            body["code_challenge"] = try NativeAccountPKCE.challenge(appleVerifier)
            apple = try await api.request(linkApple ? "/auth/apple/link/start" : "/auth/apple/start",token:linkApple ? model.routerAccount.credential?.token : nil,method:"POST",body:body)
        } catch { issue=error.localizedDescription }
    }
    private func requestEmailCode() async {
        requestingCode=true; defer { requestingCode=false }
        do {
            emailVerifier = try NativeAccountPKCE.verifier()
            var body = BrewHTTPClient.device(account.installationIdentifier)
            body["email"] = Validation.normalizedEmail(email)
            body["code_challenge"] = try NativeAccountPKCE.challenge(emailVerifier)
            emailChallenge = try await api.request("/auth/email/start",method:"POST",body:body)
            issue=nil
        } catch { issue=error.localizedDescription }
    }
}

private struct AccountMethodButton:View {
    let title:String
    let icon:String
    var busy=false
    var action:()->Void
    @Environment(\.isEnabled) private var enabled
    var body:some View {
        Button(action:action) {
            HStack(spacing:9) {
                if busy { ProgressView().tint(.black) } else { Image(systemName:icon).font(.system(size:19)) }
                Text(title).font(.system(size:17,weight:.medium))
            }.frame(maxWidth:.infinity).frame(height:56).foregroundStyle(.black)
                .background(.white,in:RoundedRectangle(cornerRadius:16)).opacity(enabled ? 1 : 0.45)
        }.buttonStyle(.plain).disabled(busy)
    }
}
