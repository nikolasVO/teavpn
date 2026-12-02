import Foundation
import NetworkExtension
import Darwin

/// A short-lived server lease is renewed by the extension, including while the app is suspended.
/// Expiry, authorization revocation and core failure stop the tunnel with an explicit error.
@MainActor
final class PacketTunnelProvider: NEPacketTunnelProvider {
    private let engine = XrayEngine()
    private var client: PhoneVPNLeaseClient?
    private var startup: Task<Void, Never>?
    private var renewal: Task<Void, Never>?
    private var watchdog: Task<Void, Never>?
    private var revision = UUID()
    private var expiresAt = Date.distantPast
    private var monotonicExpiry: TimeInterval = 0
    private var activeConfig: String?

    nonisolated override func startTunnel(options: [String: NSObject]?, completionHandler: @escaping (Error?) -> Void) {
        Task { @MainActor in
            guard self.startup == nil else { completionHandler(PhoneVPNError.tunnel); return }
            let ticket = UUID(); self.revision = ticket
            let client = PhoneVPNLeaseClient(); self.client = client
            self.startup = Task { @MainActor in
                do {
                    guard let configuration = self.protocolConfiguration as? NETunnelProviderProtocol,
                          let ref = configuration.passwordReference,
                          let country = configuration.providerConfiguration?["country"] as? String else { throw PhoneVPNError.invalidConfiguration }
                    let token = try PhoneVPNKeychain.load(ref)
                    let lease = try await client.lease(token: token, country: country)
                    try self.check(ticket)
                    let settings = NEPacketTunnelNetworkSettings(tunnelRemoteAddress: "198.18.0.1")
                    settings.mtu = NSNumber(value: PhoneVPNConfiguration.mtu)
                    let ipv4 = NEIPv4Settings(addresses: ["10.88.0.2"], subnetMasks: ["255.255.255.0"])
                    ipv4.includedRoutes = [NEIPv4Route.default()]
                    let ipv6 = NEIPv6Settings(addresses: ["fd88:7465:6100::2"], networkPrefixLengths: [64])
                    ipv6.includedRoutes = [NEIPv6Route.default()]
                    settings.ipv4Settings = ipv4; settings.ipv6Settings = ipv6
                    let dns = NEDNSSettings(servers: ["1.1.1.1", "2606:4700:4700::1111"])
                    dns.matchDomains = [""]; dns.matchDomainsNoSearch = true; settings.dnsSettings = dns
                    try await self.setTunnelNetworkSettings(settings)
                    try self.check(ticket)
                    let fd = try Self.tunnelDescriptor()
                    let config = try PhoneVPNConfiguration.runtime(lease.config, tunFD: fd)
                    try await self.engine.start(config)
                    try self.check(ticket)
                    self.activeConfig = config; self.accept(lease)
                    self.startWatchdog(ticket)
                    self.startRenewal(ticket, token: token, country: country, fd: fd, interval: lease.refreshAfter, client: client)
                    completionHandler(nil)
                } catch {
                    await self.engine.stop()
                    if self.revision == ticket { self.client?.close(); self.client = nil; self.startup = nil }
                    completionHandler(error is CancellationError ? PhoneVPNError.cancelled : ((error as? PhoneVPNError) ?? PhoneVPNError.service))
                }
            }
        }
    }
    private func check(_ ticket: UUID) throws {
        try Task.checkCancellation()
        guard ticket == revision else { throw CancellationError() }
    }
    private func accept(_ lease: PhoneVPNLease) {
        expiresAt = lease.expiresAt
        monotonicExpiry = ProcessInfo.processInfo.systemUptime + max(0, lease.expiresAt.timeIntervalSinceNow)
    }
    private func startWatchdog(_ ticket: UUID) {
        watchdog = Task { @MainActor in
            while !Task.isCancelled && self.revision == ticket {
                do {
                    try await Task.sleep(nanoseconds: 2_000_000_000)
                    try self.check(ticket)
                    guard Date() < self.expiresAt, ProcessInfo.processInfo.systemUptime < self.monotonicExpiry else { throw PhoneVPNError.expired }
                    if !self.reasserting, try await !self.engine.isRunning() { throw PhoneVPNError.engine }
                } catch is CancellationError { return }
                catch { await self.fail(error, ticket: ticket); return }
            }
        }
    }
    private func startRenewal(_ ticket: UUID, token: String, country: String, fd: Int32, interval: TimeInterval, client: PhoneVPNLeaseClient) {
        renewal = Task { @MainActor in
            var delay = interval
            while !Task.isCancelled && self.revision == ticket {
                do {
                    try await Task.sleep(nanoseconds: UInt64(max(1, delay) * 1_000_000_000))
                    let lease = try await client.lease(token: token, country: country)
                    try self.check(ticket)
                    let config = try PhoneVPNConfiguration.runtime(lease.config, tunFD: fd)
                    if config != self.activeConfig {
                        self.reasserting = true
                        await self.engine.stop()
                        try self.check(ticket)
                        try await self.engine.start(config)
                        try self.check(ticket)
                        self.activeConfig = config; self.reasserting = false
                    }
                    self.accept(lease); delay = lease.refreshAfter
                } catch is CancellationError { return }
                catch {
                    guard self.revision == ticket else { return }
                    // Temporary API failure cannot extend the previous authorization deadline.
                    if let problem = error as? PhoneVPNError, [.unauthorized, .unsupportedPolicy, .invalidConfiguration, .engine].contains(problem) {
                        await self.fail(problem, ticket: ticket); return
                    }
                    delay = 15
                }
            }
        }
    }
    private func fail(_ error: Error, ticket: UUID) async {
        guard revision == ticket else { return }
        revision = UUID(); renewal?.cancel(); watchdog?.cancel(); client?.close(); client = nil
        await engine.stop(); activeConfig = nil; reasserting = false
        // Do not expose server/core error strings: they can contain credentials.
        cancelTunnelWithError((error as? PhoneVPNError) ?? PhoneVPNError.service)
    }
    nonisolated override func stopTunnel(with reason: NEProviderStopReason, completionHandler: @escaping () -> Void) {
        Task { @MainActor in
            self.revision = UUID(); self.startup?.cancel(); self.renewal?.cancel(); self.watchdog?.cancel()
            self.client?.close(); self.client = nil
            await self.startup?.value
            await self.engine.stop()
            self.startup = nil; self.renewal = nil; self.watchdog = nil; self.activeConfig = nil
            self.reasserting = false; completionHandler()
        }
    }
    nonisolated override func wake() {
        Task { @MainActor in
            if Date() >= self.expiresAt || ProcessInfo.processInfo.systemUptime >= self.monotonicExpiry {
                await self.fail(PhoneVPNError.expired, ticket: self.revision)
            }
        }
    }
    /// Public socket API; no KVC/private NetworkExtension APIs. Ambiguous handles fail closed.
    private static func tunnelDescriptor() throws -> Int32 {
        var matches: [Int32] = []
        for fd: Int32 in 0..<1024 {
            var name = [CChar](repeating: 0, count: Int(IFNAMSIZ))
            var length = socklen_t(name.count)
            if getsockopt(fd, 2 /* SYSPROTO_CONTROL */, 2 /* UTUN_OPT_IFNAME */, &name, &length) == 0,
               String(cString: name).hasPrefix("utun") { matches.append(fd) }
        }
        guard matches.count == 1, let fd = matches.first else { throw PhoneVPNError.tunnel }
        return fd
    }
}
