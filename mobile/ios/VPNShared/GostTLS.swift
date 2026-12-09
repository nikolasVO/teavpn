import Foundation
#if canImport(TeaGOST)
import TeaGOST
#endif

struct GostTLSProfile: Equatable {
    let host: String
    let port: UInt16
    let certificate: String

    static func parse(_ source: Data) throws -> GostTLSProfile? {
        guard !source.isEmpty, source.count <= 262144,
              let root = try JSONSerialization.jsonObject(with: source) as? [String: Any] else {
            throw PhoneVPNError.invalidConfiguration
        }
        guard let metadata = root["teavpn"] as? [String: Any], metadata["gost_tls"] != nil else { return nil }
        guard metadata["pinned_ru"] == nil, metadata["resilience"] == nil,
              let value = metadata["gost_tls"] as? [String: Any],
              Set(value.keys) == ["version", "host", "port", "server_name", "server_certificate_pem"],
              value["version"] as? Int == 1, value["server_name"] as? String == "gost.teavpn.cc",
              let host = value["host"] as? String,
              let port = value["port"] as? Int, (port == 443 || (1024...65535).contains(port)),
              let certificate = value["server_certificate_pem"] as? String,
              (100...8192).contains(certificate.utf8.count),
              certificate.hasPrefix("-----BEGIN CERTIFICATE-----\n"),
              certificate.trimmingCharacters(in: .whitespacesAndNewlines).hasSuffix("-----END CERTIFICATE-----"),
              let nodes = root["outbounds"] as? [[String: Any]] else { throw PhoneVPNError.invalidConfiguration }
        let parts = host.split(separator: ".", omittingEmptySubsequences: false)
        let numbers = parts.compactMap { Int($0) }
        guard parts.count == 4, numbers.count == 4,
              zip(parts, numbers).allSatisfy({ (0...255).contains($1) && String($1) == $0 }),
              (1...223).contains(numbers[0]), ![10, 127].contains(numbers[0]),
              !(numbers[0] == 172 && (16...31).contains(numbers[1])),
              !(numbers[0] == 192 && numbers[1] == 168),
              !(numbers[0] == 169 && numbers[1] == 254),
              !(numbers[0] == 100 && (64...127).contains(numbers[1])) else { throw PhoneVPNError.invalidConfiguration }
        let selected = nodes.filter { $0["protocol"] as? String == "vless" }
        guard selected.count == 1, let node = selected.first,
              let settings = node["settings"] as? [String: Any],
              let peers = settings["vnext"] as? [[String: Any]], peers.count == 1,
              peers[0]["address"] as? String == host, peers[0]["port"] as? Int == 443,
              let stream = node["streamSettings"] as? [String: Any],
              stream["network"] as? String == "tcp", stream["security"] as? String == "reality" else {
            throw PhoneVPNError.invalidConfiguration
        }
        return .init(host: host, port: UInt16(port), certificate: certificate)
    }
}

final class GostTLSBridge {
    static var available: Bool {
        #if canImport(TeaGOST)
        return true
        #else
        return false
        #endif
    }
    let profile: GostTLSProfile
    let port: UInt16
    #if canImport(TeaGOST)
    private var handle: OpaquePointer?
    #endif

    init(_ profile: GostTLSProfile) throws {
        self.profile = profile
        #if canImport(TeaGOST)
        let result = profile.host.withCString { host in
            profile.certificate.withCString { certificate in
                "127.0.0.1".withCString { local in
                    "gost.teavpn.cc".withCString { name in
                        var options = tea_gost_options()
                        options.listen_ip = local; options.peer_ip = host; options.peer_port = profile.port
                        options.server_name = name; options.trusted_pem = certificate
                        options.max_connections = 32; options.idle_seconds = 300
                        return tea_gost_start(&options)
                    }
                }
            }
        }
        guard let result else { throw PhoneVPNError.engine }
        self.handle = result; self.port = tea_gost_port(result)
        #else
        throw PhoneVPNError.unsupportedPolicy
        #endif
    }
    func close() {
        #if canImport(TeaGOST)
        if let handle { tea_gost_stop(handle); self.handle = nil }
        #endif
    }
    deinit { close() }
}
