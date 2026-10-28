import Foundation

/// Portable behavioral checks for machines with Swift but without XCTest/Xcode.
@main
struct CoreChecks {
    static var passed = 0
    static func check(_ condition: @autoclosure () -> Bool, _ message: String) {
        guard condition() else { fatalError("FAIL: " + message) }
        passed += 1
    }
    static func main() async throws {
        let suiteName = "tea.core.offline-checks." + UUID().uuidString
        let defaults = UserDefaults(suiteName: suiteName)!
        defer { defaults.removePersistentDomain(forName: suiteName) }
        let demo = OfflineDemoRepository(defaults: defaults)
        let preferences = DefaultsSettingsRepository(defaults: defaults)
        let first = demo.load()
        check(first.access == .active, "initial demo access")
        check(!first.explanationAccepted && !first.otherDevicesRemoved, "initial demo acknowledgements and devices")
        check(abs(first.exampleExpiry.timeIntervalSinceNow - 30 * 24 * 60 * 60) < 5, "initial demo expiry")
        check(OfflineDemoRepository(defaults: defaults).load() == first, "expiry stable after repository recreation")
        var value = first
        value.explanationAccepted = true
        value.otherDevicesRemoved = true
        for access in AccessStatus.allCases {
            value.access = access
            demo.save(value)
            check(OfflineDemoRepository(defaults: defaults).load() == value, "persist full demo state: \(access)")
        }
        let object = try JSONSerialization.jsonObject(with: JSONEncoder().encode(value)) as! [String: Any]
        check(Set(object.keys) == ["access", "otherDevicesRemoved", "explanationAccepted", "exampleExpiry"], "only non-sensitive UI state stored")
        defaults.set(Data("corrupted".utf8), forKey: "tea.offline-demo.v1")
        let recovered = demo.load()
        check(recovered.access == .active && !recovered.explanationAccepted, "corrupt demo recovers")
        check(demo.load() == recovered, "recovered state persisted")
        let unknown = String(decoding: try JSONEncoder().encode(recovered), as: UTF8.self).replacingOccurrences(of: "active", with: "unknown")
        defaults.set(Data(unknown.utf8), forKey: "tea.offline-demo.v1")
        check(demo.load().access == .active, "unknown demo state recovers")
        var settings = UserSettings()
        settings.theme = .light
        settings.language = .en
        settings.selectedServerID = "de"
        preferences.save(settings)
        value.access = .expired
        demo.save(value)
        demo.reset()
        let reset = demo.load()
        check(reset.access == .active && !reset.explanationAccepted && !reset.otherDevicesRemoved, "logout resets demo state")
        check(preferences.load() == settings, "demo reset keeps user preferences")
        settings.selectedServerID = "unknown"
        preferences.save(settings)
        check(preferences.load().selectedServerID == "nl", "invalid server normalizes")
        preferences.reset()
        check(preferences.load() == UserSettings(), "settings reset")

        var machine = DemoConnectionMachine()
        check(machine.snapshot.phase == .disconnected && !machine.snapshot.isTrafficProtected, "starts disconnected and unprotected")
        let cancelled = try machine.begin(serverID: "de", scenario: .normal)!
        machine.disconnect()
        check(!machine.complete(ticket: cancelled, now: Date()), "cancelled completion ignored")
        let previous = try machine.begin(serverID: "nl", scenario: .normal)!
        let current = try machine.begin(serverID: "fr", scenario: .normal)!
        check(!machine.complete(ticket: previous, now: Date()), "previous completion ignored")
        let start = Date(timeIntervalSince1970: 100)
        check(machine.complete(ticket: current, now: start), "current completion accepted")
        check(machine.snapshot.phase == .demoActive && machine.snapshot.serverID == "fr", "selected server active in demo")
        check(!machine.snapshot.isTrafficProtected, "demo never protects traffic")
        check(machine.snapshot.elapsed(at: start.addingTimeInterval(4)) == 4, "timer follows demo start")
        check(machine.snapshot.elapsed(at: start.addingTimeInterval(-4)) == 0, "timer never negative")
        check(!machine.complete(ticket: current, now: Date()), "duplicate completion ignored")
        let failed = try machine.begin(serverID: "fi", scenario: .connectionError)!
        check(machine.complete(ticket: failed, now: Date()), "error completion accepted")
        check(machine.snapshot.phase == .failed && machine.snapshot.startedAt == nil, "error does not start timer")
        let offlineTicket = try machine.begin(serverID: "pl", scenario: .offline)
        check(offlineTicket == nil, "offline completes immediately")
        check(machine.snapshot.phase == .offline && !machine.snapshot.isTrafficProtected, "offline stays unprotected")
        do {
            _ = try machine.begin(serverID: "unknown", scenario: .normal)
            fatalError("FAIL: invalid server accepted")
        } catch ConnectionError.unknownServer { passed += 1 }
        for _ in 0..<100 {
            let ticket = try machine.begin(serverID: "nl", scenario: .normal)!
            machine.disconnect()
            check(!machine.complete(ticket: ticket, now: Date()) && machine.snapshot.phase == .disconnected, "repeated cancel remains disconnected")
        }
        check(TimeDisplay.session(.infinity) == "00:00:00", "invalid timer safe")
        check(TimeDisplay.session(3661) == "01:01:01", "timer format")
        check(Validation.form(email: "test@example.com", password: "12345678") == nil, "valid local form")
        check(Validation.form(email: "bad", password: "12345678") == .email, "invalid email rejected")
        check(Validation.form(email: "test@example.com", password: "123") == .password, "short password rejected")
        check(Validation.form(email: "test@example.com", password: "12345678", confirmation: "different") == .passwordMismatch, "password mismatch rejected")
        check(Validation.httpsURL("http://example.com") == nil, "cleartext URL rejected")
        check(Validation.httpsURL("https://user:pass@example.com") == nil, "credential URL rejected")
        check(Validation.httpsURL("https://example.com/path") != nil, "public HTTPS URL accepted")
        check(IntegrationConfiguration(channel: .storePreview).purchaseURL == nil, "store preview external purchase policy")
        check(IntegrationConfiguration(channel: .appStore).purchaseURL == nil, "app store external purchase policy")
        let auth = NotConfiguredAuthentication()
        for provider in IdentityProvider.allCases {
            let result = await auth.signIn(using: provider)
            check(result == .notConfigured, "auth placeholder cannot create account: \(provider)")
        }
        let recovery = await auth.requestPasswordReset(email: "test@example.com")
        check(recovery == .notConfigured, "recovery sends no email")
        print("PASS: \(passed) iOS core behavioral assertions (Foundation, no XCTest). Native UI/build not run.")
    }
}
