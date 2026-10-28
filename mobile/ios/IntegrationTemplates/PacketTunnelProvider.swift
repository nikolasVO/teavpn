// NOT INCLUDED IN THE APPLICATION TARGET. Architecture placeholder only.
// Add a separate Network Extension target in Xcode after choosing and integrating the real VPN engine.
import NetworkExtension

final class PacketTunnelProvider: NEPacketTunnelProvider {
    override func startTunnel(options: [String: NSObject]?, completionHandler: @escaping (Error?) -> Void) {
        // Never call completionHandler(nil) until a real authenticated tunnel has started.
        completionHandler(NSError(domain: "app.teavpn.integration", code: 1,
            userInfo: [NSLocalizedDescriptionKey: "VPN engine and server configuration are not integrated."]))
    }
    override func stopTunnel(with reason: NEProviderStopReason, completionHandler: @escaping () -> Void) {
        completionHandler()
    }
}
