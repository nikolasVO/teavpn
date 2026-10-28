import Foundation
import Combine

enum TVRoute: String, CaseIterable, Identifiable {
    case home, servers, settings, demo, help
    var id: String { rawValue }
    var title: String {
        switch self {
        case .home: return "Главная"
        case .servers: return "Серверы"
        case .settings: return "Настройки"
        case .demo: return "Сценарии"
        case .help: return "Помощь"
        }
    }
    var symbol: String {
        switch self {
        case .home: return "house"
        case .servers: return "globe"
        case .settings: return "slider.horizontal.3"
        case .demo: return "play.rectangle"
        case .help: return "questionmark.circle"
        }
    }
}

/// Apple TV presentation state around the exact demo machine used by the iOS app.
/// It has no authentication, sockets, VPN permissions or tunnel implementation.
@MainActor
final class TVModel: ObservableObject {
    @Published private(set) var settings: UserSettings
    @Published private(set) var connection = ConnectionSnapshot()
    @Published private(set) var entered = false
    @Published private(set) var route: TVRoute = .home
    @Published private(set) var consentPresented = false
    @Published private(set) var access: AccessStatus
    @Published private(set) var scenario: DemoScenario = .normal
    @Published private(set) var notice: String?
    private let preferences: SettingsRepository
    private let demoRepository: OfflineDemoRepository
    private var demoState: OfflineDemoState
    private var machine = DemoConnectionMachine()
    private var connectionTask: Task<Void, Never>?
    private let delayNanoseconds: UInt64

    init(preferences: SettingsRepository = DefaultsSettingsRepository(),
         demoRepository: OfflineDemoRepository = OfflineDemoRepository(),
         delayNanoseconds: UInt64 = 1_000_000_000) {
        self.preferences = preferences
        self.demoRepository = demoRepository
        self.delayNanoseconds = delayNanoseconds
        self.settings = preferences.load()
        let saved = demoRepository.load()
        self.demoState = saved
        self.access = saved.access
    }

    var selectedServer: VPNServer { DemoData.server(settings.automaticServer ? "nl" : settings.selectedServerID) }
    var sessionRunning: Bool { connection.phase == .connecting || connection.phase == .demoActive }
    var phaseTitle: String {
        switch connection.phase {
        case .disconnected: return "Готово к демонстрации"
        case .connecting: return "Запускаем демо…"
        case .demoActive: return "Демо активно"
        case .failed: return "Пример ошибки подключения"
        case .offline: return "Пример отсутствия сети"
        }
    }
    var phaseDescription: String {
        switch connection.phase {
        case .disconnected: return "Выберите локацию и попробуйте интерфейс."
        case .connecting: return "Воспроизводится локальный сценарий."
        case .demoActive: return "Это симуляция. VPN не подключён."
        case .failed: return "Измените сценарий или повторите демонстрацию."
        case .offline: return "Сеть не проверяется: выбран сценарий «Нет сети»."
        }
    }
    var powerTitle: String {
        switch connection.phase {
        case .connecting: return "Отменить демо"
        case .demoActive: return "Остановить демо"
        case .failed, .offline: return "Повторить демо"
        case .disconnected: return "Запустить демо"
        }
    }
    func enter() { entered = true; route = .home; notice = nil }
    func navigate(_ destination: TVRoute) { route = destination; notice = nil }
    func back() {
        if consentPresented { consentPresented = false }
        else { route = .home; notice = nil }
    }
    func requestConnection() {
        guard entered else { return }
        if sessionRunning { disconnect(); return }
        guard access == .active else {
            route = .demo
            notice = "Выбран пример недоступной подписки. Включите «Доступ активен», чтобы проверить подключение. Это локальные демонстрационные данные."
            return
        }
        guard demoState.explanationAccepted else { consentPresented = true; return }
        startConnection()
    }
    func acceptConsent() {
        guard entered, consentPresented else { return }
        consentPresented = false
        demoState.explanationAccepted = true
        demoRepository.save(demoState)
        startConnection()
    }
    func cancelConsent() { consentPresented = false }
    private func startConnection() {
        guard entered, access == .active, demoState.explanationAccepted else { return }
        connectionTask?.cancel()
        do {
            let ticket = try machine.begin(serverID: selectedServer.id, scenario: scenario)
            connection = machine.snapshot
            guard let ticket else { return }
            connectionTask = Task { [weak self, delayNanoseconds] in
                do { try await Task.sleep(nanoseconds: delayNanoseconds) } catch { return }
                guard !Task.isCancelled, let self else { return }
                _ = self.machine.complete(ticket: ticket, now: Date())
                self.connection = self.machine.snapshot
                self.connectionTask = nil
            }
        } catch {
            disconnect()
            notice = "Не удалось выбрать демонстрационный сервер. Выберите другую локацию."
        }
    }
    func disconnect() {
        connectionTask?.cancel(); connectionTask = nil
        machine.disconnect(); connection = machine.snapshot
    }
    func suspend() { disconnect(); consentPresented = false }
    func chooseServer(_ id: String?) {
        guard id == nil || DemoData.servers.contains(where: { $0.id == id }) else { return }
        disconnect()
        settings.automaticServer = id == nil
        settings.selectedServerID = id ?? "nl"
        preferences.save(settings)
        route = .home
    }
    func setTheme(_ theme: ThemeMode) { settings.theme = theme; preferences.save(settings) }
    func setScenario(_ value: DemoScenario) {
        disconnect(); scenario = value; notice = nil
    }
    func setAccess(_ value: AccessStatus) {
        disconnect(); access = value; demoState.access = value
        demoRepository.save(demoState); notice = nil
    }
    func clearNotice() { notice = nil }
    /// Called only after confirmation in the view. The model clears its own app preferences.
    func reset() {
        disconnect(); preferences.reset(); demoRepository.reset()
        settings = preferences.load(); demoState = demoRepository.load(); access = demoState.access
        scenario = .normal; entered = false; route = .home; consentPresented = false; notice = nil
    }
}
