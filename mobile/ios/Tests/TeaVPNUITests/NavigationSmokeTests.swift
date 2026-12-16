import XCTest
import UIKit

/// Records transport facts only: no bodies, credentials, certificates or addresses.
private final class LiveTLSMetrics: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    private let lock = NSLock()
    private var values: [[String: String]] = []
    func urlSession(_ session: URLSession, task: URLSessionTask, didFinishCollecting metrics: URLSessionTaskMetrics) {
        let rows = metrics.transactionMetrics.map { metric in
            ["cellular": String(metric.isCellular), "proxy": String(metric.isProxyConnection),
             "protocol": metric.networkProtocolName ?? "unknown",
             "tls": metric.negotiatedTLSProtocolVersion.map { String($0.rawValue) } ?? "unknown"]
        }
        lock.lock(); values.append(contentsOf: rows); lock.unlock()
    }
    func snapshot() -> [[String: String]] {
        lock.lock(); defer { lock.unlock() }; return values
    }
}

/// Explicit physical-device check; simulator/ordinary CI remains offline.
final class LiveBrewConnectivityTests: XCTestCase {
    func testFreeVPNTransfersTrafficOnPhysicalPhone() throws {
        #if targetEnvironment(simulator)
        throw XCTSkip("Run explicitly on the owner's physical phone with the live free pool enabled")
        #else
        let app = XCUIApplication(); app.launchArguments = []; app.launch(); acceptPrivacyDisclosureIfNeeded(app)
        XCTAssertTrue(app.buttons["tab.home"].waitForExistence(timeout: 10))
        app.buttons["tab.home"].tap()
        guard app.buttons["connection.login"].waitForExistence(timeout: 5) else {
            throw XCTSkip("This live free-pool check requires a guest")
        }
        app.buttons["tab.brew"].tap()
        let cup = app.buttons["brew.cup"], connect = app.buttons["brew.connect"]
        let ready = NSPredicate { _, _ in cup.exists && cup.isEnabled && connect.exists && connect.isEnabled }
        XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: ready, object: nil)], timeout: 45), .completed)
        // Earn six real seconds rather than manufacturing a test balance.
        cup.tap(withNumberOfTaps: 6, numberOfTouches: 1)
        let scroll = app.scrollViews["brew.scroll"]
        for _ in 0..<4 {
            if connect.isHittable && connect.frame.maxY < app.buttons["tab.brew"].frame.minY - 8 { break }
            scroll.swipeUp()
        }
        let monitor = addUIInterruptionMonitor(withDescription: "VPN configuration permission") { alert in
            for label in ["Allow", "Разрешить"] where alert.buttons[label].exists {
                alert.buttons[label].tap(); return true
            }
            return false
        }
        defer { removeUIInterruptionMonitor(monitor) }
        connect.tap()
        app.buttons["tab.home"].tap()
        let status = app.staticTexts["connection.status"]
        let connected = NSPredicate { _, _ in status.exists && (status.label.contains("■ VPN ПОДКЛЮЧЁН") || status.label.contains("■ VPN CONNECTED")) }
        let result = XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: connected, object: nil)], timeout: 30)
        let screenshot = XCTAttachment(screenshot: app.screenshot())
        screenshot.name = "Free-VPN-physical-phone-status"; screenshot.lifetime = .keepAlways; add(screenshot)
        guard result == .completed else {
            if app.buttons["connection.cancel"].exists { app.buttons["connection.cancel"].tap() }
            XCTFail("The physical free VPN did not reach connected state"); return
        }
        defer { if app.buttons["connection.power"].exists { app.buttons["connection.power"].tap() } }
        let session = URLSession(configuration: .ephemeral)
        defer { session.invalidateAndCancel() }
        let finished = expectation(description: "HTTPS through the system VPN")
        var received: Data?, response: URLResponse?, failure: Error?
        session.dataTask(with: URL(string: "https://api.ipify.org?format=json")!) { data, reply, error in
            received = data; response = reply; failure = error; finished.fulfill()
        }.resume()
        wait(for: [finished], timeout: 12)
        XCTAssertNil(failure)
        XCTAssertEqual((response as? HTTPURLResponse)?.statusCode, 200)
        let data = try XCTUnwrap(received)
        let address = try JSONDecoder().decode([String: String].self, from: data)["ip"]
        XCTAssertEqual(address, "195.38.165.108", "HTTPS traffic must leave through the dedicated KG2 pool")
        let summary = XCTAttachment(string: "system_vpn_connected=true\nkg2_exit_verified=\(address == "195.38.165.108")")
        summary.name = "Free-VPN-physical-traffic"; summary.lifetime = .keepAlways; add(summary)
        #endif
    }
    func testGuestTapSurvivesRelaunchOnPhysicalPhone() throws {
        #if targetEnvironment(simulator)
        throw XCTSkip("Run explicitly on the owner's physical phone")
        #else
        let app = XCUIApplication(); app.launchArguments = []; app.launch(); acceptPrivacyDisclosureIfNeeded(app)
        XCTAssertTrue(app.buttons["tab.home"].waitForExistence(timeout: 10))
        app.buttons["tab.home"].tap()
        guard app.buttons["connection.login"].waitForExistence(timeout: 5) else {
            throw XCTSkip("This live accrual check requires a guest")
        }
        app.buttons["tab.brew"].tap()
        let balance = app.staticTexts["brew.balance"], cup = app.buttons["brew.cup"]
        func seconds() -> Int? {
            let parts = balance.label.split(whereSeparator: { !$0.isNumber }).compactMap { Int($0) }
            guard balance.exists, parts.count == 3 else { return nil }
            return parts[0] * 3600 + parts[1] * 60 + parts[2]
        }
        let ready = NSPredicate { _, _ in seconds() != nil && cup.exists && cup.isEnabled }
        XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: ready, object: nil)], timeout: 45), .completed)
        let before = try XCTUnwrap(seconds())
        cup.tap()
        let credited = NSPredicate { _, _ in seconds() == before + 1 }
        XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: credited, object: nil)], timeout: 20), .completed, "One real tap must be confirmed by the server")
        app.terminate(); app.launch(); acceptPrivacyDisclosureIfNeeded(app); app.buttons["tab.brew"].tap()
        XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: credited, object: nil)], timeout: 45), .completed, "The confirmed second must survive relaunch")
        let connectEnabled = app.buttons["brew.connect"].isEnabled
        let summary = XCTAttachment(string: "server_confirmed_delta_seconds=1\npersisted_after_relaunch=true\nconnect_button_enabled=\(connectEnabled)")
        summary.name = "Guest-accrual-and-relaunch"; summary.lifetime = .keepAlways; add(summary)
        let screenshot = XCTAttachment(screenshot: app.screenshot())
        screenshot.name = "Guest-brew-after-confirmed-tap"; screenshot.lifetime = .keepAlways; add(screenshot)
        #endif
    }
    func testCellularTLSMatrixOnPhysicalPhone() async throws {
        #if targetEnvironment(simulator)
        throw XCTSkip("Run explicitly on the owner's physical phone with Wi-Fi and VPN off")
        #else
        var probes: [[String: Any]] = []
        for (host, tls12) in [("teavpn.cc", false), ("teavpn.cc", true), ("vpn-free.org", false), ("www.apple.com", false)] {
            let configuration = URLSessionConfiguration.ephemeral
            configuration.timeoutIntervalForRequest = 8; configuration.timeoutIntervalForResource = 10
            configuration.urlCache = nil; configuration.httpCookieStorage = nil
            configuration.httpShouldSetCookies = false
            if tls12 { configuration.tlsMaximumSupportedProtocolVersion = .TLSv12 }
            let metrics = LiveTLSMetrics()
            let session = URLSession(configuration: configuration, delegate: metrics, delegateQueue: nil)
            var row: [String: Any] = ["host": host, "mode": tls12 ? "TLS1.2" : "default"]
            let path = host == "www.apple.com" ? "/" : "/api/tea-brew/v1/auth/providers"
            do {
                let (_, response) = try await session.data(from: URL(string: "https://" + host + path)!)
                row["status"] = (response as? HTTPURLResponse)?.statusCode ?? 0
            } catch {
                var failure = error as NSError
                var chain: [[String: Any]] = []
                let domains = Set([NSURLErrorDomain, "kCFErrorDomainCFNetwork", NSOSStatusErrorDomain, NSPOSIXErrorDomain])
                for _ in 0..<4 {
                    var item: [String: Any] = ["domain": domains.contains(failure.domain) ? failure.domain : "other", "code": failure.code]
                    for key in ["_kCFStreamErrorCodeKey", "_kCFStreamErrorDomainKey", "_kCFNetworkCFStreamSSLErrorOriginalValue"] {
                        if let number = failure.userInfo[key] as? NSNumber { item[key] = number }
                    }
                    chain.append(item)
                    guard let next = failure.userInfo[NSUnderlyingErrorKey] as? NSError else { break }
                    failure = next
                }
                row["errors"] = chain
            }
            row["transactions"] = metrics.snapshot()
            probes.append(row); session.invalidateAndCancel()
        }
        let attachment = XCTAttachment(string: String(data: try JSONSerialization.data(withJSONObject: probes, options: [.prettyPrinted, .sortedKeys]), encoding: .utf8)!)
        attachment.name = "Cellular-strict-TLS-matrix"; attachment.lifetime = .keepAlways; add(attachment)
        XCTAssertTrue(probes.contains { $0["host"] as? String == "teavpn.cc" && $0["mode"] as? String == "default" && $0["status"] as? Int == 200 }, "Default TeaVPN TLS failed; inspect the matrix attachment")
        XCTAssertTrue(probes.allSatisfy { probe in
            guard let transactions = probe["transactions"] as? [[String: String]], !transactions.isEmpty else { return false }
            return transactions.allSatisfy { $0["cellular"] == "true" && $0["proxy"] == "false" }
        }, "The probes must use cellular without a proxy; inspect transport metrics")
        #endif
    }
    func testGuestConnectOpensAccountOnPhysicalPhone() throws {
        #if targetEnvironment(simulator)
        throw XCTSkip("Run explicitly on the owner's physical phone")
        #else
        let app = XCUIApplication(); app.launchArguments = []; app.launch(); acceptPrivacyDisclosureIfNeeded(app)
        XCTAssertTrue(app.buttons["tab.home"].waitForExistence(timeout: 10))
        app.buttons["tab.home"].tap()
        guard app.buttons["connection.login"].waitForExistence(timeout: 5) else {
            throw XCTSkip("A customer is signed in; this check must not start their VPN")
        }
        let power = app.buttons["connection.power"]
        XCTAssertTrue(power.isEnabled)
        power.tap()
        XCTAssertTrue(app.buttons["account.email"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["account.telegram"].exists)
        XCTAssertFalse(app.buttons["brew.cup"].exists)
        let screenshot = XCTAttachment(screenshot: app.screenshot())
        screenshot.name = "Physical-phone-connect-opens-account"; screenshot.lifetime = .keepAlways; add(screenshot)
        #endif
    }
    func testProductionTLSAndBrewStateOnPhysicalPhone() async throws {
        #if targetEnvironment(simulator)
        throw XCTSkip("Run explicitly on the owner's physical phone")
        #else
        var probes: [[String: String]]=[]
        for host in ["teavpn.cc", "vpn-free.org"] {
            let configuration=URLSessionConfiguration.ephemeral
            configuration.timeoutIntervalForRequest=8;configuration.timeoutIntervalForResource=10
            let session=URLSession(configuration:configuration)
            for attempt in 0..<3 {
                do {
                    let (_,response)=try await session.data(from:URL(string:"https://\(host)/api/tea-brew/v1/auth/providers")!)
                    probes.append(["host":host,"attempt":String(attempt),"status":String((response as? HTTPURLResponse)?.statusCode ?? 0)])
                } catch {
                    let error=error as NSError
                    probes.append(["host":host,"attempt":String(attempt),"error_domain":error.domain,"error_code":String(error.code)])
                }
            }
            session.invalidateAndCancel()
        }
        let diagnostic=XCTAttachment(string:String(data:try JSONSerialization.data(withJSONObject:probes,options:.prettyPrinted),encoding:.utf8)!)
        diagnostic.name="Physical-phone-strict-TLS-probes";diagnostic.lifetime = .keepAlways;add(diagnostic)
        XCTAssertTrue(probes.contains { $0["host"]=="teavpn.cc" && $0["status"]=="200" },"No successful strict TLS request from the physical phone")
        let app=XCUIApplication();app.launchArguments=[];app.launch(); acceptPrivacyDisclosureIfNeeded(app)
        XCTAssertTrue(app.buttons["tab.brew"].waitForExistence(timeout:10))
        app.buttons["tab.brew"].tap()
        let balance=app.staticTexts["brew.balance"]
        let loaded=NSPredicate { _,_ in
            balance.exists && balance.label != "—" && !balance.label.isEmpty
                && app.buttons["brew.cup"].isEnabled
                && !app.staticTexts["Не удалось обновить заварку"].exists
                && !app.staticTexts["Could not update your brew"].exists
        }
        XCTAssertEqual(XCTWaiter.wait(for:[XCTNSPredicateExpectation(predicate:loaded,object:nil)],timeout:65),.completed,"Brew state and tap session did not become ready")
        let screenshot=XCTAttachment(screenshot:app.screenshot());screenshot.name="Physical-phone-brew-state";screenshot.lifetime = .keepAlways;add(screenshot)
        #endif
    }
}

