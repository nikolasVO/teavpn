import XCTest

func revealPrivacyActions(_ app: XCUIApplication) {
    let scroll = app.scrollViews["privacy.scroll"]
    for _ in 0..<18 {
        if app.switches["privacy.acknowledge"].isHittable && app.buttons["privacy.decline"].isHittable { return }
        scroll.swipeUp()
    }
    XCTFail("Privacy actions must be reachable on this device")
}

func acceptPrivacyDisclosureIfNeeded(_ app: XCUIApplication) {
    guard app.staticTexts["privacy.title"].waitForExistence(timeout: 4) else { return }
    revealPrivacyActions(app)
    let accept = app.buttons["privacy.accept"]
    XCTAssertFalse(accept.isEnabled, "Agreement must never be preselected")
    app.switches["privacy.acknowledge"].tap()
    XCTAssertTrue(accept.isEnabled)
    accept.tap()
    XCTAssertTrue(app.buttons["tab.home"].waitForExistence(timeout: 10))
}

final class PrivacyConsentUITests: XCTestCase {
    private func launch() -> XCUIApplication {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["-ui-testing"]
        app.launch()
        XCTAssertTrue(app.staticTexts["privacy.title"].waitForExistence(timeout: 10))
        return app
    }
    func testFreshInstallDeclineKeepsEveryServiceUnavailable() {
        let app = launch()
        XCTAssertFalse(app.buttons["tab.home"].exists)
        XCTAssertFalse(app.buttons["account.apple"].exists)
        XCTAssertFalse(app.buttons["brew.cup"].exists)
        revealPrivacyActions(app)
        app.buttons["privacy.decline"].tap()
        XCTAssertTrue(app.staticTexts["privacy.declined"].exists)
        XCTAssertFalse(app.buttons["privacy.accept"].isEnabled)
        XCTAssertFalse(app.buttons["tab.home"].exists)
        app.terminate()
        app.launchArguments = ["-ui-testing", "-ui-testing-preserve-state"]
        app.launch()
        XCTAssertTrue(app.staticTexts["privacy.title"].waitForExistence(timeout: 10))
        XCTAssertFalse(app.buttons["tab.home"].exists)
    }
    func testExplicitAcceptancePersistsAndPolicyCanBeReadAgain() {
        let app = launch()
        acceptPrivacyDisclosureIfNeeded(app)
        app.terminate()
        app.launchArguments = ["-ui-testing", "-ui-testing-preserve-state"]
        app.launch()
        XCTAssertTrue(app.buttons["tab.home"].waitForExistence(timeout: 10))
        XCTAssertFalse(app.staticTexts["privacy.title"].exists)
        app.buttons["tab.settings"].tap()
        let privacy = app.buttons["settings.privacy"]
        for _ in 0..<4 {
            if privacy.isHittable { break }
            app.scrollViews.firstMatch.swipeUp()
        }
        privacy.tap()
        XCTAssertTrue(app.staticTexts["privacy.title"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["tab.settings"].exists)
        XCTAssertFalse(app.buttons["privacy.accept"].exists)
    }
    func testDisclosureHasBothLanguagesAndDirectPolicyLink() {
        let app = launch()
        app.buttons["privacy.language.en"].tap()
        XCTAssertEqual(app.staticTexts["privacy.title"].label, "Data and VPN")
        app.buttons["privacy.language.ru"].tap()
        XCTAssertEqual(app.staticTexts["privacy.title"].label, "Данные и VPN")
        revealPrivacyActions(app)
        XCTAssertTrue(app.buttons["privacy.policy"].exists)
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = "Privacy-before-first-use"; attachment.lifetime = .keepAlways; add(attachment)
    }
}
