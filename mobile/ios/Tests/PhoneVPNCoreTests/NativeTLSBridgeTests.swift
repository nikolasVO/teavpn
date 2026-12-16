import Foundation
import Network
import XCTest
@testable import PhoneVPNCore

final class NativeTLSBridgeTests: XCTestCase {
    private func node(_ update: (inout [String: Any]) -> Void = { _ in }) throws -> Data {
        var tls: [String: Any] = ["serverName": "vpn.example.test"]
        update(&tls)
        return try JSONSerialization.data(withJSONObject: ["outbounds": [["protocol": "vless",
            "settings": ["vnext": [["address": "203.0.113.1", "port": 20000,
                "users": [["id": "00000000-0000-4000-8000-000000000001", "encryption": "none"]]]]],
            "streamSettings": ["network": "tcp", "security": "tls", "tlsSettings": tls]]]])
    }
    func testLocalAdapterCannotCreateUnencryptedRemoteOutbound() throws {
        let source = try node()
        let result = try PhoneVPNConfiguration.runtime(source, tunFD: 42, tlsLocalPort: 45678)
        let root = try JSONSerialization.jsonObject(with: Data(result.utf8)) as! [String: Any]
        let outbound = (root["outbounds"] as! [[String: Any]])[0]
        let peer = ((outbound["settings"] as! [String: Any])["vnext"] as! [[String: Any]])[0]
        XCTAssertEqual(peer["address"] as? String, "127.0.0.1")
        XCTAssertEqual(peer["port"] as? Int, 45678)
        XCTAssertEqual((peer["users"] as! [[String: Any]])[0]["id"] as? String, "00000000-0000-4000-8000-000000000001")
        XCTAssertEqual((outbound["streamSettings"] as! [String: Any])["security"] as? String, "none")
        let mux = outbound["mux"] as! [String: Any]
        XCTAssertEqual(mux["enabled"] as? Bool, true)
        XCTAssertEqual(mux["concurrency"] as? Int, 8)
        XCTAssertEqual(mux["xudpProxyUDP443"] as? String, "allow")
        XCTAssertEqual((root["log"] as! [String: String])["loglevel"], "none")
        XCTAssertThrowsError(try PhoneVPNConfiguration.runtime(source, tunFD: 42, tlsLocalPort: 0))
        XCTAssertThrowsError(try PhoneVPNConfiguration.runtime(node { $0["allowInsecure"] = true }, tunFD: 42, tlsLocalPort: 45678))
    }
    func testProfileDoesNotAcceptUntrustedCertificatesOrUnsupportedFingerprint() throws {
        XCTAssertEqual(try NativeTLSProfile.parse(node()).serverName, "vpn.example.test")
        for key in ["allowInsecure", "allowInsecureIfPinnedPeerCertificate"] {
            XCTAssertThrowsError(try NativeTLSProfile.parse(node { $0[key] = true }))
        }
        XCTAssertThrowsError(try NativeTLSProfile.parse(node { $0["certificateFile"] = "/private/untrusted.pem" }))
        XCTAssertThrowsError(try NativeTLSProfile.parse(node { $0["fingerprint"] = "chrome" }))
    }
    #if os(macOS)
    func testUntrustedTLSCannotReceiveApplicationBytes() async throws {
        // Generate a fresh test-only identity. Never install it in a trust store.
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let config = directory.appendingPathComponent("openssl.cnf")
        try "[req]\nprompt=no\ndistinguished_name=dn\nx509_extensions=ext\n[dn]\nCN=localhost\n[ext]\nsubjectAltName=DNS:localhost\n".write(to: config, atomically: true, encoding: .utf8)
        let certificate = directory.appendingPathComponent("cert.pem"), key = directory.appendingPathComponent("key.pem")
        let generate = Process(); generate.executableURL = URL(fileURLWithPath: "/usr/bin/openssl")
        generate.arguments = ["req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-config", config.path,
            "-keyout", key.path, "-out", certificate.path]
        generate.standardOutput = FileHandle.nullDevice; generate.standardError = FileHandle.nullDevice
        try generate.run(); generate.waitUntilExit(); XCTAssertEqual(generate.terminationStatus, 0)
        let fixture = Process(), output = Pipe()
        fixture.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        fixture.arguments = ["-u", "-c", """
        import socket,ssl,sys
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.load_cert_chain(sys.argv[1],sys.argv[2])
        listener=socket.socket();listener.bind(('127.0.0.1',0));listener.listen(1);listener.settimeout(8)
        print(listener.getsockname()[1],flush=True)
        connection,_=listener.accept();connection.settimeout(5)
        try:
            tls=context.wrap_socket(connection,server_side=True)
            data=tls.recv(4096)
            print('APPLICATION_DATA' if data else 'EMPTY_DATA',flush=True)
        except ssl.SSLError:print('TLS_REJECTED',flush=True)
        finally:connection.close();listener.close()
        """, certificate.path, key.path]
        fixture.standardOutput = output; fixture.standardError = FileHandle.nullDevice
        try fixture.run()
        defer { if fixture.isRunning { fixture.terminate() }; fixture.waitUntilExit() }
        DispatchQueue.global().asyncAfter(deadline: .now() + 12) { if fixture.isRunning { fixture.terminate() } }
        var line = Data()
        while line.last != 10 {
            let byte = output.fileHandleForReading.readData(ofLength: 1)
            guard !byte.isEmpty, line.count < 8 else { XCTFail("TLS fixture did not bind"); return }
            line.append(byte)
        }
        let port = try XCTUnwrap(UInt16(String(decoding: line, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)))
        let adapter = try NativeTLSBridge(.init(host: "127.0.0.1", port: port, serverName: "localhost", alpn: []))
        defer { adapter.close() }
        try await adapter.start(); XCTAssertTrue(adapter.alive)
        let client = NWConnection(host: "127.0.0.1", port: NWEndpoint.Port(rawValue: adapter.port)!, using: .tcp)
        defer { client.cancel() }
        let ended = expectation(description: "Untrusted peer is rejected")
        ended.assertForOverFulfill = false
        client.stateUpdateHandler = { state in
            switch state {
            case .ready:
                client.send(content: Data("synthetic-private-VLESS-payload".utf8), completion: .contentProcessed { _ in })
                client.receive(minimumIncompleteLength: 1, maximumLength: 128) { _, _, _, _ in ended.fulfill() }
            case .failed, .cancelled: ended.fulfill()
            default: break
            }
        }
        client.start(queue: DispatchQueue(label: "tls-adapter-test"))
        await fulfillment(of: [ended], timeout: 10)
        fixture.waitUntilExit()
        let result = String(decoding: output.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
        XCTAssertTrue(result.contains("TLS_REJECTED"), "The system must reject the self-signed peer before any application data")
        XCTAssertFalse(result.contains("APPLICATION_DATA"))
        adapter.close(); XCTAssertFalse(adapter.alive)
    }
    #endif
}
