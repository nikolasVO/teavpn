import XCTest
@testable import TeaCore

final class ValidationTests: XCTestCase {
    func testValidEmails() {
        for value in ["nik@example.com", " NIK@EXAMPLE.COM ", "a+b@sub.example.org", "a.b@x.co"] { XCTAssertTrue(Validation.email(value), value) }
    }
    func testInvalidEmails() {
        for value in ["", "not-an-email", "a@", "a @example.com", "a@example", "a@example..com", "a@-bad.com"] { XCTAssertFalse(Validation.email(value), value) }
    }
    func testEmailNormalization() { XCTAssertEqual(Validation.normalizedEmail(" Nik@Example.COM\n"), "nik@example.com") }
    func testFormValidationOrder() {
        XCTAssertEqual(Validation.form(email: "bad", password: "123"), .email)
        XCTAssertEqual(Validation.form(email: "a@b.com", password: "1234567"), .password)
        XCTAssertEqual(Validation.form(email: "a@b.com", password: "12345678", confirmation: "99999999"), .passwordMismatch)
        XCTAssertNil(Validation.form(email: "a@b.com", password: "12345678", confirmation: "12345678"))
    }
    func testLongPasswordRejected() { XCTAssertEqual(Validation.form(email: "a@b.com", password: String(repeating: "a", count: 129)), .password) }
    func testHTTPSLinkAccepted() { XCTAssertEqual(Validation.httpsURL("https://vpn-vip-hub.emergent.host")?.host, "vpn-vip-hub.emergent.host") }
    func testHTTPSQueryAccepted() { XCTAssertNotNil(Validation.httpsURL("https://example.com/a?b=c#d")) }
    func testUnsafeSchemesRejected() {
        for url in ["http://example.com", "javascript:alert(1)", "file:///etc/passwd", "tg://resolve?domain=test", "/relative"] { XCTAssertNil(Validation.httpsURL(url), url) }
    }
    func testCredentialsAndWhitespaceRejected() {
        for url in ["https://name:password@example.com", "https://user@example.com", " https://example.com", "https://example.com\n", "https://exa mple.com", "https://"] { XCTAssertNil(Validation.httpsURL(url), url) }
    }
    func testInvalidPortRejected() { XCTAssertNil(Validation.httpsURL("https://example.com:99999")) }
    func testTelegramUsernameAccepted() {
        XCTAssertEqual(Validation.telegramURL(username: "@teavpn_support")?.absoluteString, "https://t.me/teavpn_support")
        XCTAssertEqual(Validation.telegramURL(username: " example_support ")?.host, "t.me")
    }
    func testTelegramMalformedUsernameRejected() {
        for handle in ["", "x", "12345", "@bad/name", "https://t.me/user", "@name?start=1", "@hello world"] { XCTAssertNil(Validation.telegramURL(username: handle), handle) }
    }
}
