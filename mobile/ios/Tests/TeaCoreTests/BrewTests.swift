import XCTest
import Foundation
@testable import TeaCore

private func brewFixture(balance:Int=0,taps:Int=0,legacyLeagueFlag:Bool?=false) throws -> BrewState {
    let stamp=ISO8601DateFormatter().string(from:Date())
    var object:[String:Any]=["owner":"guest_synthetic","guest":true,"server_time":stamp,"day":"2026-12-05","reset_at":"2099-01-01T00:00:00Z",
        "balance_seconds":balance,"balance_limit_seconds":86400,"daily_taps":taps,"daily_tap_limit":2700,"seconds_per_tap":1,"taps_per_second":8,
        "tea_strength":Double(taps)/27,"streak":0,"best_streak":0,"points":0,"nickname":"Synthetic","selected_cup":"TEA BASIC","cups":["TEA BASIC"],
        "enabled":true,"free_connections_enabled":true,"haptics":false,"marketing_notifications":false,
        "speed_mbps":20,"daily_traffic_bytes":0,"daily_traffic_limit_bytes":5368709120,"tasks":[],"referrals":["awarded":0,"season_limit":5,"points":500,"active_days_required":3]]
    if let legacyLeagueFlag { object["league_enabled"] = legacyLeagueFlag }
    let decoder=JSONDecoder();decoder.keyDecodingStrategy = .convertFromSnakeCase
    return try decoder.decode(BrewState.self,from:JSONSerialization.data(withJSONObject:object))
}
final class BrewCompatibilityTests:XCTestCase {
    func testStateDecodesWithAndWithoutRetiredLeagueFlag() throws {
        for flag:Bool? in [nil, false, true] {
            let state=try brewFixture(balance:120,taps:30,legacyLeagueFlag:flag)
            XCTAssertEqual(state.balanceSeconds,120)
            XCTAssertEqual(state.dailyTaps,30)
            XCTAssertTrue(state.guest)
            XCTAssertTrue(state.freeConnectionsEnabled)
        }
    }
}
private final class MemoryBrewStore:BrewIdentityStore {
    var value:BrewLocalIdentity?
    var failSave=false
    func load() throws -> BrewLocalIdentity? { value }
    func save(_ value:BrewLocalIdentity) throws { if failSave { throw BrewIssue.storage }; self.value=value }
    func clear() throws { value=nil }
}
private final class CyclicDiagnosticError: NSError, @unchecked Sendable {
    init() { super.init(domain: "NSPOSIXErrorDomain", code: 9, userInfo: nil) }
    required init?(coder: NSCoder) { fatalError("Not used in tests") }
    override var userInfo: [String: Any] { [NSUnderlyingErrorKey: self] }
}
private actor BrewServer:BrewAPI {
    var received:[BrewBatch]=[]
    var processed:[String:BrewTapReply]=[:]
    var committed=0
    var loseFirstResponse=false
    var refuseMerge=false
    var requiredToken:String?
    var unavailable=false
    var cancelGuest=false
    var cancelState=false
    var cancelTaps=false
    var deletionCount=0
    var rejectDeletion=false
    func cancelNextGuest() { cancelGuest=true }
    func cancelNextState() { cancelState=true }
    func cancelNextTaps() { cancelTaps=true }
    func setUnavailable(_ value:Bool) { unavailable=value }
    func configureLoss() { loseFirstResponse=true }
    func configureRefusal() { refuseMerge=true }
    func expireToken() { requiredToken="synthetic-renewed-token" }
    func batches()->[BrewBatch] { received }
    func rejectNextDeletion() { rejectDeletion=true }
    func deletions() -> Int { deletionCount }
    func deleteAccount(token:String) async throws -> BrewDeletionReply {
        if rejectDeletion { throw BrewIssue.server(503,"Synthetic unavailable") }
        deletionCount += 1
        return .init(deleted:true,requestId:nil,completionDeadline:nil,status:nil)
    }
    func guest(installation:UUID,secret:String) async throws -> BrewGuestReply {
        if cancelGuest { cancelGuest=false;throw CancellationError() }
        if unavailable { throw BrewIssue.server(404,"Not Found") }
        return .init(token:requiredToken ?? "synthetic-guest-token-for-tests",owner:"guest_synthetic",expiresAt:"2099-01-01T00:00:00Z")
    }
    func state(token:String) async throws -> BrewState {
        if cancelState { cancelState=false;throw CancellationError() }
        if let requiredToken, token != requiredToken { throw BrewIssue.server(401,"Expired") }
        return try brewFixture(balance:committed,taps:committed)
    }
    func beginTaps(token:String) async throws -> BrewTapSession {
        .init(sessionId:"bts_"+String(repeating:"a",count:24),serverTime:ISO8601DateFormatter().string(from:Date()),expiresAt:"2099-01-01T00:00:00Z")
    }
    func taps(token:String,batch:BrewBatch) async throws -> BrewTapReply {
        if cancelTaps { cancelTaps=false;throw CancellationError() }
        if let requiredToken, token != requiredToken { throw BrewIssue.server(401,"Expired") }
        received.append(batch)
        if let result=processed[batch.batchId] { return result }
        committed+=batch.events.count
        let reply=BrewTapReply(accepted:batch.events.count,creditedSeconds:batch.events.count,state:try brewFixture(balance:committed,taps:committed))
        processed[batch.batchId]=reply
        if loseFirstResponse { loseFirstResponse=false;throw BrewIssue.network }
        return reply
    }
    func merge(token:String,guest:String) async throws {
        if refuseMerge { throw BrewIssue.server(409,"Synthetic active lease; wait for its receipt") }
    }
}

