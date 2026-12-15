import Foundation
import Security

public struct BrewTask: Decodable, Identifiable, Sendable {
    public let id, title, metric: String
    public let target, points, progress: Int
    public let completed: Bool
}
public struct BrewReward: Decodable, Sendable {
    public let days, seconds: Int
    public let points: Int?
    public let cup: String?
}
public struct BrewState: Decodable, Sendable {
    public struct Referrals:Decodable,Sendable { public let awarded,seasonLimit,points,activeDaysRequired:Int }
    public let owner: String
    public let guest: Bool
    public let serverTime, day, resetAt: String
    public let balanceSeconds, balanceLimitSeconds, dailyTaps, dailyTapLimit, secondsPerTap, tapsPerSecond: Int
    public let teaStrength: Double
    public let streak, bestStreak, points: Int
    public let nickname, selectedCup: String
    public let cups: [String]
    public let badges: [String]?
    public let enabled, freeConnectionsEnabled, haptics, marketingNotifications, leagueEnabled: Bool
    public let speedMbps, dailyTrafficBytes, dailyTrafficLimitBytes: Int64
    public let tasks: [BrewTask]
    public let nextReward: BrewReward?
    public let referrals:Referrals
    public static func duration(_ seconds: Int) -> String {
        let value = max(0, seconds)
        return String(format: "%02d ч %02d мин %02d сек", value / 3600, value / 60 % 60, value % 60)
    }
}
public struct BrewDay: Decodable, Identifiable, Sendable {
    public let day: String
    public let taps, earnedSeconds, vpnSeconds: Int
    public let active, complete: Bool
    public let tasks: [String]
    public let teaStrength:Double?
    public let points:Int?
    public let rewarded:Bool?
    public var id: String { day }
}
public struct BrewLedgerEntry: Decodable, Identifiable, Sendable {
    public let kind, createdAt: String
    public let seconds: Int
    public let day:String?
    public var id: String { createdAt + kind }
}
public struct BrewCalendar: Decodable, Sendable {
    public let month: String
    public let days: [BrewDay]
    public let completedCups: Int
    public let rewards: [BrewLedgerEntry]
    public let streakRewards: [BrewReward]
}
public struct BrewPrize: Decodable, Sendable {
    public let place, months: Int
    public let title, product: String
}
public struct BrewLeader: Decodable, Identifiable, Sendable {
    public let place, points: Int
    public let nickname, participant: String
    public var id: String { participant }
}
public struct BrewLeagueHistory: Decodable, Identifiable, Sendable {
    public let season: String
    public let confirmed: Bool
    public let winners: [BrewLeader]
    public var id: String { season }
}
public struct BrewLeague: Decodable, Sendable {
    public let enabled: Bool
    public let message, season, endsAt, officialRules, appleDisclaimer: String?
    public let leaderboard: [BrewLeader]
    public let position, points, pointsToPrize: Int?
    public let prizes: [BrewPrize]?
    public let history: [BrewLeagueHistory]?
}
public struct BrewNotification: Decodable, Identifiable, Sendable {
    public let title, createdAt: String
    public var id: String { createdAt + title }
}
public struct BrewPrizeClaim: Decodable, Identifiable, Sendable {
    public let _id, season, status: String
    public let place: Int
    public let prize: BrewPrize
    public var id: String { _id }
}
public struct BrewItems<Item: Decodable>: Decodable { public let items: [Item] }
public struct BrewTapSession: Codable, Sendable {
    public let sessionId, serverTime, expiresAt: String
}
public struct BrewTap: Codable, Sendable {
    public let id: String
    public let offsetMs: Int
}
public struct BrewBatch: Codable, Sendable {
    public let sessionId, batchId: String
    public let events: [BrewTap]
}
public struct BrewTapReply: Decodable, Sendable {
    public let accepted, creditedSeconds: Int
    public let state: BrewState
}
public struct BrewGuestReply: Decodable, Sendable { public let token, owner, expiresAt: String }
public struct BrewProviders: Decodable, Sendable {
    public struct Provider: Decodable, Sendable { public let enabled: Bool }
    public let apple, emailOtp, telegram: Provider
}
public struct BrewAuthChallenge: Decodable, Sendable {
    public let requestId, expiresAt: String
    public let nonce: String?
}

public enum BrewIssue: Error, LocalizedError {
    case server(Int, String), network, networkCode(Int), networkDetails(Int, [String]), invalidResponse, storage

    /// Keep diagnostic output to numeric codes and known error domains only.
    /// NSError.userInfo may also contain URLs, credentials or certificate details.
    static func networkError(_ error: NSError) -> BrewIssue {
        let allowed = Set(["NSURLErrorDomain", "kCFErrorDomainCFNetwork", "NSOSStatusErrorDomain", "NSPOSIXErrorDomain"])
        var seen: Set<ObjectIdentifier> = [ObjectIdentifier(error)]
        var current = error
        var details: [String] = []
        for _ in 0..<4 {
            guard let next = current.userInfo[NSUnderlyingErrorKey] as? NSError,
                  seen.insert(ObjectIdentifier(next)).inserted else { break }
            let domain = allowed.contains(next.domain) ? next.domain : "other"
            details.append("\(domain): \(next.code)")
            current = next
        }
        return details.isEmpty ? .networkCode(error.code) : .networkDetails(error.code, details)
    }

