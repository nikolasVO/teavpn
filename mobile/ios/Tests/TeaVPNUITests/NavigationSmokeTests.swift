import XCTest

/// Native UI tests: run on an iOS simulator through Scripts/test-ios.sh.
/// These tests are included, but have not been executed in the Linux authoring environment.
final class NavigationSmokeTests: XCTestCase {
    var app: XCUIApplication!
    override func setUpWithError() throws {
        continueAfterFailure = false
        app = XCUIApplication()
        app.launchArguments = ["-ui-testing"]
        app.launch()
    }
    func enterDemo() {
        let button = app.buttons["welcome.demo"]
        if !button.isHittable { app.swipeUp() }
        XCTAssertTrue(button.waitForExistence(timeout: 5))
        button.tap()
        XCTAssertTrue(app.buttons["tab.home"].waitForExistence(timeout: 5))
    }
    func capture(_ name: String) {
        let screenshot = XCTAttachment(screenshot: app.screenshot())
        screenshot.name = name; screenshot.lifetime = .keepAlways
        add(screenshot)
    }
    func testRouterLoginIsReachableWithoutEnteringDemo() {
        let entry = app.buttons["welcome.router"]
        if !entry.isHittable { app.swipeUp() }
        XCTAssertTrue(entry.waitForExistence(timeout: 5)); entry.tap()
        XCTAssertTrue(app.buttons["router.login"].waitForExistence(timeout: 5))
        XCTAssertFalse(app.buttons["tab.home"].exists)
        capture("Router-real-account-login")
    }
    func testRouterTabUsesRealAccountLogin() {
        enterDemo(); app.buttons["tab.router"].tap()
        XCTAssertTrue(app.buttons["router.login"].waitForExistence(timeout: 5))
        capture("Router-tab-login")
    }
    func testDemoNeverClaimsProtection() {
        enterDemo()
        XCTAssertTrue(app.staticTexts["connection.disclaimer"].exists)
        XCTAssertEqual(app.staticTexts["connection.status"].label, "Не подключено")
        capture("Home-dark")
    }
    func testCountrySelectionReturnsToHome() {
        enterDemo(); app.buttons["tab.servers"].tap()
        capture("Servers-dark")
        app.buttons["server.de"].tap()
        XCTAssertTrue(app.staticTexts["Германия"].waitForExistence(timeout: 3))
        XCTAssertEqual(app.staticTexts["connection.status"].label, "Не подключено")
    }
    func testLightAndDarkThemes() {
        enterDemo(); app.buttons["tab.profile"].tap(); app.buttons["profile.settings"].tap()
        app.buttons["settings.appearance"].tap()
        app.buttons["theme.light"].tap()
        capture("Appearance-light")
        app.buttons["theme.done"].tap()
        XCTAssertTrue(app.staticTexts["Светлая"].waitForExistence(timeout: 3))
        capture("Settings-light")
        app.buttons["settings.appearance"].tap(); app.buttons["theme.dark"].tap(); app.buttons["theme.done"].tap()
        XCTAssertTrue(app.staticTexts["Тёмная"].waitForExistence(timeout: 3))
    }
    func testSupportIsExplicitPlaceholder() {
        enterDemo(); app.buttons["tab.profile"].tap(); app.buttons["profile.support"].tap()
        XCTAssertTrue(app.alerts["Поддержка будет в Telegram"].waitForExistence(timeout: 3))
    }
    func testAppleAuthenticationDoesNotCreateSession() {
        app.buttons["Создать аккаунт"].tap()
        app.buttons["auth.apple"].tap()
        XCTAssertTrue(app.alerts["Пока не подключено"].waitForExistence(timeout: 3))
        XCTAssertFalse(app.buttons["tab.profile"].exists)
    }
    func testDemoConnectionAndDisconnect() {
        enterDemo(); app.buttons["connection.power"].tap()
        app.buttons["permission.startDemo"].tap()
        let active = NSPredicate(format: "label == %@", "Демо включено")
        expectation(for: active, evaluatedWith: app.staticTexts["connection.status"])
        waitForExpectations(timeout: 5)
        XCTAssertTrue(app.staticTexts["connection.disclaimer"].exists)
        app.buttons["connection.power"].tap()
        XCTAssertEqual(app.staticTexts["connection.status"].label, "Не подключено")
    }
    func testLanguageCanChangeWithoutRestart() {
        enterDemo(); app.buttons["tab.profile"].tap(); app.buttons["profile.settings"].tap()
        app.buttons["settings.language"].tap(); app.buttons["language.en"].tap()
        XCTAssertTrue(app.staticTexts["App language"].waitForExistence(timeout: 3))
        app.buttons["tab.home"].tap()
        XCTAssertEqual(app.staticTexts["connection.status"].label, "Not connected")
    }
    func testStorePreviewHidesPurchaseLink() {
        enterDemo(); app.buttons["tab.subscription"].tap()
        #if APP_STORE_PREVIEW
        XCTAssertFalse(app.buttons["access.website"].exists)
        #else
        XCTAssertTrue(app.buttons["access.website"].exists)
        #endif
        capture("Subscription")
    }
    func testLocalAccessSurvivesRelaunchAndLogoutResetsIt() {
        enterDemo()
        app.buttons["tab.subscription"].tap()
        app.swipeUp()
        app.buttons["access.scenarios"].tap()
        app.buttons["scenario.access.expired"].tap()
        app.terminate()
        app.launchArguments = ["-ui-testing", "-ui-testing-preserve-state"]
        app.launch()
        enterDemo()
        app.buttons["tab.subscription"].tap()
        XCTAssertEqual(app.staticTexts["access.status"].label, "Срок доступа истёк")
        app.buttons["tab.home"].tap()
        XCTAssertEqual(app.staticTexts["connection.status"].label, "Не подключено")
        app.buttons["tab.profile"].tap()
        app.swipeUp()
        app.buttons["profile.logout"].tap()
        app.buttons["profile.logout.confirm"].tap()
        enterDemo()
        app.buttons["tab.subscription"].tap()
        XCTAssertEqual(app.staticTexts["access.status"].label, "Активна · Демо")
    }

}
