import SwiftUI

@main
@MainActor
struct TeaVPNApp: App {
    @StateObject private var model: AppModel
    init() {
        if ProcessInfo.processInfo.arguments.contains("-ui-testing") {
            let suite = UserDefaults(suiteName: "app.teavpn.ios.uitests")!
            if !ProcessInfo.processInfo.arguments.contains("-ui-testing-preserve-state") {
                suite.removePersistentDomain(forName: "app.teavpn.ios.uitests")
            }
            _model = StateObject(wrappedValue: AppModel(preferences: DefaultsSettingsRepository(defaults: suite),
                                                       demoRepository: OfflineDemoRepository(defaults: suite),
                                                       routerAccount: RouterAccountModel(store: UITestRouterStore()),
                                                       privacyConsent: PrivacyConsentStore(defaults: suite)))
        } else { _model = StateObject(wrappedValue: AppModel()) }
    }
    var body: some Scene {
        WindowGroup {
            TeaRootView().environmentObject(model)
                .preferredColorScheme(model.preferredColorScheme)
        }
    }
}

// UI tests must never load a developer/customer Keychain session or contact the account API on launch.
private final class UITestRouterStore: RouterCredentialStore {
    private var value: RouterCredential?
    func load() throws -> RouterCredential? { value }
    func save(_ credential: RouterCredential) throws { value = credential }
    func clear() throws { value = nil }
}
