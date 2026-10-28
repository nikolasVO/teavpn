import Foundation

public enum ConnectionError: Error, Equatable { case unknownServer }

/// A deterministic UI simulation. No sockets, VPN manager, network routes or packet processing.
/// A generation ticket prevents a cancelled attempt from later becoming "active".
public struct DemoConnectionMachine: Sendable {
    public private(set) var snapshot = ConnectionSnapshot()
    private var ticket: UUID?
    private var scenario: DemoScenario = .normal
    public init() {}

    @discardableResult
    public mutating func begin(serverID: String, scenario: DemoScenario) throws -> UUID? {
        guard DemoData.servers.contains(where: { $0.id == serverID }) else { throw ConnectionError.unknownServer }
        disconnect()
        self.scenario = scenario
        snapshot.serverID = serverID
        guard scenario != .offline else {
            snapshot.phase = .offline
            return nil
        }
        let next = UUID()
        ticket = next
        snapshot.phase = .connecting
        return next
    }

    @discardableResult
    public mutating func complete(ticket completionTicket: UUID, now: Date) -> Bool {
        guard ticket == completionTicket, snapshot.phase == .connecting else { return false }
        ticket = nil
        if scenario == .connectionError {
            snapshot.phase = .failed
            snapshot.startedAt = nil
        } else {
            snapshot.phase = .demoActive
            snapshot.startedAt = now
        }
        return true
    }

    public mutating func disconnect() {
        ticket = nil
        snapshot = ConnectionSnapshot()
    }
}

public enum TimeDisplay {
    public static func session(_ seconds: TimeInterval) -> String {
        guard seconds.isFinite else { return "00:00:00" }
        let total = Int(min(max(0, seconds), 359_999))
        return String(format: "%02d:%02d:%02d", total / 3600, total / 60 % 60, total % 60)
    }
}
