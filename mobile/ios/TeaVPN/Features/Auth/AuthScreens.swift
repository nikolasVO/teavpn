import SwiftUI

struct WelcomeScreen: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    var body: some View {
        ScreenBody {
            VStack(spacing: 24) {
                ZStack {
                    RoundedRectangle(cornerRadius: 30).fill(c.surface).frame(height: 260)
                    Circle().fill(c.elevated).frame(width: 180, height: 180)
                    Text("T").font(.system(size: 80, weight: .bold)).foregroundStyle(c.onAccent)
                        .frame(width: 138, height: 138).background(c.accent, in: Circle())
                }.padding(.top, 18).accessibilityHidden(true)
                PageHeading(title: model.t("Интернет без границ", "Internet without borders"),
                    subtitle: model.t("TEA VPN для iPhone. Простой интерфейс без сложных настроек.", "TEA VPN for iPhone. A simple interface without complicated settings."))
                InfoCard(title: model.t("Демонстрационная версия", "Demo version"),
                    message: model.t("Можно посмотреть все экраны. VPN на iPhone и демонстрационный вход пока не подключены — трафик не защищён. Управление роутером доступно отдельно.", "Explore all screens. iPhone VPN and demo sign-in are not connected yet — traffic is not protected. Router management is available separately."), warning: true)
                TeaButton(title: model.t("Управлять роутером", "Manage my router"), kind: .secondary) { model.navigate(.router) }
                    .accessibilityIdentifier("welcome.router")
                TeaButton(title: model.t("Создать аккаунт", "Create an account")) { model.navigate(.registration) }
                TeaButton(title: model.t("Уже есть аккаунт? Войти", "Already have an account? Sign in"), kind: .secondary) { model.navigate(.login) }
                Button { model.enterDemo() } label: {
                    TeaText(model.t("Посмотреть демоверсию", "Explore the demo"), size: 14, weight: .semibold)
                        .foregroundStyle(c.accentText).frame(maxWidth: .infinity, minHeight: 44)
                }.accessibilityIdentifier("welcome.demo")
            }
        }
    }
}

struct AuthScreen: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    @Environment(\.openURL) private var openURL
    let registering: Bool
    @State private var email = ""
    @State private var password = ""
    @State private var confirmation = ""
    @State private var error: String?
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t(registering ? "Создать аккаунт" : "С возвращением", registering ? "Create an account" : "Welcome back"),
                        subtitle: model.t("Один аккаунт для всех устройств", "One account for all your devices"))
            VStack(spacing: 12) {
                SocialButton(provider: .apple) { Task { await model.signIn(.apple) } }
                SocialButton(provider: .telegram) { Task { await model.signIn(.telegram) } }
                SocialButton(provider: .google) { Task { await model.signIn(.google) } }
            }
            HStack(spacing: 12) {
                Rectangle().fill(c.border).frame(height: 1)
                TeaText(model.t("или через email", "or with email"), size: 12).foregroundStyle(c.muted).layoutPriority(1)
                Rectangle().fill(c.border).frame(height: 1)
            }
            VStack(spacing: 14) {
                AuthField(title: "Email", placeholder: "you@example.com", value: $email)
                AuthField(title: model.t("Пароль", "Password"), placeholder: model.t("Не менее 8 символов", "At least 8 characters"), value: $password, secure: true)
                if registering {
                    AuthField(title: model.t("Повторите пароль", "Repeat password"), placeholder: "••••••••", value: $confirmation, secure: true)
                } else {
                    Button { model.navigate(.passwordReset) } label: {
                        TeaText(model.t("Забыли пароль?", "Forgot password?"), size: 13).foregroundStyle(c.accentText)
                            .frame(maxWidth: .infinity, minHeight: 44, alignment: .trailing)
                    }
                }
                if let error { TeaText(error, size: 12).foregroundStyle(c.danger).frame(maxWidth: .infinity, alignment: .leading) }
            }
            TeaButton(title: model.t(registering ? "Создать аккаунт" : "Войти", registering ? "Create account" : "Sign in")) { submit() }
                .accessibilityIdentifier("auth.submit")
            TeaText(model.t("Вход пока не подключён. Не вводите реальные пароли в демоверсию.", "Sign-in is not connected. Do not enter real passwords in this demo."), size: 12)
                .foregroundStyle(c.warning).multilineTextAlignment(.center).frame(maxWidth: .infinity)
            VStack(spacing: 4) {
                TeaText(model.t("Продолжая, вы принимаете", "By continuing, you accept"), size: 11.5).foregroundStyle(c.muted)
                HStack(spacing: 8) {
                    Button(model.t("условия", "terms")) { model.open(Validation.httpsURL(model.configuration.termsURL), using: openURL, feature: model.t("Условия использования", "Terms of use")) }
                    TeaText(model.t("и", "and"), size: 11.5).foregroundStyle(c.muted)
                    Button(model.t("политику конфиденциальности", "privacy policy")) { model.open(Validation.httpsURL(model.configuration.privacyURL), using: openURL, feature: model.t("Политика конфиденциальности", "Privacy policy")) }
                }.font(.system(size: 11.5)).tint(c.muted)
            }.frame(maxWidth: .infinity)
            Button { model.navigate(registering ? .login : .registration) } label: {
                TeaText(model.t(registering ? "Уже есть аккаунт? Войти" : "Нет аккаунта? Зарегистрироваться", registering ? "Already have an account? Sign in" : "No account? Register"), size: 13, weight: .semibold)
                    .foregroundStyle(c.accentText).frame(maxWidth: .infinity, minHeight: 44)
            }
            TeaButton(title: model.t("Посмотреть демоверсию", "Explore the demo"), kind: .secondary) { model.enterDemo() }
        }.onDisappear { password = ""; confirmation = "" }
    }
    private func submit() {
        let issue = Validation.form(email: email, password: password, confirmation: registering ? confirmation : nil)
        guard issue == nil else {
            switch issue {
            case .email: error = model.t("Введите корректный email.", "Enter a valid email.")
            case .password: error = model.t("Пароль: от 8 до 128 символов.", "Password: 8 to 128 characters.")
            case .passwordMismatch: error = model.t("Пароли не совпадают.", "Passwords do not match.")
            case nil: break
            }
            return
        }
        password = ""; confirmation = ""; error = nil
        // Never send or persist password values in the placeholder implementation.
        Task { await model.signIn(.email) }
    }
}

