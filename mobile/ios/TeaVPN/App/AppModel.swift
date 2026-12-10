import Foundation
import SwiftUI
import Combine

struct AppNotice: Identifiable {
    let id = UUID()
    let title: String
    let message: String
}
enum MainTab: String, CaseIterable, Identifiable {
    case home, brew, router, settings
    var id: String { rawValue }
    var asset: String { switch self { case .home: return "home"; case .brew: return "cup.and.saucer"; case .router: return "monitor"; case .settings: return "settings" } }
    func label(_ l: AppLanguage) -> String {
        switch self {
        case .home: return "VPN"
        case .brew: return l.text("Чай", "Brew")
        case .router: return l.text("Роутер", "Router")
        case .settings: return l.text("Настройки", "Settings")
        }
    }
}
enum AppRoute: String, Hashable {
    case login, registration, passwordReset, settings, appearance, language, vpnSettings
    case notifications, devices, help, about, privacy, demoLab, permission, activated, router
    case regions, routerRegions, routerExceptions, profile, subscription, authentication, linkApple
    var isAuthentication: Bool { self == .login || self == .registration || self == .passwordReset }
    var isAuthenticationEntry: Bool { self == .login || self == .registration }
}

@MainActor
final class AppModel: ObservableObject {
    @Published private(set) var privacyAccepted: Bool
    private let privacyConsent: PrivacyConsentStore
    @Published var settings: UserSettings { didSet { preferences.save(settings) } }
    @Published private(set) var connection = ConnectionSnapshot()
    @Published private(set) var inDemo = false
    @Published var tab: MainTab = .home
    @Published var path: [AppRoute] = [] {
        didSet {
            // Also catches NavigationStack's interactive Back gesture and leave/re-enter cycles.
            if !inDemo, oldValue != path { lifecycleRevision &+= 1 }
        }
    }
    @Published var notice: AppNotice?
    @Published private(set) var access: AccessStatus = .active
    @Published private(set) var devices = DemoData.devices
    @Published var scenario: DemoScenario = .normal
    @Published private(set) var refreshing = false
    let routerAccount: RouterAccountModel
    let nativeAccount: NativeAccountModel
    let phoneVPN = PhoneVPNModel()
    let brew: BrewModel
    private var vpnCredentialObserver: AnyCancellable?
    let configuration: IntegrationConfiguration
    var exampleExpiry: Date { demoState.exampleExpiry }
    private let demoRepository: OfflineDemoRepository
    private var demoState: OfflineDemoState { didSet { demoRepository.save(demoState) } }
    private let preferences: SettingsRepository
    private let authentication: any AuthenticationGateway
    private var machine = DemoConnectionMachine()
    private var connectTask: Task<Void, Never>?
    private var acceptedDemoExplanation = false
    private(set) var lifecycleRevision: UInt64 = 0

