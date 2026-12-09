import XCTest
import Foundation
@testable import TeaCore

private let nativeTestToken = "synthetic-native-session-token"
private let nativeVerifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
private let nativeRequestID = "mra_" + String(repeating: "a", count: 24)
private func nativeFixture() throws -> Data {
    let fallback = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("android/app/src/test/resources/native-account-backend-fixture.json")
    let url = ProcessInfo.processInfo.environment["TEAVPN_NATIVE_FIXTURE"].map { URL(fileURLWithPath: $0) } ?? fallback
    return try Data(contentsOf: url)
}
private func nativeSnapshot(userID: String = "owner-a", status: String = "active", serversAvailable: Bool = true) throws -> NativeAccountSnapshot {
    var json = try JSONSerialization.jsonObject(with: nativeFixture()) as! [String: Any]
    var user = json["user"] as! [String: Any]; user["id"] = userID; json["user"] = user
    var subscription = json["subscription"] as! [String: Any]; subscription["status"] = status; json["subscription"] = subscription
    if !serversAvailable {
        json["servers"] = (json["servers"] as! [[String: Any]]).map { server in
            var value = server; value["available"] = false; return value
        }
    }
    return try JSONDecoder().decode(NativeAccountSnapshot.self, from: JSONSerialization.data(withJSONObject: json))
}
private func nativeLoginJSON(token: String = nativeTestToken, expiresAt: String = "2099-01-01T00:00:00Z") throws -> Data {
    let fixture = try JSONSerialization.jsonObject(with: nativeFixture()) as! [String: Any]
    return try JSONSerialization.data(withJSONObject: ["token": token, "user": fixture["user"]!,
        "device_id": "90d52f21-378c-4959-8f0e-8bd3bd7d95d7", "expires_at": expiresAt])
}
private func nativeLogin(token: String = nativeTestToken) throws -> NativeAccountLogin {
    try JSONDecoder().decode(NativeAccountLogin.self, from: nativeLoginJSON(token: token))
}
private func nativeTelegramStartJSON(url: String? = nil, requestID: String = nativeRequestID) throws -> Data {
    try JSONSerialization.data(withJSONObject: ["request_id": requestID,
        "device_code": "mdd_" + String(repeating: "b", count: 43), "user_code": "ABCD-1234",
        "verification_url": url ?? "https://teavpn.cc/api/mobile/v1/auth/telegram/open/" + requestID,
        "expires_at": "2099-01-01T00:00:00Z", "interval": 3])
}
private func nativeRequestJSON(_ request: URLRequest) throws -> [String: Any] {
    let data: Data
    if let body = request.httpBody { data = body }
    else if let stream = request.httpBodyStream {
        stream.open(); defer { stream.close() }; var bytes = [UInt8](repeating: 0, count: 4096); var body = Data()
        while stream.hasBytesAvailable {
            let count = stream.read(&bytes, maxLength: bytes.count)
            if count <= 0 { break }; body.append(contentsOf: bytes.prefix(count))
        }
        data = body
    } else { throw NativeAccountIssue.invalidResponse }
    return try JSONSerialization.jsonObject(with:data) as! [String:Any]
}
private func nativeRequestBody(_ request:URLRequest) throws -> [String:String] {
    try nativeRequestJSON(request).compactMapValues { $0 as? String }
}
private final class NativeURLProtocol: URLProtocol {
    static var handler: ((URLRequest) throws -> (Int, Data, URL?))?
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        do {
            let (status, data, url) = try Self.handler!(request)
            let response = HTTPURLResponse(url: url ?? request.url!, statusCode: status, httpVersion: "HTTP/1.1", headerFields: ["Content-Type": "application/json"])!
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: data); client?.urlProtocolDidFinishLoading(self)
        } catch { client?.urlProtocol(self, didFailWithError: error) }
    }
    override func stopLoading() {}
}

