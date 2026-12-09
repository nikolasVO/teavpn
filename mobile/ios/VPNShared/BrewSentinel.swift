import Foundation
import Network
import Security

/// A persistent, authenticated VLESS/TLS control stream makes an idle *VPN*
/// observable on the node. It carries random PING/PONGs to the node's private
/// echo port, no browsing data and no third-party destination.
enum BrewSentinelProtocol {
    static func header(uuid: UUID) -> Data {
        var value=uuid.uuid
        var data=Data([0]) // VLESS version
        withUnsafeBytes(of:&value) { data.append(contentsOf:$0) }
        // No addons; TCP; port 9444; IPv4; loopback. This is the only private
        // destination explicitly allowed by the dedicated free-pool config.
        data.append(contentsOf:[0,1,0x24,0xE4,1,127,0,0,1])
        return data
    }
}

private final class BrewSentinelReadyContinuation:@unchecked Sendable {
    private let lock=NSLock()
    private var continuation:CheckedContinuation<Void,Error>?
    init(_ value:CheckedContinuation<Void,Error>) { continuation=value }
    func finish(_ error:Error?=nil) {
        lock.lock();let current=continuation;continuation=nil;lock.unlock()
        guard let current else { return }
        if let error { current.resume(throwing:error) } else { current.resume() }
    }
}

@MainActor
final class BrewSentinel {
    private(set) var alive=false
    private var connection:NWConnection?
    private var task:Task<Void,Never>?
    func start(config:Data) async throws {
        stop()
        guard let object=try JSONSerialization.jsonObject(with:config) as? [String:Any],
              let outbound=(object["outbounds"] as? [[String:Any]])?.first(where:{$0["protocol"] as? String == "vless"}),
              let settings=outbound["settings"] as? [String:Any],let node=(settings["vnext"] as? [[String:Any]])?.first,
              let host=node["address"] as? String,PhoneVPNConfiguration.validHost(host),
              let port=node["port"] as? Int,(1...65535).contains(port),
              let user=(node["users"] as? [[String:Any]])?.first,let rawID=user["id"] as? String,let id=UUID(uuidString:rawID),
              let stream=outbound["streamSettings"] as? [String:Any],stream["network"] as? String == "tcp",stream["security"] as? String == "tls",
              let tlsSettings=stream["tlsSettings"] as? [String:Any],let serverName=tlsSettings["serverName"] as? String,
              PhoneVPNConfiguration.validHost(serverName) else { throw PhoneVPNError.invalidConfiguration }
        let tls=NWProtocolTLS.Options()
        sec_protocol_options_set_tls_server_name(tls.securityProtocolOptions,serverName)
        let connection=NWConnection(host:NWEndpoint.Host(host),port:NWEndpoint.Port(rawValue:UInt16(port))!,using:NWParameters(tls:tls,tcp:NWProtocolTCP.Options()))
        self.connection=connection
        let header=BrewSentinelProtocol.header(uuid:id)
        do {
            try await Self.timed(connection:connection,seconds:8) {
                try await Self.ready(connection)
                let nonce=UUID().uuidString.replacingOccurrences(of:"-",with:"")
                var initial=header;initial.append(Data(("PING "+nonce+"\n").utf8))
                try await Self.send(initial,to:connection)
                let reply=try await Self.read(2,from:connection)
                guard reply[0] == 0 else { throw PhoneVPNError.invalidConfiguration }
                if reply[1]>0 { _=try await Self.read(Int(reply[1]),from:connection) }
                let expected=Data(("PONG "+nonce+"\n").utf8)
                guard try await Self.read(expected.count,from:connection) == expected else { throw PhoneVPNError.service }
            }
            try Task.checkCancellation()
            alive=true
            task=Task { [weak self] in
                do {
                    while !Task.isCancelled {
                        try await Task.sleep(nanoseconds:3_000_000_000)
                        try await Self.timed(connection:connection,seconds:5) { try await Self.ping(connection) }
                    }
                } catch {
                    self?.alive=false
                    connection.cancel()
                }
            }
        } catch { stop(); throw error }
    }
    func stop() { task?.cancel(); task=nil; connection?.cancel(); connection=nil; alive=false }
    private nonisolated static func timed(connection:NWConnection,seconds:UInt64,operation:@escaping @Sendable () async throws -> Void) async throws {
        try await withThrowingTaskGroup(of:Void.self) { group in
            group.addTask { try await operation() }
            group.addTask { try await Task.sleep(nanoseconds:seconds*1_000_000_000); connection.cancel(); throw PhoneVPNError.service }
            defer { group.cancelAll() }
            _=try await group.next()
        }
    }
    private nonisolated static func ready(_ connection:NWConnection) async throws {
        try await withTaskCancellationHandler(operation: {
            try await withCheckedThrowingContinuation { (continuation:CheckedContinuation<Void,Error>) in
                let completion=BrewSentinelReadyContinuation(continuation)
                connection.stateUpdateHandler={ state in
                    switch state {
                    case .ready:completion.finish()
                    case .failed, .cancelled:completion.finish(PhoneVPNError.service)
                    default:break
                    }
                }
                connection.start(queue:DispatchQueue(label:"app.teavpn.brew.sentinel"))
            }
        },onCancel:{ connection.cancel() })
    }
    private nonisolated static func send(_ data:Data,to connection:NWConnection) async throws {
        try await withTaskCancellationHandler(operation: {
            try await withCheckedThrowingContinuation { (continuation:CheckedContinuation<Void,Error>) in
                connection.send(content:data,completion:.contentProcessed { error in
                    if error != nil { continuation.resume(throwing:PhoneVPNError.service) } else { continuation.resume() }
                })
            }
        },onCancel:{ connection.cancel() })
    }
    private nonisolated static func read(_ count:Int,from connection:NWConnection) async throws -> Data {
        var result=Data()
        while result.count<count {
            let size=count-result.count
            let part:Data=try await withTaskCancellationHandler(operation: {
                try await withCheckedThrowingContinuation { continuation in
                    connection.receive(minimumIncompleteLength:size,maximumLength:size) { data,_,_,error in
                        if let data,!data.isEmpty,error == nil { continuation.resume(returning:data) }
                        else { continuation.resume(throwing:PhoneVPNError.service) }
                    }
                }
            },onCancel:{ connection.cancel() })
            result.append(part)
        }
        return result
    }
    private nonisolated static func ping(_ connection:NWConnection) async throws {
        let nonce=UUID().uuidString.replacingOccurrences(of:"-",with:"")
        try await send(Data(("PING "+nonce+"\n").utf8),to:connection)
        let expected=Data(("PONG "+nonce+"\n").utf8)
        guard try await read(expected.count,from:connection) == expected else { throw PhoneVPNError.service }
    }
}
