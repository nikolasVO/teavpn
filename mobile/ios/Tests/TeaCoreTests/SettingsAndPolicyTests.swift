import XCTest
@testable import TeaCore

final class SettingsAndPolicyTests: XCTestCase {
    private var suiteName: String!
    private var defaults: UserDefaults!
    private var repository: DefaultsSettingsRepository!
    override func setUp() {
        suiteName = "tea.tests." + UUID().uuidString
        defaults = UserDefaults(suiteName: suiteName)!
        repository = DefaultsSettingsRepository(defaults: defaults)
    }
    override func tearDown() { defaults.removePersistentDomain(forName: suiteName); repository = nil; defaults = nil }
    func testDefaultsMatchDesign() {
        let settings = repository.load()
        XCTAssertEqual(settings.theme, .dark)
        XCTAssertEqual(settings.language, .ru)
        XCTAssertEqual(settings.selectedServerID, "nl")
        XCTAssertFalse(settings.connectOnLaunch)
        XCTAssertTrue(settings.automaticServer)
    }
    func testPersistenceRoundTrip() {
        var value = UserSettings(); value.theme = .light; value.language = .en
        value.selectedServerID = "fi"; value.automaticServer = false; value.notifyStatus = true
        repository.save(value)
        XCTAssertEqual(repository.load(), value)
    }
    func testAllThemeModesRoundTrip() {
        for mode in ThemeMode.allCases { var s = UserSettings(); s.theme = mode; repository.save(s); XCTAssertEqual(repository.load().theme, mode) }
    }
    func testResetOnlyRemovesOwnedPreferences() {
        defaults.set("keep", forKey: "another-key")
        var value = UserSettings(); value.theme = .light; repository.save(value); repository.reset()
        XCTAssertEqual(repository.load(), UserSettings())
        XCTAssertEqual(defaults.string(forKey: "another-key"), "keep")
    }
    func testCorruptSettingsFallBackSafely() {
        defaults.set(Data("invalid-json".utf8), forKey: "tea.preferences.v1")
        XCTAssertEqual(repository.load(), UserSettings())
    }
    func testUnknownEnumFallsBackSafely() {
        defaults.set(Data("{\"theme\":\"unknown\"}".utf8), forKey: "tea.preferences.v1")
        XCTAssertEqual(repository.load(), UserSettings())
    }
    func testUnknownServerNormalizes() {
        var value = UserSettings(); value.selectedServerID = "invalid"; repository.save(value)
        XCTAssertEqual(repository.load().selectedServerID, "nl")
    }
    func testPreferencesContainNoSecretFields() throws {
        let data = try JSONEncoder().encode(UserSettings())
        let object = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        for key in ["password", "token", "secret", "email", "subscription", "connection"] { XCTAssertNil(object[key]) }
    }
    func testLanguageResolution() {
        XCTAssertEqual(AppLanguage.system.resolved(preferredLanguages: ["ru-RU"]), .ru)
        XCTAssertEqual(AppLanguage.system.resolved(preferredLanguages: ["en-GB"]), .en)
        XCTAssertEqual(AppLanguage.system.resolved(preferredLanguages: ["fi-FI"]), .en)
        XCTAssertEqual(AppLanguage.system.resolved(preferredLanguages: []), .en)
        XCTAssertEqual(AppLanguage.ru.resolved(preferredLanguages: ["en"]), .ru)
    }
    func testLanguageText() {
        XCTAssertEqual(AppLanguage.ru.text("Да", "Yes"), "Да")
        XCTAssertEqual(AppLanguage.en.text("Да", "Yes"), "Yes")
    }
    func testCatalogContainsFiveUniqueCountries() {
        XCTAssertEqual(DemoData.servers.count, 5)
        XCTAssertEqual(Set(DemoData.servers.map(\.id)).count, 5)
        XCTAssertEqual(DemoData.server("bad").id, "nl")
    }
    func testCatalogTranslationsAndFlags() {
        for server in DemoData.servers {
            XCTAssertFalse(server.country(.ru).isEmpty)
            XCTAssertFalse(server.country(.en).isEmpty)
            XCTAssertEqual(server.flagAsset, "flag_" + server.id)
        }
    }
    func testOnlyOneCurrentDevice() { XCTAssertEqual(DemoData.devices.filter(\.isCurrent).count, 1) }
    func testDevelopmentPurchaseUsesGivenWebsite() {
        let config = IntegrationConfiguration()
        XCTAssertEqual(config.purchaseURL?.absoluteString, "https://vpn-vip-hub.emergent.host")
        XCTAssertTrue(config.demoMode)
        XCTAssertNil(config.supportURL)
    }
    func testCheckoutCanOverrideDevelopmentWebsite() {
        XCTAssertEqual(IntegrationConfiguration(checkoutURL: "https://example.com/checkout").purchaseURL?.path, "/checkout")
    }
    func testDisabledDevelopmentPurchaseHasNoURL() { XCTAssertNil(IntegrationConfiguration(allowDevelopmentWebsiteLink: false).purchaseURL) }
    func testStorePreviewFailsClosedEvenWithToggleEnabled() {
        XCTAssertNil(IntegrationConfiguration(checkoutURL: "https://example.com/pay", channel: .storePreview, allowDevelopmentWebsiteLink: true).purchaseURL)
    }
    func testAppStoreFailsClosedEvenWithToggleEnabled() {
        XCTAssertNil(IntegrationConfiguration(checkoutURL: "https://example.com/pay", channel: .appStore, allowDevelopmentWebsiteLink: true).purchaseURL)
    }
    func testInvalidCheckoutDoesNotFallbackSilently() { XCTAssertNil(IntegrationConfiguration(checkoutURL: "http://bad.example").purchaseURL) }
    func testAuthProvidersRemainUnconfigured() async {
        let gateway = NotConfiguredAuthentication()
        for provider in IdentityProvider.allCases {
            let result = await gateway.signIn(using: provider)
            XCTAssertEqual(result, .notConfigured)
        }
    }
    func testRecoveryRemainsUnconfigured() async {
        let result = await NotConfiguredAuthentication().requestPasswordReset(email: "nobody@example.com")
        XCTAssertEqual(result, .notConfigured)
    }
}
