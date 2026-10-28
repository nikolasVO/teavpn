import Foundation

public protocol SettingsRepository: AnyObject {
    func load() -> UserSettings
    func save(_ settings: UserSettings)
    func reset()
}
/// Only non-sensitive UI preferences. Never store passwords, OAuth or VPN secrets here.
public final class DefaultsSettingsRepository: SettingsRepository {
    private let defaults: UserDefaults
    private let key = "tea.preferences.v1"
    public init(defaults: UserDefaults = .standard) { self.defaults = defaults }
    public func load() -> UserSettings {
        guard let data = defaults.data(forKey: key),
              var value = try? JSONDecoder().decode(UserSettings.self, from: data) else { return UserSettings() }
        value.normalize()
        return value
    }
    public func save(_ settings: UserSettings) {
        var value = settings
        value.normalize()
        guard let data = try? JSONEncoder().encode(value) else { return }
        defaults.set(data, forKey: key)
    }
    public func reset() { defaults.removeObject(forKey: key) }
}

/// Non-sensitive, local demo state. Connection state is intentionally never restored.
public struct OfflineDemoState: Codable, Equatable {
    public var access: AccessStatus = .active
    public var otherDevicesRemoved = false
    public var explanationAccepted = false
    public var exampleExpiry = Date().addingTimeInterval(30 * 24 * 60 * 60)
    public init() {}
}

public final class OfflineDemoRepository {
    private let defaults: UserDefaults
    private let key = "tea.offline-demo.v1"
    public init(defaults: UserDefaults = .standard) { self.defaults = defaults }
    public func load() -> OfflineDemoState {
        if let data = defaults.data(forKey: key),
           let value = try? JSONDecoder().decode(OfflineDemoState.self, from: data),
           value.exampleExpiry.timeIntervalSince1970.isFinite { return value }
        let value = OfflineDemoState()
        save(value)
        return value
    }
    public func save(_ value: OfflineDemoState) {
        guard let data = try? JSONEncoder().encode(value) else { return }
        defaults.set(data, forKey: key)
    }
    public func reset() { defaults.removeObject(forKey: key) }
}
