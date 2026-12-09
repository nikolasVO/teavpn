import Foundation
import XCTest
@testable import PhoneVPNCore

private extension Data {
    func withGost(certificate: String) throws -> Data {
        var root = try JSONSerialization.jsonObject(with: self) as! [String: Any]
        root["teavpn"] = ["gost_tls": ["version": 1, "host": "195.38.165.81", "port": 24443,
            "server_name": "gost.teavpn.cc", "server_certificate_pem": certificate]]
        return try JSONSerialization.data(withJSONObject: root)
    }
}

final class PhoneVPNTests: XCTestCase {
    private func gostNode() throws -> Data {
        let certificate = "-----BEGIN CERTIFICATE-----\n" + String(repeating: "A", count: 100) + "\n-----END CERTIFICATE-----\n"
        return try transformNode { node in
            var settings = node["settings"] as! [String: Any]
            var peers = settings["vnext"] as! [[String: Any]]; peers[0]["address"] = "195.38.165.81"
            settings["vnext"] = peers; node["settings"] = settings
            node["streamSettings"] = ["network": "tcp", "security": "reality",
                "realitySettings": ["serverName": "example.org", "publicKey": String(repeating: "A", count: 43), "shortId": "abcd"]]
        }.withGost(certificate: certificate)
    }
    func testGostRequiresLocalBridgeAndPreservesInnerAuthentication() throws {
        let data = try gostNode()
        XCTAssertThrowsError(try PhoneVPNConfiguration.runtime(data, tunFD: 42))
        let runtime = try PhoneVPNConfiguration.runtime(data, tunFD: 42, gostLocalPort: 12345)
        let root = try JSONSerialization.jsonObject(with: Data(runtime.utf8)) as! [String: Any]
        let node = (root["outbounds"] as! [[String: Any]])[0]
        let peer = ((node["settings"] as! [String: Any])["vnext"] as! [[String: Any]])[0]
        XCTAssertEqual(peer["address"] as? String, "127.0.0.1"); XCTAssertEqual(peer["port"] as? Int, 12345)
        XCTAssertEqual((peer["users"] as! [[String: Any]])[0]["id"] as? String, "00000000-0000-4000-8000-000000000001")
        XCTAssertEqual((node["streamSettings"] as! [String: Any])["security"] as? String, "reality")
    }
    func testGostRejectsEndpointRedirectionAndPolicyDowngrade() throws {
        let original = try JSONSerialization.jsonObject(with: gostNode()) as! [String: Any]
        for marker in ["pinned_ru", "resilience"] {
            var value = original; var metadata = value["teavpn"] as! [String: Any]
            metadata[marker] = [:]; value["teavpn"] = metadata
            XCTAssertThrowsError(try GostTLSProfile.parse(JSONSerialization.data(withJSONObject: value)))
        }
        var value = original; var metadata = value["teavpn"] as! [String: Any]
        var descriptor = metadata["gost_tls"] as! [String: Any]; descriptor["host"] = "8.8.8.8"
        metadata["gost_tls"] = descriptor; value["teavpn"] = metadata
        XCTAssertThrowsError(try GostTLSProfile.parse(JSONSerialization.data(withJSONObject: value)))
    }
    private func node(_ update: (inout [String: Any]) -> Void = { _ in }) throws -> Data {
        var source: [String: Any] = ["outbounds": [["protocol": "vless", "tag": "server",
            "settings": ["vnext": [["address": "203.0.113.1", "port": 443,
                "users": [["id": "00000000-0000-4000-8000-000000000001", "encryption": "none"]]]]],
            "streamSettings": ["network": "tcp", "security": "tls", "tlsSettings": ["serverName": "example.org"]]]]]
        update(&source)
        return try JSONSerialization.data(withJSONObject: source)
    }
    private func transformNode(_ change: (inout [String: Any]) -> Void) throws -> Data {
        try node { root in
            var nodes = root["outbounds"] as! [[String: Any]]; change(&nodes[0]); root["outbounds"] = nodes
        }
    }
    func testProjectsOnlyAuthorizedNodeAndLocalTun() throws {
        let data = try node { source in
            source["env"] = ["XRAY_LOCATION_ASSET": "/private"]
            source["inbounds"] = [["listen": "0.0.0.0", "port": 1080]]
            source["log"] = ["access": "/private/access.log"]
        }
        let runtime = try PhoneVPNConfiguration.runtime(data, tunFD: 42)
        let root = try JSONSerialization.jsonObject(with: Data(runtime.utf8)) as! [String: Any]
        XCTAssertEqual(root["env"] as? [String: String], ["xray.tun.fd": "42"])
        let outbounds = root["outbounds"] as! [[String: Any]]
        XCTAssertEqual(outbounds.count, 1); XCTAssertEqual(outbounds[0]["tag"] as? String, "tea-proxy")
        XCTAssertFalse(runtime.contains("/private")); XCTAssertFalse(runtime.contains("0.0.0.0"))
    }
    func testRejectsPlaintextAndDisabledCertificateVerification() throws {
        let plaintext = try transformNode { $0["streamSettings"] = ["network": "tcp", "security": "none"] }
        XCTAssertThrowsError(try PhoneVPNConfiguration.runtime(plaintext, tunFD: 3))
        let insecure = try transformNode { $0["streamSettings"] = ["network": "tcp", "security": "tls", "tlsSettings": ["serverName": "example.org", "allowInsecure": true]] }
        XCTAssertThrowsError(try PhoneVPNConfiguration.runtime(insecure, tunFD: 3))
    }
    func testRejectsPolicyDowngradeAndAmbiguousNodes() throws {
        for policy in ["pinned_ru", "resilience"] {
            let source = try node { $0["teavpn"] = [policy: [:]] }
            XCTAssertThrowsError(try PhoneVPNConfiguration.runtime(source, tunFD: 3)) { XCTAssertEqual($0 as? PhoneVPNError, .unsupportedPolicy) }
        }
        let multiple = try node { $0["outbounds"] = ($0["outbounds"] as! [[String: Any]]) + ($0["outbounds"] as! [[String: Any]]) }
        XCTAssertThrowsError(try PhoneVPNConfiguration.runtime(multiple, tunFD: 3))
    }
    func testRejectsUntrustedTLSFilesAndNegativeDescriptor() throws {
        let paths = try transformNode { $0["streamSettings"] = ["network": "tcp", "security": "tls", "tlsSettings": ["serverName": "example.org", "certificates": [["certificateFile": "/private/data"]]]] }
        XCTAssertThrowsError(try PhoneVPNConfiguration.runtime(paths, tunFD: 3))
        XCTAssertThrowsError(try PhoneVPNConfiguration.runtime(node(), tunFD: -1))
    }
    func testDropsOutboundProxyChainsAndInterfaceBindings() throws {
        let source = try transformNode { node in
            node["proxySettings"] = ["tag": "bypass"]; node["sendThrough"] = "en0"
            var stream = node["streamSettings"] as! [String: Any]; stream["sockopt"] = ["dialerProxy": "bypass"]; node["streamSettings"] = stream
        }
        let config = try PhoneVPNConfiguration.runtime(source, tunFD: 3)
        XCTAssertFalse(config.contains("bypass")); XCTAssertFalse(config.contains("en0"))
    }
    func testLeaseCountryAndExpiryAreMandatory() throws {
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        func lease(_ offset: Double, country: String = "NL") throws -> Data {
            try JSONSerialization.data(withJSONObject: ["country": country, "expires_at": ISO8601DateFormatter().string(from: now.addingTimeInterval(offset)), "config": ["outbounds": []], "refresh_after": 300])
        }
        let valid = try PhoneVPNLease.parse(lease(600), country: "NL", now: now)
        XCTAssertEqual(valid.refreshAfter, 300)
        XCTAssertThrowsError(try PhoneVPNLease.parse(lease(-1), country: "NL", now: now))
        XCTAssertThrowsError(try PhoneVPNLease.parse(lease(3600), country: "NL", now: now))
        XCTAssertThrowsError(try PhoneVPNLease.parse(lease(600, country: "DE"), country: "NL", now: now))
        XCTAssertEqual(try PhoneVPNLease.parse(lease(60), country: "NL", now: now).refreshAfter, 30)
    }
    func testRealBackendXHTTPShape() throws {
        let source = try transformNode { $0["streamSettings"] = ["network": "xhttp", "security": "tls", "tlsSettings": ["serverName": "teavpn.cc", "alpn": ["h2", "http/1.1"]], "xhttpSettings": ["host": "teavpn.cc", "path": "/mobile", "mode": "packet-up", "extra": ["xPaddingBytes": "100-1000", "noGRPCHeader": true]]] }
        XCTAssertTrue(try PhoneVPNConfiguration.runtime(source, tunFD: 7).contains("xhttp"))
        let unsafe = try transformNode { $0["streamSettings"] = ["network": "xhttp", "security": "tls", "tlsSettings": ["serverName": "teavpn.cc"], "xhttpSettings": ["host": "teavpn.cc", "path": "/mobile", "mode": "packet-up", "extra": ["downloadSettings": ["address": "127.0.0.1"]]]] }
        XCTAssertThrowsError(try PhoneVPNConfiguration.runtime(unsafe, tunFD: 7))
    }
}
