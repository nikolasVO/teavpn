import Foundation

public struct AccountRouter: Codable, Identifiable, Equatable, Sendable {
    public let id: String
    public let name: String
    public let model: String
    public let online: Bool
    public let managementAvailable: Bool
    public let enabled: Bool
    public let connected: Bool
    public let country: String?
    public let bypassDomains: [String]
    public let observedAt: String?
    public let countries: [RouterCountry]
    public let canSetCountry: Bool?
    public let networks: RouterNetworks?
    public let canSetLanVpn: Bool?
    enum CodingKeys: String, CodingKey {
        case id, name, model, online, enabled, connected, country, countries
        case managementAvailable = "management_available", bypassDomains = "bypass_domains", observedAt = "observed_at"
        case canSetCountry = "can_set_country"
        case networks, canSetLanVpn = "can_set_lan_vpn"
    }
    public init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        id = try values.decode(String.self, forKey: .id)
        name = try values.decode(String.self, forKey: .name)
        model = try values.decode(String.self, forKey: .model)
        online = try values.decode(Bool.self, forKey: .online)
        managementAvailable = try values.decode(Bool.self, forKey: .managementAvailable)
        enabled = try values.decode(Bool.self, forKey: .enabled)
        connected = try values.decode(Bool.self, forKey: .connected)
        country = try values.decodeIfPresent(String.self, forKey: .country)
        bypassDomains = try values.decode([String].self, forKey: .bypassDomains)
        observedAt = try values.decodeIfPresent(String.self, forKey: .observedAt)
        countries = try values.decodeIfPresent([RouterCountry].self, forKey: .countries) ?? []
        canSetCountry = try values.decodeIfPresent(Bool.self, forKey: .canSetCountry)
        networks = try values.decodeIfPresent(RouterNetworks.self, forKey: .networks)
        canSetLanVpn = try values.decodeIfPresent(Bool.self, forKey: .canSetLanVpn)
    }
    public var canControl: Bool { online && managementAvailable && observedAt != nil }
}
public struct RouterNetworks: Codable, Equatable, Sendable {
    public let splitConfigured: Bool
    public let ssid2g: String
    public let ssid5g: String
    public let ssidVpn: String
    public let lanVpn: Bool?
    enum CodingKeys: String, CodingKey {
        case splitConfigured = "split_configured", ssid2g = "ssid_2g", ssid5g = "ssid_5g", ssidVpn = "ssid_vpn", lanVpn = "lan_vpn"
    }
}
public struct RouterCountry: Codable, Equatable, Sendable { public let id: String; public let name: String }
public struct RouterCommand: Codable, Equatable, Identifiable, Sendable {
    public let id: String
    public let action: String
    public let status: String
    public let createdAt: String
    public let finishedAt: String?
    public let errorCode: String?
    enum CodingKeys: String, CodingKey {
        case id, action, status
        case createdAt = "created_at", finishedAt = "finished_at", errorCode = "error_code"
    }
    public var state: RouterCommandState { RouterCommandState(status: status) }
}
public enum RouterCommandState: Equatable, Sendable {
    case pending, succeeded, failed, unknown
    public init(status: String) {
        switch status {
        case "queued", "leased", "claimed", "running", "awaiting_reconnect": self = .pending
        case "succeeded": self = .succeeded
        case "failed", "expired", "cancelled": self = .failed
        default: self = .unknown
        }
    }
}
public enum RouterAction: String, Codable, Sendable { case vpnEnable = "vpn_enable", vpnDisable = "vpn_disable", bypassAdd = "bypass_add", bypassRemove = "bypass_remove", setCountry = "set_country", lanVpnEnable = "lan_vpn_enable", lanVpnDisable = "lan_vpn_disable" }
public struct RouterLogin: Codable, Sendable {
    public let token: String
    public let user: User
    public struct User: Codable, Sendable { public let id: String; public let email: String }
}
public struct RouterPendingCommand: Codable, Equatable, Sendable {
    public let routerID: String
    public let action: RouterAction
    public let domain: String?
    public let country: String?
    public let key: UUID
    public var commandID: String?
}
public struct RouterCredential: Codable, Equatable, Sendable {
    public let token: String
    public let email: String
    public var pending: RouterPendingCommand? = nil
    public var appleUserID: String? = nil
}
public enum RouterIssue: Error, Equatable, Sendable {
    case invalidDomain, invalidCountry, invalidCredentials, unauthenticated, forbidden, offline, conflict, notFound, rateLimited, unavailable, invalidResponse, network, storage, uncertain
}

