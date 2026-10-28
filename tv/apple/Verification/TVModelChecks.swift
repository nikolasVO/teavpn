import Foundation

@main
@MainActor
struct TVModelChecks {
    static var passed = 0
    static func check(_ value: @autoclosure () -> Bool, _ message: String) {
        guard value() else { fatalError("FAIL: " + message) }
        passed += 1
    }
    static func main() async throws {
        let suite = "tea.tv.model-checks." + UUID().uuidString
        let defaults = UserDefaults(suiteName: suite)!
        defer { defaults.removePersistentDomain(forName: suite) }
        let preferences = DefaultsSettingsRepository(defaults: defaults)
        let repository = OfflineDemoRepository(defaults: defaults)
        let model = TVModel(preferences: preferences, demoRepository: repository, delayNanoseconds: 5_000_000)
        check(!model.entered && model.connection.phase == .disconnected, "cold launch shows welcome, no session")
        model.requestConnection(); model.acceptConsent()
        check(!model.consentPresented && model.connection.phase == .disconnected, "connection cannot start outside demo")
        model.enter(); model.requestConnection()
        check(model.consentPresented && model.connection.phase == .disconnected, "first start requires acknowledgement")
        model.cancelConsent(); model.acceptConsent()
        check(!repository.load().explanationAccepted && model.connection.phase == .disconnected, "cancelled consent cannot be accepted by stale action")
        model.requestConnection(); model.acceptConsent()
        check(model.connection.phase == .connecting && repository.load().explanationAccepted, "explicit acknowledgement starts simulation")
        try await Task.sleep(nanoseconds: 20_000_000)
        check(model.connection.phase == .demoActive && !model.connection.isTrafficProtected, "active demo is never protection")
        check(model.connection.serverID == model.selectedServer.id, "displayed server and simulation match")
        model.requestConnection()
        check(model.connection.phase == .disconnected, "power stops active demo")
        model.requestConnection(); model.disconnect()
        try await Task.sleep(nanoseconds: 20_000_000)
        check(model.connection.phase == .disconnected, "cancelled task cannot activate later")

        for server in DemoData.servers {
            model.chooseServer(server.id)
            check(model.selectedServer.id == server.id && !model.settings.automaticServer, "manual location \(server.id)")
            model.requestConnection()
            check(model.connection.serverID == server.id, "engine location \(server.id)")
            model.disconnect()
        }
        let before = model.selectedServer.id
        model.chooseServer("unknown")
        check(model.selectedServer.id == before, "unknown location rejected")
        model.chooseServer(nil)
        check(model.settings.automaticServer && model.selectedServer.id == "nl", "automatic location is truthful static example")
        model.requestConnection(); model.chooseServer("fi")
        try await Task.sleep(nanoseconds: 20_000_000)
        check(model.connection.phase == .disconnected && model.selectedServer.id == "fi", "switching location cancels pending demo")

        model.setScenario(.connectionError); model.requestConnection()
        try await Task.sleep(nanoseconds: 20_000_000)
        check(model.connection.phase == .failed && !model.connection.isTrafficProtected, "error scenario")
        model.setScenario(.offline); model.requestConnection()
        check(model.connection.phase == .offline, "offline scenario requires no timer or reachability check")
        model.setScenario(.normal); model.requestConnection(); model.setScenario(.connectionError)
        try await Task.sleep(nanoseconds: 20_000_000)
        check(model.connection.phase == .disconnected, "scenario change cancels pending demo")
        model.setScenario(.normal); model.requestConnection(); model.setAccess(.expired)
        try await Task.sleep(nanoseconds: 20_000_000)
        check(model.connection.phase == .disconnected, "access revocation cancels pending demo")
        model.requestConnection()
        check(model.route == .demo && model.notice != nil && model.connection.phase == .disconnected, "expired access explains local scenario")
        model.setAccess(.none); model.requestConnection()
        check(model.connection.phase == .disconnected, "no access cannot start")
        model.setAccess(.active); model.setTheme(.light); model.chooseServer("de")
        model.requestConnection(); model.suspend()
        try await Task.sleep(nanoseconds: 20_000_000)
        check(model.connection.phase == .disconnected && !model.consentPresented, "background transition clears session")
        model.navigate(.help); model.back()
        check(model.route == .home, "back returns to home")
        let restored = TVModel(preferences: preferences, demoRepository: repository, delayNanoseconds: 5_000_000)
        check(restored.settings.theme == .light && restored.selectedServer.id == "de", "theme and selected location persist")
        check(!restored.entered && restored.connection.phase == .disconnected && restored.scenario == .normal, "session and scenarios never restore")
        restored.enter(); restored.requestConnection()
        check(restored.connection.phase == .connecting && !restored.consentPresented, "acknowledgement persists")
        restored.setAccess(.expired)
        let expired = TVModel(preferences: preferences, demoRepository: repository)
        check(expired.access == .expired, "demo access persists")
        restored.setAccess(.active); restored.requestConnection(); restored.reset()
        try await Task.sleep(nanoseconds: 20_000_000)
        check(!restored.entered && restored.settings == UserSettings(), "reset clears preferences and welcome state")
        check(restored.connection.phase == .disconnected && restored.scenario == .normal && restored.notice == nil, "reset clears pending effects")
        check(!repository.load().explanationAccepted, "reset revokes demo acknowledgement")
        restored.enter(); restored.requestConnection()
        check(restored.consentPresented, "reset requires acknowledgement again")
        restored.back()
        check(!restored.consentPresented && restored.connection.phase == .disconnected, "back cancels acknowledgement")
        print("PASS: \(passed) Apple TV model assertions using shared iOS core on macOS. No tvOS UI/build is claimed.")
    }
}
