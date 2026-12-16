import SwiftUI
#if os(iOS)
import AuthenticationServices
#endif

struct TeaRootView: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.colorScheme) private var colorScheme
    var body: some View {
        Group {
            if model.privacyAccepted {
                TeaServiceView()
            } else {
                PrivacyDisclosureScreen()
                    .environment(\.tea, colorScheme == .dark ? TeaPalette.dark : TeaPalette.light)
            }
        }
    }
}

/// No service views or their startup/lifecycle tasks exist before the privacy decision.
private struct TeaServiceView: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.scenePhase) private var scenePhase
    var body: some View {
        let palette = model.tab == .brew || colorScheme == .dark ? TeaPalette.dark : TeaPalette.light
        NavigationStack(path: $model.path) {
            TeaScaffold { tabContent }
                .navigationDestination(for: AppRoute.self) { route in TeaScaffold { destination(route) } }
        }
        .environmentObject(model.routerAccount).environmentObject(model.nativeAccount)
        .environmentObject(model.phoneVPN)
        .environmentObject(model.brew)
        .environment(\.tea, palette)
        .environment(\.locale, Locale(identifier: model.language.resolved() == .ru ? "ru_RU" : "en_US"))
        .tint(palette.accentText)
        .task { if model.nativeAccount.authenticated { await model.nativeAccount.refresh() } }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { Task { await model.nativeAccount.refresh() } }
        }
        #if os(iOS)
        .onReceive(NotificationCenter.default.publisher(for: ASAuthorizationAppleIDProvider.credentialRevokedNotification)) { _ in
            Task { await model.nativeAccount.refresh() }
        }
        #endif
        .task { await model.phoneVPN.restore() }
        #if DEBUG
        // Explicit device diagnostic without XCTest accessibility injection.
        // The owner still connects through the normal disclosure/permission UI.
        .task {
            guard ProcessInfo.processInfo.arguments.contains("-live-free-vpn-check"),
                  ProcessInfo.processInfo.arguments.contains("-live-privacy-qa"),
                  !model.nativeAccount.authenticated else { return }
            UIApplication.shared.isIdleTimerDisabled = true
            defer { if !ProcessInfo.processInfo.arguments.contains("-live-qa-keep-awake") { UIApplication.shared.isIdleTimerDisabled = false } }
            let file=FileManager.default.urls(for:.documentDirectory,in:.userDomainMask)[0].appendingPathComponent("free-vpn-check.json")
            try? FileManager.default.removeItem(at:file)
            var report:[String:Any]=["connected":false,"https_ok":false,"kg2_exit":false,"country_kg":false]
            func persist() {
                if let data = try? JSONSerialization.data(withJSONObject: report, options: [.sortedKeys]) { try? data.write(to: file, options: .atomic) }
            }
            PhoneVPNKeychain.clearQAPhase()
            let ipv6Configuration = URLSessionConfiguration.ephemeral
            ipv6Configuration.timeoutIntervalForRequest = 5; ipv6Configuration.timeoutIntervalForResource = 6
            let ipv6Session = URLSession(configuration: ipv6Configuration)
            defer { ipv6Session.invalidateAndCancel() }
            let ipv6URL = URL(string: "https://ipv6.icanhazip.com")!
            let ipv6Before = try? await ipv6Session.data(from: ipv6URL)
            let ipv6BaselineOK = (ipv6Before?.1 as? HTTPURLResponse)?.statusCode == 200
            report["ipv6_baseline_available"] = ipv6BaselineOK
            do {
                var attempted=false
                for _ in 0..<120 {
                    try Task.checkCancellation()
                    let phase = PhoneVPNKeychain.qaPhase()
                    report["native_phase"] = phase
                    if phase >= 80 { break }
                    if model.phoneVPN.status == .connected { break }
                    if attempted, !model.phoneVPN.active, model.phoneVPN.issue != nil { break }
                    // This explicit development check may reuse consent and a
                    // system profile already approved by the owner. Earn a
                    // bounded test budget through the normal tap/outbox API.
                    if !attempted,!model.phoneVPN.active,model.brew.guest,model.brew.canTap,
                       model.privacyAccepted {
                        attempted=true
                        var taps=0
                        for _ in 0..<32 {
                            if model.brew.tap() { taps+=1 }
                            try await Task.sleep(nanoseconds:180_000_000)
                        }
                        await model.brew.flush()
                        report["test_taps"]=taps
                        report["balance_seconds"] = model.brew.state?.balanceSeconds ?? -1
                        report["qa_owner"] = model.brew.state?.owner ?? ""
                        report["phase"] = "attempting"; persist()
                        if model.brew.canConnect,let token=model.brew.token {
                            await model.phoneVPN.connectBrew(token:token)
                        }
                    }
                    try await Task.sleep(nanoseconds:1_000_000_000)
                }
                guard model.phoneVPN.status == .connected,model.phoneVPN.activeCountry == "KG",model.brew.guest else {
                    throw URLError(.timedOut)
                }
                report["connected"]=true
                report["phase"] = "connected"; persist()
                let config=URLSessionConfiguration.ephemeral
                config.timeoutIntervalForRequest=15;config.timeoutIntervalForResource=20
                let session=URLSession(configuration:config)
                defer { session.invalidateAndCancel();model.phoneVPN.disconnect() }
                let nonce=UUID().uuidString.lowercased()
                report["probe_id"]=nonce
                var probes:[[String:Any]]=[]
                for address in ["https://1.1.1.1/cdn-cgi/trace","https://www.cloudflare.com/cdn-cgi/trace","https://api.ipify.org?format=json","https://teavpn.cc/api/tea-brew/v1/auth/providers"] {
                    let url=URL(string:address)!
                    var probe:[String:Any]=["host":url.host!]
                    do {
                        let (data,response)=try await session.data(from:url)
                        let code=(response as? HTTPURLResponse)?.statusCode ?? 0
                        probe["status"]=code
                        if code == 200 { report["https_ok"]=true }
                        let lines=String(decoding:data,as:UTF8.self).split(separator:"\n")
                        if lines.contains("ip=195.38.165.108") { report["kg2_exit"]=true }
                        if lines.contains("loc=KG") { report["country_kg"]=true }
                        if let value=try? JSONSerialization.jsonObject(with:data) as? [String:String],value["ip"] == "195.38.165.108" {
                            report["kg2_exit"]=true
                        }
                    } catch {
                        var current=error as NSError
                        var errors:[[String:Any]]=[]
                        for _ in 0..<4 {
                            var item:[String:Any]=["code":current.code]
                            for key in ["_kCFStreamErrorCodeKey","_kCFStreamErrorDomainKey","_kCFNetworkCFStreamSSLErrorOriginalValue"] {
                                if let value=current.userInfo[key] as? NSNumber { item[key]=value }
                            }
                            errors.append(item)
                            guard let next=current.userInfo[NSUnderlyingErrorKey] as? NSError else { break }
                            current=next
                        }
                        probe["errors"]=errors
                    }
                    probes.append(probe)
                    report["probes"] = probes; persist()
                }
                report["probes"]=probes
                if let token = model.brew.token {
                    do {
                        let state = try await BrewHTTPClient.shared.state(token: token)
                        report["state_through_vpn"] = state.owner == model.brew.state?.owner && state.guest
                    } catch { report["state_through_vpn"] = false; report["state_error_code"] = (error as NSError).code }
                }
                let ipv6During = try? await ipv6Session.data(from: ipv6URL)
                let ipv6TunnelOK = (ipv6During?.1 as? HTTPURLResponse)?.statusCode == 200
                report["ipv6_tunnel_available"] = ipv6TunnelOK
                report["ipv6_same_address_bypass"] = ipv6BaselineOK && ipv6TunnelOK && ipv6Before?.0 == ipv6During?.0
            } catch {
                report["error_code"]=(error as NSError).code
            }
            report["vpn_state"] = String(describing: model.phoneVPN.status)
            report["native_phase"] = PhoneVPNKeychain.qaPhase()
            report["adapter_stats"] = PhoneVPNKeychain.qaSnapshot()
            PhoneVPNKeychain.clearQAPhase()
            report["phase"] = "finished"
            if let data=try? JSONSerialization.data(withJSONObject:report,options:[.sortedKeys]) {
                try? data.write(to:file,options:.atomic)
            }
        }
        .task {
            guard ProcessInfo.processInfo.arguments.contains("-live-paid-vpn-check"),
                  ProcessInfo.processInfo.arguments.contains("-live-privacy-qa"),
                  !model.nativeAccount.authenticated else { return }
            UIApplication.shared.isIdleTimerDisabled = true
            defer { if !ProcessInfo.processInfo.arguments.contains("-live-qa-keep-awake") { UIApplication.shared.isIdleTimerDisabled = false } }
            let directory = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
            let input = directory.appendingPathComponent("registered-qa-input.json")
            let output = directory.appendingPathComponent("registered-vpn-check.json")
            var report: [String: Any] = ["connected": false, "https_ok": false]
            var login: NativeAccountLogin?
            do {
                let data = try Data(contentsOf: input)
                try FileManager.default.removeItem(at: input)
                guard let credentials = try JSONSerialization.jsonObject(with: data) as? [String: String],
                      let email = credentials["email"], let password = credentials["password"],
                      let country = credentials["country"] else { throw PhoneVPNError.invalidConfiguration }
                let api = NativeAccountHTTPClient()
                let session = try await api.login(email: email, password: password, installationID: UUID())
                login = session
                report["password_login"] = true
                let account = try await api.account(token: session.token)
                report["account_loaded"] = true
                report["subscription_active"] = account.subscription.status == "active"
                await model.phoneVPN.connect(token: session.token, country: country)
                for _ in 0..<40 {
                    if model.phoneVPN.status == .connected { break }
                    if !model.phoneVPN.active, model.phoneVPN.issue != nil { break }
                    try await Task.sleep(nanoseconds: 1_000_000_000)
                }
                guard model.phoneVPN.status == .connected else { throw PhoneVPNError.tunnel }
                report["connected"] = true
                let configuration = URLSessionConfiguration.ephemeral
                configuration.timeoutIntervalForRequest = 8; configuration.timeoutIntervalForResource = 10
                let probe = URLSession(configuration: configuration)
                defer { probe.invalidateAndCancel() }
                var probes: [[String: Any]] = []
                for address in ["https://1.1.1.1/cdn-cgi/trace", "https://www.cloudflare.com/cdn-cgi/trace"] {
                    do {
                        let (data, response) = try await probe.data(from: URL(string: address)!)
                        let code = (response as? HTTPURLResponse)?.statusCode ?? 0
                        if code == 200 { report["https_ok"] = true }
                        let lines = String(decoding: data, as: UTF8.self).split(separator: "\n")
                        report["expected_exit"] = lines.contains(Substring("ip=" + (credentials["expected_ip"] ?? "")))
                        probes.append(["host": URL(string: address)!.host!, "status": code])
                    } catch { probes.append(["host": URL(string: address)!.host!, "error_code": (error as NSError).code]) }
                }
                report["probes"] = probes
            } catch { report["error_code"] = (error as NSError).code }
            model.phoneVPN.disconnect(clearSession: true)
            if let login {
                for _ in 0..<15 {
                    if !model.phoneVPN.active, model.phoneVPN.status != .disconnecting { break }
                    try? await Task.sleep(nanoseconds: 1_000_000_000)
                }
                var request = URLRequest(url: URL(string: "https://teavpn.cc/api/mobile/v1/devices/" + login.deviceID)!)
                request.httpMethod = "DELETE"; request.setValue("Bearer " + login.token, forHTTPHeaderField: "Authorization")
                let configuration = URLSessionConfiguration.ephemeral
                configuration.timeoutIntervalForRequest = 8; configuration.timeoutIntervalForResource = 10
                let cleanup = URLSession(configuration: configuration)
                defer { cleanup.invalidateAndCancel() }
                let response = try? await cleanup.data(for: request)
                report["qa_session_revoked"] = (response?.1 as? HTTPURLResponse)?.statusCode == 200
                // This identifier permits scoped server-side cleanup if the network reply was lost.
                report["qa_device_id"] = login.deviceID
            }
            if let data = try? JSONSerialization.data(withJSONObject: report, options: [.sortedKeys]) {
                try? data.write(to: output, options: .atomic)
            }
        }
        .task {
            guard ProcessInfo.processInfo.arguments.contains("-live-guest-marker-check"),
                  ProcessInfo.processInfo.arguments.contains("-live-privacy-qa"),
                  !model.nativeAccount.authenticated else { return }
            UIApplication.shared.isIdleTimerDisabled = true
            model.selectTab(.settings); model.navigate(.profile)
            try? await Task.sleep(nanoseconds: 2_000_000_000)
            let directory = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
            let report: [String: Bool] = ["guest_deleted": model.brew.guestDeleted,
                "guest_token_present": model.brew.token != nil, "active_guest_identity": model.brew.hasGuestIdentity,
                "registered_account_loaded": model.nativeAccount.authenticated]
            if let data = try? JSONSerialization.data(withJSONObject: report, options: [.sortedKeys]) {
                try? data.write(to: directory.appendingPathComponent("guest-marker-check.json"), options: .atomic)
            }
            if let window = UIApplication.shared.connectedScenes.compactMap({ $0 as? UIWindowScene }).flatMap(\.windows).first(where: \.isKeyWindow) {
                let picture = UIGraphicsImageRenderer(bounds: window.bounds).image { _ in window.drawHierarchy(in: window.bounds, afterScreenUpdates: true) }
                try? picture.pngData()?.write(to: directory.appendingPathComponent("guest-marker-check.png"), options: .atomic)
            }
        }
        #endif
        .task(id: model.routerAccount.credential?.token) {
            if RuntimeFlags.uiTestingGuest {
                await model.brew.synchronize(accountToken: nil)
                return
            }
            guard !RuntimeFlags.uiTesting else { return }
            let token=model.routerAccount.credential?.token
            for attempt in 0..<7 {
                guard !Task.isCancelled,model.routerAccount.credential?.token == token else { return }
                await model.brew.synchronize(accountToken:token)
                if model.brew.matchesAccount(token) { return }
                if attempt<6 { do { try await Task.sleep(nanoseconds:5_000_000_000) } catch { return } }
            }
        }
        .alert(item: $model.notice) { notice in
            Alert(title: Text(notice.title), message: Text(notice.message), dismissButton: .default(Text(model.t("Понятно", "Got it"))))
        }
    }
    @ViewBuilder private var tabContent: some View {
        switch model.tab {
        case .home: HomeScreen()
        case .brew: BrewScreen()
        case .router: RouterScreen()
        case .settings: SettingsScreen()
        }
    }
    @ViewBuilder private func destination(_ route: AppRoute) -> some View {
        switch route {
        case .login, .authentication: NativeAccountLoginScreen()
        case .linkApple: NativeAccountLoginScreen(linkApple:true)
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
        case .privacy: PrivacyDisclosureScreen(reviewOnly: true)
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
                            Image(systemName: tab == .home ? "house" : (tab == .brew ? "cup.and.saucer" : (tab == .router ? "wifi.router" : "gearshape")))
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
