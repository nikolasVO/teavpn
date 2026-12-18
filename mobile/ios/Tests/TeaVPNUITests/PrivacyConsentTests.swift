import XCTest
import Foundation

/// Explicit opt-in physical QA uses a separate guest Keychain namespace and preferences.
/// The owner's account credential store is never loaded in this launch mode.
final class Build10PhysicalPrivacyTests: XCTestCase {
    private func launchGuest() throws -> XCUIApplication {
        #if targetEnvironment(simulator)
        throw XCTSkip("Physical iPhone required")
        #else
        continueAfterFailure = false
        let app = XCUIApplication(); app.launchArguments = ["-live-privacy-qa"]; app.launch()
        if app.staticTexts["privacy.title"].waitForExistence(timeout: 4) {
            app.buttons["privacy.language.en"].tap(); acceptPrivacyDisclosureIfNeeded(app)
        }
        XCTAssertTrue(app.buttons["tab.settings"].waitForExistence(timeout: 15))
        app.buttons["tab.brew"].tap()
        if app.buttons["brew.guest.new"].waitForExistence(timeout: 2) { app.buttons["brew.guest.new"].tap() }
        let balance = app.staticTexts["brew.balance"]
        let loaded = NSPredicate { _, _ in balance.exists && balance.label != "—" && !balance.label.isEmpty }
        let ready = XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: loaded, object: nil)], timeout: 65)
        if ready != .completed {
            let failure = XCTAttachment(screenshot: app.screenshot())
            failure.name = "Build10-physical-guest-bootstrap-failure"; failure.lifetime = .keepAlways; add(failure)
        }
        XCTAssertEqual(ready, .completed, "A real isolated guest must load before deletion/VPN tests")
        app.buttons["tab.settings"].tap(); app.buttons["settings.guest"].tap()
        XCTAssertTrue(app.buttons["profile.guest.delete"].waitForExistence(timeout: 15))
        return app
        #endif
    }
    private func fetch(_ url: String) -> (Data?, Int, Error?) {
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 8; config.timeoutIntervalForResource = 10
        let session = URLSession(configuration: config)
        defer { session.invalidateAndCancel() }
        let done = expectation(description: "Physical network probe")
        var result: (Data?, Int, Error?) = (nil, 0, nil)
        session.dataTask(with: URL(string: url)!) { data, response, error in
            result = (data, (response as? HTTPURLResponse)?.statusCode ?? 0, error); done.fulfill()
        }.resume()
        wait(for: [done], timeout: 12)
        return result
    }
    func testZPhysicalTLSFacts() throws {
        #if targetEnvironment(simulator)
        throw XCTSkip("Physical iPhone required")
        #else
        var rows: [[String: String]] = []
        for host in ["teavpn.cc", "www.apple.com"] {
            let result = fetch("https://" + host + (host == "teavpn.cc" ? "/api/tea-brew/v1/auth/providers" : "/"))
            rows.append(["host": host, "status": String(result.1), "error_code": String((result.2 as NSError?)?.code ?? 0)])
        }
        let facts = XCTAttachment(string: String(data: try JSONSerialization.data(withJSONObject: rows), encoding: .utf8)!)
        facts.name = "Build10-physical-strict-TLS-facts"; facts.lifetime = .keepAlways; add(facts)
        XCTAssertTrue(rows.contains { $0["host"] == "teavpn.cc" && $0["status"] == "200" })
        #endif
    }
    func testAGuestAccrualAndRealVPNHTTPSDNSIPv6() throws {
        let app = try launchGuest()
        // Keep only comparison facts, never publish the phone's pre-VPN address.
        let ipv6Before = fetch("https://ipv6.icanhazip.com")
        app.buttons["tab.brew"].tap()
        let cup = app.buttons["brew.cup"], balance = app.staticTexts["brew.balance"]
        func seconds() -> Int? {
            let values = balance.label.split(whereSeparator: { !$0.isNumber }).compactMap { Int($0) }
            return values.count == 3 ? values[0] * 3600 + values[1] * 60 + values[2] : nil
        }
        let ready = NSPredicate { _, _ in cup.exists && cup.isEnabled && seconds() != nil }
        XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: ready, object: nil)], timeout: 35), .completed)
        let before = try XCTUnwrap(seconds())
        for _ in 0..<40 { cup.tap() }
        let earned = NSPredicate { _, _ in (seconds() ?? 0) >= before + 30 }
        XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: earned, object: nil)], timeout: 20), .completed)
        let connect = app.buttons["brew.connect"]
        for _ in 0..<5 { if connect.isHittable { break }; app.scrollViews["brew.scroll"].swipeUp() }
        let monitor = addUIInterruptionMonitor(withDescription: "VPN configuration") { alert in
            for label in ["Allow", "Разрешить"] where alert.buttons[label].exists { alert.buttons[label].tap(); return true }
            return false
        }
        defer { removeUIInterruptionMonitor(monitor) }
        connect.tap(); app.buttons["tab.home"].tap()
        defer { if app.buttons["connection.power"].exists { app.buttons["connection.power"].tap() } }
        let status = app.staticTexts["connection.status"]
        let connected = NSPredicate { _, _ in status.exists && status.label.contains("VPN CONNECTED") }
        XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: connected, object: nil)], timeout: 35), .completed)
        let probe = fetch("https://api64.ipify.org?format=json")
        XCTAssertNil(probe.2); XCTAssertEqual(probe.1, 200)
        let addresses = try JSONDecoder().decode([String: String].self, from: XCTUnwrap(probe.0))
        XCTAssertEqual(addresses["ip"], "195.38.165.108", "Guest HTTPS/DNS must exit through KG2")
        let ipv6During = fetch("https://ipv6.icanhazip.com")
        let bypass = ipv6Before.1 == 200 && ipv6During.1 == 200 && ipv6Before.0 == ipv6During.0
        XCTAssertFalse(bypass, "IPv6 must not expose the original network address")
        let facts = XCTAttachment(string: "guest_accrual=true\nhttps_dns_kg2=true\nipv6_baseline_available=\(ipv6Before.1 == 200)\nipv6_tunnel_available=\(ipv6During.1 == 200)\nipv6_same_address_bypass=\(bypass)")
        facts.name = "Build10-physical-VPN-facts"; facts.lifetime = .keepAlways; add(facts)
        let screenshot = XCTAttachment(screenshot: app.screenshot())
        screenshot.name = "Build10-physical-guest-VPN"; screenshot.lifetime = .keepAlways; add(screenshot)
    }
    func testBGuestDeletionOnProductionAndPersistentLocalMarker() throws {
        let app = try launchGuest()
        app.buttons["profile.guest.delete"].tap()
        app.buttons["profile.guest.cancel"].firstMatch.tap()
        XCTAssertTrue(app.buttons["profile.guest.delete"].exists)
        app.buttons["profile.guest.delete"].tap(); app.buttons["profile.guest.confirm"].firstMatch.tap()
        XCTAssertTrue(app.buttons["profile.guest.new"].waitForExistence(timeout: 30))
        let screenshot = XCTAttachment(screenshot: app.screenshot())
        screenshot.name = "Build10-physical-guest-deletion-result"; screenshot.lifetime = .keepAlways; add(screenshot)
        app.terminate(); app.launch()
        app.buttons["tab.settings"].tap(); app.buttons["settings.guest"].tap()
        XCTAssertTrue(app.buttons["profile.guest.new"].waitForExistence(timeout: 10))
        XCTAssertFalse(app.buttons["profile.guest.delete"].exists, "Relaunch must not silently create another guest")
    }
}

