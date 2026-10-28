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
                                                       demoRepository: OfflineDemoRepository(defaults: suite)))
        } else { _model = StateObject(wrappedValue: AppModel()) }
    }
    var body: some Scene {
        WindowGroup {
            TeaRootView().environmentObject(model)
                .preferredColorScheme(model.preferredColorScheme)
        }
    }
}
