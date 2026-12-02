import XCTest
import UIKit

/// Run on an iOS simulator through Scripts/test-ios.sh. No customer credential is loaded.
final class NavigationSmokeTests: XCTestCase {
    var app: XCUIApplication!
    override func setUpWithError() throws {
        continueAfterFailure = false
        XCUIDevice.shared.orientation = .portrait
        app = XCUIApplication(); app.launchArguments = ["-ui-testing"]; app.launch()
    }
    private func capture(_ name: String) {
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = name; attachment.lifetime = .keepAlways; add(attachment)
    }
    func testThreeTabsAndSignedOutPhoneVPN() {
        for tab in ["home", "router", "settings"] { XCTAssertTrue(app.buttons["tab." + tab].waitForExistence(timeout: 5)) }
        XCTAssertFalse(app.buttons["tab.servers"].exists); XCTAssertFalse(app.buttons["tab.profile"].exists)
        XCTAssertFalse(app.buttons["connection.power"].isEnabled)
        XCTAssertTrue(app.staticTexts["connection.disclaimer"].exists)
        capture("VPN-terminal-dark")
    }
    func testRegionsRequireAccountAndBackReturnsHome() {
        app.buttons["connection.region"].tap()
        XCTAssertTrue(app.staticTexts["Регион"].waitForExistence(timeout: 3))
        XCTAssertFalse(app.buttons["server.de"].exists)
        app.buttons["navigation.back"].tap()
        XCTAssertTrue(app.buttons["connection.region"].waitForExistence(timeout: 3))
    }
    func testRouterAccountLoginIsReachable() {
        app.buttons["tab.router"].tap()
        XCTAssertTrue(app.buttons["router.login"].waitForExistence(timeout: 3))
        capture("Router-terminal-signed-out")
        app.buttons["router.login"].tap()
        XCTAssertTrue(app.buttons["account.login"].waitForExistence(timeout: 3))
        #if DEBUG && !APP_STORE_PREVIEW
        XCTAssertTrue(app.buttons["account.telegram"].exists)
        XCTAssertTrue(app.buttons["account.google"].exists)
        #else
        XCTAssertFalse(app.buttons["account.telegram"].exists)
        XCTAssertFalse(app.buttons["account.google"].exists)
        #endif
    }
    func testLightThemeAndNestedSettings() {
        app.buttons["tab.settings"].tap()
        app.buttons["settings.appearance"].tap()
        app.buttons["theme.light"].tap(); capture("Appearance-terminal-light")
        app.buttons["theme.done"].tap()
        XCTAssertTrue(app.staticTexts["Светлая"].waitForExistence(timeout: 3))
        capture("Settings-terminal-light")
        app.buttons["tab.home"].tap()
        XCTAssertFalse(app.buttons["connection.power"].isEnabled)
    }
    func testSignedOutVPNRemainsDisabledAfterLanguageChange() {
        app.buttons["tab.settings"].tap(); app.buttons["settings.language"].tap()
        app.buttons["language.en"].tap(); app.buttons["tab.home"].tap()
        XCTAssertEqual(app.staticTexts["connection.status"].label, "□ VPN IS OFF")
        XCTAssertFalse(app.buttons["connection.power"].isEnabled)
    }
    func testHomeSignInAndLegalDisclosure() {
        XCTAssertTrue(app.buttons["connection.login"].waitForExistence(timeout: 5))
        app.buttons["connection.login"].tap()
        XCTAssertTrue(app.buttons["account.login"].waitForExistence(timeout: 3))
        XCTAssertTrue(app.buttons["Конфиденциальность"].exists)
        XCTAssertTrue(app.buttons["Условия"].exists)
        capture("Account-data-disclosure")
    }
    func testIPadLandscape() throws {
        guard UIDevice.current.userInterfaceIdiom == .pad else { throw XCTSkip("iPad-only orientation check") }
        XCUIDevice.shared.orientation = .landscapeLeft
        XCTAssertTrue(app.buttons["tab.settings"].waitForExistence(timeout: 5))
        app.buttons["tab.settings"].tap()
        XCTAssertTrue(app.buttons["settings.account"].waitForExistence(timeout: 3))
        let settled = NSPredicate { [self] _, _ in
            let window = app.windows.firstMatch.frame
            return window.width > window.height && abs(app.buttons["settings.account"].frame.midX - window.midX) < 3
        }
        XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: settled, object: nil)], timeout: 10), .completed)
        capture("iPad-landscape-settings")
    }
    func testStorePurchasePolicyInSubscriptionScreen() {
        app.buttons["tab.settings"].tap()
        app.buttons["settings.subscription"].tap()
        #if DEBUG && !APP_STORE_PREVIEW
        XCTAssertTrue(app.buttons["access.website"].exists)
        #else
        XCTAssertFalse(app.buttons["access.website"].exists)
        #endif
    }
}
