import Foundation
import Combine
#if os(iOS)
import NetworkExtension
#endif

@MainActor
final class PhoneVPNModel: ObservableObject {
    enum Status { case disconnected, connecting, connected, disconnecting, reconnecting }
    @Published private(set) var status: Status = .disconnected
    @Published private(set) var issue: String?
    @Published private(set) var busy = false
    @Published private(set) var activeCountry: String?
    private var revision = UUID()
    private let testing: Bool
    #if os(iOS)
    private var manager: NETunnelProviderManager?
    private var observer: NSObjectProtocol?
    #endif
    init(testing: Bool = RuntimeFlags.uiTesting) { self.testing = testing }
    var active: Bool { status == .connected || status == .connecting || status == .reconnecting }
    func connectBrew(token:String) async {
        guard !testing,!busy,!active else { return }
        let ticket=UUID();revision=ticket;busy=true;issue=nil
        do {
            struct Reply:Decodable { let token:String }
            let grant:Reply=try await BrewHTTPClient.shared.request("/vpn/token",token:token,method:"POST",body:[:])
            try check(ticket)
            busy=false
            await connect(token:grant.token,country:"KG",free:true)
        } catch {
            guard ticket==revision else { return }
            busy=false;issue=error is CancellationError ? nil : error.localizedDescription
        }
    }
    func restore() async {
        #if os(iOS)
        guard !testing, !busy, manager == nil else { return }
        let ticket = revision
        do {
            let managers = try await NETunnelProviderManager.loadAllFromPreferences()
            guard ticket == revision, !busy else { return }
            manager = managers.first { ($0.protocolConfiguration as? NETunnelProviderProtocol)?.providerBundleIdentifier == Self.providerID }
            observe(); updateStatus()
        } catch { issue = "Не удалось прочитать системные настройки VPN." }
        #endif
    }
    func connect(token: String, country: String, free: Bool = false) async {
        guard !testing, !busy, !active else { return }
        let ticket = UUID(); revision = ticket; busy = true; issue = nil
        defer { if ticket == revision { busy = false } }
        #if os(iOS)
        do {
            let managers = try await NETunnelProviderManager.loadAllFromPreferences()
            try check(ticket)
            let value = managers.first { ($0.protocolConfiguration as? NETunnelProviderProtocol)?.providerBundleIdentifier == Self.providerID } ?? NETunnelProviderManager()
            let configuration = NETunnelProviderProtocol()
            configuration.providerBundleIdentifier = Self.providerID
            configuration.serverAddress = "TeaVPN · " + country
            configuration.providerConfiguration = ["country": country, "free": free]
            configuration.passwordReference = try PhoneVPNKeychain.save(token)
            configuration.includeAllNetworks = true
            configuration.excludeLocalNetworks = false
            configuration.enforceRoutes = true
            configuration.disconnectOnSleep = false
            value.protocolConfiguration = configuration
            value.localizedDescription = "TeaVPN"
            value.isEnabled = true; value.isOnDemandEnabled = false; value.onDemandRules = []
            manager = value; observe()
            // The system owns the user's VPN permission prompt.
            try await value.saveToPreferences()
            try check(ticket)
            try await value.loadFromPreferences()
            try check(ticket)
            #if DEBUG
            if ProcessInfo.processInfo.arguments.contains("-live-privacy-qa") {
                PhoneVPNKeychain.qaPhase(0)
                try value.connection.startVPNTunnel(options: ["qa": NSNumber(value: true),
                    "qaNativePreflight": NSNumber(value: ProcessInfo.processInfo.arguments.contains("-live-native-preflight"))])
            } else { try value.connection.startVPNTunnel() }
            #else
            try value.connection.startVPNTunnel()
            #endif
            updateStatus()
        } catch is CancellationError { return }
        catch {
            guard ticket == revision else { return }
            status = .disconnected
            issue = "Не удалось подключить VPN. Проверьте разрешение VPN, интернет и доступ аккаунта."
            try? PhoneVPNKeychain.clear()
        }
        #else
        issue = "Для системного VPN нужен iPhone или iPad."
        #endif
    }
    func disconnect(clearSession: Bool = false) {
        revision = UUID(); busy = false
        #if os(iOS)
        manager?.connection.stopVPNTunnel()
        if clearSession { try? PhoneVPNKeychain.clear() }
        updateStatus()
        #else
        status = .disconnected
        #endif
    }
    private func check(_ ticket: UUID) throws {
        try Task.checkCancellation()
        guard ticket == revision else { throw CancellationError() }
    }
    #if os(iOS)
    private static var providerID: String { (Bundle.main.bundleIdentifier ?? "app.teavpn.ios") + ".PacketTunnel" }
    private func observe() {
        if let observer { NotificationCenter.default.removeObserver(observer) }
        guard let connection = manager?.connection else { return }
        observer = NotificationCenter.default.addObserver(forName: .NEVPNStatusDidChange, object: connection, queue: .main) { [weak self] _ in
            Task { @MainActor in self?.updateStatus() }
        }
    }
    private func updateStatus() {
        guard let manager else { status = .disconnected; return }
        activeCountry = (manager.protocolConfiguration as? NETunnelProviderProtocol)?.providerConfiguration?["country"] as? String
        switch manager.connection.status {
        case .connected: status = .connected; issue = nil
        case .connecting: status = .connecting
        case .reasserting: status = .reconnecting
        case .disconnecting: status = .disconnecting
        default:
            let wasActive = active
            status = .disconnected
            if wasActive { issue = "VPN отключён. Проверьте подключение и срок доступа." }
        }
    }
    #endif
}