private final class BrewTransportProtocol: URLProtocol {
    static var errors: [URLError.Code] = []
    static var requests: [URLRequest] = []
    static var status = 200
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        Self.requests.append(request)
        if !Self.errors.isEmpty {
            client?.urlProtocol(self, didFailWithError: URLError(Self.errors.removeFirst()))
        } else {
            let response = HTTPURLResponse(url: request.url!, statusCode: Self.status, httpVersion: nil, headerFields: nil)!
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: Data("{\"ok\":true}".utf8))
            client?.urlProtocolDidFinishLoading(self)
        }
    }
    override func stopLoading() {}
}

final class BrewTransportTests:XCTestCase {
    private struct Reply: Decodable { let ok: Bool }
    override func setUp() {
        super.setUp();BrewTransportProtocol.errors=[];BrewTransportProtocol.requests=[];BrewTransportProtocol.status=200
    }
    private func client() -> BrewHTTPClient {
        let configuration=URLSessionConfiguration.ephemeral
        configuration.protocolClasses=[BrewTransportProtocol.self]
        return BrewHTTPClient(configuration:configuration)
    }
    func testTransientTLSHandshakeFailureRetriesTheSameOriginAndThenSucceeds() async throws {
        BrewTransportProtocol.errors=[.secureConnectionFailed,.secureConnectionFailed]
        let result:Reply=try await client().request("/auth/guest",method:"POST",body:["installation_id":"synthetic-id"])
        XCTAssertTrue(result.ok)
        XCTAssertEqual(BrewTransportProtocol.requests.count,3)
        XCTAssertTrue(BrewTransportProtocol.requests.allSatisfy { $0.url?.host=="teavpn.cc" && $0.httpMethod=="POST" })
    }
    func testPersistentTLSFailureIsBoundedToThreeAttempts() async {
        BrewTransportProtocol.errors=Array(repeating:.secureConnectionFailed,count:4)
        do { let _:Reply=try await client().request("/state");XCTFail("Expected TLS failure") }
        catch { XCTAssertTrue(error.localizedDescription.contains("-1200")) }
        XCTAssertEqual(BrewTransportProtocol.requests.count,3)
    }
    func testCertificateRejectionIsNotRetriedOrAccepted() async {
        BrewTransportProtocol.errors=[.serverCertificateUntrusted]
        do { let _:Reply=try await client().request("/state");XCTFail("Expected trust rejection") }
        catch { XCTAssertTrue(error.localizedDescription.contains("-1202")) }
        XCTAssertEqual(BrewTransportProtocol.requests.count,1)
    }
    func testCancellationAndHTTPFailureAreNotReplayed() async {
        BrewTransportProtocol.errors=[.cancelled]
        do { let _:Reply=try await client().request("/state");XCTFail("Expected cancellation") }
        catch { XCTAssertTrue(error is CancellationError) }
        XCTAssertEqual(BrewTransportProtocol.requests.count,1)
        BrewTransportProtocol.requests=[];BrewTransportProtocol.status=503
        do { let _:Reply=try await client().request("/tap-sessions",method:"POST");XCTFail("Expected HTTP failure") }
        catch { guard case BrewIssue.server(503,_)=error else { return XCTFail("Expected server error") } }
        XCTAssertEqual(BrewTransportProtocol.requests.count,1)
    }
}