    init(preferences: SettingsRepository = DefaultsSettingsRepository(),
         configuration: IntegrationConfiguration = AppConfiguration.current,
         authentication: any AuthenticationGateway = NotConfiguredAuthentication(),
         demoRepository: OfflineDemoRepository = OfflineDemoRepository(),
         routerAccount: RouterAccountModel? = nil, brew: BrewModel? = nil,
         privacyConsent: PrivacyConsentStore = PrivacyConsentStore()) {
        self.privacyConsent = privacyConsent
        self.privacyAccepted = privacyConsent.accepted
        let sharedRouterAccount = routerAccount ?? RouterAccountModel()
        self.routerAccount = sharedRouterAccount
        self.brew = brew ?? BrewModel()
        self.nativeAccount = NativeAccountModel(routerAccount: sharedRouterAccount)
        self.demoRepository = demoRepository
        let demo = demoRepository.load()
        self.demoState = demo
        self.preferences = preferences
        self.configuration = configuration
        self.authentication = authentication
        self.settings = preferences.load()
        self.access = demo.access
        self.acceptedDemoExplanation = demo.explanationAccepted
        self.devices = demo.otherDevicesRemoved ? DemoData.devices.filter { $0.isCurrent } : DemoData.devices
        var observedVPNToken = sharedRouterAccount.credential?.token
        vpnCredentialObserver = sharedRouterAccount.$credential.sink { [weak self] credential in
            guard credential?.token != observedVPNToken else { return }
            observedVPNToken = credential?.token
            self?.phoneVPN.disconnect(clearSession: true)
        }
    }
    func t(_ ru: String, _ en: String) -> String { settings.language.text(ru, en) }
    func acceptPrivacyConsent() {
        privacyConsent.accept()
        privacyAccepted = privacyConsent.accepted
    }
    func declinePrivacyConsent() {
        privacyConsent.decline()
        privacyAccepted = false
    }
    var language: AppLanguage { settings.language }
    var selectedServer: VPNServer { DemoData.server(settings.automaticServer ? "nl" : settings.selectedServerID) }
    var preferredColorScheme: ColorScheme? {
        switch settings.theme { case .system: return nil; case .light: return .light; case .dark: return .dark }
    }
    var isConnecting: Bool { connection.phase == .connecting }
    func enterDemo() {
        guard !inDemo else { return }
        lifecycleRevision &+= 1
        notice = nil
        inDemo = true; path = []; tab = .home
        if settings.connectOnLaunch { requestConnection() }
    }
    func navigate(_ route: AppRoute) {
        guard path.last != route else { return }
        // Login and registration are alternatives within one flow; reset retains its Back path.
        if route.isAuthenticationEntry {
            while path.last?.isAuthentication == true { path.removeLast() }
        }
        path.append(route)
    }
    func goBack() { if !path.isEmpty { path.removeLast() } }
    func selectTab(_ newTab: MainTab) { path = []; tab = newTab }
    func show(_ title: String, _ message: String) { notice = .init(title: title, message: message) }
    func missing(_ feature: String) {
        show(t("Пока не подключено", "Not connected yet"),
             feature + t(" — заглушка. Для работы нужна серверная интеграция. Данные никуда не отправлены.",
                          " is a placeholder. A server integration is required. No data has been sent."))
    }
    func signIn(_ provider: IdentityProvider) async {
        guard !inDemo else { return }
        let currentRevision = lifecycleRevision
        let currentPath = path
        let result = await authentication.signIn(using: provider)
        guard !Task.isCancelled, !inDemo, currentRevision == lifecycleRevision, currentPath == path else { return }
        guard result == .notConfigured else { return }
        missing(provider == .email ? "Email" : provider.rawValue.capitalized)
    }
    func resetPassword(email: String) async {
        guard !inDemo else { return }
        let currentRevision = lifecycleRevision
        let currentPath = path
        _ = await authentication.requestPasswordReset(email: email)
        guard !Task.isCancelled, !inDemo, currentRevision == lifecycleRevision, currentPath == path else { return }
        show(t("Письмо не отправлено", "No email was sent"), t("Восстановление пароля пока не подключено. Введённый адрес не сохраняется и не передаётся на сервер.", "Password recovery is not connected. The entered address is not saved or sent to a server."))
    }
    func requestConnection() {
        guard inDemo else { return }
        if connection.phase == .connecting || connection.phase == .demoActive { disconnect(); return }
        guard access == .active else { navigate(.subscription); return }
        guard acceptedDemoExplanation else { navigate(.permission); return }
        startDemoConnection()
    }
    func acceptDemoExplanation() {
        guard inDemo else { return }
        acceptedDemoExplanation = true
        demoState.explanationAccepted = true
        selectTab(.home)
        startDemoConnection()
    }
    private func startDemoConnection() {
        guard inDemo, access == .active else { navigate(.subscription); return }
        connectTask?.cancel()
        do {
            let ticket = try machine.begin(serverID: selectedServer.id, scenario: scenario)
            connection = machine.snapshot
            guard let ticket else { return }
            connectTask = Task { [weak self] in
                do { try await Task.sleep(nanoseconds: 1_200_000_000) }
                catch { return }
                guard !Task.isCancelled, let self else { return }
                _ = self.machine.complete(ticket: ticket, now: Date())
                self.connection = self.machine.snapshot
            }
        } catch { missing(t("VPN-движок", "VPN engine")) }
    }
    func disconnect() {
        connectTask?.cancel(); connectTask = nil
        machine.disconnect(); connection = machine.snapshot
    }
    func chooseServer(_ id: String?, returnHome: Bool = true) {
        guard id == nil || DemoData.servers.contains(where: { $0.id == id }) else { return }
        disconnect()
        settings.automaticServer = id == nil
        settings.selectedServerID = id ?? "nl"
        if returnHome { selectTab(.home) }
    }
    func setAccess(_ value: AccessStatus) {
        access = value
        demoState.access = value
        if value != .active { disconnect() }
    }
    func refresh(_ subscription: Bool) async {
        guard inDemo, !refreshing else { return }
        refreshing = true
        let currentRevision = lifecycleRevision
        defer { if lifecycleRevision == currentRevision { refreshing = false } }
        do { try await Task.sleep(nanoseconds: 400_000_000) } catch { return }
        guard inDemo, lifecycleRevision == currentRevision else { return }
        show(t("Демонстрационные данные", "Demo data"), subscription
             ? t("API подписки ещё не подключён. Возврат с сайта не активирует доступ: оплату должен подтвердить сервер.", "The access API is not connected. Returning from the website does not activate access: payment must be confirmed by the server.")
             : t("Каталог серверов локальный. API обновления будет подключён позднее.", "The server list is local. Its update API will be connected later."))
    }
    func resetSettings() {
        disconnect(); preferences.reset(); settings = UserSettings()
    }
    func removeOtherDevices() {
        devices.removeAll { !$0.isCurrent }
        demoState.otherDevicesRemoved = true
    }
    func logout() {
        lifecycleRevision &+= 1
        disconnect(); path = []; tab = .home; inDemo = false
        access = .active; scenario = .normal; devices = DemoData.devices
        acceptedDemoExplanation = false
        notice = nil
        refreshing = false
        demoRepository.reset()
        demoState = demoRepository.load()
    }
    func resetLocalData() { resetSettings(); logout() }
    func binding<Value>(_ keyPath: WritableKeyPath<UserSettings, Value>) -> Binding<Value> {
        Binding(get: { self.settings[keyPath: keyPath] }, set: { self.settings[keyPath: keyPath] = $0 })
    }
}