    public var errorDescription: String? {
        switch self {
        case .server(_, let message): return message
        case .network: return "Не удалось связаться с TeaVPN. Проверьте подключение и повторите попытку."
        case .networkDetails(let code, let details):
            return (BrewIssue.networkCode(code).errorDescription ?? "") + " Причина: " + details.joined(separator: " → ") + "."
        case .networkCode(let code):
            let message: String
            switch URLError.Code(rawValue: code) {
            case .notConnectedToInternet, .dataNotAllowed, .internationalRoamingOff, .callIsActive:
                message = "Нет доступа к интернету или соединение ограничено. Проверьте сеть."
            case .cannotFindHost, .dnsLookupFailed, .cannotConnectToHost, .networkConnectionLost:
                message = "Не удалось связаться с сервером TeaVPN. Проверьте сеть и DNS."
            case .secureConnectionFailed, .serverCertificateHasBadDate, .serverCertificateUntrusted,
                 .serverCertificateHasUnknownRoot, .serverCertificateNotYetValid,
                 .clientCertificateRejected, .clientCertificateRequired, .appTransportSecurityRequiresSecureConnection:
                message = "Не удалось установить защищённое соединение с TeaVPN. Проверьте дату и время и настройки сети."
            case .timedOut:
                message = "Сервер TeaVPN не ответил вовремя. Проверьте сеть и повторите попытку."
            default:
                message = "Не удалось связаться с TeaVPN. Проверьте сеть и повторите попытку."
            }
            return message + " Код: \(code)."
        case .invalidResponse: return "Не удалось подтвердить ответ TeaVPN."
        case .storage: return "Не удалось сохранить гостевую сессию в Связке ключей."
        }
    }
}

public struct BrewDeletionReply: Decodable, Sendable {
    public let deleted: Bool
    public let requestId: String?
    public let completionDeadline: String?
    public let status: String?
}

public protocol BrewAPI: Sendable {
    func guest(installation: UUID, secret: String) async throws -> BrewGuestReply
    func state(token: String) async throws -> BrewState
    func beginTaps(token: String) async throws -> BrewTapSession
    func taps(token: String, batch: BrewBatch) async throws -> BrewTapReply
    func merge(token: String, guest: String) async throws
    func deleteAccount(token: String) async throws -> BrewDeletionReply
}

