import XCTest
import Foundation
@testable import TeaCore

private let routerJSON = #"{"id":"router_1","name":"Home","model":"Xiaomi RD23","online":true,"management_available":true,"can_set_country":true,"enabled":false,"connected":false,"country":"NL","bypass_domains":[],"observed_at":"2026-11-06T12:00:00Z","countries":[{"id":"NL","name":"Нидерланды"},{"id":"DE","name":"Германия"}]}"#
private func sampleRouter(online: Bool = true, enabled: Bool = false, supportsCountry: Bool = true, country: String = "NL") -> AccountRouter {
    try! JSONDecoder().decode(AccountRouter.self, from: Data(routerJSON.replacingOccurrences(of: "\"online\":true", with: "\"online\":\(online)").replacingOccurrences(of: "\"enabled\":false", with: "\"enabled\":\(enabled)").replacingOccurrences(of: "\"can_set_country\":true", with: "\"can_set_country\":\(supportsCountry)").replacingOccurrences(of: "\"country\":\"NL\"", with: "\"country\":\"\(country)\"").utf8))
}
private func sampleCommand(_ status: String, action: RouterAction = .vpnEnable) -> RouterCommand {
    RouterCommand(id: "command_1", action: action.rawValue, status: status, createdAt: "2026-11-06T12:00:00Z", finishedAt: nil, errorCode: nil)
}
private final class MemoryRouterStore: RouterCredentialStore {
    var value: RouterCredential?
    var failSave = false
    init(authenticated: Bool = true) { value = authenticated ? .init(token: "test-token", email: "test@example.com") : nil }
    func load() throws -> RouterCredential? { value }
    func save(_ credential: RouterCredential) throws { if failSave { throw RouterIssue.storage }; value = credential }
    func clear() throws { value = nil }
}
private actor FakeRouterAPI: RouterAPI {
    var value = sampleRouter()
    var postCount = 0
    var pollCount = 0
    var keys: [UUID] = []
    var requestedCountries: [String?] = []
    var lastAction: RouterAction = .vpnEnable
    var listDelay: UInt64 = 0
    var postDelay: UInt64 = 0
    var postError: RouterIssue?
    var listError: RouterIssue?
    var finalStatus = "succeeded"
    var observeMutation = true
    var lastDomain: String?
    func configure(online: Bool = true, enabled: Bool = false, supportsCountry: Bool = true, country: String = "NL", listDelay: UInt64 = 0, postDelay: UInt64 = 0, postError: RouterIssue? = nil, listError: RouterIssue? = nil, finalStatus: String = "succeeded", observeMutation: Bool = true) {
        value = sampleRouter(online: online, enabled: enabled, supportsCountry: supportsCountry, country: country); self.listDelay = listDelay; self.postDelay = postDelay
        self.postError = postError; self.listError = listError; self.finalStatus = finalStatus; self.observeMutation = observeMutation
    }
    func login(email: String, password: String) async throws -> RouterLogin {
        if postDelay > 0 { try? await Task.sleep(nanoseconds: postDelay) }
        return .init(token: "fresh-test-token", user: .init(id: "user1", email: email))
    }
    func list(token: String) async throws -> [AccountRouter] {
        if listDelay > 0 { try? await Task.sleep(nanoseconds: listDelay) }
        if let listError { throw listError }; return [value]
    }
    func router(id: String, token: String) async throws -> AccountRouter { value }
    func command(routerID: String, action: RouterAction, domain: String?, country: String?, key: UUID, token: String) async throws -> RouterCommand {
        postCount += 1; keys.append(key); requestedCountries.append(country); lastAction = action; lastDomain = domain
        if postDelay > 0 { try? await Task.sleep(nanoseconds: postDelay) }
        if let postError { throw postError }
        return sampleCommand("queued", action: action)
    }
    func command(routerID: String, id: String, token: String) async throws -> RouterCommand {
        pollCount += 1
        if observeMutation && finalStatus == "succeeded" && lastAction != .setCountry {
            var json = try JSONSerialization.jsonObject(with: JSONEncoder().encode(value)) as! [String: Any]
            switch lastAction {
            case .vpnEnable: json["enabled"] = true
            case .vpnDisable: json["enabled"] = false
            case .bypassAdd: json["bypass_domains"] = value.bypassDomains + (lastDomain.map { [$0] } ?? [])
            case .bypassRemove: json["bypass_domains"] = value.bypassDomains.filter { $0 != lastDomain }
            case .setCountry, .lanVpnEnable, .lanVpnDisable: break
            }
            value = try JSONDecoder().decode(AccountRouter.self, from: JSONSerialization.data(withJSONObject: json))
        }
        return sampleCommand(finalStatus, action: lastAction)
    }
    func counts() -> (Int, Int) { (postCount, pollCount) }
    func submittedKeys() -> [UUID] { keys }
    func submittedCountries() -> [String?] { requestedCountries }
}