final class BrewNetworkErrorTests:XCTestCase {
    func testNetworkErrorsHaveUsefulDistinctDescriptionsAndCodes() {
        let cases: [(URLError.Code, String)] = [
            (.notConnectedToInternet, "Нет доступа к интернету"),
            (.dataNotAllowed, "Нет доступа к интернету"),
            (.cannotFindHost, "Проверьте сеть и DNS"),
            (.dnsLookupFailed, "Проверьте сеть и DNS"),
            (.cannotConnectToHost, "Проверьте сеть и DNS"),
            (.secureConnectionFailed, "защищённое соединение"),
            (.serverCertificateUntrusted, "защищённое соединение"),
            (.timedOut, "не ответил вовремя"),
            (.badServerResponse, "Не удалось связаться")
        ]
        for (code, expected) in cases {
            let error = URLError(code, userInfo: [NSLocalizedDescriptionKey: "sensitive-token-and-address"])
            let description = BrewIssue.networkCode(error.errorCode).localizedDescription
            XCTAssertTrue(description.contains(expected), description)
            XCTAssertTrue(description.contains("Код: \(error.errorCode)."), description)
            XCTAssertFalse(description.contains("sensitive-token-and-address"), description)
            XCTAssertFalse(description.contains("прогресс сохранён"), description)
        }
    }

    func testUnderlyingCodesArePreservedWithoutSensitiveUserInfo() {
        let nested = NSError(domain: "NSOSStatusErrorDomain", code: -9813, userInfo: [
            NSLocalizedDescriptionKey: "secret certificate details",
            NSURLErrorFailingURLStringErrorKey: "https://private.example/token"
        ])
        let error = NSError(domain: NSURLErrorDomain, code: -1200, userInfo: [NSUnderlyingErrorKey: nested])
        let description = BrewIssue.networkError(error).localizedDescription
        XCTAssertTrue(description.contains("Код: -1200."))
        XCTAssertTrue(description.contains("NSOSStatusErrorDomain: -9813"))
        XCTAssertFalse(description.contains("secret"))
        XCTAssertFalse(description.contains("private.example"))
        XCTAssertFalse(description.contains("token"))
    }

    func testUnknownDomainsAreRedactedAndUnderlyingDepthIsBounded() {
        var nested = NSError(domain: "NSPOSIXErrorDomain", code: 5)
        for code in (1...5).reversed() {
            nested = NSError(domain: "sensitive-domain.example", code: code, userInfo: [NSUnderlyingErrorKey: nested])
        }
        let error = NSError(domain: NSURLErrorDomain, code: -1005, userInfo: [NSUnderlyingErrorKey: nested])
        let description = BrewIssue.networkError(error).localizedDescription
        for code in 1...4 { XCTAssertTrue(description.contains("other: \(code)"), description) }
        XCTAssertFalse(description.contains("other: 5"), description)
        XCTAssertFalse(description.contains("sensitive-domain.example"), description)
        XCTAssertFalse(description.contains("NSPOSIXErrorDomain"), description)
    }

    func testWithoutUnderlyingErrorDescriptionStaysUnchanged() {
        let error = NSError(domain: NSURLErrorDomain, code: -1200)
        XCTAssertEqual(BrewIssue.networkError(error).localizedDescription, BrewIssue.networkCode(-1200).localizedDescription)
    }

    func testCyclicUnderlyingErrorStopsAfterFirstOccurrence() {
        let cyclic = CyclicDiagnosticError()
        let error = NSError(domain: NSURLErrorDomain, code: -1200, userInfo: [NSUnderlyingErrorKey: cyclic])
        let description = BrewIssue.networkError(error).localizedDescription
        XCTAssertEqual(description.components(separatedBy: "NSPOSIXErrorDomain: 9").count, 2)
    }
}