public enum RouterCountryCode {
    /// Keep the exact server identifier; phone/demo country selections are unrelated.
    public static func validate(_ value: String) throws -> String {
        guard value.utf8.count == 2, value.unicodeScalars.allSatisfy({ (65...90).contains($0.value) }) else { throw RouterIssue.invalidCountry }
        return value
    }
}

/// A domain exclusion applies to the host and its subdomains, never to a URL path.
public enum RouterDomain {
    public static func normalize(_ input: String) throws -> String {
        var raw = input.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        while raw.hasSuffix(".") { raw.removeLast() }
        guard !raw.isEmpty, raw.utf8.count <= 1024,
              !raw.contains(where: { "/:@?#*\\%".contains($0) }),
              !raw.unicodeScalars.contains(where: { scalar in
                  CharacterSet.whitespacesAndNewlines.contains(scalar) || CharacterSet.controlCharacters.contains(scalar) || scalar.properties.generalCategory == .format
              }),
              let url = URL(string: "https://" + raw), url.scheme == "https",
              url.user == nil, url.password == nil, url.port == nil, url.path.isEmpty,
              url.query == nil, url.fragment == nil, let host = url.host else { throw RouterIssue.invalidDomain }
        let text = host.lowercased()
        guard text.count <= 253, text.unicodeScalars.allSatisfy({ $0.isASCII }), text.contains(".") else { throw RouterIssue.invalidDomain }
        let labels = text.split(separator: ".", omittingEmptySubsequences: false)
        guard labels.count >= 2, labels.allSatisfy({ label in
            (1...63).contains(label.count) && label.first != "-" && label.last != "-" &&
            label.allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "-") })
        }), !labels.last!.allSatisfy({ $0.isNumber }) else { throw RouterIssue.invalidDomain }
        return text
    }
}

public protocol RouterAPI: Sendable {
    func login(email: String, password: String) async throws -> RouterLogin
    func list(token: String) async throws -> [AccountRouter]
    func router(id: String, token: String) async throws -> AccountRouter
    func command(routerID: String, action: RouterAction, domain: String?, country: String?, key: UUID, token: String) async throws -> RouterCommand
    func command(routerID: String, id: String, token: String) async throws -> RouterCommand
}

