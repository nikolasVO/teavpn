import Foundation

public enum ThemeMode: String, Codable, CaseIterable, Sendable { case system, light, dark }
public enum AppLanguage: String, Codable, CaseIterable, Sendable {
    case system, ru, en
    public func resolved(preferredLanguages: [String] = Locale.preferredLanguages) -> AppLanguage {
        guard self == .system else { return self }
        return preferredLanguages.first?.lowercased().hasPrefix("ru") == true ? .ru : .en
    }
    public func text(_ russian: String, _ english: String) -> String {
        resolved() == .ru ? russian : english
    }
}
public enum AccessStatus: String, Codable, CaseIterable, Sendable { case active, expired, none }
public enum DemoScenario: String, CaseIterable, Sendable { case normal, connectionError, offline }
public enum ConnectionPhase: String, Sendable { case disconnected, connecting, demoActive, failed, offline }

public struct UserSettings: Codable, Equatable, Sendable {
    public var theme: ThemeMode = .dark
    public var language: AppLanguage = .ru
    public var connectOnLaunch = false
    public var reconnect = true
    public var automaticServer = true
    public var notifyExpiry = true
    public var notifyErrors = true
    public var notifyStatus = false
    public var selectedServerID = "nl"
    public init() {}
    public mutating func normalize() {
        if !DemoData.servers.contains(where: { $0.id == selectedServerID }) { selectedServerID = "nl" }
    }
}

public struct VPNServer: Identifiable, Equatable, Sendable {
    public let id: String
    public let countryRU: String
    public let countryEN: String
    public let cityRU: String
    public let cityEN: String
    public var flagAsset: String { "flag_" + id }
    public func country(_ language: AppLanguage) -> String { language.text(countryRU, countryEN) }
    public func city(_ language: AppLanguage) -> String { language.text(cityRU, cityEN) }
}
public struct DemoDevice: Identifiable, Equatable, Sendable {
    public let id: String
    public let name: String
    public let isCurrent: Bool
}
public enum DemoData {
    public static let servers: [VPNServer] = [
        .init(id: "nl", countryRU: "Нидерланды", countryEN: "Netherlands", cityRU: "Амстердам", cityEN: "Amsterdam"),
        .init(id: "de", countryRU: "Германия", countryEN: "Germany", cityRU: "Франкфурт", cityEN: "Frankfurt"),
        .init(id: "fi", countryRU: "Финляндия", countryEN: "Finland", cityRU: "Хельсинки", cityEN: "Helsinki"),
        .init(id: "pl", countryRU: "Польша", countryEN: "Poland", cityRU: "Варшава", cityEN: "Warsaw"),
        .init(id: "fr", countryRU: "Франция", countryEN: "France", cityRU: "Париж", cityEN: "Paris")
    ]
    public static let devices: [DemoDevice] = [
        .init(id: "current", name: "iPhone", isCurrent: true),
        .init(id: "desktop", name: "MacBook Pro", isCurrent: false)
    ]
    public static func server(_ id: String) -> VPNServer { servers.first(where: { $0.id == id }) ?? servers[0] }
}

public struct ConnectionSnapshot: Equatable, Sendable {
    public var phase: ConnectionPhase = .disconnected
    public var serverID: String?
    public var startedAt: Date?
    public init() {}
    /// Demo never represents a protected network connection.
    public var isTrafficProtected: Bool { false }
    public func elapsed(at date: Date) -> TimeInterval {
        guard phase == .demoActive, let start = startedAt else { return 0 }
        return max(0, date.timeIntervalSince(start))
    }
}
