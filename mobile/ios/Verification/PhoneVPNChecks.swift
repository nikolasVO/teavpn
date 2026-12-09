import Foundation

// Minimal XCTest-compatible runner for exactly the same test bodies on Command Line Tools.
class XCTestCase {}
private var assertions = 0
func XCTAssertEqual<T: Equatable>(_ lhs: T, _ rhs: T, file: StaticString = #filePath, line: UInt = #line) {
    assertions += 1; precondition(lhs == rhs, "Values differ at \(file):\(line)")
}
func XCTAssertTrue(_ value: @autoclosure () throws -> Bool, file: StaticString = #filePath, line: UInt = #line) {
    assertions += 1
    do { let result = try value(); precondition(result, "Expected true at \(file):\(line)") }
    catch { preconditionFailure("Unexpected error at \(file):\(line)") }
}
func XCTAssertFalse(_ value: @autoclosure () throws -> Bool, file: StaticString = #filePath, line: UInt = #line) {
    assertions += 1
    do { let result = try value(); precondition(!result, "Expected false at \(file):\(line)") }
    catch { preconditionFailure("Unexpected error at \(file):\(line)") }
}
func XCTAssertThrowsError<T>(_ value: @autoclosure () throws -> T, file: StaticString = #filePath, line: UInt = #line, _ handler: (Error) -> Void = { _ in }) {
    assertions += 1
    do { _ = try value(); preconditionFailure("Expected error at \(file):\(line)") } catch { handler(error) }
}
@main struct Checks {
    static func main() throws {
        let tests = PhoneVPNTests()
        try tests.testProjectsOnlyAuthorizedNodeAndLocalTun()
        try tests.testRejectsPlaintextAndDisabledCertificateVerification()
        try tests.testRejectsPolicyDowngradeAndAmbiguousNodes()
        try tests.testRejectsUntrustedTLSFilesAndNegativeDescriptor()
        try tests.testDropsOutboundProxyChainsAndInterfaceBindings()
        try tests.testLeaseCountryAndExpiryAreMandatory()
        try tests.testRealBackendXHTTPShape()
        try tests.testGostRequiresLocalBridgeAndPreservesInnerAuthentication()
        try tests.testGostRejectsEndpointRedirectionAndPolicyDowngrade()
        print("PASS: \(assertions) phone VPN assertions / 9 test bodies (offline; no device VPN validation).")
    }
}