final class RouterDomainTests: XCTestCase {
    func testDomainNormalizationAndSubdomains() throws {
        XCTAssertEqual(try RouterDomain.normalize("  EXAMPLE.com \n"), "example.com")
        XCTAssertEqual(try RouterDomain.normalize("a.b.example.com"), "a.b.example.com")
        XCTAssertEqual(try RouterDomain.normalize("xn--e1afmkfd.xn--p1ai"), "xn--e1afmkfd.xn--p1ai")
        XCTAssertEqual(try RouterDomain.normalize("ПРИМЕР.РФ"), "xn--e1afmkfd.xn--p1ai")
        XCTAssertEqual(try RouterDomain.normalize("example.com."), "example.com")
    }
    func testRejectsURLPathsWildcardIPsAndInvalidLabels() {
        for value in ["", "example", "https://example.com", "example.com/path", "a@example.com", "example.com:443", "*.example.com", "127.0.0.1", "::1", "example.com?x", "-bad.com", "bad-.com", "a..com", "abc.123", "exa\u{200B}mple.com", "exa\u{0000}mple.com", "exam\u{202E}ple.com", "a b.com", String(repeating: "a", count: 64) + ".com"] {
            XCTAssertThrowsError(try RouterDomain.normalize(value), value)
        }
    }
    func testUnknownReceiptFailsClosed() {
        XCTAssertEqual(RouterCommandState(status: "succeeded"), .succeeded)
        XCTAssertEqual(RouterCommandState(status: "claimed"), .pending)
        XCTAssertEqual(RouterCommandState(status: "leased"), .pending)
        XCTAssertEqual(RouterCommandState(status: "unexpected-new-status"), .unknown)
    }
    func testRouterDecodesServerFields() throws {
        let router = sampleRouter()
        XCTAssertTrue(router.canControl); XCTAssertFalse(router.enabled)
        XCTAssertEqual(router.countries.first?.id, "NL")
        XCTAssertFalse(sampleRouter(online: false).canControl)
    }
    func testThreeNetworksAndLanDecodeWithoutChangingVpnState() throws {
        var fields = try JSONSerialization.jsonObject(with: Data(routerJSON.utf8)) as! [String: Any]
        fields["can_set_lan_vpn"] = true
        fields["networks"] = ["split_configured": true, "ssid_2g": "tea_2.4", "ssid_5g": "tea_5", "ssid_vpn": "teavpn_5", "lan_vpn": true] as [String: Any]
        let router = try JSONDecoder().decode(AccountRouter.self, from: JSONSerialization.data(withJSONObject: fields))
        XCTAssertEqual(router.networks?.ssidVpn, "teavpn_5")
        XCTAssertEqual(router.networks?.lanVpn, true)
        XCTAssertEqual(router.canSetLanVpn, true)
        XCTAssertFalse(router.enabled)
        XCTAssertNil(sampleRouter().networks)
        XCTAssertNil(sampleRouter().canSetLanVpn)
    }
    func testAbsentObservedSnapshotCannotBeControlled() throws {
        let data = Data(routerJSON.replacingOccurrences(of: "\"observed_at\":\"2026-11-06T12:00:00Z\"", with: "\"observed_at\":null").utf8)
        let router = try JSONDecoder().decode(AccountRouter.self, from: data)
        XCTAssertTrue(router.online); XCTAssertFalse(router.canControl)
    }
    func testIDsCannotChangeURLPathOrOrigin() {
        for value in ["../other", "https://evil.test", "router?x", "a/b", "", "a%2fb", String(repeating: "x", count: 129)] {
            XCTAssertThrowsError(try RouterHTTPClient.safeID(value))
        }
        XCTAssertEqual(try RouterHTTPClient.safeID("router_1-ab"), "router_1-ab")
    }
    func testOldServerAndLegacyPendingDecodeWithoutCountrySupport() throws {
        var fields = try JSONSerialization.jsonObject(with: Data(routerJSON.utf8)) as! [String: Any]
        fields.removeValue(forKey: "can_set_country"); fields.removeValue(forKey: "countries")
        let legacy = String(data: try JSONSerialization.data(withJSONObject: fields), encoding: .utf8)!
        let legacyRouter = try JSONDecoder().decode(AccountRouter.self, from: Data(legacy.utf8))
        XCTAssertNil(legacyRouter.canSetCountry); XCTAssertTrue(legacyRouter.countries.isEmpty)
        let pending = #"{"routerID":"router_1","action":"vpn_enable","domain":null,"key":"11111111-1111-4111-8111-111111111111","commandID":null}"#
        let decoded = try JSONDecoder().decode(RouterPendingCommand.self, from: Data(pending.utf8))
        XCTAssertNil(decoded.country); XCTAssertEqual(decoded.action, .vpnEnable)
        for value in ["nl", "DE ", "../DE", "", "ＤＥ", "USA"] { XCTAssertThrowsError(try RouterCountryCode.validate(value)) }
        XCTAssertEqual(try RouterCountryCode.validate("DE"), "DE")
    }
}

