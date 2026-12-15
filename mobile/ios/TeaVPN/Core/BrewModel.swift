import Foundation
import Combine

/// A pending animation is never a spendable reward. Only a server reply updates the wallet.
@MainActor
final class BrewModel: ObservableObject {
    @Published private(set) var state: BrewState?
    @Published private(set) var loading = false
    @Published private(set) var issue: String?
    @Published private(set) var pendingCount = 0
    @Published private(set) var creditedSeconds = 0
    @Published private(set) var guestDeleted = false
    @Published private(set) var deleting = false
    private(set) var token: String?
    private let api: any BrewAPI
    private let store: any BrewIdentityStore
    private var identity: BrewLocalIdentity?
    private var tapSession: BrewTapSession?
    private var sessionOrigin: TimeInterval = 0
    private var recentTaps: [TimeInterval] = []
    private var pending: [BrewTap] = []
    private var inFlight: BrewBatch?
    private var sending = false
    private var schedule: Task<Void, Never>?
    private var revision = UUID()
    private var signedToken: String?

    init(api: any BrewAPI = BrewHTTPClient.shared, store: any BrewIdentityStore = BrewKeychainStore()) {
        self.api = api; self.store = store
        do {
            guard !RuntimeFlags.uiTesting else { return }
            identity = try store.load(); guestDeleted = identity?.deleted == true; token = guestDeleted ? nil : identity?.token
            inFlight = identity?.pending; pendingCount = inFlight?.events.count ?? 0
        } catch { issue = BrewIssue.storage.localizedDescription }
    }
    var hasGuestIdentity: Bool { !guestDeleted && signedToken == nil && identity?.token != nil }
    var canTap: Bool {
        !guestDeleted && !deleting && state?.enabled == true && (state?.dailyTaps ?? 0) + pendingCount < (state?.dailyTapLimit ?? 0)
            && tapSession != nil && pendingCount < 64
    }
    var canConnect: Bool { state?.freeConnectionsEnabled == true && (state?.balanceSeconds ?? 0) > 0 && token != nil }
    var guest: Bool { state?.guest ?? true }

