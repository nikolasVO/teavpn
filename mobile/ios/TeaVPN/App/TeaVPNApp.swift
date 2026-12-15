import SwiftUI

@main
@MainActor
struct TeaVPNApp: App {
    @StateObject private var model: AppModel
    init() {
        #if DEBUG
        if RuntimeFlags.uiTesting {
            let suite = UserDefaults(suiteName: "app.teavpn.ios.uitests")!
            if !ProcessInfo.processInfo.arguments.contains("-ui-testing-preserve-state") {
                suite.removePersistentDomain(forName: "app.teavpn.ios.uitests")
            }
            _model = StateObject(wrappedValue: AppModel(preferences: DefaultsSettingsRepository(defaults: suite),
                                                       demoRepository: OfflineDemoRepository(defaults: suite),
                                                       routerAccount: RouterAccountModel(store: UITestRouterStore()),
                                                       brew: BrewModel(api: UITestBrewAPI(), store: UITestBrewStore()),
                                                       privacyConsent: PrivacyConsentStore(defaults: suite)))
        } else if ProcessInfo.processInfo.arguments.contains("-live-privacy-qa") {
            let suite = UserDefaults(suiteName: "app.teavpn.ios.privacyqa")!
            _model = StateObject(wrappedValue: AppModel(preferences: DefaultsSettingsRepository(defaults: suite),
                demoRepository: OfflineDemoRepository(defaults: suite),
                routerAccount: RouterAccountModel(store: UITestRouterStore()),
                brew: BrewModel(store: BrewKeychainStore(namespace: "app.teavpn.brew.privacyqa")),
                privacyConsent: PrivacyConsentStore(defaults: suite)))
        } else { _model = StateObject(wrappedValue: AppModel()) }
        #else
        _model = StateObject(wrappedValue: AppModel())
        #endif
    }
    var body: some Scene {
        WindowGroup {
            TeaRootView().environmentObject(model)
                .preferredColorScheme(model.preferredColorScheme)
        }
    }
}

#if DEBUG
// UI tests must never load a developer/customer Keychain session or contact the account API on launch.
private final class UITestRouterStore: RouterCredentialStore {
    private var value: RouterCredential?
    func load() throws -> RouterCredential? { value }
    func save(_ credential: RouterCredential) throws { value = credential }
    func clear() throws { value = nil }
}

private final class UITestBrewStore: BrewIdentityStore {
    private var value: BrewLocalIdentity?
    func load() throws -> BrewLocalIdentity? { value }
    func save(_ value: BrewLocalIdentity) throws { self.value = value }
    func clear() throws { value = nil }
}
private actor UITestBrewAPI: BrewAPI {
    func guest(installation: UUID, secret: String) async throws -> BrewGuestReply {
        .init(token: "isolated-ui-test-guest-token", owner: "guest_ui_test", expiresAt: "2099-01-01T00:00:00Z")
    }
    func state(token: String) async throws -> BrewState { throw BrewIssue.network }
    func beginTaps(token: String) async throws -> BrewTapSession { throw BrewIssue.network }
    func taps(token: String, batch: BrewBatch) async throws -> BrewTapReply { throw BrewIssue.network }
    func merge(token: String, guest: String) async throws { throw BrewIssue.network }
    func deleteAccount(token: String) async throws -> BrewDeletionReply {
        .init(deleted: true, requestId: nil, completionDeadline: nil, status: nil)
    }
}

#endif
