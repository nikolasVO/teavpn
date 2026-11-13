import Foundation

// A small standalone XCTest-compatible runner for macOS Command Line Tools, which do not ship XCTest.
// Scripts/test-router-offline.sh compiles the SAME RouterTests.swift source against these assertions.
class XCTestCase { func tearDown() {} }
private let counter = CheckCounter()
private final class CheckCounter {
    let lock = NSLock(); var passed = 0
    func record(_ ok: Bool, _ message: String) {
        guard ok else { fatalError("FAIL: " + message) }
        lock.lock(); passed += 1; lock.unlock()
    }
}
func XCTAssertTrue(_ value: @autoclosure () -> Bool, _ message: String = "", file: StaticString = #filePath, line: UInt = #line) { counter.record(value(), "\(file):\(line) " + message) }
func XCTAssertFalse(_ value: @autoclosure () -> Bool, _ message: String = "", file: StaticString = #filePath, line: UInt = #line) { XCTAssertTrue(!value(), message, file: file, line: line) }
func XCTAssertNil<T>(_ value: @autoclosure () -> T?, _ message: String = "", file: StaticString = #filePath, line: UInt = #line) { XCTAssertTrue(value() == nil, message, file: file, line: line) }
func XCTAssertNotNil<T>(_ value: @autoclosure () -> T?, _ message: String = "", file: StaticString = #filePath, line: UInt = #line) { XCTAssertTrue(value() != nil, message, file: file, line: line) }
func XCTAssertEqual<T: Equatable>(_ left: @autoclosure () throws -> T, _ right: @autoclosure () throws -> T, _ message: String = "", file: StaticString = #filePath, line: UInt = #line) { do { let a = try left(); let b = try right(); XCTAssertTrue(a == b, message, file: file, line: line) } catch { fatalError("FAIL: unexpected error \(file):\(line)") } }
func XCTAssertThrowsError<T>(_ expression: @autoclosure () throws -> T, _ message: String = "", file: StaticString = #filePath, line: UInt = #line) {
    do { _ = try expression(); fatalError("FAIL: expected error \(file):\(line) " + message) } catch { counter.record(true, message) }
}
func XCTFail(_ message: String, file: StaticString = #filePath, line: UInt = #line) { fatalError("FAIL: \(file):\(line) " + message) }

@main
@MainActor
struct RouterChecks {
    static func main() async throws {
        let domains = RouterDomainTests()
        try domains.testDomainNormalizationAndSubdomains()
        domains.testRejectsURLPathsWildcardIPsAndInvalidLabels()
        domains.testUnknownReceiptFailsClosed()
        try domains.testRouterDecodesServerFields()
        try domains.testThreeNetworksAndLanDecodeWithoutChangingVpnState()
        try domains.testAbsentObservedSnapshotCannotBeControlled()
        domains.testIDsCannotChangeURLPathOrOrigin()
        try domains.testOldServerAndLegacyPendingDecodeWithoutCountrySupport()
        let account = RouterAccountTests()
        await account.testRealLoginStoresOnlySessionAndLoadsRouters()
        try await account.testLeavingSignInRejectsLateResponse()
        await account.testCredentialSaveFailureDoesNotCreateMemoryOnlySession()
        try await account.testCommandNeverOptimisticallyChangesActualState()
        try await account.testBypassAcknowledgementNeedsObservedDomainList()
        try await account.testBoundedPendingPollingNeverResubmitsPOST()
        try await account.testLostPOSTAcknowledgementDoesNotRetry()
        try await account.testRelaunchResolvesLostAcknowledgementWithSamePersistedKey()
        try await account.testRelaunchPendingReceiptOnlyUsesGET()
        try await account.testLeasedAndUnrecognizedStatesCannotBeClearedAsTerminal()
        try await account.testUnknownTerminalNeedsExplicitReconciliation()
        await account.testPersistingIntentFailurePreventsPOST()
        try await account.testExplicitPOSTRejectionsClearIntentAndAllowIntentionalRetry()
        try await account.testLostAcknowledgementThen429KeepsSamePersistedKey()
        try await account.testSlowPOSTConsumesWallBudgetWithoutStartingPollRequests()
        await account.testOfflineAndInvalidDomainDoNotSendCommand()
        await account.testUnauthorizedRefreshClearsKeychainSession()
        try await account.testLogoutRejectsLateRefreshResponse()
        try await account.testLogoutRejectsLateCommandResponse()
        try await account.testFailedCommandIsNotPresentedAsSuccess()
        try await account.testCountrySelectionRequiresCapabilityAndActualCountryCatalog()
        try await account.testCountrySuccessRequiresObservedSnapshotAndPreservesVpnState()
        try await account.testCountryIntentSurvivesRelaunchAndLostReplyWithSameParameters()
        let http = RouterHTTPTests()
        try await http.testListUsesExactHTTPSOriginAndBearerHeader(); http.tearDown()
        try await http.testCommandUsesExactActionDomainAndIdempotencyKey(); http.tearDown()
        try await http.testCountryCommandUsesOnlyCanonicalCountryAndSameNonce(); http.tearDown()
        await http.testDetailCannotReturnAnotherRoutersSnapshot(); http.tearDown()
        http.testRedirectDelegateNeverForwardsCredentials()
        await http.testRedirectResponseIsRejectedWithoutInterpretingBody(); http.tearDown()
        await http.testUnknownUnauthorizedAndOversizeResponsesAreSafeErrors(); http.tearDown()
        await http.testHeaderInjectionRejectedBeforeNetwork(); http.tearDown()
        print("PASS: \(counter.passed) router assertions (39 tests, real Core, offline fixtures; no iOS build).")
    }
}
