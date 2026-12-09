import Foundation

@main struct XraySmoke {
    static func main() async throws {
        let engine = XrayEngine()
        let version = try await engine.invoke("xrayVersion")
        guard let value = version["version"] as? String, value.contains("26.10.31") else { throw PhoneVPNError.engine }
        let config = "{\"log\":{\"loglevel\":\"none\"},\"inbounds\":[],\"outbounds\":[{\"protocol\":\"blackhole\",\"tag\":\"block\"}]}"
        _ = try await engine.invoke("testXray", payload: ["xrayJson": config])
        try await engine.start(config)
        guard try await engine.isRunning() else { throw PhoneVPNError.engine }
        await engine.stop()
        guard try await !engine.isRunning() else { throw PhoneVPNError.engine }
        print("PASS: locked Apple Xray core loaded, validated config, started, reported state and stopped (macOS, no device tunnel).")
    }
}
