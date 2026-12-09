import Foundation
import CryptoKit
import Security

public struct NativeAccountUser: Codable, Equatable, Sendable {
    public let id: String
    public let name: String
    public let email: String?
    public let username: String?
}
public struct NativeAccountSubscription: Codable, Equatable, Sendable {
    public let status: String
    public let planName: String
    public let expiresAt: String?
    public let lifetime: Bool
    /// The backend counts active VPN profiles, not physical devices or simultaneous tunnels.
    public let deviceLimit: Int
    public let trafficUsedBytes: Int64
    public let trafficLimitBytes: Int64?
    enum CodingKeys: String, CodingKey {
        case status, lifetime
        case planName = "plan_name", expiresAt = "expires_at", deviceLimit = "device_limit"
        case trafficUsedBytes = "traffic_used_bytes", trafficLimitBytes = "traffic_limit_bytes"
    }
}
public struct NativeAccountProfile: Codable, Equatable, Sendable {
    public let id: String
    public let name: String
    public let status: String
    public let expiresAt: String?
    enum CodingKeys: String, CodingKey { case id, name, status; case expiresAt = "expires_at" }
}
public struct NativeAccountServer: Codable, Identifiable, Equatable, Sendable {
    public let id: String
    public let name: String
    public let countryCode: String
    public let countryName: String
    public let city: String
    public let available: Bool
    enum CodingKeys: String, CodingKey {
        case id, name, city, available
        case countryCode = "country_code", countryName = "country_name"
    }
}
public struct NativeAccountDevice: Codable, Identifiable, Equatable, Sendable {
    public let id: String
    public let name: String
    public let platform: String
    public let lastSeenAt: String?
    public let current: Bool
    public let canRevoke: Bool
    enum CodingKeys: String, CodingKey {
        case id, name, platform, current
        case lastSeenAt = "last_seen_at", canRevoke = "can_revoke"
    }
}
public struct NativeAccountSnapshot: Codable, Equatable, Sendable {
    public let user: NativeAccountUser
    public let subscription: NativeAccountSubscription
    public let profiles: [NativeAccountProfile]
    public let servers: [NativeAccountServer]
    public let devices: [NativeAccountDevice]
    public let observedAt: String?
    public let requiresSessionUpgrade: Bool
    enum CodingKeys: String, CodingKey {
        case user, subscription, profiles, servers, devices
        case observedAt = "observed_at", requiresSessionUpgrade = "requires_session_upgrade"
    }
}
public struct NativeAccountLogin: Codable, Sendable {
    public let token: String
    public let user: NativeAccountUser
    public let deviceID: String
    public let expiresAt: String
    enum CodingKeys: String, CodingKey { case token, user; case deviceID = "device_id", expiresAt = "expires_at" }
}
public enum NativeLoginProvider: String, Sendable { case telegram, google }
public struct NativeAuthProviders: Decodable, Sendable {
    public struct Provider: Decodable, Sendable { public let enabled: Bool }
    public let google: Provider
}
public struct NativeTelegramRequest: Sendable {
    public let requestID: String
    let deviceCode: String
    let verifier: String
    public let verificationURL: URL
    public let userCode: String
    public let expiresAt: Date
    public let interval: Int
    public var provider: NativeLoginProvider = .telegram
}
public enum NativeTelegramPoll: Sendable {
    case pending(interval: Int)
    case approved(NativeAccountLogin)
}
public enum NativeAccountIssue: Error, Equatable, Sendable {
    case credentials, unauthenticated, forbidden, expired, rateLimited, unavailable, invalidResponse, network, storage, pendingRouterCommand
    public var message: String {
        switch self {
        case .credentials: return "Неверный email или пароль."
        case .unauthenticated: return "Сессия истекла. Войдите снова."
        case .forbidden: return "У аккаунта нет доступа к этой операции."
        case .expired: return "Запрос входа истёк. Начните вход заново."
        case .rateLimited: return "Слишком много запросов. Попробуйте немного позже."
        case .unavailable: return "Сервис временно недоступен. Повторите попытку."
        case .invalidResponse: return "Не удалось подтвердить ответ сервера."
        case .network: return "Нет связи с сервером. Проверьте интернет."
        case .storage: return "Не удалось сохранить сессию в Keychain."
        case .pendingRouterCommand: return "Сначала дождитесь подтверждения команды роутера или выйдите из текущего аккаунта."
        }
    }
}
public enum NativeAccountPKCE {
    public static func verifier() throws -> String {
        var bytes = [UInt8](repeating: 0, count: 32)
        guard SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes) == errSecSuccess else { throw NativeAccountIssue.storage }
        return base64URL(Data(bytes))
    }
    public static func challenge(_ verifier: String) throws -> String {
        guard verifier.range(of: "^[A-Za-z0-9._~-]{43,128}$", options: .regularExpression) != nil else { throw NativeAccountIssue.invalidResponse }
        return base64URL(Data(SHA256.hash(data: Data(verifier.utf8))))
    }
    private static func base64URL(_ data: Data) -> String { data.base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "") }
    public static func verificationURL(_ value: String) throws -> URL {
        guard value.utf8.count <= 2048, let parts = URLComponents(string: value),
              parts.scheme == "https", parts.host == "teavpn.cc", parts.port == nil,
              parts.user == nil, parts.password == nil, parts.query == nil, parts.fragment == nil,
              parts.percentEncodedPath == parts.path,
              parts.path.range(of: "^/api/mobile/v1/auth/telegram/open/mra_[A-Za-z0-9_-]{24}$", options: .regularExpression) != nil,
              let url = parts.url else { throw NativeAccountIssue.invalidResponse }
        return url
    }
    public static func googleVerificationURL(_ value: String, requestID: String) throws -> URL {
        guard requestID.range(of: "^mga_[A-Za-z0-9_-]{24}$", options: .regularExpression) != nil,
              value == "https://teavpn.cc/app-login/" + requestID,
              let url = URL(string: value) else { throw NativeAccountIssue.invalidResponse }
        return url
    }
}
public protocol NativeAccountAPI: Sendable {
    func providers() async throws -> NativeAuthProviders
    func startGoogle(installationID: UUID, verifier: String) async throws -> NativeTelegramRequest
    func pollGoogle(_ pending: NativeTelegramRequest) async throws -> NativeTelegramPoll
    func login(email: String, password: String, installationID: UUID) async throws -> NativeAccountLogin
    func account(token: String) async throws -> NativeAccountSnapshot
    func startTelegram(installationID: UUID, verifier: String) async throws -> NativeTelegramRequest
    func pollTelegram(_ pending: NativeTelegramRequest) async throws -> NativeTelegramPoll
}
public extension NativeAccountAPI {
    func providers() async throws -> NativeAuthProviders { .init(google: .init(enabled: false)) }
    func startGoogle(installationID: UUID, verifier: String) async throws -> NativeTelegramRequest { throw NativeAccountIssue.unavailable }
    func pollGoogle(_ pending: NativeTelegramRequest) async throws -> NativeTelegramPoll { throw NativeAccountIssue.unavailable }
}