func revealPrivacyActions(_ app: XCUIApplication) {
    let scroll = app.scrollViews["privacy.scroll"]
    let controls = [app.switches["privacy.acknowledge"], app.buttons["privacy.accept"], app.buttons["privacy.decline"]]
    func fullyVisible() -> Bool {
        let viewport = scroll.frame.intersection(app.frame).insetBy(dx: 4, dy: 12)
        return controls.allSatisfy { $0.exists && $0.isHittable && !$0.frame.isEmpty && viewport.contains($0.frame) }
    }
    for _ in 0..<18 {
        if fullyVisible() {
            // SwiftUI can report offscreen controls as hittable while the long
            // disclosure is still laying out. Require complete, stable geometry
            // before the real acknowledgement tap; never preseed agreement.
            var previous = controls.map { $0.frame }
            var stableSince = Date()
            let settled = NSPredicate { _, _ in
                guard fullyVisible() else { stableSince = Date(); return false }
                let frames = controls.map { $0.frame }
                if frames != previous { previous = frames; stableSince = Date(); return false }
                return Date().timeIntervalSince(stableSince) >= 0.5
            }
            if XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: settled, object: nil)], timeout: 5) == .completed { return }
        }
        scroll.swipeUp()
    }
    XCTFail("Privacy actions must be reachable on this device")
}