/// Run on an iOS simulator through Scripts/test-ios.sh. No customer credential is loaded.
final class NavigationSmokeTests: XCTestCase {
    var app: XCUIApplication!
    override func setUpWithError() throws {
        continueAfterFailure = false
        XCUIDevice.shared.orientation = .portrait
        app = XCUIApplication(); app.launchArguments = ["-ui-testing"]; app.launch(); acceptPrivacyDisclosureIfNeeded(app)
    }
    private func capture(_ name: String) {
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = name; attachment.lifetime = .keepAlways; add(attachment)
    }
    func testAnimatedCupKeepsNavigationResponsive() {
        for _ in 0..<3 {
            app.buttons["tab.brew"].tap()
            sleep(2)
            let snapshotStart = Date()
            XCTAssertTrue(app.buttons["brew.cup"].waitForExistence(timeout:3))
            XCTAssertEqual(app.buttons["brew.cup"].label,"Заварить чай")
            // Element queries also include test-service IPC and idle waits.
            // Keep the functional timeout and label assertion; record driver cost.
            let snapshot = XCTAttachment(string: "xctest_snapshot_round_trip_seconds=\(Date().timeIntervalSince(snapshotStart))")
            snapshot.name = "Navigation-snapshot-driver-round-trip"; snapshot.lifetime = .keepAlways; add(snapshot)
            let navigationStart = Date()
            app.buttons["tab.home"].tap()
            // tap() also waits for SpringBoard interruption handling; that
            // driver round trip is not an application input-latency measurement.
            let dispatch = XCTAttachment(string: "xctest_tap_round_trip_seconds=\(Date().timeIntervalSince(navigationStart))")
            dispatch.name = "Navigation-driver-round-trip"; dispatch.lifetime = .keepAlways; add(dispatch)
            XCTAssertTrue(app.staticTexts["connection.status"].waitForExistence(timeout:3))
        }
    }
    func testFourTabsAndGuestBrewEntry() {
        for tab in ["home", "brew", "router", "settings"] { XCTAssertTrue(app.buttons["tab." + tab].waitForExistence(timeout: 5)) }
        XCTAssertFalse(app.buttons["tab.servers"].exists); XCTAssertFalse(app.buttons["tab.profile"].exists)
        XCTAssertTrue(app.buttons["connection.power"].isEnabled)
        XCTAssertTrue(app.staticTexts["connection.disclaimer"].exists)
        capture("VPN-terminal-dark")
        app.buttons["connection.power"].tap()
        XCTAssertTrue(app.buttons["account.email"].waitForExistence(timeout: 3))
        XCTAssertTrue(app.buttons["account.telegram"].exists)
        XCTAssertFalse(app.buttons["brew.cup"].exists)
        capture("VPN-connect-needs-account")
        app.buttons["navigation.back"].tap()
        let scroll = app.scrollViews["connection.scroll"]
        let brew = app.buttons["connection.brew"]
        XCTAssertTrue(scroll.waitForExistence(timeout: 3))
        XCTAssertTrue(brew.waitForExistence(timeout: 3))
        // XCTest can call a partially covered button hittable while its center
        // is under the fixed tab bar. Scroll the whole button above that bar.
        for _ in 0..<4 {
            if brew.frame.minY >= scroll.frame.minY && brew.frame.maxY <= app.buttons["tab.home"].frame.minY - 8 { break }
            scroll.swipeUp()
        }
        XCTAssertGreaterThanOrEqual(brew.frame.minY, scroll.frame.minY)
        XCTAssertLessThanOrEqual(brew.frame.maxY, app.buttons["tab.home"].frame.minY - 8)
        XCTAssertTrue(brew.isHittable)
        brew.tap()
        XCTAssertTrue(app.buttons["brew.cup"].waitForExistence(timeout: 3))
        XCTAssertTrue(app.buttons["tab.brew"].isSelected)
        XCTAssertFalse(app.buttons["account.email.code"].exists)
        capture("Brew-guest-offline")
    }
    func testBrewConnectButtonCanBeScrolledAboveTabBar() {
        app.buttons["tab.brew"].tap()
        let scroll = app.scrollViews["brew.scroll"]
        let connect = app.buttons["brew.connect"]
        let tab = app.buttons["tab.brew"]
        XCTAssertTrue(scroll.waitForExistence(timeout: 5))
        XCTAssertTrue(connect.waitForExistence(timeout: 5))
        // SwiftUI reports CGRect.null for clipped off-screen controls. Query one
        // snapshot per check and wait for scrolling to settle before asserting.
        let visible = NSPredicate { _, _ in
            let frame = connect.frame
            return !frame.isNull && !frame.isInfinite && !frame.isEmpty
                && frame.minY >= scroll.frame.minY && frame.maxY <= tab.frame.minY - 8
        }
        for _ in 0..<6 {
            if visible.evaluate(with: nil) { break }
            // Anchor the gesture to the visible window, not SwiftUI's clipped
            // content frame (which can include controls outside the viewport).
            app.coordinate(withNormalizedOffset: CGVector(dx: 0.93, dy: 0.75))
                .press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.93, dy: 0.35)))
            if XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: visible, object: nil)], timeout: 2) == .completed { break }
        }
        XCTAssertTrue(visible.evaluate(with: nil), "The whole VPN button must be above the bottom navigation")
        // In the offline fixture the button is intentionally disabled; when enabled,
        // also ensure that its visible center can receive a touch.
        if connect.isEnabled { XCTAssertTrue(connect.isHittable) }
        capture("Brew-connect-above-tabs")
    }
    func testGuestCountryExplainsAutoKG() {
        app.buttons["connection.region"].tap()
        XCTAssertTrue(app.alerts["Другие страны"].waitForExistence(timeout: 3))
        XCTAssertFalse(app.buttons["server.de"].exists)
        app.alerts.buttons["Понятно"].tap()
        XCTAssertTrue(app.buttons["connection.region"].waitForExistence(timeout: 3))
    }
    func testRouterAccountLoginIsReachable() {
        app.buttons["tab.router"].tap()
        XCTAssertTrue(app.buttons["router.login"].waitForExistence(timeout: 3))
        capture("Router-terminal-signed-out")
        app.buttons["router.login"].tap()
        XCTAssertTrue(app.buttons["account.email"].waitForExistence(timeout: 3))
        XCTAssertTrue(app.buttons["account.telegram"].exists)
        XCTAssertTrue(app.buttons["account.apple"].exists)
        XCTAssertFalse(app.buttons["account.google"].exists)
    }
    func testLightThemeAndNestedSettings() {
        app.buttons["tab.settings"].tap()
        app.buttons["settings.appearance"].tap()
        app.buttons["theme.light"].tap(); capture("Appearance-terminal-light")
        app.buttons["theme.done"].tap()
        XCTAssertTrue(app.staticTexts["Светлая"].waitForExistence(timeout: 3))
        capture("Settings-terminal-light")
        app.buttons["tab.home"].tap()
        XCTAssertTrue(app.buttons["connection.power"].isEnabled)
    }
    func testGuestBrewEntryAfterLanguageChange() {
        app.buttons["tab.settings"].tap()
        let language = app.buttons["settings.language"]
        // Guest deletion adds a Settings row. On smaller phones the language
        // row starts below the tab bar and must be scrolled into the viewport.
        for _ in 0..<5 {
            if language.isHittable && language.frame.maxY < app.buttons["tab.home"].frame.minY - 4 { break }
            app.scrollViews.firstMatch.swipeUp()
        }
        XCTAssertTrue(language.isHittable)
        XCTAssertLessThan(language.frame.maxY, app.buttons["tab.home"].frame.minY - 4)
        language.tap()
        XCTAssertTrue(app.buttons["language.en"].waitForExistence(timeout: 5))
        app.buttons["language.en"].tap(); app.buttons["tab.home"].tap()
        XCTAssertEqual(app.staticTexts["connection.status"].label, "□ VPN IS OFF")
        XCTAssertTrue(app.buttons["connection.power"].isEnabled)
    }
    func testHomeSignInAndLegalDisclosure() {
        XCTAssertTrue(app.buttons["connection.login"].waitForExistence(timeout: 5))
        app.buttons["connection.login"].tap()
        XCTAssertTrue(app.buttons["account.email"].waitForExistence(timeout: 3))
        XCTAssertTrue(app.buttons["Конфиденциальность"].exists)
        XCTAssertTrue(app.buttons["Условия"].exists)
        capture("Account-data-disclosure")
        app.buttons["account.email"].tap()
        XCTAssertTrue(app.buttons["account.email.code"].waitForExistence(timeout: 3))
        capture("Account-email-form")
    }
    func testIPadLandscape() throws {
        guard UIDevice.current.userInterfaceIdiom == .pad else { throw XCTSkip("iPad-only orientation check") }
        XCUIDevice.shared.orientation = .landscapeLeft
        // Rotation can still be animating when XCTest reports the orientation
        // change. Wait for the window before deriving the Settings tap point.
        let landscape = NSPredicate { [self] _, _ in
            let window = app.windows.firstMatch.frame
            return window.width > window.height
        }
        XCTAssertEqual(XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: landscape, object: nil)], timeout: 20), .completed)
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
    func testAccountAccessScreenHasNoWebsiteOrPurchaseLink() {
        app.buttons["tab.settings"].tap()
        app.buttons["settings.subscription"].tap()
        XCTAssertTrue(app.staticTexts["Доступ аккаунта"].waitForExistence(timeout: 5) || app.staticTexts["Account access"].exists)
        XCTAssertFalse(app.buttons["access.website"].exists)
    }
}
