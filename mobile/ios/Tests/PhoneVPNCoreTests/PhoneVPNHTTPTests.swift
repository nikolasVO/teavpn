import Foundation
import XCTest
@testable import PhoneVPNCore

private final class LeaseProtocol: URLProtocol {
    static var reply: (URLRequest) throws -> (Int, Data) = { _ in throw URLError(.notConnectedToInternet) }
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        do {
            let (status, data) = try Self.reply(request)
            let response = HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: "HTTP/1.1", headerFields: ["Content-Type": "application/json"])!
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: data); client?.urlProtocolDidFinishLoading(self)
        } catch { client?.urlProtocol(self, didFailWithError: error) }
    }
    override func stopLoading() {}
}

final class PhoneVPNHTTPTests: XCTestCase {
    private func client() -> PhoneVPNLeaseClient {
        let configuration = URLSessionConfiguration.ephemeral; configuration.protocolClasses = [LeaseProtocol.self]
        return PhoneVPNLeaseClient(configuration: configuration)
    }
    override func tearDown() { LeaseProtocol.reply = { _ in throw URLError(.notConnectedToInternet) }; super.tearDown() }
    func testAuthenticatedLeaseMatchesBackendContractWithoutAdvertisingUnsupportedCapabilities() async throws {
        let expiry = ISO8601DateFormatter().string(from: Date().addingTimeInterval(600))
        LeaseProtocol.reply = { request in
            XCTAssertEqual(request.url?.absoluteString, "https://teavpn.cc/api/mobile/v1/vpn/config")
            XCTAssertEqual(request.httpMethod, "POST")
            XCTAssertEqual(request.value(forHTTPHeaderField: "Authorization"), "Bearer synthetic-review-token")
            XCTAssertNil(request.value(forHTTPHeaderField: "Cookie"))
            var data = request.httpBody ?? Data()
            if data.isEmpty, let stream = request.httpBodyStream {
                stream.open(); defer { stream.close() }
                var buffer = [UInt8](repeating: 0, count: 1024)
                while stream.hasBytesAvailable {
                    let count = stream.read(&buffer, maxLength: buffer.count)
                    guard count > 0 else { break }; data.append(buffer, count: count)
                }
            }
            let body = try JSONSerialization.jsonObject(with: data) as! [String: Any]
            XCTAssertEqual(body["country"] as? String, "NL")
            XCTAssertEqual(body["capabilities"] as? [String], [])
            return (200, try JSONSerialization.data(withJSONObject: ["country": "NL", "config": ["outbounds": []], "expires_at": expiry, "refresh_after": 300]))
        }
        let value = client(); defer { value.close() }
        let lease = try await value.lease(token: "synthetic-review-token", country: "NL")
        XCTAssertEqual(lease.country, "NL")
        XCTAssertFalse(lease.free)
    }
    func testRevocationAndUnsupportedPolicyAreExplicitErrors() async throws {
        for (status, expected) in [(401, PhoneVPNError.unauthorized), (403, .unauthorized), (426, .unsupportedPolicy)] {
            LeaseProtocol.reply = { _ in (status, Data()) }
            let value = client(); defer { value.close() }
            do { _ = try await value.lease(token: "synthetic-review-token", country: "NL"); XCTFail("Expected rejection") }
            catch { XCTAssertEqual(error as? PhoneVPNError, expected) }
        }
    }
    func testInvalidAuthorizationNeverReachesTransport() async {
        LeaseProtocol.reply = { _ in XCTFail("Invalid request reached network"); return (200, Data()) }
        let value = client(); defer { value.close() }
        for (token, country) in [("short", "NL"), ("synthetic\r\nAuthorization", "NL"), ("synthetic-review-token", "nl")] {
            do { _ = try await value.lease(token: token, country: country); XCTFail("Expected rejection") }
            catch { XCTAssertEqual(error as? PhoneVPNError, .unauthorized) }
        }
    }
    func testFreeLeaseUsesIsolatedAudienceEndpointAndRejectsOtherCountries() async throws {
        LeaseProtocol.reply = { request in
            XCTAssertEqual(request.url?.path,"/api/tea-brew/v1/vpn/config")
            let expiry=ISO8601DateFormatter().string(from:Date().addingTimeInterval(25))
            return (200,try JSONSerialization.data(withJSONObject:["country":"KG","access":"tea_brew","expires_at":expiry,"refresh_after":10,"config":["outbounds":[]]]))
        }
        let value=client();defer { value.close() }
        let lease=try await value.lease(token:"synthetic-guest-token",country:"KG",free:true)
        XCTAssertEqual(lease.country,"KG")
        XCTAssertTrue(lease.free)
        do { _=try await value.lease(token:"synthetic-guest-token",country:"NL",free:true);XCTFail("Free country override accepted") }
        catch { XCTAssertEqual(error as? PhoneVPNError,.unsupportedPolicy) }
    }
    func testBrewSentinelHeaderIsAuthenticatedAndPinsOnlyItsPrivateEchoPort() {
        let id=UUID(uuidString:"00112233-4455-6677-8899-aabbccddeeff")!
        let bytes=Array(BrewSentinelProtocol.header(uuid:id))
        XCTAssertEqual(bytes.count,26)
        XCTAssertEqual(Array(bytes[1...16]),[0x00,0x11,0x22,0x33,0x44,0x55,0x66,0x77,0x88,0x99,0xaa,0xbb,0xcc,0xdd,0xee,0xff])
        XCTAssertEqual(Array(bytes[17...]),[0,1,0x24,0xe4,1,127,0,0,1])
    }
}