    func synchronize(accountToken: String?) async {
        guard !loading, !deleting, !(guestDeleted && accountToken == nil) else { return }
        loading = true
        defer { loading = false }
        do {
            if accountToken != nil, identity?.deleted == true {
                try store.clear(); identity = nil; guestDeleted = false
            }
            // Renewal preserves the installation and outbox. An expired JWT must
            // not prevent replay of a batch whose response was lost.
            if var value = identity, value.deleted != true {
                let reply = try await api.guest(installation: value.installation, secret: value.secret)
                value.token = reply.token
                try store.save(value); identity = value; token = reply.token
            }
            // Resolve every retryable batch with the same IDs before changing identity.
            if identity?.pending != nil || inFlight != nil || !pending.isEmpty { await flush() }
            if identity?.pending != nil || inFlight != nil || !pending.isEmpty {
                throw BrewIssue.server(409, "Сначала дождитесь подтверждения нажатий. Гостевой прогресс сохранён.")
            }
            if let accountToken {
                if let guestToken = identity?.token {
                    try await api.merge(token: accountToken, guest: guestToken)
                    // Persistence precedes publication of the identity change.
                    try store.clear(); identity = nil
                }
                if signedToken != accountToken { invalidate() }
                signedToken = accountToken; token = accountToken
            } else {
                if signedToken != nil { invalidate(); signedToken = nil; token = nil }
                if identity == nil {
                    let value = BrewLocalIdentity(installation: UUID(), secret: try NativeAccountPKCE.verifier())
                    try store.save(value); identity = value
                }
                guard var value = identity else { throw BrewIssue.storage }
                if value.token == nil {
                    let reply = try await api.guest(installation: value.installation, secret: value.secret)
                    value.token = reply.token
                    try store.save(value); identity = value; token = reply.token
                }
            }
            guard let token else { throw BrewIssue.invalidResponse }
            state = try await api.state(token: token)
            try await begin(token: token)
            issue = nil
        } catch BrewIssue.server(let status, _) where status == 404 {
            issue = "Заваривание пока недоступно. Не удалось загрузить игровую сессию. Попробуйте позже."
        } catch is CancellationError {
            // Screen/identity changes cancel work; keep the last genuine error.
        } catch { if !Task.isCancelled { issue = error.localizedDescription } }
    }
    /// The server must confirm revocation before local credentials are forgotten.
    func deleteGuest() async throws -> BrewDeletionReply {
        guard hasGuestIdentity, !loading, !deleting, let token else { throw BrewIssue.invalidResponse }
        deleting = true
        defer { deleting = false }
        let reply = try await api.deleteAccount(token: token)
        guard reply.deleted else { throw BrewIssue.invalidResponse }
        do { try rememberDeletion() }
        catch { issue = BrewIssue.storage.localizedDescription }
        return reply
    }
    /// A durable marker prevents lifecycle tasks/relaunch from silently recreating a guest.
    /// It contains no former guest secret or token. Fresh play requires a separate user action.
    func rememberDeletion() throws {
        invalidate(); token = nil; signedToken = nil; guestDeleted = true
        let marker = BrewLocalIdentity(installation: UUID(), secret: "", deleted: true)
        identity = marker
        try store.save(marker)
    }
    func startNewGuest() async {
        guard guestDeleted, !loading, !deleting else { return }
        do { try store.clear(); identity = nil; guestDeleted = false; issue = nil }
        catch { issue = BrewIssue.storage.localizedDescription; return }
        await synchronize(accountToken: nil)
    }
    func refresh() async {
        guard let token, !loading else { return }
        do {
            await flush()
            state = try await api.state(token: token)
            if tapSession == nil { try await begin(token: token) }
            issue = nil
        } catch BrewIssue.server(let status, _) where status == 401 && identity != nil {
            await synchronize(accountToken:signedToken)
        } catch is CancellationError {
        } catch { if !Task.isCancelled { issue = error.localizedDescription } }
    }
    private func begin(token: String) async throws {
        let started = ProcessInfo.processInfo.systemUptime
        let result = try await api.beginTaps(token: token)
        tapSession = result
        let serverStart = NativeAccountHTTPClient.date(result.serverTime) ?? Date()
        // Server session can be reused after a screen change. Account for its actual age.
        let observed = NativeAccountHTTPClient.date(state?.serverTime ?? "") ?? serverStart
        sessionOrigin = started - max(0, observed.timeIntervalSince(serverStart))
    }
    @discardableResult func tap() -> Bool {
        guard canTap else { return false }
        let stamp = ProcessInfo.processInfo.systemUptime
        recentTaps.removeAll { $0 <= stamp - 1 }
        guard recentTaps.count < (state?.tapsPerSecond ?? 8) else { return false }
        let offset = Int(max(0, stamp - sessionOrigin) * 1000)
        if offset >= 295000 {
            self.tapSession = nil
            schedule = Task { await flush(); if let token { try? await begin(token: token) } }
            return false
        }
        recentTaps.append(stamp)
        pending.append(.init(id: UUID().uuidString, offsetMs: offset))
        pendingCount += 1
        if schedule == nil {
            schedule = Task {
                repeat {
                    do { try await Task.sleep(nanoseconds: 650_000_000) } catch { return }
                    await flush()
                } while !pending.isEmpty && inFlight == nil
                schedule = nil
            }
        }
        return true
    }
    func flush() async {
        guard !sending, let token else { return }
        sending = true
        let ticket = revision
        defer { sending = false }
        do {
            var batch = inFlight ?? identity?.pending
            if batch == nil, !pending.isEmpty, let tapSession {
                batch = BrewBatch(sessionId: tapSession.sessionId, batchId: UUID().uuidString, events: pending)
                if var identity {
                    identity.pending = batch
                    try store.save(identity); self.identity = identity
                }
                inFlight = batch
                pending = []
            }
            guard let batch else { return }
            let response = try await api.taps(token: token, batch: batch)
            guard ticket == revision else { return }
            if var identity {
                identity.pending = nil
                try store.save(identity); self.identity = identity
            }
            inFlight = nil; pendingCount = pending.count
            state = response.state; creditedSeconds = response.creditedSeconds; issue = nil
        } catch BrewIssue.server(let status, let message) where status == 410 {
            // Expired unconfirmed taps are not money and never enter the wallet.
            if var identity { identity.pending = nil; try? store.save(identity); self.identity = identity }
            inFlight = nil; pending = []; pendingCount = 0; tapSession = nil; issue = message
        } catch is CancellationError {
            // Keep the durable outbox and the same batch ID for a later retry.
        } catch { if ticket == revision && !Task.isCancelled { issue = error.localizedDescription } }
    }
    private func invalidate() {
        revision = UUID(); schedule?.cancel(); schedule = nil; tapSession = nil
        inFlight = nil; pending = []; pendingCount = 0; recentTaps = []; state = nil
    }
    func saveCup(_ cup: String) async {
        guard let token else { return }
        do {
            struct Reply: Decodable { let saved: Bool }
            let _: Reply = try await BrewHTTPClient.shared.request("/cup", token: token, method: "PUT", body: ["cup": cup])
            await refresh()
        } catch is CancellationError {
        } catch { if !Task.isCancelled { issue = error.localizedDescription } }
    }
    func setIssue(_ value: String) { issue = value }
    func matchesAccount(_ value:String?) -> Bool {
        guard state != nil else { return false }
        return value == nil ? signedToken == nil && guest : signedToken == value && !guest
    }
}
