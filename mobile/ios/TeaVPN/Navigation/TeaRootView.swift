import SwiftUI

struct TeaRootView: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.colorScheme) private var colorScheme
    var body: some View {
        let palette = colorScheme == .dark ? TeaPalette.dark : TeaPalette.light
        NavigationStack(path: $model.path) {
            TeaScaffold { tabContent }
                .navigationDestination(for: AppRoute.self) { route in TeaScaffold { destination(route) } }
        }
        .environmentObject(model.routerAccount).environmentObject(model.nativeAccount)
        .environmentObject(model.phoneVPN)
        .environment(\.tea, palette)
        .environment(\.locale, Locale(identifier: model.language.resolved() == .ru ? "ru_RU" : "en_US"))
        .tint(palette.accentText)
        .task { if model.nativeAccount.authenticated { await model.nativeAccount.refresh() } }
        .task { await model.phoneVPN.restore() }
        .alert(item: $model.notice) { notice in
            Alert(title: Text(notice.title), message: Text(notice.message), dismissButton: .default(Text(model.t("Понятно", "Got it"))))
        }
    }
    @ViewBuilder private var tabContent: some View {
        switch model.tab {
        case .home: HomeScreen()
        case .router: RouterScreen()
        case .settings: SettingsScreen()
        }
    }
    @ViewBuilder private func destination(_ route: AppRoute) -> some View {
        switch route {
        case .login, .authentication: NativeAccountLoginScreen()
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
        case .regions: ServersScreen()
        case .routerRegions: RouterRegionSelectionScreen()
        case .routerExceptions: RouterExceptionsScreen()
        case .profile: ProfileScreen()
        case .subscription: SubscriptionScreen()
        }
    }
}

struct TeaScaffold<Content: View>: View {
    @EnvironmentObject private var model: AppModel
    @EnvironmentObject private var account: NativeAccountModel
    @Environment(\.tea) private var c
    private let content: Content
    init(@ViewBuilder content: () -> Content) { self.content = content() }
    var body: some View {
        VStack(spacing: 8) {
            if !model.path.isEmpty {
                HStack {
                    Button { model.goBack() } label: { TeaText("←",size:28).foregroundStyle(c.accentText).frame(width:44,height:44) }
                        .buttonStyle(.plain).accessibilityLabel(model.t("Назад", "Back")).accessibilityIdentifier("navigation.back")
                    Spacer()
                }.padding(.horizontal,20)
            } else if model.tab == .home {
                VStack(spacing: 15) {
                    ViewThatFits(in: .horizontal) {
                        HStack(spacing: 12) { brand; Spacer(minLength: 8); planBadge.fixedSize() }
                        VStack(alignment: .leading, spacing: 10) { brand; planBadge }
                    }.frame(minHeight:44)
                    TerminalRule().stroke(c.border,lineWidth:1).frame(height:8)
                }.padding(.horizontal,26).padding(.top,8)
            } else { Color.clear.frame(height:6) }
            content.frame(maxWidth:.infinity,maxHeight:.infinity,alignment:.top)
        }
        .frame(maxWidth:560,maxHeight:.infinity).frame(maxWidth:.infinity,maxHeight:.infinity)
        .background(c.background.ignoresSafeArea())
        .safeAreaInset(edge:.bottom,spacing:0) {
            BottomTabs().frame(maxWidth:560).padding(.horizontal,24).padding(.top,8).padding(.bottom,4)
                .frame(maxWidth:.infinity).background(c.background)
        }
        #if os(iOS)
        .toolbar(.hidden,for:.navigationBar)
        #endif
    }
    private var brand: some View {
        HStack(spacing: 12) {
            TeaCup().frame(width:35,height:40)
            TeaText("TeaVPN",size:25,weight:.semibold).foregroundStyle(c.text)
        }
    }
    @ViewBuilder private var planBadge: some View {
        if let subscription = account.snapshot?.subscription {
            TeaText("[ " + subscription.planName.uppercased() + " ]",size:13).foregroundStyle(c.accentText)
                .accessibilityIdentifier("account.plan")
        }
    }
}
struct BottomTabs: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.tea) private var c
    var body: some View {
        VStack(spacing:5) {
            TerminalRule().stroke(c.border,lineWidth:1).frame(height:8)
            HStack(spacing:0) {
                ForEach(MainTab.allCases) { tab in
                    let selected = model.tab == tab
                    Button { model.selectTab(tab) } label: {
                        VStack(spacing:6) {
                            Image(systemName: tab == .home ? "house" : (tab == .router ? "wifi.router" : "gearshape"))
                                .font(.system(size:23,weight:.light)).frame(height:26)
                            TeaText(tab.label(model.language),size:11)
                        }.foregroundStyle(selected ? c.accentText : c.muted)
                            .frame(maxWidth:.infinity,minHeight:59).contentShape(Rectangle())
                    }.buttonStyle(.plain).accessibilityIdentifier("tab."+tab.rawValue)
                        .accessibilityLabel(tab.label(model.language)).accessibilityAddTraits(selected ? .isSelected : [])
                }
            }
        }
    }
}