@MainActor
final class RouterAccountTests: XCTestCase {
    private func finish(_ model: RouterAccountModel) async throws {
        for _ in 0..<100 where model.busy { try await Task.sleep(nanoseconds: 1_000_000) }
        XCTAssertFalse(model.busy)
    }
    func testRealLoginStoresOnlySessionAndLoadsRouters() async {
        let store = MemoryRouterStore(authenticated: false); let api = FakeRouterAPI()
        let model = RouterAccountModel(api: api, store: store)
        await model.login(email: " TEST@example.com ", password: "not-persisted")
        XCTAssertTrue(model.authenticated); XCTAssertEqual(store.value?.email, "test@example.com")
        await model.refresh(); XCTAssertEqual(model.selected?.id, "router_1")
    }
    func testLeavingSignInRejectsLateResponse() async throws {
        let api = FakeRouterAPI(); await api.configure(postDelay: 25_000_000)
        let store = MemoryRouterStore(authenticated: false)
        let model = RouterAccountModel(api: api, store: store)
        let task = Task { await model.login(email: "test@example.com", password: "not-saved") }
        try await Task.sleep(nanoseconds: 1_000_000); model.cancelSignIn(); await task.value
        XCTAssertFalse(model.authenticated); XCTAssertNil(store.value); XCTAssertFalse(model.signingIn)
    }
    func testCredentialSaveFailureDoesNotCreateMemoryOnlySession() async {
        let store = MemoryRouterStore(authenticated: false); store.failSave = true
        let model = RouterAccountModel(api: FakeRouterAPI(), store: store)
        await model.login(email: "test@example.com", password: "not-persisted")
        XCTAssertFalse(model.authenticated); XCTAssertEqual(model.issue, .storage)
    }
    func testCommandNeverOptimisticallyChangesActualState() async throws {
        let api = FakeRouterAPI(); await api.configure(postDelay: 20_000_000, observeMutation: false)
        let model = RouterAccountModel(api: api, store: MemoryRouterStore(), pollNanoseconds: 1, maxPolls: 2)
        await model.refresh(); model.submit(.vpnEnable)
        XCTAssertTrue(model.busy); XCTAssertFalse(model.selected!.enabled); XCTAssertFalse(model.canMutate)
        try await finish(model)
        XCTAssertEqual(model.lastCommand?.state, .succeeded)
        // Even a successful receipt cannot invent an enabled snapshot or unlock mutations.
        XCTAssertFalse(model.selected!.enabled)
        XCTAssertTrue(model.hasPendingCommand); XCTAssertTrue(model.commandUnconfirmed)
        let counts = await api.counts(); XCTAssertEqual(counts.0, 1); XCTAssertEqual(counts.1, 1)
    }
    func testBypassAcknowledgementNeedsObservedDomainList() async throws {
        let api = FakeRouterAPI(); await api.configure(observeMutation: false)
        let model = RouterAccountModel(api: api, store: MemoryRouterStore(), pollNanoseconds: 1)
        await model.refresh(); model.submit(.bypassAdd, domain: "example.com"); try await finish(model)
        XCTAssertTrue(model.hasPendingCommand); XCTAssertEqual(model.issue, .uncertain)
        XCTAssertFalse(model.selected!.bypassDomains.contains("example.com"))
        await api.configure(); model.resumePending(); try await finish(model)
        XCTAssertTrue(model.selected!.bypassDomains.contains("example.com")); XCTAssertFalse(model.hasPendingCommand)
    }
    func testBoundedPendingPollingNeverResubmitsPOST() async throws {
        let api = FakeRouterAPI(); await api.configure(finalStatus: "queued")
        let model = RouterAccountModel(api: api, store: MemoryRouterStore(), pollNanoseconds: 1, maxPolls: 2)
        await model.refresh(); model.submit(.vpnEnable); try await finish(model)
        XCTAssertTrue(model.commandUnconfirmed); XCTAssertEqual(model.issue, .uncertain)
        XCTAssertTrue(model.hasPendingCommand); XCTAssertFalse(model.canMutate)
        model.submit(.vpnEnable) // A second tap cannot create another command while the first is unresolved.
        let counts = await api.counts(); XCTAssertEqual(counts.0, 1); XCTAssertEqual(counts.1, 2)
    }
    func testLostPOSTAcknowledgementDoesNotRetry() async throws {
        let api = FakeRouterAPI(); await api.configure(postError: .network)
        let model = RouterAccountModel(api: api, store: MemoryRouterStore(), pollNanoseconds: 1)
        await model.refresh(); model.submit(.vpnEnable); try await finish(model)
        XCTAssertTrue(model.commandUnconfirmed); XCTAssertEqual(model.issue, .uncertain)
        let counts = await api.counts(); XCTAssertEqual(counts.0, 1); XCTAssertEqual(counts.1, 0)
    }
    func testRelaunchResolvesLostAcknowledgementWithSamePersistedKey() async throws {
        let api = FakeRouterAPI(); await api.configure(postError: .network)
        let store = MemoryRouterStore()
        let first = RouterAccountModel(api: api, store: store, pollNanoseconds: 1)
        await first.refresh(); first.submit(.vpnEnable); try await finish(first)
        let key = store.value?.pending?.key
        XCTAssertNotNil(key)
        await api.configure()
        let restored = RouterAccountModel(api: api, store: store, pollNanoseconds: 1)
        await restored.refresh(); XCTAssertFalse(restored.canMutate)
        restored.resumePending(); try await finish(restored)
        let keys = await api.submittedKeys()
        XCTAssertEqual(keys.count, 2); XCTAssertEqual(keys.first, keys.last)
        XCTAssertFalse(restored.hasPendingCommand); XCTAssertNil(store.value?.pending)
    }
    func testRelaunchPendingReceiptOnlyUsesGET() async throws {
        let api = FakeRouterAPI(); await api.configure(finalStatus: "queued")
        let store = MemoryRouterStore()
        let first = RouterAccountModel(api: api, store: store, pollNanoseconds: 1, maxPolls: 1)
        await first.refresh(); first.submit(.vpnEnable); try await finish(first)
        XCTAssertEqual(store.value?.pending?.commandID, "command_1")
        await api.configure(finalStatus: "succeeded")
        let restored = RouterAccountModel(api: api, store: store, pollNanoseconds: 1)
        XCTAssertEqual(restored.selectedID, "router_1")
        await restored.refresh(); restored.resumePending(); try await finish(restored)
        let counts = await api.counts(); XCTAssertEqual(counts.0, 1)
        XCTAssertFalse(restored.hasPendingCommand)
    }
    func testLeasedAndUnrecognizedStatesCannotBeClearedAsTerminal() async throws {
        for status in ["leased", "new_unrecognized_status"] {
            let api = FakeRouterAPI(); await api.configure(finalStatus: status)
            let model = RouterAccountModel(api: api, store: MemoryRouterStore(), pollNanoseconds: 1, maxPolls: 1)
            await model.refresh(); model.submit(.vpnEnable); try await finish(model)
            XCTAssertTrue(model.hasPendingCommand); XCTAssertFalse(model.canMutate)
            await model.reconcileUnknown()
            XCTAssertTrue(model.hasPendingCommand); XCTAssertFalse(model.canMutate)
            let counts = await api.counts(); XCTAssertEqual(counts.0, 1)
        }
    }
    func testUnknownTerminalNeedsExplicitReconciliation() async throws {
        let api = FakeRouterAPI(); await api.configure(finalStatus: "unknown")
        let model = RouterAccountModel(api: api, store: MemoryRouterStore(), pollNanoseconds: 1)
        await model.refresh(); model.submit(.vpnEnable); try await finish(model)
        XCTAssertTrue(model.hasPendingCommand); XCTAssertFalse(model.canMutate)
        await model.refresh(); XCTAssertTrue(model.hasPendingCommand)
        await model.reconcileUnknown(); XCTAssertFalse(model.hasPendingCommand); XCTAssertTrue(model.canMutate)
        let counts = await api.counts(); XCTAssertEqual(counts.0, 1)
    }
    func testPersistingIntentFailurePreventsPOST() async {
        let api = FakeRouterAPI(); let store = MemoryRouterStore(); store.failSave = true
        let model = RouterAccountModel(api: api, store: store)
        await model.refresh(); model.submit(.vpnEnable)
        XCTAssertEqual(model.issue, .storage)
        let counts = await api.counts(); XCTAssertEqual(counts.0, 0)
    }
    func testExplicitPOSTRejectionsClearIntentAndAllowIntentionalRetry() async throws {
        for rejection in [RouterIssue.forbidden, .conflict, .invalidDomain, .notFound] {
            let api = FakeRouterAPI(); await api.configure(postError: rejection)
            let store = MemoryRouterStore()
            let model = RouterAccountModel(api: api, store: store, pollNanoseconds: 1)
            await model.refresh(); model.submit(.vpnEnable); try await finish(model)
            XCTAssertFalse(model.hasPendingCommand); XCTAssertNil(store.value?.pending)
            XCTAssertEqual(model.issue, rejection); XCTAssertTrue(model.canMutate)
            await api.configure(); model.submit(.vpnEnable); try await finish(model)
            XCTAssertEqual(model.lastCommand?.state, .succeeded)
            let keys = await api.submittedKeys(); XCTAssertEqual(keys.count, 2); XCTAssertFalse(keys[0] == keys[1])
        }
    }
    func testLostAcknowledgementThen429KeepsSamePersistedKey() async throws {
        let api = FakeRouterAPI(); await api.configure(postError: .network)
        let store = MemoryRouterStore()
        let model = RouterAccountModel(api: api, store: store, pollNanoseconds: 1)
        await model.refresh(); model.submit(.vpnEnable); try await finish(model)
        let key = store.value?.pending?.key
        await api.configure(postError: .rateLimited); model.resumePending(); try await finish(model)
        XCTAssertEqual(store.value?.pending?.key, key); XCTAssertTrue(model.hasPendingCommand)
        XCTAssertEqual(model.issue, .rateLimited); XCTAssertFalse(model.canMutate)
        await api.configure(); model.resumePending(); try await finish(model)
        XCTAssertFalse(model.hasPendingCommand)
        let keys = await api.submittedKeys(); XCTAssertEqual(keys.count, 3); XCTAssertTrue(keys.allSatisfy { $0 == key })
    }
    func testSlowPOSTConsumesWallBudgetWithoutStartingPollRequests() async throws {
        let api = FakeRouterAPI(); await api.configure(postDelay: 20_000_000)
        let model = RouterAccountModel(api: api, store: MemoryRouterStore(), pollNanoseconds: 1, maxPolls: 90, pollTimeoutNanoseconds: 1_000_000)
        await model.refresh(); model.submit(.vpnEnable); try await finish(model)
        XCTAssertTrue(model.hasPendingCommand); XCTAssertTrue(model.commandUnconfirmed); XCTAssertFalse(model.canMutate)
        let counts = await api.counts(); XCTAssertEqual(counts.0, 1); XCTAssertEqual(counts.1, 0)
    }
    func testOfflineAndInvalidDomainDoNotSendCommand() async {
        let api = FakeRouterAPI(); await api.configure(online: false)
        let model = RouterAccountModel(api: api, store: MemoryRouterStore())
        await model.refresh(); model.submit(.vpnEnable)
        await api.configure(); await model.refresh(); model.submit(.bypassAdd, domain: "https://example.com")
        XCTAssertEqual(model.issue, .invalidDomain)
        let counts = await api.counts(); XCTAssertEqual(counts.0, 0)
    }
    func testUnauthorizedRefreshClearsKeychainSession() async {
        let api = FakeRouterAPI(); await api.configure(listError: .unauthenticated)
        let store = MemoryRouterStore(); let model = RouterAccountModel(api: api, store: store)
        await model.refresh()
        XCTAssertFalse(model.authenticated); XCTAssertNil(store.value); XCTAssertTrue(model.routers.isEmpty)
        XCTAssertEqual(model.issue, .unauthenticated)
    }
    func testLogoutRejectsLateRefreshResponse() async throws {
        let api = FakeRouterAPI(); await api.configure(listDelay: 25_000_000)
        let model = RouterAccountModel(api: api, store: MemoryRouterStore())
        let task = Task { await model.refresh() }
        try await Task.sleep(nanoseconds: 1_000_000); model.logout(); await task.value
        XCTAssertFalse(model.authenticated); XCTAssertTrue(model.routers.isEmpty); XCTAssertFalse(model.refreshing)
    }
    func testLogoutRejectsLateCommandResponse() async throws {
        let api = FakeRouterAPI(); await api.configure(postDelay: 25_000_000)
        let model = RouterAccountModel(api: api, store: MemoryRouterStore(), pollNanoseconds: 1)
        await model.refresh(); model.submit(.vpnEnable)
        try await Task.sleep(nanoseconds: 1_000_000); model.logout()
        try await Task.sleep(nanoseconds: 40_000_000)
        XCTAssertFalse(model.authenticated); XCTAssertNil(model.lastCommand); XCTAssertTrue(model.routers.isEmpty); XCTAssertFalse(model.busy)
    }
    func testFailedCommandIsNotPresentedAsSuccess() async throws {
        let api = FakeRouterAPI(); await api.configure(finalStatus: "failed")
        let model = RouterAccountModel(api: api, store: MemoryRouterStore(), pollNanoseconds: 1)
        await model.refresh(); model.submit(.vpnEnable); try await finish(model)
        XCTAssertEqual(model.lastCommand?.state, .failed); XCTAssertFalse(model.selected!.enabled)
    }
    func testCountrySelectionRequiresCapabilityAndActualCountryCatalog() async throws {
        let api = FakeRouterAPI(); let model = RouterAccountModel(api: api, store: MemoryRouterStore())
        await api.configure(supportsCountry: false); await model.refresh()
        XCTAssertFalse(model.canSelectCountry); model.submit(.setCountry, country: "DE")
        await api.configure(); await model.refresh(); XCTAssertTrue(model.canSelectCountry)
        for value in ["nl", "FI", "DE ", "USA"] { model.submit(.setCountry, country: value); XCTAssertEqual(model.issue, .invalidCountry) }
        model.submit(.setCountry, country: "NL") // No redundant change of the observed current country.
        let counts = await api.counts(); XCTAssertEqual(counts.0, 0); XCTAssertFalse(model.hasPendingCommand)
    }
    func testCountrySuccessRequiresObservedSnapshotAndPreservesVpnState() async throws {
        let api = FakeRouterAPI(); let store = MemoryRouterStore()
        let model = RouterAccountModel(api: api, store: store, pollNanoseconds: 1)
        await model.refresh(); model.submit(.setCountry, country: "DE")
        XCTAssertEqual(model.selected?.country, "NL"); XCTAssertFalse(model.selected!.enabled)
        try await finish(model)
        XCTAssertTrue(model.hasPendingCommand); XCTAssertTrue(model.commandUnconfirmed)
        XCTAssertEqual(model.selected?.country, "NL"); XCTAssertEqual(store.value?.pending?.country, "DE")
        await api.configure(country: "DE"); model.resumePending(); try await finish(model)
        XCTAssertEqual(model.selected?.country, "DE"); XCTAssertFalse(model.selected!.enabled)
        XCTAssertFalse(model.hasPendingCommand)
        let counts = await api.counts(); XCTAssertEqual(counts.0, 1)
    }
    func testCountryIntentSurvivesRelaunchAndLostReplyWithSameParameters() async throws {
        let api = FakeRouterAPI(); await api.configure(postError: .network)
        let store = MemoryRouterStore(); let first = RouterAccountModel(api: api, store: store, pollNanoseconds: 1)
        await first.refresh(); first.submit(.setCountry, country: "DE"); try await finish(first)
        let key = store.value?.pending?.key
        let saved = try JSONEncoder().encode(store.value!)
        store.value = try JSONDecoder().decode(RouterCredential.self, from: saved)
        await api.configure(country: "DE")
        let restored = RouterAccountModel(api: api, store: store, pollNanoseconds: 1)
        await restored.refresh(); restored.resumePending(); try await finish(restored)
        let keys = await api.submittedKeys(); let countries = await api.submittedCountries()
        XCTAssertEqual(keys, [key!, key!]); XCTAssertEqual(countries, ["DE", "DE"])
        XCTAssertEqual(restored.selected?.country, "DE"); XCTAssertFalse(restored.hasPendingCommand)
    }
}

