import Foundation
import Network
import Security

struct NativeTLSProfile: Equatable {
    let host: String
    let port: UInt16
    let serverName: String
    let alpn: [String]
    static func parse(_ data: Data) throws -> NativeTLSProfile {
        _ = try PhoneVPNConfiguration.runtime(data, tunFD: 0)
        guard let root = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              let node = (root["outbounds"] as? [[String: Any]])?.first(where: { $0["protocol"] as? String == "vless" }),
              let settings = node["settings"] as? [String: Any], let peer = (settings["vnext"] as? [[String: Any]])?.first,
              let host = peer["address"] as? String, PhoneVPNConfiguration.validHost(host),
              let port = peer["port"] as? Int, (1...65535).contains(port),
              let user = (peer["users"] as? [[String: Any]])?.first,
              (user["flow"] as? String ?? "").isEmpty,
              let stream = node["streamSettings"] as? [String: Any], stream["network"] as? String == "tcp",
              stream["security"] as? String == "tls", let tls = stream["tlsSettings"] as? [String: Any],
              let name = tls["serverName"] as? String, PhoneVPNConfiguration.validHost(name),
              tls["allowInsecure"] == nil || tls["allowInsecure"] as? Bool == false,
              tls["fingerprint"] == nil else { throw PhoneVPNError.unsupportedPolicy }
        return .init(host: host, port: UInt16(port), serverName: name, alpn: tls["alpn"] as? [String] ?? [])
    }
}

private final class NativeTLSReady: @unchecked Sendable {
    private let lock = NSLock()
    private var continuation: CheckedContinuation<Void, Error>?
    init(_ continuation: CheckedContinuation<Void, Error>) { self.continuation = continuation }
    func finish(_ error: Error? = nil) {
        lock.lock(); let value = continuation; continuation = nil; lock.unlock()
        if let error { value?.resume(throwing: error) } else { value?.resume() }
    }
}

/// Internal transport adapter to one leased VPN peer. Only loopback accepts local
/// VLESS streams; the external connection always uses system-verified TLS/SNI.
/// Each direction has one bounded buffer, no inspection, persistence or logging.
final class NativeTLSBridge: @unchecked Sendable {
    let profile: NativeTLSProfile
    private let listener: NWListener
    private let queue = DispatchQueue(label: "app.teavpn.tls.transport")
    private let lock = NSLock()
    private var running = false
    private var pairs: [UUID: NativeTLSPair] = [:] // queue owned
    #if DEBUG
    private var counters: [String: Int] = [:]
    func qaSnapshot() -> [String: Int] {
        queue.sync { var result = counters; result["active"] = pairs.count; return result }
    }
    #endif
    var port: UInt16 { listener.port?.rawValue ?? 0 }
    var alive: Bool { lock.lock(); defer { lock.unlock() }; return running }
    init(_ profile: NativeTLSProfile) throws {
        self.profile = profile
        let parameters = NWParameters.tcp
        parameters.requiredLocalEndpoint = .hostPort(host: "127.0.0.1", port: .any)
        listener = try NWListener(using: parameters)
    }
    func start() async throws {
        try await withThrowingTaskGroup(of: Void.self) { group in
            group.addTask { try await self.ready() }
            group.addTask {
                try await Task.sleep(nanoseconds: 8_000_000_000)
                self.close(); throw PhoneVPNError.service
            }
            defer { group.cancelAll() }
            _ = try await group.next()
        }
        guard port != 0, alive else { throw PhoneVPNError.service }
    }
    private func ready() async throws {
        try await withTaskCancellationHandler(operation: {
            try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, Error>) in
                let ready = NativeTLSReady(continuation)
                listener.stateUpdateHandler = { [weak self] state in
                    guard let self else { ready.finish(PhoneVPNError.cancelled); return }
                    switch state {
                    case .ready: self.lock.lock(); self.running = true; self.lock.unlock(); ready.finish()
                    case .failed, .cancelled: self.lock.lock(); self.running = false; self.lock.unlock(); ready.finish(PhoneVPNError.service)
                    default: break
                    }
                }
                listener.newConnectionHandler = { [weak self] local in
                    guard let self else { local.cancel(); return }
                    guard self.pairs.count < 32, self.alive else {
                        #if DEBUG
                        self.counters["rejected", default: 0] += 1
                        #endif
                        local.cancel(); return
                    }
                    let id = UUID()
                    let pair = NativeTLSPair(local: local, profile: self.profile, queue: self.queue) { [weak self] in self?.pairs.removeValue(forKey: id) }
                    #if DEBUG
                    self.counters["accepted", default: 0] += 1
                    self.counters["peak"] = max(self.counters["peak"] ?? 0, self.pairs.count + 1)
                    pair.onTLSReady = { [weak self] in self?.counters["tls_ready", default: 0] += 1 }
                    pair.onTLSFailure = { [weak self] error in
                        self?.counters["tls_failed", default: 0] += 1
                        if case .tls(let code) = error { self?.counters["last_tls_error"] = Int(code) }
                        if case .posix(let code) = error { self?.counters["last_posix_error"] = Int(code.rawValue) }
                    }
                    #endif
                    self.pairs[id] = pair; pair.start()
                }
                listener.start(queue: queue)
            }
        }, onCancel: { self.close() })
    }
    func close() {
        lock.lock(); running = false; lock.unlock()
        listener.cancel()
        queue.async {
            let current = Array(self.pairs.values); self.pairs.removeAll()
            for pair in current { pair.close() }
        }
    }
    deinit { listener.cancel() }
}

