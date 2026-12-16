import Foundation
import LibXray

/// The extension is the only process linking Go. Lifecycle calls are serialized.
actor XrayEngine {
    func invoke(_ method: String, payload: [String: String] = [:]) throws -> [String: Any] {
        let request = try JSONSerialization.data(withJSONObject: ["apiVersion": 3, "method": method, "payload": payload])
        var bytes = Array(request) + [0]
        let pointer = bytes.withUnsafeMutableBytes { raw in
            CGoInvoke(raw.baseAddress!.assumingMemoryBound(to: CChar.self))
        }
        guard let pointer else { throw PhoneVPNError.engine }
        defer { CGoFree(pointer) }
        let response = Data(String(cString: pointer).utf8)
        guard response.count <= 1048576,
              let envelope = try JSONSerialization.jsonObject(with: response) as? [String: Any],
              envelope["success"] as? Bool == true else { throw PhoneVPNError.engine }
        return envelope["data"] as? [String: Any] ?? [:]
    }
    func start(_ config: String) throws {
        _ = try invoke("runXray", payload: ["xrayJson": config])
        guard try isRunning() else { throw PhoneVPNError.engine }
    }
    func stop() { _ = try? invoke("stopXray") }
    func isRunning() throws -> Bool { try invoke("getXrayState")["running"] as? Bool == true }
    #if DEBUG
    /// Two real TLS probes before the TUN routes exist; only a two-bit result leaves Go.
    func qaTLSPreflight(_ source: Data) throws -> Int {
        let original = try JSONSerialization.jsonObject(with: source) as! [String: Any]
        var system = original
        var outbounds = system["outbounds"] as! [[String: Any]]
        var stream = outbounds[0]["streamSettings"] as! [String: Any]
        var tls = stream["tlsSettings"] as! [String: Any]; tls["useSystemCA"] = true
        stream["tlsSettings"] = tls; outbounds[0]["streamSettings"] = stream; system["outbounds"] = outbounds
        let configs = try [original, system].map { ["xrayJson": String(decoding: try JSONSerialization.data(withJSONObject: $0), as: UTF8.self)] }
        let data = try JSONSerialization.data(withJSONObject: ["apiVersion": 3, "method": "pingBatch",
            "payload": ["configs": configs, "timeout": 5, "url": "http://1.1.1.1/cdn-cgi/trace"]])
        var bytes = Array(data) + [0]
        let pointer = bytes.withUnsafeMutableBytes { CGoInvoke($0.baseAddress!.assumingMemoryBound(to: CChar.self)) }
        guard let pointer else { throw PhoneVPNError.engine }; defer { CGoFree(pointer) }
        let result = try JSONSerialization.jsonObject(with: Data(String(cString: pointer).utf8)) as! [String: Any]
        guard let resultData = result["data"] as? [String: Any], let results = resultData["results"] as? [[String: Any]], results.count == 2 else { throw PhoneVPNError.engine }
        return (results[0]["success"] as? Bool == true ? 1 : 0) | (results[1]["success"] as? Bool == true ? 2 : 0)
    }
    #endif
}