private final class RouterURLProtocol: URLProtocol {
    static var handler: ((URLRequest) throws -> (Int, Data))?
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        do {
            let (status, data) = try Self.handler!(request)
            let response = HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: "HTTP/1.1", headerFields: ["Content-Type": "application/json"])!
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: data); client?.urlProtocolDidFinishLoading(self)
        } catch { client?.urlProtocol(self, didFailWithError: error) }
    }
    override func stopLoading() {}
}
final class RouterHTTPTests: XCTestCase {
    override func tearDown() { RouterURLProtocol.handler = nil; super.tearDown() }
    private func client() -> RouterHTTPClient {
        let config = URLSessionConfiguration.ephemeral; config.protocolClasses = [RouterURLProtocol.self]
        return RouterHTTPClient(session: URLSession(configuration: config))
    }
    func testListUsesExactHTTPSOriginAndBearerHeader() async throws {
        RouterURLProtocol.handler = { request in
            XCTAssertEqual(request.url?.absoluteString, "https://teavpn.cc/api/router/v1/account/routers")
            XCTAssertEqual(request.value(forHTTPHeaderField: "Authorization"), "Bearer test-token")
            XCTAssertEqual(request.value(forHTTPHeaderField: "Cache-Control"), "no-store")
            return (200, Data(("{\"routers\":[" + routerJSON + "]}").utf8))
        }
        let routers = try await client().list(token: "test-token"); XCTAssertEqual(routers.count, 1)
    }
    func testCommandUsesExactActionDomainAndIdempotencyKey() async throws {
        let key = UUID()
        RouterURLProtocol.handler = { request in
            XCTAssertEqual(request.httpMethod, "POST")
            XCTAssertEqual(request.url?.path, "/api/router/v1/account/routers/router_1/commands")
            let data: Data
            if let body = request.httpBody { data = body }
            else if let stream = request.httpBodyStream {
                stream.open(); defer { stream.close() }; var all = Data(); var bytes = [UInt8](repeating: 0, count: 4096)
                while stream.hasBytesAvailable { let count = stream.read(&bytes, maxLength: bytes.count); if count <= 0 { break }; all.append(contentsOf: bytes.prefix(count)) }
                data = all
            } else { XCTFail("missing command body"); data = Data() }
            let body = try JSONSerialization.jsonObject(with: data) as! [String: Any]
            XCTAssertEqual(body["action"] as? String, "bypass_add")
            XCTAssertEqual(body["idempotency_key"] as? String, key.uuidString)
            XCTAssertEqual((body["parameters"] as? [String: String])?["domain"], "example.com")
            return (202, Data(#"{"command":{"id":"command_1","action":"bypass_add","status":"queued","created_at":"2026-11-06T12:00:00Z"}}"#.utf8))
        }
        let result = try await client().command(routerID: "router_1", action: .bypassAdd, domain: " EXAMPLE.COM ", key: key, token: "test-token")
        XCTAssertEqual(result.action, "bypass_add"); XCTAssertEqual(result.state, .pending)
    }
    func testCountryCommandUsesOnlyCanonicalCountryAndSameNonce() async throws {
        let key = UUID(uuidString: "11111111-1111-4111-8111-111111111111")!
        RouterURLProtocol.handler = { request in
            XCTAssertEqual(request.url?.absoluteString, "https://teavpn.cc/api/router/v1/account/routers/router_1/commands")
            let data: Data
            if let body = request.httpBody { data = body }
            else if let stream = request.httpBodyStream {
                stream.open(); defer { stream.close() }; var result = Data(); var buffer = [UInt8](repeating: 0, count: 4096)
                while stream.hasBytesAvailable { let count = stream.read(&buffer, maxLength: buffer.count); if count <= 0 { break }; result.append(buffer, count: count) }
                data = result
            } else { throw RouterIssue.invalidResponse }
            let body = try JSONSerialization.jsonObject(with: data) as! [String: Any]
            XCTAssertEqual(body["action"] as? String, "set_country")
            XCTAssertEqual(body["parameters"] as? [String: String], ["country": "DE"])
            XCTAssertEqual(body["idempotency_key"] as? String, key.uuidString)
            return (202, Data(#"{"command":{"id":"command_1","action":"set_country","status":"queued","created_at":"2026-11-06T12:00:00Z"}}"#.utf8))
        }
        _ = try await client().command(routerID: "router_1", action: .setCountry, domain: nil, country: "DE", key: key, token: "test-token")
        RouterURLProtocol.handler = { _ in XCTFail("Invalid country reached the network"); return (200, Data()) }
        do { _ = try await client().command(routerID: "router_1", action: .setCountry, domain: nil, country: "de", key: key, token: "test-token"); XCTFail("lowercase country accepted") }
        catch { XCTAssertEqual(error as? RouterIssue, .invalidCountry) }
    }
    func testDetailCannotReturnAnotherRoutersSnapshot() async {
        RouterURLProtocol.handler = { _ in (200, Data(("{\"router\":" + routerJSON.replacingOccurrences(of: "router_1", with: "router_2") + "}").utf8)) }
        do { _ = try await client().router(id: "router_1", token: "test-token"); XCTFail("wrong router accepted") }
        catch { XCTAssertEqual(error as? RouterIssue, .invalidResponse) }
    }
    func testRedirectDelegateNeverForwardsCredentials() {
        let session = URLSession(configuration: .ephemeral)
        defer { session.invalidateAndCancel() }
        let delegate = RouterRedirectGuard()
        let source = URL(string: "https://teavpn.cc/api/router/v1/account/routers")!
        var redirected = URLRequest(url: URL(string: "https://other.example/steal")!)
        redirected.setValue("Bearer test-token", forHTTPHeaderField: "Authorization")
        let response = HTTPURLResponse(url: source, statusCode: 302, httpVersion: nil, headerFields: ["Location": redirected.url!.absoluteString])!
        delegate.urlSession(session, task: session.dataTask(with: source), willPerformHTTPRedirection: response, newRequest: redirected) { request in XCTAssertNil(request) }
    }
    func testRedirectResponseIsRejectedWithoutInterpretingBody() async {
        RouterURLProtocol.handler = { _ in (302, Data("{}".utf8)) }
        do { _ = try await client().list(token: "test-token"); XCTFail("redirect accepted") }
        catch { XCTAssertEqual(error as? RouterIssue, .invalidResponse) }
    }
    func testUnknownUnauthorizedAndOversizeResponsesAreSafeErrors() async {
        for (status, body, issue) in [(401, "private error", RouterIssue.unauthenticated), (429, "private rate limit", .rateLimited), (200, "secret malformed response", .invalidResponse), (200, String(repeating: "x", count: 524289), .invalidResponse)] {
            RouterURLProtocol.handler = { _ in (status, Data(body.utf8)) }
            do { _ = try await client().list(token: "test-token"); XCTFail("response accepted") }
            catch { XCTAssertEqual(error as? RouterIssue, issue) }
        }
    }
    func testHeaderInjectionRejectedBeforeNetwork() async {
        RouterURLProtocol.handler = { _ in XCTFail("network attempted"); return (200, Data()) }
        do { _ = try await client().list(token: "bad\r\nX-Header: value"); XCTFail("injected token accepted") }
        catch { XCTAssertEqual(error as? RouterIssue, .unauthenticated) }
    }
}
