import Foundation
import Darwin

/// Read-only smoke of the SHIPPING RouterHTTPClient against its fixed HTTPS origin.
/// The owner/operator supplies a short-lived user token via stdin, never argv or an environment variable.
@main
struct RouterLiveChecks {
    static func main() async {
        let input = FileHandle.standardInput.readDataToEndOfFile()
        guard input.count <= 16384, let text = String(data: input, encoding: .utf8) else { finish(false, issue: "invalid_input"); return }
        let token = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !token.isEmpty, !token.contains(where: { $0.isWhitespace || $0.isNewline }) else { finish(false, issue: "invalid_input"); return }
        do {
            let client = RouterHTTPClient()
            let routers = try await client.list(token: token)
            var summaries: [[String: Any]] = []
            for entry in routers {
                let actual = try await client.router(id: entry.id, token: token)
                summaries.append(["online": actual.online, "management_available": actual.managementAvailable,
                    "vpn_enabled": actual.enabled, "vpn_connected": actual.connected, "bypass_count": actual.bypassDomains.count])
            }
            let data = try JSONSerialization.data(withJSONObject: ["success": true, "router_count": routers.count,
                "detail_count": summaries.count, "routers": summaries], options: [.sortedKeys])
            FileHandle.standardOutput.write(data); FileHandle.standardOutput.write(Data([10]))
        } catch {
            // Fixed public classifications only: no token, account identity, raw response or error description.
            let issue: String
            switch error as? RouterIssue {
            case .unauthenticated: issue = "unauthenticated"
            case .forbidden: issue = "forbidden"
            case .invalidResponse: issue = "invalid_response"
            case .network: issue = "network"
            default: issue = "unavailable"
            }
            finish(false, issue: issue)
        }
    }
    private static func finish(_ success: Bool, issue: String) {
        let data = try! JSONSerialization.data(withJSONObject: ["success": success, "issue": issue], options: [.sortedKeys])
        FileHandle.standardOutput.write(data); FileHandle.standardOutput.write(Data([10])); exit(success ? 0 : 1)
    }
}