private final class NativeTLSPair {
    private let local: NWConnection
    private let remote: NWConnection
    private let queue: DispatchQueue
    private let ended: () -> Void
    private var closed = false
    private var connected = false
    private var finishedDirections = 0
    #if DEBUG
    var onTLSReady: (() -> Void)?
    var onTLSFailure: ((NWError) -> Void)?
    #endif
    init(local: NWConnection, profile: NativeTLSProfile, queue: DispatchQueue, ended: @escaping () -> Void) {
        self.local = local; self.queue = queue; self.ended = ended
        let tls = NWProtocolTLS.Options()
        sec_protocol_options_set_tls_server_name(tls.securityProtocolOptions, profile.serverName)
        sec_protocol_options_set_min_tls_protocol_version(tls.securityProtocolOptions, .TLSv12)
        for protocolName in profile.alpn { sec_protocol_options_add_tls_application_protocol(tls.securityProtocolOptions, protocolName) }
        remote = NWConnection(host: NWEndpoint.Host(profile.host), port: NWEndpoint.Port(rawValue: profile.port)!,
            using: NWParameters(tls: tls, tcp: NWProtocolTCP.Options()))
    }
    func start() {
        local.stateUpdateHandler = { [weak self] state in
            switch state { case .failed, .cancelled: self?.close(); default: break }
        }
        remote.stateUpdateHandler = { [weak self] state in
            guard let self else { return }
            switch state {
            case .ready:
                guard !self.connected else { return }; self.connected = true
                #if DEBUG
                self.onTLSReady?()
                #endif
                self.forward(self.local, to: self.remote); self.forward(self.remote, to: self.local)
            case .failed(let error):
                #if DEBUG
                self.onTLSFailure?(error)
                #endif
                self.close()
            case .cancelled: self.close()
            default: break
            }
        }
        local.start(queue: queue); remote.start(queue: queue)
        queue.asyncAfter(deadline: .now() + 8) { [weak self] in if self?.connected == false { self?.close() } }
    }
    private func forward(_ from: NWConnection, to: NWConnection) {
        guard !closed else { return }
        from.receive(minimumIncompleteLength: 1, maximumLength: 16384) { [weak self] data, _, complete, error in
            guard let self, !self.closed else { return }
            guard error == nil else { self.close(); return }
            if let data, !data.isEmpty {
                to.send(content: data, contentContext: complete ? .finalMessage : .defaultMessage, isComplete: true, completion: .contentProcessed { [weak self] error in
                    guard let self else { return }
                    if error != nil { self.close() } else if complete { self.finishDirection() } else { self.forward(from, to: to) }
                })
            } else if complete {
                to.send(content: nil, contentContext: .finalMessage, isComplete: true, completion: .contentProcessed { [weak self] error in
                    if error != nil { self?.close() } else { self?.finishDirection() }
                })
            } else { self.forward(from, to: to) }
        }
    }
    private func finishDirection() { finishedDirections += 1; if finishedDirections == 2 { close() } }
    func close() {
        guard !closed else { return }; closed = true
        local.cancel(); remote.cancel(); ended()
    }
    deinit { local.cancel(); remote.cancel() }
}