public final class BrewHTTPClient: BrewAPI, @unchecked Sendable {
    public static let shared = BrewHTTPClient()
    private let session: URLSession
    private let redirectGuard: RouterRedirectGuard
    public convenience init() { self.init(configuration: .ephemeral) }
    init(configuration: URLSessionConfiguration) {
        let config = configuration.copy() as! URLSessionConfiguration
        config.urlCache = nil; config.httpCookieStorage = nil; config.httpShouldSetCookies = false
        config.timeoutIntervalForRequest = 15; config.timeoutIntervalForResource = 20
        redirectGuard = RouterRedirectGuard()
        session = URLSession(configuration: config, delegate: redirectGuard, delegateQueue: nil)
    }
    deinit { session.invalidateAndCancel() }
    private func transport(_ request: URLRequest) async throws -> (Data, URLResponse) {
        for attempt in 0..<3 {
            try Task.checkCancellation()
            do { return try await session.data(for: request) }
            catch {
                try Task.checkCancellation()
                let failure = error as NSError
                // Retry a failed TLS handshake before any HTTP request is sent.
                // Certificate rejection and HTTP/application errors are not retried.
                guard attempt < 2, failure.domain == NSURLErrorDomain,
                      failure.code == URLError.secureConnectionFailed.rawValue else { throw error }
                try await Task.sleep(nanoseconds: UInt64(attempt + 1) * 250_000_000)
            }
        }
        throw BrewIssue.network
    }
    public func request<T: Decodable>(_ path: String, token: String? = nil, method: String = "GET",
        body: [String: Any]? = nil, headers: [String: String] = [:], snakeKeys: Bool = true) async throws -> T {
        guard path.hasPrefix("/"), !path.contains(".."), !path.contains("://"),
              let url = URL(string: "https://teavpn.cc/api/tea-brew/v1" + path), url.host == "teavpn.cc" else { throw BrewIssue.invalidResponse }
        var request = URLRequest(url: url)
        request.httpMethod = method
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue("no-store", forHTTPHeaderField: "Cache-Control")
        if let token {
            guard token.utf8.count >= 16, token.utf8.count < 16384, !token.contains(where: { $0.isWhitespace || $0.isNewline }) else { throw BrewIssue.invalidResponse }
            request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        }
        for (key, value) in headers { request.setValue(value, forHTTPHeaderField: key) }
        if let body {
            request.httpBody = try JSONSerialization.data(withJSONObject: body)
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        let data: Data; let response: URLResponse
        do { (data, response) = try await transport(request) }
        catch is CancellationError { throw CancellationError() }
        catch let error as URLError where error.code == .cancelled { throw CancellationError() }
        catch let error as URLError { throw BrewIssue.networkError(error as NSError) }
        catch {
            // Foundation can surface URLSession failures as NSError instead of URLError.
            let failure = error as NSError
            guard failure.domain == NSURLErrorDomain else { throw BrewIssue.network }
            if failure.code == URLError.cancelled.rawValue { throw CancellationError() }
            throw BrewIssue.networkError(failure)
        }
        try Task.checkCancellation()
        guard let http = response as? HTTPURLResponse, http.url == url, data.count <= 2 * 1024 * 1024 else { throw BrewIssue.invalidResponse }
        guard http.statusCode == 200 else {
            let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
            let message = object?["detail"] as? String ?? "Действие не выполнено. Повторите позже."
            throw BrewIssue.server(http.statusCode, String(message.prefix(500)))
        }
        let decoder = JSONDecoder()
        if snakeKeys { decoder.keyDecodingStrategy = .convertFromSnakeCase }
        do { return try decoder.decode(T.self, from: data) } catch { throw BrewIssue.invalidResponse }
    }
    public static func device(_ installation: UUID) -> [String: Any] {
        ["platform": "ios", "device_name": "TeaVPN iPhone / iPad", "installation_id": installation.uuidString.lowercased()]
    }
    public func guest(installation: UUID, secret: String) async throws -> BrewGuestReply {
        var body = Self.device(installation); body["secret"] = secret
        return try await request("/auth/guest", method: "POST", body: body)
    }
    public func state(token: String) async throws -> BrewState { try await request("/state", token: token) }
    public func beginTaps(token: String) async throws -> BrewTapSession { try await request("/tap-sessions", token: token, method: "POST") }
    public func taps(token: String, batch: BrewBatch) async throws -> BrewTapReply {
        try await request("/taps", token: token, method: "POST", body: ["session_id": batch.sessionId, "batch_id": batch.batchId,
            "events": batch.events.map { ["id": $0.id, "offset_ms": $0.offsetMs] as [String: Any] }])
    }
    public func deleteAccount(token: String) async throws -> BrewDeletionReply {
        let reply: BrewDeletionReply = try await request("/auth/account", token: token, method: "DELETE", body: ["confirmation": "DELETE"])
        guard reply.deleted else { throw BrewIssue.invalidResponse }
        return reply
    }
    private struct Saved: Decodable { let merged: Bool }
    public func merge(token: String, guest: String) async throws {
        let result: Saved = try await request("/auth/merge", token: token, method: "POST", body: [:], headers: ["X-Tea-Guest": guest])
        guard result.merged else { throw BrewIssue.invalidResponse }
    }
}

struct BrewLocalIdentity: Codable {
    let installation: UUID
    let secret: String
    var token: String?
    var pending: BrewBatch?
    var deleted: Bool?
}
protocol BrewIdentityStore {
    func load() throws -> BrewLocalIdentity?
    func save(_ value: BrewLocalIdentity) throws
    func clear() throws
}
struct BrewKeychainStore: BrewIdentityStore {
    var namespace = "app.teavpn.brew.guest"
    private var query: [String: Any] {
        var value:[String:Any] = [kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: namespace, kSecAttrAccount as String: "current", kSecAttrSynchronizable as String: false]
        if let shared=Bundle.main.object(forInfoDictionaryKey:"VPNKeychainGroup") as? String,shared.hasSuffix(".shared") {
            value[kSecAttrAccessGroup as String]=String(shared.dropLast(7))
        }
        return value
    }
    func load() throws -> BrewLocalIdentity? {
        var query = query; query[kSecReturnData as String] = true; query[kSecMatchLimit as String] = kSecMatchLimitOne
        var value: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &value)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess, let data = value as? Data else { throw BrewIssue.storage }
        return try JSONDecoder().decode(BrewLocalIdentity.self, from: data)
    }
    func save(_ value: BrewLocalIdentity) throws {
        let attributes: [String: Any] = [kSecValueData as String: try JSONEncoder().encode(value),
            kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly]
        let result = SecItemUpdate(query as CFDictionary, attributes as CFDictionary)
        if result == errSecItemNotFound {
            guard SecItemAdd(query.merging(attributes) { _, value in value } as CFDictionary, nil) == errSecSuccess else { throw BrewIssue.storage }
        } else if result != errSecSuccess { throw BrewIssue.storage }
    }
    func clear() throws {
        let result = SecItemDelete(query as CFDictionary)
        guard result == errSecSuccess || result == errSecItemNotFound else { throw BrewIssue.storage }
    }
}
