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
}
