import SwiftUI

@main
struct TeaTVApp: App {
    @StateObject private var model = TVModel()
    @Environment(\.scenePhase) private var scenePhase
    var body: some Scene {
        WindowGroup {
            TVRootView(model: model)
                .preferredColorScheme(model.settings.theme == .system ? nil : model.settings.theme == .dark ? .dark : .light)
                .onChange(of: scenePhase) { _, phase in
                    if phase == .background { model.suspend() }
                }
        }
    }
}