final class NativeAccountHTTPTests: XCTestCase {
    override func tearDown() { NativeURLProtocol.handler = nil; super.tearDown() }
    private func client() -> NativeAccountHTTPClient {
        let configuration = NativeAccountHTTPClient.privateConfiguration()
        configuration.protocolClasses = [NativeURLProtocol.self]
        return NativeAccountHTTPClient(session: URLSession(configuration: configuration))
    }
    func testGoogleHandoffUsesPinnedBrowserURLAndNativeProofOnlyInPOST() async throws {
        let id = "mga_" + String(repeating:"g",count:24)
        let url = "https://teavpn.cc/app-login/" + id
        var call = 0
        NativeURLProtocol.handler = { request in
            call += 1; XCTAssertNil(request.value(forHTTPHeaderField:"Authorization"))
            if call == 1 { XCTAssertEqual(request.url?.path,"/api/mobile/v1/auth/providers"); return (200,Data("{\"google\":{\"enabled\":true}}".utf8),nil) }
            let body = try nativeRequestBody(request)
            if call == 2 {
                XCTAssertEqual(request.url?.path,"/api/mobile/v1/auth/google/start")
                XCTAssertEqual(body["code_challenge"],try NativeAccountPKCE.challenge(nativeVerifier)); XCTAssertNil(body["code_verifier"])
                return (200,try JSONSerialization.data(withJSONObject:["request_id":id,"verification_url":url,"device_code":"mdd_"+String(repeating:"b",count:43),"user_code":"ABCD-1234","expires_at":"2099-01-01T00:00:00Z","interval":3,"provider":"google"]),nil)
            }
            XCTAssertEqual(request.url?.path,"/api/mobile/v1/auth/google/poll")
            XCTAssertEqual(body["code_verifier"],nativeVerifier); XCTAssertEqual(body["request_id"],id)
            var result=try JSONSerialization.jsonObject(with:nativeLoginJSON()) as! [String:Any];result["status"]="approved"
            return (200,try JSONSerialization.data(withJSONObject:result),nil)
        }
        let api=client(); let available=try await api.providers(); XCTAssertTrue(available.google.enabled)
        let pending=try await api.startGoogle(installationID:UUID(),verifier:nativeVerifier)
        XCTAssertEqual(pending.provider,.google); XCTAssertEqual(pending.verificationURL.absoluteString,url)
        switch try await api.pollGoogle(pending) { case .approved(let login): XCTAssertEqual(login.token,nativeTestToken); default:XCTFail("Expected Google device session") }
        do { _ = try await api.pollTelegram(pending); XCTFail("Google proof crossed into Telegram") } catch { XCTAssertEqual(error as? NativeAccountIssue,.invalidResponse) }
    }
    func testGoogleURLRejectsAdditionalParametersAndDifferentOriginOrRequest() {
        let id="mga_"+String(repeating:"g",count:24);let url="https://teavpn.cc/app-login/"+id
        for invalid in [url+"?code=secret",url+"#verifier",url+"/",url.replacingOccurrences(of:"teavpn.cc",with:"evil.test"),url.replacingOccurrences(of:"mga_",with:"mra_")] {
            XCTAssertThrowsError(try NativeAccountPKCE.googleVerificationURL(invalid,requestID:id))
        }
    }
    func testEmailLoginUsesProductionNativeContractWithoutAuthorization() async throws {
        let installation = UUID()
        NativeURLProtocol.handler = { request in
            XCTAssertEqual(request.url?.absoluteString, "https://teavpn.cc/api/mobile/v1/auth/email")
            XCTAssertEqual(request.httpMethod, "POST"); XCTAssertNil(request.value(forHTTPHeaderField: "Authorization"))
            XCTAssertEqual(request.value(forHTTPHeaderField: "Content-Type"), "application/json")
            XCTAssertEqual(request.value(forHTTPHeaderField: "Cache-Control"), "no-store")
            let body = try nativeRequestBody(request)
            XCTAssertEqual(Set(body.keys), Set(["email", "password", "platform", "installation_id", "device_name"]))
            XCTAssertEqual(body["email"], "a@example.test"); XCTAssertEqual(body["password"], "synthetic-password")
            XCTAssertEqual(body["platform"], "ios"); XCTAssertEqual(body["installation_id"], installation.uuidString.lowercased())
            XCTAssertTrue((body["device_name"]?.count ?? 1000) <= 96)
            return (200, try nativeLoginJSON(), nil)
        }
        let login = try await client().login(email: "a@example.test", password: "synthetic-password", installationID: installation)
        XCTAssertEqual(login.user.id, "owner-a"); XCTAssertEqual(login.token, nativeTestToken)
        XCTAssertFalse(login.deviceID.isEmpty)
    }
    func testAccountDecodesActualBackendFixtureIncludingProfileLimits() async throws {
        NativeURLProtocol.handler = { request in
            XCTAssertEqual(request.url?.absoluteString, "https://teavpn.cc/api/mobile/v1/account")
            XCTAssertEqual(request.httpMethod, "GET"); XCTAssertNil(request.httpBody)
            XCTAssertEqual(request.value(forHTTPHeaderField: "Authorization"), "Bearer " + nativeTestToken)
            return (200, try nativeFixture(), nil)
        }
        let snapshot = try await client().account(token: nativeTestToken)
        XCTAssertEqual(snapshot.user.id, "owner-a"); XCTAssertEqual(snapshot.subscription.status, "active")
        XCTAssertEqual(snapshot.subscription.deviceLimit, 1); XCTAssertEqual(snapshot.subscription.trafficUsedBytes, 1024)
        XCTAssertEqual(snapshot.servers.map(\.countryCode), ["DE", "NL"])
        XCTAssertEqual(snapshot.profiles.first?.id, "profile-a"); XCTAssertEqual(snapshot.devices.count, 1)
        XCTAssertFalse(snapshot.requiresSessionUpgrade)
    }
    func testLegacyRouterTokenCanReadAccountUpgradeFlag() async throws {
        NativeURLProtocol.handler = { _ in
            let json = String(data: try nativeFixture(), encoding: .utf8)!.replacingOccurrences(of: "\"requires_session_upgrade\": false", with: "\"requires_session_upgrade\": true")
            return (200, Data(json.utf8), nil)
        }
        let snapshot = try await client().account(token: nativeTestToken)
        XCTAssertTrue(snapshot.requiresSessionUpgrade)
    }
    func testPKCEUsesRFC7636VectorAndCryptographicVerifier() throws {
        XCTAssertEqual(try NativeAccountPKCE.challenge(nativeVerifier), "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM")
        let a = try NativeAccountPKCE.verifier(); let b = try NativeAccountPKCE.verifier()
        XCTAssertEqual(a.count, 43); XCTAssertFalse(a == b); XCTAssertEqual(try NativeAccountPKCE.challenge(a).count, 43)
        for invalid in ["", String(repeating: "a", count: 42), String(repeating: "a", count: 129), String(repeating: "a", count: 42) + "/"] {
            XCTAssertThrowsError(try NativeAccountPKCE.challenge(invalid))
        }
    }
    func testTelegramStartSendsOnlyChallengeAndValidatesBrowserURL() async throws {
        NativeURLProtocol.handler = { request in
            XCTAssertEqual(request.url?.path, "/api/mobile/v1/auth/telegram/start")
            let json=try nativeRequestJSON(request)
            let body=json.compactMapValues { $0 as? String }
            XCTAssertEqual(json["allow_registration"] as? Bool,true)
            XCTAssertEqual(body["code_challenge"], try NativeAccountPKCE.challenge(nativeVerifier))
            XCTAssertEqual(body["platform"], "ios"); XCTAssertNil(body["code_verifier"]); XCTAssertNil(body["device_code"])
            XCTAssertNil(request.value(forHTTPHeaderField: "Authorization"))
            return (200, try nativeTelegramStartJSON(), nil)
        }
        let pending = try await client().startTelegram(installationID: UUID(), verifier: nativeVerifier)
        XCTAssertEqual(pending.requestID, nativeRequestID); XCTAssertEqual(pending.userCode, "ABCD-1234")
        XCTAssertNil(pending.verificationURL.query); XCTAssertEqual(pending.verificationURL.lastPathComponent, nativeRequestID)
    }
    func testTelegramURLCannotLeakCredentialsOrChangeOrigin() {
        let prefix = "https://teavpn.cc/api/mobile/v1/auth/telegram/open/"
        for url in ["http://teavpn.cc/api/mobile/v1/auth/telegram/open/" + nativeRequestID,
            "https://evil.test/api/mobile/v1/auth/telegram/open/" + nativeRequestID,
            "https://teavpn.cc:443/api/mobile/v1/auth/telegram/open/" + nativeRequestID,
            "https://user@teavpn.cc/api/mobile/v1/auth/telegram/open/" + nativeRequestID,
            prefix + nativeRequestID + "?token=private", prefix + nativeRequestID + "#private",
            prefix + "%6dra_" + String(repeating: "a", count: 24), prefix + "../" + nativeRequestID] {
            XCTAssertThrowsError(try NativeAccountPKCE.verificationURL(url))
        }
    }
    func testTelegramStartRejectsMismatchedRequestAndBrowserHandoff() async {
        NativeURLProtocol.handler = { _ in (200, try nativeTelegramStartJSON(url: "https://teavpn.cc/api/mobile/v1/auth/telegram/open/mra_" + String(repeating: "c", count: 24)), nil) }
        do { _ = try await client().startTelegram(installationID: UUID(), verifier: nativeVerifier); XCTFail("mismatched handoff accepted") }
        catch { XCTAssertEqual(error as? NativeAccountIssue, .invalidResponse) }
    }
    func testTelegramPollUsesVerifierAndDecodesPendingThenApproved() async throws {
        var pendingReply = true
        NativeURLProtocol.handler = { request in
            XCTAssertEqual(request.url?.path, "/api/mobile/v1/auth/telegram/poll")
            let body = try nativeRequestBody(request)
            XCTAssertEqual(body["request_id"], nativeRequestID); XCTAssertEqual(body["code_verifier"], nativeVerifier)
            XCTAssertEqual(body["device_code"], "mdd_" + String(repeating: "b", count: 43))
            XCTAssertNil(request.value(forHTTPHeaderField: "Authorization"))
            if pendingReply { return (200, Data(#"{"status":"pending","interval":3}"#.utf8), nil) }
            var reply = try JSONSerialization.jsonObject(with: nativeLoginJSON()) as! [String: Any]; reply["status"] = "approved"
            return (200, try JSONSerialization.data(withJSONObject: reply), nil)
        }
        let pending = NativeTelegramRequest(requestID: nativeRequestID, deviceCode: "mdd_" + String(repeating: "b", count: 43), verifier: nativeVerifier,
            verificationURL: URL(string: "https://teavpn.cc/api/mobile/v1/auth/telegram/open/" + nativeRequestID)!, userCode: "ABCD-1234", expiresAt: Date().addingTimeInterval(60), interval: 3)
        let http = client()
        if case .pending(let interval) = try await http.pollTelegram(pending) { XCTAssertEqual(interval, 3) } else { XCTFail("pending missing") }
        pendingReply = false
        if case .approved(let login) = try await http.pollTelegram(pending) { XCTAssertEqual(login.user.id, "owner-a") } else { XCTFail("approval missing") }
    }
    func testPrivateSessionDisablesCookiesAndCachesAndRejectsRedirects() {
        let configuration = NativeAccountHTTPClient.privateConfiguration()
        XCTAssertNil(configuration.urlCache); XCTAssertNil(configuration.httpCookieStorage); XCTAssertFalse(configuration.httpShouldSetCookies)
        XCTAssertEqual(configuration.requestCachePolicy, .reloadIgnoringLocalCacheData)
        let session = URLSession(configuration: configuration); defer { session.invalidateAndCancel() }
        let source = URL(string: "https://teavpn.cc/api/mobile/v1/account")!
        for destination in ["https://evil.test/steal", source.absoluteString + "/redirect"] {
            let target = URL(string: destination)!
            let reply = HTTPURLResponse(url: source, statusCode: 302, httpVersion: nil, headerFields: ["Location": destination])!
            RouterRedirectGuard().urlSession(session, task: session.dataTask(with: source), willPerformHTTPRedirection: reply, newRequest: URLRequest(url: target)) { XCTAssertNil($0) }
        }
    }
    func testSafeStatusMappingNeverIncludesPrivateServerBody() async {
        for (status, expected) in [(401, NativeAccountIssue.unauthenticated), (403, .forbidden), (410, .expired), (429, .rateLimited), (503, .unavailable), (302, .invalidResponse), (422, .invalidResponse)] {
            NativeURLProtocol.handler = { _ in (status, Data("private backend details".utf8), nil) }
            do { _ = try await client().account(token: nativeTestToken); XCTFail("error status accepted") }
            catch { XCTAssertEqual(error as? NativeAccountIssue, expected); XCTAssertFalse(expected.message.contains("private backend")) }
        }
        NativeURLProtocol.handler = { _ in (401, Data(), nil) }
        do { _ = try await client().login(email: "a@example.test", password: "bad", installationID: UUID()); XCTFail("bad credentials accepted") }
        catch { XCTAssertEqual(error as? NativeAccountIssue, .credentials) }
    }
    func testNetworkAndCancellationRemainDistinct() async {
        NativeURLProtocol.handler = { _ in throw URLError(.notConnectedToInternet) }
        do { _ = try await client().account(token: nativeTestToken); XCTFail("offline accepted") }
        catch { XCTAssertEqual(error as? NativeAccountIssue, .network) }
        NativeURLProtocol.handler = { _ in throw URLError(.cancelled) }
        do { _ = try await client().account(token: nativeTestToken); XCTFail("cancelled accepted") }
        catch { XCTAssertTrue(error is CancellationError) }
    }
    func testMalformedOversizeAndCrossOriginResponsesAreRejected() async {
        for (data, url) in [(Data("private malformed reply".utf8), Optional<URL>.none),
            (Data(repeating: 65, count: 524289), nil),
            (try! nativeFixture(), URL(string: "https://teavpn.cc:444/api/mobile/v1/account")),
            (try! nativeFixture(), URL(string: "https://teavpn.cc/api/mobile/v1/other")),
            (try! nativeFixture(), URL(string: "https://evil.test/api/mobile/v1/account"))] {
            NativeURLProtocol.handler = { _ in (200, data, url) }
            do { _ = try await client().account(token: nativeTestToken); XCTFail("invalid response accepted") }
            catch { XCTAssertEqual(error as? NativeAccountIssue, .invalidResponse) }
        }
    }
    func testInvalidTokensNeverReachTransportAndExpiredLoginIsRejected() async {
        NativeURLProtocol.handler = { _ in XCTFail("invalid token reached network"); return (200, Data(), nil) }
        for token in ["short", nativeTestToken + "\r\nX-Private: x", nativeTestToken + "\u{0000}"] {
            do { _ = try await client().account(token: token); XCTFail("invalid bearer accepted") }
            catch { XCTAssertEqual(error as? NativeAccountIssue, .unauthenticated) }
        }
        NativeURLProtocol.handler = { _ in (200, try nativeLoginJSON(expiresAt: "2020-01-01T00:00:00Z"), nil) }
        do { _ = try await client().login(email: "a@example.test", password: "bad", installationID: UUID()); XCTFail("expired login accepted") }
        catch { XCTAssertEqual(error as? NativeAccountIssue, .invalidResponse) }
    }
    func testAccountRejectsDuplicateAndNonCanonicalCountries() async throws {
        let fixture = try nativeFixture()
        for code in ["DE", "de", "../DE"] {
            var json = try JSONSerialization.jsonObject(with: fixture) as! [String: Any]
            var servers = json["servers"] as! [[String: Any]]; servers[1]["id"] = code; servers[1]["country_code"] = code; json["servers"] = servers
            let body = try JSONSerialization.data(withJSONObject: json)
            NativeURLProtocol.handler = { _ in (200, body, nil) }
            do { _ = try await client().account(token: nativeTestToken); XCTFail("invalid countries accepted") }
            catch { XCTAssertEqual(error as? NativeAccountIssue, .invalidResponse) }
        }
    }
}

private final class NativeMemoryStore: RouterCredentialStore {
    var value: RouterCredential?; var failSave = false; var failClear = false
    init(value: RouterCredential? = nil) { self.value = value }
    func load() throws -> RouterCredential? { value }
    func save(_ credential: RouterCredential) throws { if failSave { throw RouterIssue.storage }; value = credential }
    func clear() throws { if failClear { throw RouterIssue.storage }; value = nil }
}
private actor NativeRouterStub: RouterAPI {
    func login(email: String, password: String) async throws -> RouterLogin { throw RouterIssue.unavailable }
    func list(token: String) async throws -> [AccountRouter] { [] }
    func router(id: String, token: String) async throws -> AccountRouter { throw RouterIssue.unavailable }
    func command(routerID: String, action: RouterAction, domain: String?, country: String?, key: UUID, token: String) async throws -> RouterCommand { throw RouterIssue.unavailable }
    func command(routerID: String, id: String, token: String) async throws -> RouterCommand { throw RouterIssue.unavailable }
}
private actor NativeFakeAPI: NativeAccountAPI {
    var googleEnabled = false
    var googleStarts = 0
    func enableGoogle() { googleEnabled = true }
    func googleCount() -> Int { googleStarts }
    func providers() async throws -> NativeAuthProviders { .init(google:.init(enabled:googleEnabled)) }
    func startGoogle(installationID: UUID, verifier: String) async throws -> NativeTelegramRequest {
        googleStarts += 1
        let id="mga_"+String(repeating:"g",count:24)
        return NativeTelegramRequest(requestID:id,deviceCode:"mdd_"+String(repeating:"b",count:43),verifier:verifier,
            verificationURL:URL(string:"https://teavpn.cc/app-login/"+id)!,userCode:"ABCD-1234",expiresAt:Date().addingTimeInterval(60),interval:0,provider:.google)
    }
    func pollGoogle(_ pending: NativeTelegramRequest) async throws -> NativeTelegramPoll {
        XCTAssertEqual(pending.provider,.google)
        pollCalls += 1
        if holdPoll { return try await withCheckedThrowingContinuation { pollWaiter = $0 } }
        return .approved(try nativeLogin())
    }
    var loginCalls = 0; var accountCalls = 0; var pollCalls = 0; var startCalls = 0
    var emails: [String] = []; var installations: [UUID] = []
    var holdLogin = false; var holdAccount = false; var holdPoll = false
    var accountFailure: NativeAccountIssue?
    var accountStatus = "active"
    var serversAvailable = true
    func setAccess(status: String, serversAvailable: Bool = true) {
        accountStatus = status; self.serversAvailable = serversAvailable
    }
    var loginWaiter: CheckedContinuation<NativeAccountLogin, Error>?
    var accountWaiter: CheckedContinuation<NativeAccountSnapshot, Error>?
    var pollWaiter: CheckedContinuation<NativeTelegramPoll, Error>?
    func configure(holdLogin: Bool = false, holdAccount: Bool = false, holdPoll: Bool = false, accountFailure: NativeAccountIssue? = nil) {
        self.holdLogin = holdLogin; self.holdAccount = holdAccount; self.holdPoll = holdPoll; self.accountFailure = accountFailure
    }
    func login(email: String, password: String, installationID: UUID) async throws -> NativeAccountLogin {
        loginCalls += 1; emails.append(email); installations.append(installationID)
        if holdLogin { return try await withCheckedThrowingContinuation { loginWaiter = $0 } }
        return try nativeLogin()
    }
    func account(token: String) async throws -> NativeAccountSnapshot {
        accountCalls += 1
        if holdAccount { holdAccount = false; return try await withCheckedThrowingContinuation { accountWaiter = $0 } }
        if let accountFailure { throw accountFailure }
        return try nativeSnapshot(status: accountStatus, serversAvailable: serversAvailable)
    }
    func startTelegram(installationID: UUID, verifier: String) async throws -> NativeTelegramRequest {
        startCalls += 1; installations.append(installationID)
        return NativeTelegramRequest(requestID: nativeRequestID, deviceCode: "mdd_" + String(repeating: "b", count: 43), verifier: verifier,
            verificationURL: URL(string: "https://teavpn.cc/api/mobile/v1/auth/telegram/open/" + nativeRequestID)!, userCode: "ABCD-1234", expiresAt: Date().addingTimeInterval(60), interval: 0)
    }
    func pollTelegram(_ pending: NativeTelegramRequest) async throws -> NativeTelegramPoll {
        pollCalls += 1
        if holdPoll { return try await withCheckedThrowingContinuation { pollWaiter = $0 } }
        return .approved(try nativeLogin())
    }
    func releaseLogin() throws { loginWaiter?.resume(returning: try nativeLogin()); loginWaiter = nil }
    func releaseAccount(userID: String = "owner-a") throws { accountWaiter?.resume(returning: try nativeSnapshot(userID: userID)); accountWaiter = nil }
    func releasePoll() throws { pollWaiter?.resume(returning: .approved(try nativeLogin())); pollWaiter = nil }
    func counts() -> (Int, Int, Int, Int) { (loginCalls, accountCalls, startCalls, pollCalls) }
    func capturedIdentity() -> ([String], [UUID]) { (emails, installations) }
}

@MainActor
final class NativeAccountModelTests: XCTestCase {
    private func setup(store: NativeMemoryStore = NativeMemoryStore(), api: NativeFakeAPI = NativeFakeAPI(),
                       appleCheck: @escaping (String) async throws -> Bool = { _ in true }) -> (NativeAccountModel, RouterAccountModel, UserDefaults, String) {
        let suite = "tea.native.tests." + UUID().uuidString; let preferences = UserDefaults(suiteName: suite)!
        let router = RouterAccountModel(api: NativeRouterStub(), store: store)
        return (NativeAccountModel(routerAccount: router, api: api, preferences: preferences, appleCredentialCheck: appleCheck), router, preferences, suite)
    }
    private func wait(_ condition: () async -> Bool) async {
        for _ in 0..<1000 { if await condition() { return }; await Task.yield() }
        XCTFail("controlled async operation did not reach expected state")
    }
    func testAppleCredentialMigrationAndRevocationClearSharedSession() async throws {
        let legacy = try JSONDecoder().decode(RouterCredential.self, from: Data("{\"token\":\"synthetic\",\"email\":\"synthetic@example.test\"}".utf8))
        XCTAssertNil(legacy.appleUserID)
        let api = NativeFakeAPI()
        let store = NativeMemoryStore(value: .init(token: nativeTestToken, email: "relay@example.test", appleUserID: "synthetic.apple"))
        let (model, router, preferences, suite) = setup(store: store, api: api, appleCheck: { user in
            XCTAssertEqual(user, "synthetic.apple"); return false
        })
        defer { preferences.removePersistentDomain(forName: suite) }
        await model.refresh()
        XCTAssertFalse(model.authenticated); XCTAssertFalse(router.authenticated); XCTAssertNil(store.value)
        XCTAssertNil(model.snapshot); XCTAssertNotNil(model.issue)
        let counts = await api.counts(); XCTAssertEqual(counts.1, 0)
    }
    func testAppleCredentialCheckFailureKeepsSessionAndLateRevocationCannotClearAnotherLogin() async throws {
        let store = NativeMemoryStore(value: .init(token: nativeTestToken, email: "relay@example.test", appleUserID: "synthetic.apple"))
        var waiter: CheckedContinuation<Bool, Error>?
        var fail = true
        let (model, router, preferences, suite) = setup(store: store, appleCheck: { _ in
            if fail { throw URLError(.notConnectedToInternet) }
            return try await withCheckedThrowingContinuation { waiter = $0 }
        })
        defer { preferences.removePersistentDomain(forName: suite) }
        await model.refresh()
        XCTAssertTrue(model.authenticated); XCTAssertNotNil(model.issue)
        fail = false
        let oldRefresh = Task { await model.refresh() }
        await wait { waiter != nil }
        try router.adoptCredential(.init(token: "synthetic-new-email-session", email: "other@example.test"))
        waiter?.resume(returning: false)
        await oldRefresh.value
        XCTAssertTrue(model.authenticated); XCTAssertEqual(router.credential?.token, "synthetic-new-email-session")
        XCTAssertNil(router.credential?.appleUserID)
    }
    func testGuestWithoutFreeTimeNeedsSignIn() {
        let (model, _, preferences, suite) = setup()
        defer { preferences.removePersistentDomain(forName: suite) }
        XCTAssertEqual(model.connectionAccess(freeTimeAvailable: false), .signIn)
        XCTAssertEqual(model.connectionAccess(freeTimeAvailable: true), .free)
    }
    func testAccountBootstrapAndNetworkFailureNeverSelectFreeRoute() async {
        let api = NativeFakeAPI(); await api.configure(accountFailure: .unavailable)
        let store = NativeMemoryStore(value: .init(token: nativeTestToken, email: "a@example.test"))
        let (model, _, preferences, suite) = setup(store: store, api: api)
        defer { preferences.removePersistentDomain(forName: suite) }
        XCTAssertEqual(model.connectionAccess(freeTimeAvailable: true), .refreshAccount)
        await model.refresh()
        XCTAssertNotNil(model.issue)
        XCTAssertEqual(model.connectionAccess(freeTimeAvailable: true), .refreshAccount)
        await api.configure(); await model.refresh()
        XCTAssertEqual(model.connectionAccess(freeTimeAvailable: true), .paid)
        model.logout()
        XCTAssertEqual(model.connectionAccess(freeTimeAvailable: false), .signIn)
    }
    func testActiveSubscriptionWithoutServerDoesNotFallBackToFreeTime() async {
        let api = NativeFakeAPI(); await api.setAccess(status: "active", serversAvailable: false)
        let store = NativeMemoryStore(value: .init(token: nativeTestToken, email: "a@example.test"))
        let (model, _, preferences, suite) = setup(store: store, api: api)
        defer { preferences.removePersistentDomain(forName: suite) }
        await model.refresh()
        XCTAssertEqual(model.connectionAccess(freeTimeAvailable: true), .unavailable)
        XCTAssertEqual(model.connectionAccess(freeTimeAvailable: false), .unavailable)
    }
    func testInactiveSubscriptionRequiresEarnedFreeTime() async {
        let api = NativeFakeAPI()
        let store = NativeMemoryStore(value: .init(token: nativeTestToken, email: "a@example.test"))
        let (model, _, preferences, suite) = setup(store: store, api: api)
        defer { preferences.removePersistentDomain(forName: suite) }
        for status in ["none", "expired"] {
            await api.setAccess(status: status); await model.refresh()
            XCTAssertEqual(model.connectionAccess(freeTimeAvailable: false), .needsTime)
            XCTAssertEqual(model.connectionAccess(freeTimeAvailable: true), .free)
        }
    }
    func testLoginSharesKeychainCredentialNormalizesEmailAndLoadsRealAccount() async throws {
        let api = NativeFakeAPI(); let store = NativeMemoryStore(); let (model, router, preferences, suite) = setup(store: store, api: api)
        defer { preferences.removePersistentDomain(forName: suite) }
        await model.login(email: " A@EXAMPLE.TEST \n", password: "synthetic-password")
        XCTAssertTrue(model.authenticated); XCTAssertTrue(router.authenticated); XCTAssertFalse(model.signingIn)
        XCTAssertEqual(store.value?.token, nativeTestToken); XCTAssertEqual(model.snapshot?.user.id, "owner-a")
        XCTAssertEqual(model.chosenServer?.countryCode, "DE"); XCTAssertFalse(model.loading); XCTAssertNil(model.issue)
        let identities = await api.capturedIdentity(); XCTAssertEqual(identities.0, ["a@example.test"])
        let stored = try JSONEncoder().encode(store.value!); XCTAssertFalse(String(data: stored, encoding: .utf8)!.contains("synthetic-password"))
        let persisted = preferences.persistentDomain(forName: suite)!
        XCTAssertEqual(Set(persisted.keys), Set(["native.installationID", "native.selectedCountry"]))
        XCTAssertFalse(String(describing: persisted).contains(nativeTestToken))
    }
    func testCredentialPublicationIsSynchronousAndLogoutClearsNativeState() async throws {
        let store = NativeMemoryStore(); let (model, router, preferences, suite) = setup(store: store)
        defer { preferences.removePersistentDomain(forName: suite) }
        try router.adoptCredential(.init(token: nativeTestToken, email: "a@example.test"))
        XCTAssertTrue(model.authenticated)
        await model.refresh(); XCTAssertNotNil(model.snapshot)
        router.logout()
        XCTAssertFalse(model.authenticated); XCTAssertNil(model.snapshot); XCTAssertNil(model.chosenServer); XCTAssertFalse(model.loading)
        XCTAssertNil(store.value)
    }
    func testKeychainSaveFailureLeavesBothSessionsSignedOut() async {
        let store = NativeMemoryStore(); store.failSave = true
        let (model, router, preferences, suite) = setup(store: store)
        defer { preferences.removePersistentDomain(forName: suite) }
        await model.login(email: "a@example.test", password: "synthetic-password")
        XCTAssertFalse(model.authenticated); XCTAssertFalse(router.authenticated); XCTAssertNil(store.value)
        XCTAssertFalse(model.signingIn); XCTAssertEqual(model.issue, NativeAccountIssue.storage.message)
    }
    func testLogoutReportsKeychainDeleteFailureAndClearsMemory() async {
        let store = NativeMemoryStore(value: .init(token: nativeTestToken, email: "a@example.test")); store.failClear = true
        let (model, router, preferences, suite) = setup(store: store)
        defer { preferences.removePersistentDomain(forName: suite) }
        await model.refresh(); model.logout()
        XCTAssertFalse(model.authenticated); XCTAssertFalse(router.authenticated); XCTAssertNil(model.snapshot)
        XCTAssertEqual(model.issue, NativeAccountIssue.storage.message)
    }
    func testCancelledLoginCannotPublishLateCredential() async throws {
        let api = NativeFakeAPI(); await api.configure(holdLogin: true)
        let store = NativeMemoryStore(); let (model, router, preferences, suite) = setup(store: store, api: api)
        defer { preferences.removePersistentDomain(forName: suite) }
        let task = Task { await model.login(email: "a@example.test", password: "synthetic-password") }
        await wait { await api.counts().0 == 1 }
        model.cancelTelegram(); try await api.releaseLogin(); await task.value
        XCTAssertFalse(model.authenticated); XCTAssertFalse(router.authenticated); XCTAssertNil(store.value); XCTAssertFalse(model.signingIn)
    }
    func testLogoutRejectsLateAccountReply() async throws {
        let api = NativeFakeAPI(); await api.configure(holdAccount: true)
        let store = NativeMemoryStore(value: .init(token: nativeTestToken, email: "a@example.test"))
        let (model, _, preferences, suite) = setup(store: store, api: api)
        defer { preferences.removePersistentDomain(forName: suite) }
        let task = Task { await model.refresh() }; await wait { await api.counts().1 == 1 }
        model.logout(); try await api.releaseAccount(); await task.value
        XCTAssertFalse(model.authenticated); XCTAssertNil(model.snapshot); XCTAssertFalse(model.loading); XCTAssertNil(model.issue)
    }
    func testSameTokenSessionReplacementDiscardsOldRefreshAndAllowsNewRefresh() async throws {
        let api = NativeFakeAPI(); await api.configure(holdAccount: true)
        let store = NativeMemoryStore(value: .init(token: nativeTestToken, email: "a@example.test"))
        let (model, router, preferences, suite) = setup(store: store, api: api)
        defer { preferences.removePersistentDomain(forName: suite) }
        let task = Task { await model.refresh() }; await wait { await api.counts().1 == 1 }
        XCTAssertTrue(model.loading)
        try router.adoptCredential(.init(token: nativeTestToken, email: "a@example.test"))
        XCTAssertFalse(model.loading); await model.refresh(); XCTAssertEqual(model.snapshot?.user.id, "owner-a")
        try await api.releaseAccount(userID: "stale-owner"); await task.value
        XCTAssertEqual(model.snapshot?.user.id, "owner-a"); XCTAssertFalse(model.loading)
    }
    func testUnauthorizedRefreshClearsSharedSessionAndOldSnapshot() async {
        let api = NativeFakeAPI(); let store = NativeMemoryStore(value: .init(token: nativeTestToken, email: "a@example.test"))
        let (model, router, preferences, suite) = setup(store: store, api: api)
        defer { preferences.removePersistentDomain(forName: suite) }
        await model.refresh(); XCTAssertNotNil(model.snapshot)
        await api.configure(accountFailure: .unauthenticated); await model.refresh()
        XCTAssertNil(model.snapshot); XCTAssertNil(store.value); XCTAssertFalse(model.authenticated); XCTAssertFalse(router.authenticated)
        XCTAssertEqual(model.issue, NativeAccountIssue.unauthenticated.message)
    }
    func testSelectionUsesOnlyAvailableBackendCountryAndPersistsAcrossModels() async {
        let store = NativeMemoryStore(value: .init(token: nativeTestToken, email: "a@example.test"))
        let (model, router, preferences, suite) = setup(store: store)
        defer { preferences.removePersistentDomain(forName: suite) }
        await model.refresh(); model.selectCountry("NL"); XCTAssertEqual(model.chosenServer?.countryCode, "NL")
        for country in ["nl", "FI", "../DE"] { model.selectCountry(country); XCTAssertEqual(model.selectedCountry, "NL") }
        let restored = NativeAccountModel(routerAccount: router, api: NativeFakeAPI(), preferences: preferences)
        await restored.refresh(); XCTAssertEqual(restored.chosenServer?.countryCode, "NL")
        XCTAssertEqual(preferences.string(forKey: "native.selectedCountry"), "NL")
    }
    func testPendingRouterIntentBlocksSessionReplacementWithoutLosingReceipt() async throws {
        let pending = RouterPendingCommand(routerID: "router-1", action: .setCountry, domain: nil, country: "NL", key: UUID(), commandID: "receipt-1")
        let original = RouterCredential(token: nativeTestToken, email: "a@example.test", pending: pending)
        let store = NativeMemoryStore(value: original); let api = NativeFakeAPI()
        let (model, router, preferences, suite) = setup(store: store, api: api)
        defer { preferences.removePersistentDomain(forName: suite) }
        XCTAssertThrowsError(try router.adoptCredential(.init(token: "another-synthetic-session", email: "b@example.test")))
        XCTAssertEqual(store.value, original); XCTAssertEqual(router.credential, original)
        await model.login(email: "b@example.test", password: "synthetic-password"); await model.startTelegram()
        XCTAssertEqual(model.issue, NativeAccountIssue.pendingRouterCommand.message); XCTAssertFalse(model.signingIn)
        XCTAssertEqual(store.value?.pending, pending); XCTAssertEqual(router.credential?.token, nativeTestToken)
        let counts = await api.counts(); XCTAssertEqual(counts.0, 0); XCTAssertEqual(counts.2, 0)
    }
    func testTelegramApprovalSharesCredentialAndRefreshesAccount() async {
        let api = NativeFakeAPI(); let store = NativeMemoryStore()
        let (model, router, preferences, suite) = setup(store: store, api: api)
        defer { preferences.removePersistentDomain(forName: suite) }
        await model.startTelegram()
        await wait { model.snapshot != nil }
        XCTAssertTrue(model.authenticated); XCTAssertTrue(router.authenticated); XCTAssertFalse(model.signingIn)
        XCTAssertNil(model.telegramURL); XCTAssertNil(model.telegramCode); XCTAssertFalse(model.waitingForTelegram)
        XCTAssertEqual(model.snapshot?.user.id, "owner-a"); XCTAssertEqual(store.value?.token, nativeTestToken)
    }
    func testGoogleAvailabilityAndApprovalShareTheExistingKeychainCustomer() async {
        let api=NativeFakeAPI();let store=NativeMemoryStore();let (model,router,preferences,suite)=setup(store:store,api:api)
        defer { preferences.removePersistentDomain(forName:suite) }
        await model.startGoogle();let before=await api.googleCount();XCTAssertEqual(before,0)
        await api.enableGoogle();await model.refreshProviders();XCTAssertTrue(model.googleAvailable)
        await model.startGoogle();await wait { model.snapshot != nil }
        XCTAssertEqual(model.loginProvider,.google);XCTAssertTrue(router.authenticated)
        XCTAssertEqual(store.value?.token,nativeTestToken);XCTAssertEqual(model.snapshot?.user.id,"owner-a")
        let count=await api.googleCount();XCTAssertEqual(count,1)
    }
    func testCancelledGoogleApprovalCannotRestoreAnOldSession() async throws {
        let api=NativeFakeAPI();await api.enableGoogle();await api.configure(holdPoll:true)
        let store=NativeMemoryStore();let (model,_,preferences,suite)=setup(store:store,api:api)
        defer { preferences.removePersistentDomain(forName:suite) }
        await model.refreshProviders();await model.startGoogle();await wait { await api.counts().3 == 1 }
        model.cancelTelegram();try await api.releasePoll()
        for _ in 0..<20 { await Task.yield() }
        XCTAssertFalse(model.authenticated);XCTAssertNil(store.value);XCTAssertFalse(model.waitingForTelegram)
    }
    func testCancellingTelegramRejectsLateApproval() async throws {
        let api = NativeFakeAPI(); await api.configure(holdPoll: true)
        let store = NativeMemoryStore(); let (model, _, preferences, suite) = setup(store: store, api: api)
        defer { preferences.removePersistentDomain(forName: suite) }
        await model.startTelegram(); await wait { await api.counts().3 == 1 }
        XCTAssertTrue(model.waitingForTelegram); XCTAssertNotNil(model.telegramURL)
        model.cancelTelegram(); try await api.releasePoll()
        for _ in 0..<20 { await Task.yield() }
        XCTAssertFalse(model.authenticated); XCTAssertNil(store.value); XCTAssertNil(model.telegramURL); XCTAssertNil(model.telegramCode)
        XCTAssertFalse(model.signingIn); XCTAssertFalse(model.waitingForTelegram); XCTAssertNil(model.issue)
    }
}
