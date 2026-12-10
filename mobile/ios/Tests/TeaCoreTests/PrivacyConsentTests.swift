import XCTest
@testable import TeaCore

final class PrivacyConsentTests: XCTestCase {
    private var suiteName: String!
    private var defaults: UserDefaults!
    override func setUp() {
        suiteName = "privacy.tests." + UUID().uuidString
        defaults = UserDefaults(suiteName: suiteName)!
    }
    override func tearDown() { defaults.removePersistentDomain(forName: suiteName) }
    func testFreshInstallAndLegacyVPNFlagDoNotGrantConsent() {
        let store = PrivacyConsentStore(defaults: defaults)
        XCTAssertFalse(store.accepted)
        defaults.set(true, forKey: "phoneVPN.dataDisclosureAccepted.v2")
        XCTAssertFalse(store.accepted)
    }
    func testExplicitAcceptancePersistsAcrossLaunches() {
        PrivacyConsentStore(defaults: defaults).accept()
        XCTAssertTrue(PrivacyConsentStore(defaults: defaults).accepted)
    }
    func testChangedDisclosureRequiresNewDecision() {
        PrivacyConsentStore(defaults: defaults, version: "previous").accept()
        XCTAssertFalse(PrivacyConsentStore(defaults: defaults).accepted)
    }
    func testDeclineRemovesOnlyConsent() {
        defaults.set("retain", forKey: "another-preference")
        let store = PrivacyConsentStore(defaults: defaults)
        store.accept(); store.decline()
        XCTAssertFalse(PrivacyConsentStore(defaults: defaults).accepted)
        XCTAssertEqual(defaults.string(forKey: "another-preference"), "retain")
    }
    func testIncompleteAndFutureDatedRecordsFailClosed() {
        defaults.set(["version": PrivacyConsentStore.currentVersion], forKey: "privacy.serviceConsent")
        XCTAssertFalse(PrivacyConsentStore(defaults: defaults).accepted)
        let store = PrivacyConsentStore(defaults: defaults)
        store.accept(at: .distantFuture)
        XCTAssertFalse(store.accepted)
    }
}