/// Reject every redirect, including same-origin redirects: credentials only reach the exact API request URL.
final class RouterRedirectGuard: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) { completionHandler(nil) }
}
public final class RouterHTTPClient: RouterAPI, @unchecked Sendable {
    public static let origin = URL(string: "https://teavpn.cc")!
    private let session: URLSession
    private let guardDelegate: RouterRedirectGuard
    public init() {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.urlCache = nil
        configuration.httpCookieStorage = nil
        configuration.httpShouldSetCookies = false
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        configuration.timeoutIntervalForRequest = 20
        configuration.timeoutIntervalForResource = 30
        guardDelegate = RouterRedirectGuard()
        session = URLSession(configuration: configuration, delegate: guardDelegate, delegateQueue: nil)
    }
    /// Internal transport injection is for offline protocol tests; production always uses the guarded session above.
    init(session: URLSession) { self.session = session; guardDelegate = RouterRedirectGuard() }
    deinit { session.invalidateAndCancel() }
    static func safeID(_ value: String) throws -> String {
        guard value.range(of: "^[A-Za-z0-9_-]{1,128}$", options: .regularExpression) != nil else { throw RouterIssue.invalidResponse }
        return value
    }
    private func request<T: Decodable>(_ path: String, token: String? = nil, body: Data? = nil) async throws -> T {
        guard path.hasPrefix("/api/"), !path.contains(".."),
              let url = URL(string: path, relativeTo: Self.origin)?.absoluteURL,
              url.scheme == "https", url.host == Self.origin.host, url.port == nil, url.user == nil, url.password == nil else { throw RouterIssue.invalidResponse }
        var request = URLRequest(url: url)
        request.httpMethod = body == nil ? "GET" : "POST"
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue("no-store", forHTTPHeaderField: "Cache-Control")
        if let token {
            guard !token.isEmpty, token.count < 16384, !token.contains(where: { $0.isWhitespace || $0.isNewline }) else { throw RouterIssue.unauthenticated }
            request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        }
        if let body { request.httpBody = body; request.setValue("application/json", forHTTPHeaderField: "Content-Type") }
        let data: Data; let response: URLResponse
        do { (data, response) = try await session.data(for: request) }
        catch is CancellationError { throw CancellationError() }
        catch let error as URLError where error.code == .cancelled { throw CancellationError() }
        catch { throw RouterIssue.network }
        try Task.checkCancellation()
        guard let http = response as? HTTPURLResponse, http.url?.host == Self.origin.host,
              http.url?.scheme == "https", data.count <= 524288 else { throw RouterIssue.invalidResponse }
        switch http.statusCode {
        case 200, 202: break
        case 401: throw token == nil ? RouterIssue.invalidCredentials : RouterIssue.unauthenticated
        case 403: throw RouterIssue.forbidden
        case 404: throw RouterIssue.notFound
        case 409: throw RouterIssue.conflict
        case 422: throw RouterIssue.invalidDomain
        case 429: throw RouterIssue.rateLimited
        case 500...599: throw RouterIssue.unavailable
        default: throw RouterIssue.invalidResponse
        }
        do { return try JSONDecoder().decode(T.self, from: data) }
        catch { throw RouterIssue.invalidResponse }
    }
    public func login(email: String, password: String) async throws -> RouterLogin {
        let result: RouterLogin = try await request("/api/auth/login-email", body: JSONEncoder().encode(["email": email, "password": password]))
        guard !result.token.isEmpty, result.token.count < 16384, !result.token.contains(where: { $0.isWhitespace || $0.isNewline }), Validation.email(result.user.email) else { throw RouterIssue.invalidResponse }
        return result
    }
    public func list(token: String) async throws -> [AccountRouter] {
        struct Envelope: Decodable { let routers: [AccountRouter] }
        let result: Envelope = try await request("/api/router/v1/account/routers", token: token)
        return result.routers
    }
    public func router(id: String, token: String) async throws -> AccountRouter {
        struct Envelope: Decodable { let router: AccountRouter }
        let result: Envelope = try await request("/api/router/v1/account/routers/" + Self.safeID(id), token: token)
        guard result.router.id == id else { throw RouterIssue.invalidResponse }
        return result.router
    }
    public func command(routerID: String, action: RouterAction, domain: String?, country: String? = nil, key: UUID, token: String) async throws -> RouterCommand {
        struct Body: Encodable { let action: String; let parameters: [String: String]; let idempotency_key: String }
        struct Envelope: Decodable { let command: RouterCommand }
        let parameters: [String: String]
        if action == .setCountry {
            guard domain == nil, let country else { throw RouterIssue.invalidCountry }
            parameters = ["country": try RouterCountryCode.validate(country)]
        } else {
            guard country == nil else { throw RouterIssue.invalidCountry }
            parameters = try domain.map { ["domain": try RouterDomain.normalize($0)] } ?? [:]
        }
        let result: Envelope
        do {
            result = try await request("/api/router/v1/account/routers/" + Self.safeID(routerID) + "/commands", token: token,
                body: JSONEncoder().encode(Body(action: action.rawValue, parameters: parameters, idempotency_key: key.uuidString)))
        } catch RouterIssue.invalidDomain where action == .setCountry { throw RouterIssue.invalidCountry }
        guard result.command.action == action.rawValue else { throw RouterIssue.invalidResponse }
        return result.command
    }
    public func command(routerID: String, id: String, token: String) async throws -> RouterCommand {
        struct Envelope: Decodable { let command: RouterCommand }
        let result: Envelope = try await request("/api/router/v1/account/routers/" + Self.safeID(routerID) + "/commands/" + Self.safeID(id), token: token)
        guard result.command.id == id else { throw RouterIssue.invalidResponse }
        return result.command
    }
}