/// An ephemeral, origin-pinned customer session. Browser handoffs never carry credentials.
public final class NativeAccountHTTPClient: NativeAccountAPI, @unchecked Sendable {
    private let session: URLSession
    private let redirectGuard: RouterRedirectGuard
    public init() {
        redirectGuard = RouterRedirectGuard()
        session = URLSession(configuration: Self.privateConfiguration(), delegate: redirectGuard, delegateQueue: nil)
    }
    static func privateConfiguration() -> URLSessionConfiguration {
        let config = URLSessionConfiguration.ephemeral
        config.urlCache = nil; config.httpCookieStorage = nil; config.httpShouldSetCookies = false
        config.requestCachePolicy = .reloadIgnoringLocalCacheData
        config.timeoutIntervalForRequest = 20; config.timeoutIntervalForResource = 30
        return config
    }
    init(session: URLSession) { self.session = session; redirectGuard = RouterRedirectGuard() }
    deinit { session.invalidateAndCancel() }
    private func request<T: Decodable>(_ path: String, token: String? = nil, body: [String: Any]? = nil) async throws -> T {
        guard path.hasPrefix("/api/mobile/v1/"), !path.contains(".."), !path.contains("?"), !path.contains("#"),
              let url = URL(string: path, relativeTo: RouterHTTPClient.origin)?.absoluteURL,
              url.scheme == "https", url.host == "teavpn.cc", url.port == nil else { throw NativeAccountIssue.invalidResponse }
        var request = URLRequest(url: url)
        request.httpMethod = body == nil ? "GET" : "POST"
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue("no-store", forHTTPHeaderField: "Cache-Control")
        if let token {
            guard token.utf8.count >= 16, token.utf8.count < 16384,
                  !token.unicodeScalars.contains(where: { CharacterSet.whitespacesAndNewlines.contains($0) || CharacterSet.controlCharacters.contains($0) }) else { throw NativeAccountIssue.unauthenticated }
            request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        }
        if let body { request.httpBody = try JSONSerialization.data(withJSONObject: body); request.setValue("application/json", forHTTPHeaderField: "Content-Type") }
        let data: Data; let response: URLResponse
        do { (data, response) = try await session.data(for: request) }
        catch is CancellationError { throw CancellationError() }
        catch let error as URLError where error.code == .cancelled { throw CancellationError() }
        catch { throw NativeAccountIssue.network }
        try Task.checkCancellation()
        guard let http = response as? HTTPURLResponse, http.url == request.url,
              data.count <= 524288 else { throw NativeAccountIssue.invalidResponse }
        switch http.statusCode {
        case 200, 202: break
        case 401: throw token == nil ? NativeAccountIssue.credentials : NativeAccountIssue.unauthenticated
        case 403: throw NativeAccountIssue.forbidden
        case 410: throw NativeAccountIssue.expired
        case 429: throw NativeAccountIssue.rateLimited
        case 500...599: throw NativeAccountIssue.unavailable
        default: throw NativeAccountIssue.invalidResponse
        }
        do { return try JSONDecoder().decode(T.self, from: data) }
        catch { throw NativeAccountIssue.invalidResponse }
    }
    private func identity(_ installationID: UUID) -> [String: Any] {
        ["platform": "ios", "device_name": "TeaVPN iOS", "installation_id": installationID.uuidString.lowercased()]
    }
    public func providers() async throws -> NativeAuthProviders { try await request("/api/mobile/v1/auth/providers") }
    public func startGoogle(installationID: UUID, verifier: String) async throws -> NativeTelegramRequest {
        struct Reply: Decodable {
            let request_id: String; let device_code: String; let verification_url: String
            let user_code: String; let expires_at: String; let interval: Int; let provider: String
        }
        var body = identity(installationID); body["code_challenge"] = try NativeAccountPKCE.challenge(verifier)
        let result: Reply = try await request("/api/mobile/v1/auth/google/start", body: body)
        guard result.provider == "google",
              result.device_code.range(of: "^mdd_[A-Za-z0-9_-]{43}$", options: .regularExpression) != nil,
              result.user_code.range(of: "^[A-F0-9]{4}-[A-F0-9]{4}$", options: .regularExpression) != nil,
              let expiry = Self.date(result.expires_at), expiry > Date(), (3...15).contains(result.interval) else { throw NativeAccountIssue.invalidResponse }
        let url = try NativeAccountPKCE.googleVerificationURL(result.verification_url, requestID: result.request_id)
        return NativeTelegramRequest(requestID: result.request_id, deviceCode: result.device_code, verifier: verifier,
            verificationURL: url, userCode: result.user_code, expiresAt: expiry, interval: result.interval, provider: .google)
    }
    public func pollGoogle(_ pending: NativeTelegramRequest) async throws -> NativeTelegramPoll {
        guard pending.provider == .google else { throw NativeAccountIssue.invalidResponse }
        _ = try NativeAccountPKCE.googleVerificationURL(pending.verificationURL.absoluteString, requestID: pending.requestID)
        return try await poll(pending, provider: .google)
    }
    private func validated(_ login: NativeAccountLogin) throws -> NativeAccountLogin {
        guard login.token.utf8.count >= 16, login.token.utf8.count < 16384,
              !login.token.unicodeScalars.contains(where: { CharacterSet.whitespacesAndNewlines.contains($0) || CharacterSet.controlCharacters.contains($0) }),
              !login.user.id.isEmpty, !login.deviceID.isEmpty,
              let expiry = Self.date(login.expiresAt), expiry > Date() else { throw NativeAccountIssue.invalidResponse }
        return login
    }
    public func login(email: String, password: String, installationID: UUID) async throws -> NativeAccountLogin {
        var body = identity(installationID); body["email"] = email; body["password"] = password
        return try validated(await request("/api/mobile/v1/auth/email", body: body))
    }
    public func account(token: String) async throws -> NativeAccountSnapshot {
        let result: NativeAccountSnapshot = try await request("/api/mobile/v1/account", token: token)
        guard ["active", "expired", "none"].contains(result.subscription.status),
              result.servers.count <= 100, result.profiles.count <= 100, result.devices.count <= 100,
              Set(result.servers.map(\.id)).count == result.servers.count,
              result.servers.allSatisfy({ $0.id == $0.countryCode && (try? RouterCountryCode.validate($0.countryCode)) != nil }) else { throw NativeAccountIssue.invalidResponse }
        return result
    }
    public func startTelegram(installationID: UUID, verifier: String) async throws -> NativeTelegramRequest {
        struct Reply: Decodable {
            let request_id: String; let device_code: String; let verification_url: String
            let user_code: String; let expires_at: String; let interval: Int
        }
        var body = identity(installationID); body["code_challenge"] = try NativeAccountPKCE.challenge(verifier)
        body["allow_registration"] = true
        let result: Reply = try await request("/api/mobile/v1/auth/telegram/start", body: body)
        guard result.request_id.range(of: "^mra_[A-Za-z0-9_-]{24}$", options: .regularExpression) != nil,
              result.device_code.range(of: "^mdd_[A-Za-z0-9_-]{43}$", options: .regularExpression) != nil,
              result.user_code.range(of: "^[A-F0-9]{4}-[A-F0-9]{4}$", options: .regularExpression) != nil,
              let expiry = Self.date(result.expires_at), expiry > Date(), (3...15).contains(result.interval) else { throw NativeAccountIssue.invalidResponse }
        let url = try NativeAccountPKCE.verificationURL(result.verification_url)
        guard url.lastPathComponent == result.request_id else { throw NativeAccountIssue.invalidResponse }
        return NativeTelegramRequest(requestID: result.request_id, deviceCode: result.device_code, verifier: verifier,
            verificationURL: url, userCode: result.user_code, expiresAt: expiry, interval: result.interval)
    }
    public func pollTelegram(_ pending: NativeTelegramRequest) async throws -> NativeTelegramPoll {
        guard pending.provider == .telegram else { throw NativeAccountIssue.invalidResponse }
        return try await poll(pending, provider: .telegram)
    }
    private func poll(_ pending: NativeTelegramRequest, provider: NativeLoginProvider) async throws -> NativeTelegramPoll {
        struct Reply: Decodable { let status: String; let interval: Int?; let token: String?; let user: NativeAccountUser?; let device_id: String?; let expires_at: String? }
        let reply: Reply = try await request("/api/mobile/v1/auth/\(provider.rawValue)/poll", body: ["request_id": pending.requestID, "device_code": pending.deviceCode, "code_verifier": pending.verifier])
        if reply.status == "pending", let interval = reply.interval, (3...15).contains(interval) { return .pending(interval: interval) }
        guard reply.status == "approved", let token = reply.token, let user = reply.user,
              let deviceID = reply.device_id, let expiry = reply.expires_at else { throw NativeAccountIssue.invalidResponse }
        return .approved(try validated(.init(token: token, user: user, deviceID: deviceID, expiresAt: expiry)))
    }
    static func date(_ value: String) -> Date? {
        let formatter = ISO8601DateFormatter(); formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return formatter.date(from: value) ?? ISO8601DateFormatter().date(from: value)
    }
}