@MainActor
final class BrewTests:XCTestCase {
    @MainActor func testGuestDeletionClearsSecretAndRequiresExplicitNewGuestAfterRelaunch() async throws {
        let server=BrewServer(), store=MemoryBrewStore()
        let model=BrewModel(api:server,store:store)
        await model.synchronize(accountToken:nil)
        XCTAssertTrue(model.hasGuestIdentity)
        let oldInstallation=store.value?.installation
        _ = try await model.deleteGuest()
        XCTAssertNil(model.token); XCTAssertNil(model.state); XCTAssertTrue(model.guestDeleted)
        XCTAssertEqual(store.value?.secret, ""); XCTAssertNil(store.value?.token)
        let relaunched=BrewModel(api:server,store:store)
        await relaunched.synchronize(accountToken:nil)
        XCTAssertTrue(relaunched.guestDeleted); XCTAssertNil(relaunched.token)
        await relaunched.startNewGuest()
        XCTAssertFalse(relaunched.guestDeleted); XCTAssertTrue(relaunched.hasGuestIdentity)
        XCTAssertNotEqual(store.value?.installation,oldInstallation)
        let deleted=await server.deletions(); XCTAssertEqual(deleted,1)
    }
    @MainActor func testFailedGuestDeletionKeepsIdentityAndBalance() async throws {
        let server=BrewServer(), store=MemoryBrewStore()
        let model=BrewModel(api:server,store:store)
        await model.synchronize(accountToken:nil)
        let secret=store.value?.secret, token=model.token
        await server.rejectNextDeletion()
        do { _ = try await model.deleteGuest(); XCTFail("Expected rejection") } catch {}
        XCTAssertEqual(store.value?.secret,secret); XCTAssertEqual(model.token,token)
        XCTAssertFalse(model.guestDeleted); XCTAssertTrue(model.hasGuestIdentity)
    }

