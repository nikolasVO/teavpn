import Foundation
import SwiftUI

private actor ControlledAuthentication: AuthenticationGateway {
    private var response: CheckedContinuation<IntegrationResult, Never>?
    private var started: CheckedContinuation<Void, Never>?
    private func pending() async -> IntegrationResult {
        await withCheckedContinuation { continuation in
            precondition(response == nil)
            response = continuation
            started?.resume(); started = nil
        }
    }
    func waitUntilStarted() async {
        if response != nil { return }
        await withCheckedContinuation { started = $0 }
    }
    func complete() {
        precondition(response != nil)
        let continuation = response; response = nil
        continuation?.resume(returning: .notConfigured)
    }
    func signIn(using provider: IdentityProvider) async -> IntegrationResult {
        await pending()
    }
    func requestPasswordReset(email: String) async -> IntegrationResult {
        await pending()
    }
}

/// Exercises the real app model on macOS using the SDK's SwiftUI framework.
/// It does not run or render the iOS app.
@main
@MainActor
struct ModelChecks {
    static var passed = 0
    static func check(_ condition: @autoclosure () -> Bool, _ message: String) {
        guard condition() else { fatalError("FAIL: " + message) }
        passed += 1
    }
    static func main() async throws {
        let suiteName = "tea.model.offline-checks." + UUID().uuidString
        let defaults = UserDefaults(suiteName: suiteName)!
        defer { defaults.removePersistentDomain(forName: suiteName) }
        let preferences = DefaultsSettingsRepository(defaults: defaults)
        let demo = OfflineDemoRepository(defaults: defaults)
        let model = AppModel(preferences: preferences, demoRepository: demo)
        model.settings.theme = .light
        model.settings.language = .en
        model.chooseServer("de", returnHome: false)
        model.enterDemo()
        check(model.inDemo && model.connection.phase == .disconnected, "enter demo without connecting")
        check(model.selectedServer.id == "de", "manual server selected")
        model.requestConnection()
        check(model.path.last == .permission && model.connection.phase == .disconnected, "first connection needs explanation")
        model.acceptDemoExplanation()
        check(model.connection.phase == .connecting && demo.load().explanationAccepted, "acknowledged demo connects")
        model.disconnect()
        try await Task.sleep(nanoseconds: 1_350_000_000)
        check(model.connection.phase == .disconnected, "cancelled async connection stays disconnected")
        model.requestConnection()
        try await Task.sleep(nanoseconds: 1_350_000_000)
        check(model.connection.phase == .demoActive && !model.connection.isTrafficProtected, "demo completes without protection")
        model.chooseServer("fi", returnHome: false)
        check(model.connection.phase == .disconnected && model.selectedServer.id == "fi", "server switch disconnects")
        model.settings.automaticServer = true
        check(model.selectedServer.id == "nl", "automatic server overrides saved manual server")
        model.requestConnection()
        check(model.connection.serverID == "nl", "engine uses displayed automatic server")
        model.setAccess(.expired)
        check(model.connection.phase == .disconnected, "access change disconnects")
        model.acceptDemoExplanation()
        check(model.connection.phase == .disconnected && model.path.last == .subscription, "expired access cannot connect from explanation")
        model.removeOtherDevices()
        check(model.devices.count == 1 && demo.load().otherDevicesRemoved, "local devices persisted")
        let expiry = model.exampleExpiry
        let restored = AppModel(preferences: preferences, demoRepository: demo)
        check(restored.access == .expired && restored.devices.count == 1, "app model restores demo data")
        check(restored.exampleExpiry == expiry && restored.connection.phase == .disconnected, "restart keeps expiry and starts disconnected")
        restored.setAccess(.active)
        restored.enterDemo()
        restored.requestConnection()
        check(restored.connection.phase == .connecting, "restart keeps explanation acknowledgement")
        restored.disconnect()
        let refresh = Task { await restored.refresh(true) }
        try await Task.sleep(nanoseconds: 10_000_000)
        check(restored.refreshing, "refresh starts")
        restored.logout()
        restored.enterDemo()
        await refresh.value
        check(restored.notice == nil && !restored.refreshing, "stale refresh cannot show notice after logout")
        check(restored.access == .active && restored.devices == DemoData.devices, "logout resets access and devices")
        check(!demo.load().explanationAccepted && !demo.load().otherDevicesRemoved, "logout clears saved demo acknowledgement and devices")
        check(restored.settings.theme == .light && restored.settings.language == .en, "logout preserves appearance and language")
        restored.requestConnection()
        check(restored.path.last == .permission && restored.connection.phase == .disconnected, "new demo requires explanation again")
        restored.resetLocalData()
        check(!restored.inDemo && restored.settings == UserSettings(), "delete local data resets settings and session")
        check(restored.connection.phase == .disconnected && restored.notice == nil, "delete local data stops connection and notices")
        let authentication = ControlledAuthentication()
        let authModel = AppModel(preferences: preferences, authentication: authentication, demoRepository: demo)
        authModel.navigate(.registration)
        authModel.navigate(.login)
        authModel.navigate(.registration)
        authModel.navigate(.login)
        check(authModel.path == [.login], "auth entry switches replace sibling route")
        authModel.navigate(.passwordReset)
        check(authModel.path == [.login, .passwordReset], "password recovery keeps login Back route")
        authModel.goBack()
        check(authModel.path == [.login], "back from recovery returns to login")
        authModel.goBack()
        check(authModel.path.isEmpty && !authModel.inDemo, "back from auth returns to welcome")
        authModel.navigate(.login)
        let delayedSignIn = Task { await authModel.signIn(.google) }
        await authentication.waitUntilStarted()
        authModel.enterDemo()
        await authentication.complete()
        await delayedSignIn.value
        check(authModel.notice == nil && authModel.inDemo, "entering demo discards pending auth response")
        authModel.logout()
        authModel.navigate(.passwordReset)
        let delayedRecovery = Task { await authModel.resetPassword(email: "demo@example.com") }
        await authentication.waitUntilStarted()
        authModel.enterDemo()
        await authentication.complete()
        await delayedRecovery.value
        check(authModel.notice == nil && authModel.inDemo, "entering demo discards pending recovery response")
        authModel.logout()
        authModel.navigate(.login)
        let cancelledAuth = Task { await authModel.signIn(.apple) }
        await authentication.waitUntilStarted()
        cancelledAuth.cancel()
        await authentication.complete()
        await cancelledAuth.value
        check(authModel.notice == nil, "cancelled authentication does not show an alert")
        let navigatedAuth = Task { await authModel.signIn(.google) }
        await authentication.waitUntilStarted()
        authModel.navigate(.registration)
        await authentication.complete()
        await navigatedAuth.value
        check(authModel.notice == nil, "leaving auth form discards its pending response")
        authModel.navigate(.login)
        let returnedAuth = Task { await authModel.signIn(.google) }
        await authentication.waitUntilStarted()
        authModel.navigate(.registration)
        authModel.navigate(.login)
        await authentication.complete()
        await returnedAuth.value
        check(authModel.notice == nil, "leaving and returning to same auth form discards its old response")
        let failedBrowser = OpenURLAction { _ in .discarded }
        authModel.open(URL(string: "https://example.com"), using: failedBrowser, feature: "Website")
        authModel.goBack()
        try await Task.sleep(nanoseconds: 10_000_000)
        check(authModel.notice == nil, "back from auth discards pending external-link failure")
        authModel.open(URL(string: "https://example.com"), using: failedBrowser, feature: "Website")
        authModel.enterDemo()
        try await Task.sleep(nanoseconds: 10_000_000)
        check(authModel.notice == nil, "entering demo discards pending external-link failure")
        authModel.open(URL(string: "https://example.com"), using: failedBrowser, feature: "Website")
        authModel.logout()
        try await Task.sleep(nanoseconds: 10_000_000)
        check(authModel.notice == nil && !authModel.inDemo, "logout discards pending external-link failure")
        authModel.enterDemo()
        authModel.open(URL(string: "https://example.com"), using: failedBrowser, feature: "Website")
        try await Task.sleep(nanoseconds: 10_000_000)
        check(authModel.notice != nil, "current external-link failure still displays an alert")
        authModel.logout()
        authModel.settings.connectOnLaunch = true
        authModel.enterDemo()
        check(authModel.path.last == .permission && authModel.connection.phase == .disconnected, "autostart still requires explanation after logout")
        authModel.acceptDemoExplanation()
        authModel.disconnect()
        let autostart = AppModel(preferences: preferences, demoRepository: demo)
        autostart.enterDemo()
        check(autostart.connection.phase == .connecting, "autostart uses restored acknowledgement")
        autostart.disconnect()
        autostart.logout()
        await autostart.refresh(true)
        check(!autostart.refreshing && autostart.notice == nil, "refresh outside demo has no effect")
        print("PASS: \(passed) iOS AppModel behavioral assertions (macOS SwiftUI, no iOS UI/build).")
    }
}