struct SocialButton: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    let provider: IdentityProvider
    let action: () -> Void
    var body: some View {
        Button(action: action) {
            HStack(spacing: 12) {
                if provider == .apple {
                    Image(systemName: "apple.logo").font(.system(size: 24)).frame(width: 24, height: 24).accessibilityHidden(true)
                } else { AssetIcon(name: provider == .google ? "brand_google" : "brand_telegram") }
                TeaText(model.t("Продолжить с ", "Continue with ") + provider.rawValue.capitalized, size: 15, weight: .semibold)
                    .multilineTextAlignment(.center).frame(maxWidth: .infinity)
                Color.clear.frame(width: 24, height: 24)
            }.padding(.horizontal, 16).padding(.vertical, 8).frame(minHeight: 56)
                .foregroundStyle(c.text).background(c.surface, in: RoundedRectangle(cornerRadius: 16))
                .overlay(RoundedRectangle(cornerRadius: 16).strokeBorder(c.border, lineWidth: 1))
        }.buttonStyle(.plain).accessibilityIdentifier("auth." + provider.rawValue)
    }
}
struct AuthField: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    let title: String
    let placeholder: String
    @Binding var value: String
    var secure = false
    @State private var visible = false
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            TeaText(title, size: 13).foregroundStyle(c.muted)
            HStack(spacing: 8) {
                Group {
                    if secure && !visible { SecureField(placeholder, text: $value).textContentType(.password) }
                    else { TextField(placeholder, text: $value).keyboardType(secure ? .default : .emailAddress).textContentType(secure ? .password : .emailAddress) }
                }.font(.system(size: 15)).foregroundStyle(c.text).tint(c.accentText)
                    .textInputAutocapitalization(.never).autocorrectionDisabled()
                    .accessibilityLabel(title).accessibilityIdentifier("field." + title)
                if secure {
                    Button { visible.toggle() } label: { AssetIcon(name: "eye", tint: c.muted).frame(width: 44, height: 44) }
                        .accessibilityLabel(model.t(visible ? "Скрыть пароль" : "Показать пароль", visible ? "Hide password" : "Show password"))
                }
            }.padding(.leading, 16).padding(.trailing, secure ? 4 : 16).frame(minHeight: 52)
                .background(c.surface, in: RoundedRectangle(cornerRadius: 14))
        }
    }
}
struct PasswordResetScreen: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    @State private var email = ""
    @State private var invalid = false
    var body: some View {
        ScreenBody {
            PageHeading(title: model.t("Сбросить пароль", "Reset password"), subtitle: model.t("Восстановление доступа по email", "Recover access with your email"))
            AuthField(title: "Email", placeholder: "you@example.com", value: $email)
            if invalid { TeaText(model.t("Введите корректный email.", "Enter a valid email."), size: 13).foregroundStyle(c.danger) }
            TeaButton(title: model.t("Отправить ссылку", "Send reset link")) {
                invalid = !Validation.email(email)
                guard !invalid else { return }
                let requestedEmail = Validation.normalizedEmail(email)
                email = ""
                Task { await model.resetPassword(email: requestedEmail) }
            }
            InfoCard(title: model.t("Пока заглушка", "Placeholder"), message: model.t("Письма не отправляются. Восстановление подключим вместе с API аккаунта.", "No emails are sent. Recovery will be connected with the account API."))
        }
    }
}