    func testCancelledBootstrapDoesNotDisplayAnInternalErrorOrReplaceTheIdentity() async {
        let api=BrewServer(),store=MemoryBrewStore(),model=BrewModel(api:api,store:store)
        model.setIssue("Previous genuine network failure")
        await api.cancelNextGuest();await model.synchronize(accountToken:nil)
        let identity=store.value?.installation
        XCTAssertEqual(model.issue,"Previous genuine network failure")
        XCTAssertFalse(model.loading)
        XCTAssertNil(model.state)
        await model.synchronize(accountToken:nil)
        XCTAssertEqual(store.value?.installation,identity)
        XCTAssertNil(model.issue)
        XCTAssertTrue(model.canTap)
    }
    func testCancelledRefreshPreservesTheConfirmedWallet() async {
        let api=BrewServer(),store=MemoryBrewStore(),model=BrewModel(api:api,store:store)
        await model.synchronize(accountToken:nil)
        XCTAssertTrue(model.tap());await model.flush()
        await api.cancelNextState();await model.refresh()
        XCTAssertNil(model.issue)
        XCTAssertEqual(model.state?.balanceSeconds,1)
    }
    func testCancelledBatchRemainsDurableAndRetriesWithoutDoubleCredit() async {
        let api=BrewServer(),store=MemoryBrewStore(),model=BrewModel(api:api,store:store)
        await model.synchronize(accountToken:nil)
        XCTAssertTrue(model.tap());await api.cancelNextTaps();await model.flush()
        let batch=store.value?.pending
        XCTAssertNotNil(batch)
        XCTAssertEqual(model.state?.balanceSeconds,0)
        XCTAssertNil(model.issue)
        await model.flush()
        let received=await api.batches()
        XCTAssertEqual(received.last?.batchId,batch?.batchId)
        XCTAssertEqual(model.state?.balanceSeconds,1)
        XCTAssertNil(store.value?.pending)
    }
    func testUnavailableBackendRetriesSameInstallationWithoutInventingRewards() async {
        let api=BrewServer(),store=MemoryBrewStore(),model=BrewModel(api:api,store:store)
        await api.setUnavailable(true)
        await model.synchronize(accountToken:nil)
        let installation=store.value?.installation,secret=store.value?.secret
        XCTAssertNotNil(installation)
        XCTAssertNil(model.state)
        XCTAssertFalse(model.tap())
        XCTAssertEqual(model.pendingCount,0)
        XCTAssertNotNil(model.issue)
        await api.setUnavailable(false)
        await model.synchronize(accountToken:nil)
        XCTAssertEqual(store.value?.installation,installation)
        XCTAssertEqual(store.value?.secret,secret)
        XCTAssertNil(model.issue)
        XCTAssertEqual(model.state?.balanceSeconds,0)
        XCTAssertTrue(model.tap())
        await model.flush()
        XCTAssertEqual(model.state?.balanceSeconds,1)
    }
    func testAnimationDoesNotGrantSpendableTimeBeforeServerConfirmation() async {
        let api=BrewServer(),store=MemoryBrewStore(),model=BrewModel(api:api,store:store)
        await model.synchronize(accountToken:nil)
        XCTAssertTrue(model.canTap)
        XCTAssertTrue(model.tap())
        XCTAssertEqual(model.pendingCount,1)
        XCTAssertEqual(model.state?.balanceSeconds,0)
        XCTAssertFalse(model.canConnect)
        await model.flush()
        XCTAssertEqual(model.state?.balanceSeconds,1)
        XCTAssertEqual(model.pendingCount,0)
        XCTAssertTrue(model.canConnect)
    }
    func testLostResponseRetriesTheSameEventAndBatchWithoutDoubleCredit() async {
        let api=BrewServer(),store=MemoryBrewStore(),model=BrewModel(api:api,store:store)
        await api.configureLoss();await model.synchronize(accountToken:nil)
        XCTAssertTrue(model.tap());await model.flush()
        XCTAssertEqual(model.state?.balanceSeconds,0)
        XCTAssertNotNil(store.value?.pending)
        await model.flush()
        let batches=await api.batches()
        XCTAssertEqual(batches.count,2)
        XCTAssertEqual(batches[0].batchId,batches[1].batchId)
        XCTAssertEqual(batches[0].events.first?.id,batches[1].events.first?.id)
        XCTAssertEqual(model.state?.balanceSeconds,1)
        XCTAssertNil(store.value?.pending)
    }
    func testRestartRecoversGuestOutboxFromKeychainStore() async {
        let api=BrewServer(),store=MemoryBrewStore(),first=BrewModel(api:api,store:store)
        await api.configureLoss();await first.synchronize(accountToken:nil)
        XCTAssertTrue(first.tap());await first.flush()
        let restored=BrewModel(api:api,store:store)
        await restored.flush()
        XCTAssertEqual(restored.state?.balanceSeconds,1)
        XCTAssertNil(store.value?.pending)
        let batches=await api.batches()
        XCTAssertEqual(batches[0].batchId,batches[1].batchId)
    }
    func testFailedStorageDoesNotCreateAMemoryOnlyGuest() async {
        let store=MemoryBrewStore();store.failSave=true
        let model=BrewModel(api:BrewServer(),store:store)
        await model.synchronize(accountToken:nil)
        XCTAssertNil(model.token);XCTAssertNil(model.state);XCTAssertFalse(model.canTap)
    }
    func testExpiredGuestTokenRenewsBeforeRetryingPersistentBatch() async {
        let api=BrewServer(),store=MemoryBrewStore(),first=BrewModel(api:api,store:store)
        await api.configureLoss();await first.synchronize(accountToken:nil)
        XCTAssertTrue(first.tap());await first.flush()
        await api.expireToken()
        let restored=BrewModel(api:api,store:store)
        await restored.synchronize(accountToken:nil)
        XCTAssertEqual(restored.state?.balanceSeconds,1)
        XCTAssertNil(store.value?.pending)
        XCTAssertNil(restored.issue)
        let batches=await api.batches()
        XCTAssertEqual(batches.count,2)
        XCTAssertEqual(batches[0].batchId,batches[1].batchId)
    }
    func testMergeConflictRetainsGuestIdentityAndConfirmedProgress() async {
        let api=BrewServer(),store=MemoryBrewStore(),model=BrewModel(api:api,store:store)
        await model.synchronize(accountToken:nil)
        XCTAssertTrue(model.tap());await model.flush()
        let secret=store.value?.secret
        await api.configureRefusal();await model.synchronize(accountToken:"synthetic-signed-in-token")
        XCTAssertEqual(store.value?.secret,secret)
        XCTAssertTrue(model.guest)
        XCTAssertEqual(model.state?.balanceSeconds,1)
        XCTAssertNotNil(model.issue)
    }
    func testActiveGuestRenewsWhenServerRejectsExpiredToken() async {
        let api=BrewServer(),store=MemoryBrewStore(),model=BrewModel(api:api,store:store)
        await model.synchronize(accountToken:nil)
        XCTAssertTrue(model.tap())
        await api.expireToken();await model.refresh()
        XCTAssertEqual(model.state?.balanceSeconds,1)
        XCTAssertNil(model.issue)
        XCTAssertNil(store.value?.pending)
        XCTAssertTrue(model.canTap)
    }
}
