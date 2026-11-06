import SwiftUI

struct TeaRootView: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.colorScheme) private var colorScheme
    var body: some View {
        let palette = colorScheme == .dark ? TeaPalette.dark : TeaPalette.light
        NavigationStack(path: $model.path) {
            TeaScaffold {
                if model.inDemo { tabContent } else { WelcomeScreen() }
            }
            .navigationDestination(for: AppRoute.self) { route in
                TeaScaffold { destination(route) }
            }
        }
        .environmentObject(model.routerAccount)
        .environment(\.tea, palette)
        .environment(\.locale, Locale(identifier: model.language.resolved() == .ru ? "ru_RU" : "en_US"))
        .tint(palette.accentText)
        .alert(item: $model.notice) { notice in
            Alert(title: Text(notice.title), message: Text(notice.message), dismissButton: .default(Text(model.t("Понятно", "Got it"))))
        }
    }
    @ViewBuilder private var tabContent: some View {
        switch model.tab {
        case .home: HomeScreen()
        case .servers: ServersScreen()
        case .subscription: SubscriptionScreen()
        case .profile: ProfileScreen()
        case .router: RouterScreen()
        }
    }
    @ViewBuilder private func destination(_ route: AppRoute) -> some View {
        switch route {
        case .login: AuthScreen(registering: false)
        case .registration: AuthScreen(registering: true)
        case .passwordReset: PasswordResetScreen()
        case .settings: SettingsScreen()
        case .appearance: AppearanceScreen()
        case .language: LanguageScreen()
        case .vpnSettings: VPNSettingsScreen()
        case .notifications: NotificationsScreen()
        case .devices: DevicesScreen()
        case .help: HelpScreen()
        case .about: AboutScreen()
        case .demoLab: DemoLabScreen()
        case .permission: PermissionScreen()
        case .activated: ActivatedScreen()
        case .router: RouterScreen()
        }
    }
}

struct TeaScaffold<Content: View>: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    private let content: Content
    init(@ViewBuilder content: () -> Content) { self.content = content() }
    var body: some View {
        VStack(spacing: 14) {
            HStack(spacing: 11) {
                Text("T").font(.system(size: 20, weight: .bold)).foregroundStyle(c.onAccent)
                    .frame(width: 32, height: 32).background(c.accent, in: RoundedRectangle(cornerRadius: 10))
                Text("TEA VPN").font(.system(size: 18, weight: .bold)).foregroundStyle(c.text)
                Spacer()
                if !model.path.isEmpty {
                    Button { model.goBack() } label: { AssetIcon(name: "back", tint: c.muted).frame(width: 44, height: 44) }
                        .accessibilityLabel(model.t("Назад", "Back")).accessibilityIdentifier("navigation.back")
                }
            }.padding(.horizontal, 26).frame(height: 44).padding(.top, 4)
            content.frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        }
        .frame(maxWidth: 560, maxHeight: .infinity)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(c.background.ignoresSafeArea())
        .safeAreaInset(edge: .bottom, spacing: 0) {
            if model.inDemo {
                BottomTabs().frame(maxWidth: 560).padding(.horizontal, 16).padding(.bottom, 8).padding(.top, 8)
                    .frame(maxWidth: .infinity).background(c.background)
            }
        }
        .toolbar(.hidden, for: .navigationBar)
    }
}
struct BottomTabs: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    var body: some View {
        HStack(spacing: 0) {
            ForEach(MainTab.allCases) { tab in
                let selected = model.tab == tab
                Button { model.selectTab(tab) } label: {
                    VStack(spacing: 5) {
                        AssetIcon(name: tab.asset, tint: selected ? c.accentText : c.muted)
                        Text(tab.label(model.language)).font(.system(size: 10))
                            .foregroundStyle(selected ? c.text : c.muted)
                    }.frame(maxWidth: .infinity, minHeight: 50).contentShape(Rectangle())
                }
                .buttonStyle(.plain).accessibilityIdentifier("tab." + tab.rawValue)
                .accessibilityLabel(tab.label(model.language)).accessibilityAddTraits(selected ? .isSelected : [])
            }
        }.padding(8).background(c.surface, in: RoundedRectangle(cornerRadius: 22))
    }
}