func acceptPrivacyDisclosureIfNeeded(_ app: XCUIApplication) {
    let launched = NSPredicate { _, _ in
        app.staticTexts["privacy.title"].exists || app.buttons["tab.home"].exists
    }
    guard XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: launched, object: nil)], timeout: 20) == .completed else {
        XCTFail("Launch must show the disclosure or an already accepted service screen")
        return
    }
    if app.buttons["tab.home"].exists { return }
    revealPrivacyActions(app)
    let accept = app.buttons["privacy.accept"]
    XCTAssertFalse(accept.isEnabled, "Agreement must never be preselected")
    let acknowledge = app.switches["privacy.acknowledge"]
    XCTAssertEqual(acknowledge.value as? String, "0", "The visible switch must start off")
    // SwiftUI exposes the whole labelled row as the switch frame. On the hosted
    // iPad its width was 572pt: a 90% offset landed at the edge of the thumb,
    // rather than inside the trailing control. Anchor a fixed inset from the
    // trailing edge so the tap stays inside the switch on both phone and iPad.
    // Keep a single real gesture and both off -> on assertions; never preseed
    // consent or retry a missed tap until the test happens to pass.
    let acknowledgementPoint = acknowledge.coordinate(withNormalizedOffset: CGVector(dx: 1, dy: 0.5))
        .withOffset(CGVector(dx: -22, dy: 0))
    let initialValue = String(describing: acknowledge.value)
    let geometry = XCTAttachment(string: "switch_frame=\(acknowledge.frame)\ntap_point=\(acknowledgementPoint.screenPoint)\ninitial_value=\(initialValue)")
    geometry.name = "Privacy-acknowledgement-gesture-geometry"; geometry.lifetime = .keepAlways
    XCTContext.runActivity(named: "Tap the visible acknowledgement control") { activity in
        activity.add(geometry)
        acknowledgementPoint.tap()
    }
    let acknowledged = NSPredicate { _, _ in (acknowledge.value as? String) == "1" && accept.isEnabled }
    XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: acknowledged, object: nil)], timeout: 8), .completed,
                   "The acknowledgement tap must enable acceptance")
    accept.tap()
    XCTAssertTrue(app.buttons["tab.home"].waitForExistence(timeout: 10))
}

final class PrivacyConsentUITests: XCTestCase {
    func testGuestDeletionRequiresConfirmationAndOffersExplicitNewGuest() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments = ["-ui-testing", "-ui-testing-guest"]
        app.launch()
        app.buttons["privacy.language.en"].tap()
        acceptPrivacyDisclosureIfNeeded(app)
        app.buttons["tab.settings"].tap()
        app.buttons["settings.guest"].tap()
        let remove = app.buttons["profile.guest.delete"]
        XCTAssertTrue(remove.waitForExistence(timeout: 10))
        let before = XCTAttachment(screenshot: app.screenshot())
        before.name = "Build10-guest-deletion-entry-EN"; before.lifetime = .keepAlways; add(before)
        remove.tap()
        app.buttons["profile.guest.cancel"].firstMatch.tap()
        XCTAssertTrue(remove.exists, "Cancellation must preserve the guest")
        remove.tap()
        let confirmation = XCTAttachment(screenshot: app.screenshot())
        confirmation.name = "Build10-guest-deletion-confirmation-EN"; confirmation.lifetime = .keepAlways; add(confirmation)
        app.buttons["profile.guest.confirm"].firstMatch.tap()
        XCTAssertTrue(app.buttons["profile.guest.new"].waitForExistence(timeout: 10))
        XCTAssertFalse(remove.exists)
        let after = XCTAttachment(screenshot: app.screenshot())
        after.name = "Build10-guest-deletion-result-EN"; after.lifetime = .keepAlways; add(after)
    }
    func testUpdatedDisclosureScreenshotsRUAndEN() {
        let app = launch()
        for language in ["ru", "en"] {
            app.buttons["privacy.language." + language].tap()
            for page in 0..<7 {
                let attachment = XCTAttachment(screenshot: app.screenshot())
                attachment.name = "Build10-disclosure-" + language + "-" + String(page)
                attachment.lifetime = .keepAlways; add(attachment)
                app.scrollViews["privacy.scroll"].swipeUp()
            }
            for _ in 0..<12 { app.scrollViews["privacy.scroll"].swipeDown() }
        }
    }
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
