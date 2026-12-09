import Foundation
import Combine
import Security

public protocol RouterCredentialStore {
    func load() throws -> RouterCredential?
    func save(_ credential: RouterCredential) throws
    func clear() throws
}

/// Tokens stay on this device and are unavailable while it is locked. Passwords are never persisted.
public struct RouterKeychainStore: RouterCredentialStore {
    private let service = "app.teavpn.router.account"
    public init() {}
    private var query: [String: Any] {
        var value: [String:Any] = [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: service,
         kSecAttrAccount as String: "current", kSecAttrSynchronizable as String: false]
        if let shared=Bundle.main.object(forInfoDictionaryKey:"VPNKeychainGroup") as? String, shared.hasSuffix(".shared") {
            value[kSecAttrAccessGroup as String]=String(shared.dropLast(7))
        }
        return value
    }
    private var legacyQuery:[String:Any]? {
        guard let shared=Bundle.main.object(forInfoDictionaryKey:"VPNKeychainGroup") as? String,shared.hasSuffix(".shared") else { return nil }
        var value=query;value[kSecAttrAccessGroup as String]=shared;return value
    }
    private func clearLegacy() throws {
        guard let legacyQuery else { return }
        let status=SecItemDelete(legacyQuery as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else { throw RouterIssue.storage }
    }
    public func load() throws -> RouterCredential? {
        var query = query
        query[kSecReturnData as String] = true; query[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: CFTypeRef?
        var status = SecItemCopyMatching(query as CFDictionary, &result)
        var migrating=false
        if status == errSecItemNotFound,var legacy=legacyQuery {
            legacy[kSecReturnData as String]=true;legacy[kSecMatchLimit as String]=kSecMatchLimitOne
            status=SecItemCopyMatching(legacy as CFDictionary,&result);migrating=status == errSecSuccess
        }
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess, let data = result as? Data else { throw RouterIssue.storage }
        do {
            let credential=try JSONDecoder().decode(RouterCredential.self, from:data)
            if migrating { try save(credential) } else { try clearLegacy() }
            return credential
        }
        catch { throw RouterIssue.storage }
    }
    public func save(_ credential: RouterCredential) throws {
        let data = try JSONEncoder().encode(credential)
        let attributes: [String: Any] = [kSecValueData as String: data,
            kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly]
        let status = SecItemUpdate(query as CFDictionary, attributes as CFDictionary)
        if status == errSecItemNotFound {
            let insertion = query.merging(attributes) { _, new in new }
            guard SecItemAdd(insertion as CFDictionary, nil) == errSecSuccess else { throw RouterIssue.storage }
        } else if status != errSecSuccess { throw RouterIssue.storage }
        try clearLegacy()
    }
    public func clear() throws {
        let status = SecItemDelete(query as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else { throw RouterIssue.storage }
        try clearLegacy()
    }
}

@MainActor
public final class RouterAccountModel: ObservableObject {
    @Published public private(set) var credential: RouterCredential?
    @Published public private(set) var routers: [AccountRouter] = []
    @Published public private(set) var selectedID: String?
    @Published public private(set) var signingIn = false
    @Published public private(set) var refreshing = false
    @Published public private(set) var hasLoaded = false
    @Published public private(set) var busy = false
    @Published public private(set) var issue: RouterIssue?
    @Published public private(set) var lastCommand: RouterCommand?
    @Published public private(set) var commandUnconfirmed = false
    @Published public private(set) var sessionID = UUID()
    private let api: any RouterAPI
    private let store: any RouterCredentialStore
    private let pollNanoseconds: UInt64
    private let maxPolls: Int
    private let pollTimeoutNanoseconds: UInt64
    private var commandTask: Task<Void, Never>?
    public init(api: any RouterAPI = RouterHTTPClient(), store: any RouterCredentialStore = RouterKeychainStore(),
                pollNanoseconds: UInt64 = 2_000_000_000, maxPolls: Int = 90, pollTimeoutNanoseconds: UInt64 = 180_000_000_000) {
        self.api = api; self.store = store; self.pollNanoseconds = pollNanoseconds; self.maxPolls = maxPolls; self.pollTimeoutNanoseconds = pollTimeoutNanoseconds
        do { credential = try store.load(); selectedID = credential?.pending?.routerID } catch { issue = .storage }
    }
    public var authenticated: Bool { credential != nil }
    public var selected: AccountRouter? { routers.first { $0.id == selectedID } }
    public var hasPendingCommand: Bool { credential?.pending != nil }
    public var canMutate: Bool { !busy && !refreshing && !hasPendingCommand && selected?.canControl == true }
    public var availableCountries: [RouterCountry] {
        var seen: Set<String> = []
        return selected?.countries.filter { (try? RouterCountryCode.validate($0.id)) != nil && seen.insert($0.id).inserted } ?? []
    }
    public var canSelectCountry: Bool { canMutate && selected?.canSetCountry == true && !availableCountries.isEmpty }
    public func select(_ id: String) {
        guard !busy, !hasPendingCommand, routers.contains(where: { $0.id == id }) else { return }
        selectedID = id; lastCommand = nil; commandUnconfirmed = false; issue = nil
    }
    public func login(email: String, password: String) async {
        guard !signingIn else { return }
        let revision = sessionID
        signingIn = true; issue = nil
        defer { if sessionID == revision { signingIn = false } }
        do {
            let login = try await api.login(email: Validation.normalizedEmail(email), password: password)
            try Task.checkCancellation()
            guard sessionID == revision else { return }
            let next = RouterCredential(token: login.token, email: login.user.email)
            try store.save(next)
            credential = next; routers = []; selectedID = nil; hasLoaded = false
            sessionID = UUID(); signingIn = false
        } catch is CancellationError { return }
        catch { if sessionID == revision { handle(error) } }
    }
    /// Native email/Telegram login shares this Keychain session with owner controls.
    /// Persistence precedes publication, so a failed Keychain write cannot create a memory-only login.
    public func adoptCredential(_ next: RouterCredential) throws {
        // A pending receipt belongs to the current owner. Replacing the token must never erase
        // its durable idempotency key or replay that intent using a different owner's session.
        guard !hasPendingCommand else { throw RouterIssue.conflict }
        try store.save(next)
        sessionID = UUID(); commandTask?.cancel(); commandTask = nil
        routers = []; selectedID = nil; busy = false; refreshing = false; signingIn = false; hasLoaded = false
        lastCommand = nil; commandUnconfirmed = false; issue = nil
        credential = next
    }
    public func cancelSignIn() {
        guard signingIn, !authenticated else { return }
        sessionID = UUID(); signingIn = false
    }
    public func logout() {
        sessionID = UUID(); commandTask?.cancel(); commandTask = nil
        credential = nil; routers = []; selectedID = nil; busy = false; refreshing = false; signingIn = false; hasLoaded = false
        lastCommand = nil; commandUnconfirmed = false; issue = nil
        do { try store.clear() } catch { issue = .storage }
    }
    /// View tasks automatically cancel this loop on navigation/background. Commands have a separate bounded receipt loop.
    public func monitor() async {
        guard authenticated else { return }
        let revision = sessionID
        while !Task.isCancelled && sessionID == revision {
            await refresh()
            if hasPendingCommand && !busy { resumePending() }
            do { try await Task.sleep(nanoseconds: 15_000_000_000) } catch { return }
        }
    }
    public func refresh() async {
        guard let credential, !refreshing else { return }
        let revision = sessionID
        refreshing = true
        defer { if sessionID == revision { refreshing = false } }
        do {
            let values = try await api.list(token: credential.token)
            try Task.checkCancellation()
            guard sessionID == revision else { return }
            routers = values; hasLoaded = true
            if !values.contains(where: { $0.id == selectedID }) { selectedID = values.first?.id }
            if issue != .uncertain { issue = nil }
        } catch is CancellationError { return }
        catch { if sessionID == revision { handle(error) } }
    }
    public func submit(_ action: RouterAction, domain: String? = nil, country: String? = nil) {
        guard canMutate, let selected, var credential else { return }
        if action == .lanVpnEnable || action == .lanVpnDisable {
            guard selected.canSetLanVpn == true, selected.networks?.lanVpn != nil, domain == nil, country == nil else { return }
        }
        let normalized: String?
        let canonicalCountry: String?
        do {
            if action == .setCountry {
                guard canSelectCountry, domain == nil, let country,
                      availableCountries.contains(where: { $0.id == country }) else { throw RouterIssue.invalidCountry }
                canonicalCountry = try RouterCountryCode.validate(country)
                guard canonicalCountry != selected.country else { return }
                normalized = nil
            } else {
                guard country == nil else { throw RouterIssue.invalidCountry }
                canonicalCountry = nil
                normalized = try domain.map(RouterDomain.normalize)
            }
        }
        catch let problem as RouterIssue { issue = problem; return }
        catch { issue = .invalidDomain; return }
        credential.pending = RouterPendingCommand(routerID: selected.id, action: action, domain: normalized, country: canonicalCountry, key: UUID(), commandID: nil)
        // The idempotency key is durable before the first POST. A process/network failure can never create a replacement key.
        do { try store.save(credential); self.credential = credential }
        catch { issue = .storage; return }
        lastCommand = nil; commandUnconfirmed = false; issue = nil
        resumePending()
    }
    /// Called after launch or manual refresh. Recover a lost acknowledgement with the same persisted key.
    public func resumePending() {
        guard !busy, let credential, let pending = credential.pending else { return }
        busy = true
        let revision = sessionID
        commandTask = Task { [weak self] in
            guard let self else { return }
            defer { if self.sessionID == revision { self.busy = false; self.commandTask = nil } }
            let deadline = ProcessInfo.processInfo.systemUptime + Double(self.pollTimeoutNanoseconds) / 1_000_000_000
            var receivedReceipt = pending.commandID != nil
            do {
                var command: RouterCommand
                if let id = pending.commandID {
                    command = try await self.api.command(routerID: pending.routerID, id: id, token: credential.token)
                } else {
                    command = try await self.api.command(routerID: pending.routerID, action: pending.action, domain: pending.domain, country: pending.country, key: pending.key, token: credential.token)
                }
                guard self.sessionID == revision, !Task.isCancelled else { return }
                receivedReceipt = true
                var updated = credential
                updated.pending?.commandID = command.id
                try self.store.save(updated); self.credential = updated; self.lastCommand = command
                var remaining = self.maxPolls
                while command.state == .pending && remaining > 0 && ProcessInfo.processInfo.systemUptime < deadline {
                    let available = max(0, deadline - ProcessInfo.processInfo.systemUptime)
                    try await Task.sleep(nanoseconds: min(self.pollNanoseconds, UInt64(available * 1_000_000_000)))
                    guard ProcessInfo.processInfo.systemUptime < deadline else { break }
                    command = try await self.api.command(routerID: pending.routerID, id: command.id, token: credential.token)
                    guard self.sessionID == revision, !Task.isCancelled else { return }
                    self.lastCommand = command; remaining -= 1
                }
                guard self.sessionID == revision, !Task.isCancelled else { return }
                guard ProcessInfo.processInfo.systemUptime < deadline else {
                    self.commandUnconfirmed = true; self.issue = .uncertain; return
                }
                // The server snapshot, never submitted intent, supplies the displayed state.
                let actual = try await self.api.router(id: pending.routerID, token: credential.token)
                guard self.sessionID == revision, !Task.isCancelled else { return }
                if let index = self.routers.firstIndex(where: { $0.id == actual.id }) { self.routers[index] = actual }
                if command.state == .succeeded && !Self.observationMatches(pending, actual) {
                    self.commandUnconfirmed = true; self.issue = .uncertain; return
                }
                if command.state == .succeeded || command.state == .failed {
                    updated.pending = nil; try self.store.save(updated); self.credential = updated
                    self.commandUnconfirmed = false; self.issue = nil
                } else {
                    // Pending and unknown outcomes keep mutations locked, including across app restarts.
                    self.commandUnconfirmed = true; self.issue = .uncertain
                }
            } catch is CancellationError { return }
            catch {
                guard self.sessionID == revision, !Task.isCancelled else { return }
                let problem = error as? RouterIssue ?? .network
                if !receivedReceipt && [.forbidden, .conflict, .invalidDomain, .invalidCountry, .notFound].contains(problem) {
                    // These explicit rejections cannot have created a command. Network/5xx/429 remain ambiguous.
                    var rejected = credential; rejected.pending = nil
                    do { try self.store.save(rejected); self.credential = rejected; self.commandUnconfirmed = false; self.issue = problem }
                    catch { self.commandUnconfirmed = true; self.issue = .storage }
                    return
                }
                self.commandUnconfirmed = true; self.handle(error)
                if self.authenticated && self.issue != .forbidden && self.issue != .storage && self.issue != .rateLimited { self.issue = .uncertain }
            }
        }
    }
    /// Unknown is a terminal server result, but clearing it requires an explicit fresh snapshot from the owner.
    public func reconcileUnknown() async {
        guard !busy, let credential, let pending = credential.pending, let id = pending.commandID else { return }
        let revision = sessionID
        busy = true
        defer { if sessionID == revision { busy = false } }
        do {
            let command = try await api.command(routerID: pending.routerID, id: id, token: credential.token)
            let actual = try await api.router(id: pending.routerID, token: credential.token)
            guard sessionID == revision, !Task.isCancelled else { return }
            lastCommand = command
            if let index = routers.firstIndex(where: { $0.id == actual.id }) { routers[index] = actual }
            if command.state == .succeeded && !Self.observationMatches(pending, actual) {
                commandUnconfirmed = true; issue = .uncertain; return
            }
            guard command.state == .succeeded || command.state == .failed || command.status == "unknown" else { commandUnconfirmed = true; issue = .uncertain; return }
            var updated = credential; updated.pending = nil
            try store.save(updated); self.credential = updated
            commandUnconfirmed = false; issue = nil
        } catch is CancellationError { return }
        catch { if sessionID == revision { handle(error) } }
    }
    private static func observationMatches(_ pending: RouterPendingCommand, _ actual: AccountRouter) -> Bool {
        guard actual.id == pending.routerID, actual.observedAt != nil else { return false }
        switch pending.action {
        case .vpnEnable: return actual.enabled
        case .vpnDisable: return !actual.enabled
        case .setCountry: return actual.country == pending.country
        case .lanVpnEnable: return actual.networks?.lanVpn == true
        case .lanVpnDisable: return actual.networks?.lanVpn == false
        case .bypassAdd: return pending.domain.map { actual.bypassDomains.contains($0) } == true
        case .bypassRemove: return pending.domain.map { !actual.bypassDomains.contains($0) } == true
        }
    }
    private func handle(_ error: Error) {
        let value = error as? RouterIssue ?? .network
        if value == .unauthenticated { logout(); issue = .unauthenticated }
        else { issue = value }
    }
}
