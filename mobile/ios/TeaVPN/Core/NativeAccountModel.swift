import Foundation
import Combine
#if os(iOS)
import AuthenticationServices
#endif

public enum NativeAppleCredential {
    public static func authorized(userID: String) async throws -> Bool {
        #if os(iOS)
        switch try await ASAuthorizationAppleIDProvider().credentialState(forUserID: userID) {
        case .authorized: return true
        case .revoked, .notFound, .transferred: return false
        @unknown default: throw NativeAccountIssue.invalidResponse
        }
        #else
        return true
        #endif
    }
}

public enum NativeConnectionAccess: Equatable {
    case signIn, refreshAccount, paid, free, unavailable, needsTime
}

/// Real customer data shares the router's Keychain credential; it never creates a simulated VPN.
@MainActor
public final class NativeAccountModel: ObservableObject {
    @Published public private(set) var snapshot: NativeAccountSnapshot?
    @Published public private(set) var loading = false
    @Published public private(set) var signingIn = false
    @Published public private(set) var issue: String?
    @Published public private(set) var selectedCountry: String?
    @Published public private(set) var telegramURL: URL?
    @Published public private(set) var telegramCode: String?
    @Published public private(set) var waitingForTelegram = false
    @Published public private(set) var loginProvider: NativeLoginProvider = .telegram
    @Published public private(set) var googleAvailable = false
    @Published public private(set) var providersLoaded = false
    @Published private var credentialRevision = UUID()
    private let routerAccount: RouterAccountModel
    private let api: any NativeAccountAPI
    private let preferences: UserDefaults
    private let installationID: UUID
    private let appleCredentialCheck: (String) async throws -> Bool
    private var observedToken: String?
    private var observedSession: UUID
    private var credentialSubscription: AnyCancellable?
    private var sessionSubscription: AnyCancellable?
    private var signInRevision = UUID()
    private var telegramTask: Task<Void, Never>?
    public init(routerAccount: RouterAccountModel, api: any NativeAccountAPI = NativeAccountHTTPClient(), preferences: UserDefaults = .standard,
                appleCredentialCheck: @escaping (String) async throws -> Bool = NativeAppleCredential.authorized) {
        self.routerAccount = routerAccount; self.api = api; self.preferences = preferences
        self.appleCredentialCheck = appleCredentialCheck
        let id = preferences.string(forKey: "native.installationID").flatMap(UUID.init(uuidString:)) ?? UUID()
        installationID = id; preferences.set(id.uuidString, forKey: "native.installationID")
        selectedCountry = preferences.string(forKey: "native.selectedCountry")
        observedToken = routerAccount.credential?.token
        observedSession = routerAccount.sessionID
        credentialSubscription = routerAccount.$credential.sink { [weak self] credential in
            guard let self, self.observedToken != credential?.token else { return }
            self.observedToken = credential?.token; self.credentialRevision = UUID()
            self.invalidateSession()
        }
        sessionSubscription = routerAccount.$sessionID.sink { [weak self] session in
            guard let self, self.observedSession != session else { return }
            self.observedSession = session; self.invalidateSession()
        }
    }
    private func invalidateSession() {
        snapshot = nil; loading = false; issue = nil
        signInRevision = UUID(); clearTelegram(); signingIn = false
    }
    public var authenticated: Bool { observedToken != nil }
    /// Missing account data must never silently select the free VPN route.
    public func connectionAccess(freeTimeAvailable: Bool) -> NativeConnectionAccess {
        guard authenticated else { return freeTimeAvailable ? .free : .signIn }
        guard let snapshot else { return .refreshAccount }
        if snapshot.subscription.status == "active" {
            return chosenServer == nil ? .unavailable : .paid
        }
        return freeTimeAvailable ? .free : .needsTime
    }
    public var installationIdentifier: UUID { installationID }
    public func completeBrewLogin(path: String, body: [String: Any], linking:Bool = false, appleUserID: String? = nil) async {
        guard !signingIn else { return }
        guard !routerAccount.hasPendingCommand else { issue = NativeAccountIssue.pendingRouterCommand.message; return }
        cancelTelegram()
        let revision = signInRevision; let session = routerAccount.sessionID
        signingIn = true; issue = nil
        defer { if revision == signInRevision { signingIn = false } }
        do {
            let result: NativeAccountLogin = try await BrewHTTPClient.shared.request(path, token:linking ? routerAccount.credential?.token : nil, method: "POST", body: body, snakeKeys: false)
            try Task.checkCancellation()
            guard revision == signInRevision, session == routerAccount.sessionID else { return }
            try adopt(result, appleUserID: appleUserID)
            await refresh()
        } catch is CancellationError { return }
        catch { if revision == signInRevision { issue = error.localizedDescription } }
    }
    public var chosenServer: NativeAccountServer? { snapshot?.servers.first { $0.countryCode == selectedCountry && $0.available } }
    public func refreshProviders() async {
        do { let value = try await api.providers(); try Task.checkCancellation(); googleAvailable = value.google.enabled; providersLoaded = true }
        catch is CancellationError { return }
        catch { googleAvailable = false; providersLoaded = true }
    }
    public func login(email: String, password: String) async {
        guard !signingIn else { return }
        guard !routerAccount.hasPendingCommand else { issue = NativeAccountIssue.pendingRouterCommand.message; return }
        cancelTelegram()
        let revision = signInRevision; let session = routerAccount.sessionID
        signingIn = true; issue = nil
        defer { if signInRevision == revision { signingIn = false } }
        do {
            let result = try await api.login(email: Validation.normalizedEmail(email), password: password, installationID: installationID)
            try Task.checkCancellation()
            guard revision == signInRevision, session == routerAccount.sessionID else { return }
            try adopt(result)
            await refresh()
        } catch is CancellationError { return }
        catch { if revision == signInRevision { handle(error) } }
    }
    private func adopt(_ login: NativeAccountLogin, appleUserID: String? = nil) throws {
        let label = login.user.email ?? login.user.username.map { "@" + $0 } ?? login.user.name
        do { try routerAccount.adoptCredential(.init(token: login.token, email: label, appleUserID: appleUserID)) }
        catch RouterIssue.conflict { throw NativeAccountIssue.pendingRouterCommand }
        catch { throw NativeAccountIssue.storage }
    }
    public func refresh() async {
        guard let token = routerAccount.credential?.token, !loading else { return }
        let revision = routerAccount.sessionID
        loading = true
        defer { if revision == routerAccount.sessionID { loading = false } }
        do {
            if let appleUserID = routerAccount.credential?.appleUserID {
                let authorized = try await appleCredentialCheck(appleUserID)
                try Task.checkCancellation()
                guard revision == routerAccount.sessionID, token == routerAccount.credential?.token else { return }
                if !authorized {
                    logout()
                    issue = "Вход через Apple отозван. Войдите в аккаунт повторно."
                    return
                }
            }
            let response = try await api.account(token: token)
            try Task.checkCancellation()
            guard revision == routerAccount.sessionID, token == routerAccount.credential?.token else { return }
            snapshot = response; issue = nil
            if !response.servers.contains(where: { $0.available && $0.countryCode == selectedCountry }) {
                selectedCountry = response.servers.first(where: \.available)?.countryCode
                persistCountry()
            }
        } catch is CancellationError { return }
        catch { if revision == routerAccount.sessionID, token == routerAccount.credential?.token { handle(error) } }
    }
    public func selectCountry(_ country: String) {
        guard snapshot?.servers.contains(where: { $0.available && $0.countryCode == country }) == true else { return }
        selectedCountry = country; persistCountry()
    }
    private func persistCountry() {
        if let selectedCountry { preferences.set(selectedCountry, forKey: "native.selectedCountry") }
        else { preferences.removeObject(forKey: "native.selectedCountry") }
    }
    public func startTelegram() async {
        await startProvider(.telegram)
    }
    public func startGoogle() async {
        guard googleAvailable else { return }
        await startProvider(.google)
    }
    private func startProvider(_ provider: NativeLoginProvider) async {
        guard !signingIn else { return }
        guard !routerAccount.hasPendingCommand else { issue = NativeAccountIssue.pendingRouterCommand.message; return }
        cancelTelegram()
        let revision = signInRevision; let session = routerAccount.sessionID
        signingIn = true; issue = nil; loginProvider = provider
        do {
            let verifier = try NativeAccountPKCE.verifier()
            let pending = try await (provider == .google ? api.startGoogle(installationID: installationID, verifier: verifier) : api.startTelegram(installationID: installationID, verifier: verifier))
            guard pending.provider == provider else { throw NativeAccountIssue.invalidResponse }
            try Task.checkCancellation()
            guard revision == signInRevision, session == routerAccount.sessionID else { return }
            telegramURL = pending.verificationURL; telegramCode = pending.userCode; waitingForTelegram = true
            telegramTask = Task { [weak self] in
                guard let self else { return }
                var interval = pending.interval
                while !Task.isCancelled, revision == self.signInRevision, session == self.routerAccount.sessionID {
                    do {
                        try await Task.sleep(nanoseconds: UInt64(interval) * 1_000_000_000)
                        guard revision == self.signInRevision, session == self.routerAccount.sessionID else { return }
                        guard Date() < pending.expiresAt else { throw NativeAccountIssue.expired }
                        switch try await (provider == .google ? self.api.pollGoogle(pending) : self.api.pollTelegram(pending)) {
                        case .pending(let next): interval = next
                        case .approved(let result):
                            guard revision == self.signInRevision, session == self.routerAccount.sessionID else { return }
                            try self.adopt(result)
                            self.clearTelegram(); self.signingIn = false
                            await self.refresh(); return
                        }
                    } catch is CancellationError { return }
                    catch {
                        guard revision == self.signInRevision, session == self.routerAccount.sessionID else { return }
                        let problem = error as? NativeAccountIssue ?? .network
                        if [.network, .unavailable, .rateLimited].contains(problem) {
                            self.issue = problem.message; interval = min(15, max(3, interval + 3)); continue
                        }
                        self.clearTelegram(); self.signingIn = false; self.handle(error); return
                    }
                }
            }
        } catch is CancellationError { if revision == signInRevision { signingIn = false } }
        catch { if revision == signInRevision { clearTelegram(); signingIn = false; handle(error) } }
    }
    public func cancelTelegram() {
        signInRevision = UUID(); telegramTask?.cancel(); telegramTask = nil
        clearTelegram(); signingIn = false
    }
    private func clearTelegram() { telegramURL = nil; telegramCode = nil; waitingForTelegram = false }
    public func logout() {
        cancelTelegram(); routerAccount.logout(); snapshot = nil; loading = false; issue = nil
        if routerAccount.issue == .storage { issue = NativeAccountIssue.storage.message }
    }
    private func handle(_ error: Error) {
        let problem = error as? NativeAccountIssue ?? .network
        if problem == .unauthenticated {
            logout()
            if routerAccount.issue == .storage { return }
        }
        issue = problem.message
    }
}
