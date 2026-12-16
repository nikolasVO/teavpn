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
    private var freeToken: String?
    private var sentinel:BrewSentinel?
    private var gostBridge: GostTLSBridge?
    private var nativeTLS: NativeTLSBridge?
    #if DEBUG
    private var isolatedQA = false
    #endif

    private func prepare(_ lease: PhoneVPNLease, fd: Int32) async throws -> (String, GostTLSBridge?, NativeTLSBridge?) {
        let profile = try GostTLSProfile.parse(lease.config)
        let bridge: GostTLSBridge?
        if profile == gostBridge?.profile { bridge = gostBridge }
        else { bridge = try profile.map { try GostTLSBridge($0) } }
        let validated = try PhoneVPNConfiguration.runtime(lease.config, tunFD: fd, gostLocalPort: bridge?.port)
        guard lease.free else { return (validated, bridge, nil) }
        let profileTLS = try NativeTLSProfile.parse(lease.config)
        let transport: NativeTLSBridge
        if let existing = nativeTLS, existing.profile == profileTLS, existing.alive { transport = existing }
        else { transport = try NativeTLSBridge(profileTLS); try await transport.start() }
        return (try PhoneVPNConfiguration.runtime(lease.config, tunFD: fd, tlsLocalPort: transport.port), nil, transport)
    }
    private func adopt(_ bridge: GostTLSBridge?) {
        if gostBridge !== bridge { gostBridge?.close(); gostBridge = bridge }
    }
    private func adoptTLS(_ bridge: NativeTLSBridge?) {
        if nativeTLS !== bridge { nativeTLS?.close(); nativeTLS = bridge }
    }

    nonisolated override func startTunnel(options: [String: NSObject]?, completionHandler: @escaping (Error?) -> Void) {
        Task { @MainActor in
            guard self.startup == nil else { completionHandler(PhoneVPNError.tunnel); return }
            let ticket = UUID(); self.revision = ticket
            let client = PhoneVPNLeaseClient(); self.client = client
            self.startup = Task { @MainActor in
                do {
                    #if DEBUG
                    let qa = options?["qa"] as? Bool ?? false
                    self.isolatedQA = qa
                    if qa { PhoneVPNKeychain.qaPhase(10) }
                    #endif
                    guard let configuration = self.protocolConfiguration as? NETunnelProviderProtocol,
                          let ref = configuration.passwordReference,
                          let country = configuration.providerConfiguration?["country"] as? String else { throw PhoneVPNError.invalidConfiguration }
                    let token = try PhoneVPNKeychain.load(ref)
                    let free = configuration.providerConfiguration?["free"] as? Bool ?? false
                    let lease = try await client.lease(token: token, country: country, free: free)
                    #if DEBUG
                    if qa { PhoneVPNKeychain.qaPhase(20) }
                    if qa, free, options?["qaNativePreflight"] as? Bool == true {
                        try await self.engine.start("{\"log\":{\"loglevel\":\"none\"},\"outbounds\":[{\"protocol\":\"blackhole\"}]}")
                        await self.engine.stop()
                        let mask = try await self.engine.qaTLSPreflight(lease.config)
                        await client.stopFree(token: token)
                        PhoneVPNKeychain.qaPhase(80 + mask)
                        completionHandler(NSError(domain: "TeaVPN.Debug.NativePreflight", code: 80 + mask)); return
                    }
                    #endif
                    self.freeToken = lease.free ? token : nil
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
                    #if DEBUG
                    if qa { PhoneVPNKeychain.qaPhase(30) }
                    #endif
                    try self.check(ticket)
                    let fd = try Self.tunnelDescriptor()
                    let (config, bridge, tlsBridge) = try await self.prepare(lease, fd: fd)
                    try self.check(ticket)
                    try await self.engine.start(config)
                    #if DEBUG
                    if qa { PhoneVPNKeychain.qaPhase(40) }
                    #endif
                    if lease.free {
                        let sentinel=BrewSentinel();self.sentinel=sentinel
                        try await sentinel.start(config:lease.config)
                    }
                    try self.check(ticket)
                    self.adopt(bridge)
                    self.adoptTLS(tlsBridge)
                    self.activeConfig = config; self.accept(lease)
                    #if DEBUG
                    if qa { PhoneVPNKeychain.qaPhase(50) }
                    #endif
                    self.startWatchdog(ticket)
                    self.startRenewal(ticket, token: token, country: country, free: lease.free, fd: fd, interval: lease.refreshAfter, client: client)
                    completionHandler(nil)
                } catch {
                    self.sentinel?.stop();self.sentinel=nil
                    await self.engine.stop()
                    self.adopt(nil)
                    self.adoptTLS(nil)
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
                    #if DEBUG
                    if self.isolatedQA, let bridge = self.nativeTLS { PhoneVPNKeychain.qaSnapshot(bridge.qaSnapshot()) }
                    #endif
                    guard Date() < self.expiresAt, ProcessInfo.processInfo.systemUptime < self.monotonicExpiry else { throw PhoneVPNError.expired }
                    if !self.reasserting, try await !self.engine.isRunning() { throw PhoneVPNError.engine }
                    if !self.reasserting,self.freeToken != nil,self.sentinel?.alive != true { throw PhoneVPNError.service }
                    if !self.reasserting, let transport = self.nativeTLS, !transport.alive { throw PhoneVPNError.service }
                } catch is CancellationError { return }
                catch { await self.fail(error, ticket: ticket); return }
            }
        }
    }
    private func startRenewal(_ ticket: UUID, token: String, country: String, free: Bool, fd: Int32, interval: TimeInterval, client: PhoneVPNLeaseClient) {
        renewal = Task { @MainActor in
            var delay = interval
            var routeFree = free
            while !Task.isCancelled && self.revision == ticket {
                do {
                    try await Task.sleep(nanoseconds: UInt64(max(1, delay) * 1_000_000_000))
                    if routeFree { self.reasserting=true }
                    let lease = try await client.lease(token: token, country: country, free: routeFree)
                    try self.check(ticket)
                    let (config, bridge, tlsBridge) = try await self.prepare(lease, fd: fd)
                    try self.check(ticket)
                    if config != self.activeConfig {
                        self.reasserting = true
                        self.sentinel?.stop();self.sentinel=nil
                        await self.engine.stop()
                        try self.check(ticket)
                        self.adopt(bridge)
                        self.adoptTLS(tlsBridge)
                        try await self.engine.start(config)
                        if lease.free {
                            let sentinel=BrewSentinel();self.sentinel=sentinel
                            try await sentinel.start(config:lease.config)
                        }
                        try self.check(ticket)
                        self.activeConfig = config; self.reasserting = false
                    }
                    self.accept(lease); delay = lease.refreshAfter
                    routeFree=lease.free;self.freeToken=lease.free ? token : nil
                    if !lease.free { self.sentinel?.stop();self.sentinel=nil }
                    self.reasserting=false
                } catch is CancellationError { return }
                catch {
                    self.reasserting=false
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
        sentinel?.stop();sentinel=nil;freeToken=nil
        await engine.stop(); activeConfig = nil; reasserting = false
        adopt(nil)
        adoptTLS(nil)
        // Do not expose server/core error strings: they can contain credentials.
        cancelTunnelWithError((error as? PhoneVPNError) ?? PhoneVPNError.service)
    }
    nonisolated override func stopTunnel(with reason: NEProviderStopReason, completionHandler: @escaping () -> Void) {
        Task { @MainActor in
            self.revision = UUID(); self.startup?.cancel(); self.renewal?.cancel(); self.watchdog?.cancel()
            self.sentinel?.stop();self.sentinel=nil
            await self.startup?.value
            await self.engine.stop()
            self.adopt(nil)
            self.adoptTLS(nil)
            if let token=self.freeToken { await self.client?.stopFree(token:token) }
            self.freeToken=nil; self.client?.close(); self.client=nil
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
