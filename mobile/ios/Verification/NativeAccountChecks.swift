import Foundation

// A small standalone XCTest-compatible runner for macOS Command Line Tools, which do not ship XCTest.
// Scripts/test-native-account-offline.sh compiles the SAME NativeAccountTests.swift source against these assertions.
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
struct NativeAccountChecks {
    static func main() async throws {
        let http = NativeAccountHTTPTests()
        try await http.testGoogleHandoffUsesPinnedBrowserURLAndNativeProofOnlyInPOST(); http.tearDown()
        http.testGoogleURLRejectsAdditionalParametersAndDifferentOriginOrRequest()
        try await http.testEmailLoginUsesProductionNativeContractWithoutAuthorization(); http.tearDown()
        try await http.testAccountDecodesActualBackendFixtureIncludingProfileLimits(); http.tearDown()
        try await http.testLegacyRouterTokenCanReadAccountUpgradeFlag(); http.tearDown()
        try http.testPKCEUsesRFC7636VectorAndCryptographicVerifier()
        try await http.testTelegramStartSendsOnlyChallengeAndValidatesBrowserURL(); http.tearDown()
        http.testTelegramURLCannotLeakCredentialsOrChangeOrigin()
        await http.testTelegramStartRejectsMismatchedRequestAndBrowserHandoff(); http.tearDown()
        try await http.testTelegramPollUsesVerifierAndDecodesPendingThenApproved(); http.tearDown()
        http.testPrivateSessionDisablesCookiesAndCachesAndRejectsRedirects()
        await http.testSafeStatusMappingNeverIncludesPrivateServerBody(); http.tearDown()
        await http.testNetworkAndCancellationRemainDistinct(); http.tearDown()
        await http.testMalformedOversizeAndCrossOriginResponsesAreRejected(); http.tearDown()
        await http.testInvalidTokensNeverReachTransportAndExpiredLoginIsRejected(); http.tearDown()
        try await http.testAccountRejectsDuplicateAndNonCanonicalCountries(); http.tearDown()
        let model = NativeAccountModelTests()
        try await model.testAppleCredentialMigrationAndRevocationClearSharedSession()
        try await model.testAppleCredentialCheckFailureKeepsSessionAndLateRevocationCannotClearAnotherLogin()
        await model.testGoogleAvailabilityAndApprovalShareTheExistingKeychainCustomer()
        try await model.testCancelledGoogleApprovalCannotRestoreAnOldSession()
        try await model.testLoginSharesKeychainCredentialNormalizesEmailAndLoadsRealAccount()
        try await model.testCredentialPublicationIsSynchronousAndLogoutClearsNativeState()
        await model.testKeychainSaveFailureLeavesBothSessionsSignedOut()
        await model.testLogoutReportsKeychainDeleteFailureAndClearsMemory()
        try await model.testCancelledLoginCannotPublishLateCredential()
        try await model.testLogoutRejectsLateAccountReply()
        try await model.testSameTokenSessionReplacementDiscardsOldRefreshAndAllowsNewRefresh()
        await model.testUnauthorizedRefreshClearsSharedSessionAndOldSnapshot()
        await model.testSelectionUsesOnlyAvailableBackendCountryAndPersistsAcrossModels()
        try await model.testPendingRouterIntentBlocksSessionReplacementWithoutLosingReceipt()
        await model.testTelegramApprovalSharesCredentialAndRefreshesAccount()
        try await model.testCancellingTelegramRejectsLateApproval()
        print("PASS: \(counter.passed) native account assertions (32 tests, real Core and backend fixture, offline; no iOS build).")
    }
}
