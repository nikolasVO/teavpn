import XCTest
@testable import TeaCore

final class OfflineDemoTests: XCTestCase {
    private var suiteName: String!
    private var defaults: UserDefaults!
    private var repository: OfflineDemoRepository!
    override func setUp() {
        suiteName = "tea.offline.tests." + UUID().uuidString
        defaults = UserDefaults(suiteName: suiteName)!
        repository = OfflineDemoRepository(defaults: defaults)
    }
    override func tearDown() {
        defaults.removePersistentDomain(forName: suiteName)
        repository = nil
        defaults = nil
    }
    func testFirstLoadPersistsStableExampleExpiry() {
        let first = repository.load()
        let restored = OfflineDemoRepository(defaults: defaults).load()
        XCTAssertEqual(first, restored)
        XCTAssertEqual(first.access, .active)
        XCTAssertFalse(first.explanationAccepted)
        XCTAssertFalse(first.otherDevicesRemoved)
        XCTAssertEqual(first.exampleExpiry.timeIntervalSinceNow, 30 * 24 * 60 * 60, accuracy: 5)
    }
    func testDemoChangesSurviveRepositoryRecreation() {
        var value = repository.load()
        value.access = .expired
        value.otherDevicesRemoved = true
        value.explanationAccepted = true
        repository.save(value)
        XCTAssertEqual(OfflineDemoRepository(defaults: defaults).load(), value)
    }
    func testAllAccessStatesRoundTrip() {
        for access in AccessStatus.allCases {
            var value = repository.load()
            value.access = access
            repository.save(value)
            XCTAssertEqual(repository.load().access, access)
        }
    }
    func testInvalidDataRecoversAndPersistsFreshState() {
        defaults.set(Data("corrupted".utf8), forKey: "tea.offline-demo.v1")
        let recovered = repository.load()
        XCTAssertEqual(recovered.access, .active)
        XCTAssertEqual(repository.load(), recovered)
    }
    func testUnknownFutureAccessDoesNotRestoreInvalidState() throws {
        let data = try JSONEncoder().encode(repository.load())
        let changed = String(decoding: data, as: UTF8.self).replacingOccurrences(of: "active", with: "unknown")
        defaults.set(Data(changed.utf8), forKey: "tea.offline-demo.v1")
        XCTAssertEqual(repository.load().access, .active)
    }
    func testResetClearsDemoStateAndKeepsAppearancePreferences() {
        let settings = DefaultsSettingsRepository(defaults: defaults)
        var preferences = UserSettings()
        preferences.theme = .light
        preferences.language = .en
        settings.save(preferences)
        var demo = repository.load()
        demo.access = .none
        demo.explanationAccepted = true
        demo.otherDevicesRemoved = true
        repository.save(demo)
        repository.reset()
        let restored = repository.load()
        XCTAssertEqual(restored.access, .active)
        XCTAssertFalse(restored.explanationAccepted)
        XCTAssertFalse(restored.otherDevicesRemoved)
        XCTAssertEqual(settings.load(), preferences)
    }
    func testStoredStateContainsNoConnectionToRestore() throws {
        let value = repository.load()
        let object = try XCTUnwrap(JSONSerialization.jsonObject(with: JSONEncoder().encode(value)) as? [String: Any])
        XCTAssertEqual(Set(object.keys), ["access", "otherDevicesRemoved", "explanationAccepted", "exampleExpiry"])
    }
}
