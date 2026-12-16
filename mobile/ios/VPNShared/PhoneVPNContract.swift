import Foundation

enum PhoneVPNError: Error, LocalizedError, Equatable {
    case invalidConfiguration, unsupportedPolicy, expired, unauthorized, service, keychain, engine, tunnel, cancelled
    var errorDescription: String? {
        switch self {
        case .invalidConfiguration: return "Некорректная конфигурация VPN. Обновите аккаунт."
        case .unsupportedPolicy: return "Этот профиль требует пока неподдерживаемой политики маршрутизации. Выберите другую страну или обратитесь в поддержку."
        case .expired: return "Срок разрешения VPN истёк. Подключитесь заново."
        case .unauthorized: return "Нет доступа к VPN. Проверьте вход и доступ аккаунта."
        case .service: return "Не удалось получить настройки VPN. Проверьте интернет и повторите попытку."
        case .keychain: return "Не удалось открыть защищённую сессию VPN. Разблокируйте iPhone и войдите заново."
        case .engine: return "VPN-движок не смог запуститься. Подключитесь заново."
        case .tunnel: return "Не удалось создать системный VPN-туннель."
        case .cancelled: return "Подключение отменено."
        }
    }
}

struct PhoneVPNLease {
    let country: String
    let config: Data
    let expiresAt: Date
    let refreshAfter: TimeInterval
    let free: Bool
    static func date(_ text: String) -> Date? {
        let parser = ISO8601DateFormatter()
        parser.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let value = parser.date(from: text) { return value }
        parser.formatOptions = [.withInternetDateTime]
        return parser.date(from: text)
    }
    static func parse(_ data: Data, country: String, now: Date = Date()) throws -> PhoneVPNLease {
        guard data.count <= 524288,
              let root = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              root["country"] as? String == country,
              let expiry = root["expires_at"] as? String, let deadline = date(expiry),
              deadline > now, deadline.timeIntervalSince(now) <= 1800,
              let config = root["config"] as? [String: Any],
              let refresh = root["refresh_after"] as? Int, (1...900).contains(refresh) else {
            throw PhoneVPNError.invalidConfiguration
        }
        return .init(country: country, config: try JSONSerialization.data(withJSONObject: config, options: [.sortedKeys]),
                     expiresAt: deadline, refreshAfter: min(Double(refresh), max(1, deadline.timeIntervalSince(now) / 2)),
                     free: root["access"] as? String == "tea_brew")
    }
}

/// Project the server's node into a locally owned runtime. Never execute server paths, listeners,
/// environment variables, direct fallbacks or an unverified split-routing policy.
enum PhoneVPNConfiguration {
    static let mtu = 1400
    static func runtime(_ source: Data, tunFD: Int32, gostLocalPort: UInt16? = nil, tlsLocalPort: UInt16? = nil) throws -> String {
        guard tunFD >= 0, !source.isEmpty, source.count <= 262144,
              let root = try JSONSerialization.jsonObject(with: source) as? [String: Any] else {
            throw PhoneVPNError.invalidConfiguration
        }
        if let metadata = root["teavpn"] as? [String: Any],
           metadata["pinned_ru"] != nil || metadata["resilience"] != nil {
            throw PhoneVPNError.unsupportedPolicy
        }
        let gost = try GostTLSProfile.parse(source)
        guard (gost == nil) == (gostLocalPort == nil), gostLocalPort != 0 else { throw PhoneVPNError.invalidConfiguration }
        guard let candidates = root["outbounds"] as? [[String: Any]], (1...3).contains(candidates.count),
              candidates.allSatisfy({ ["vless", "freedom", "blackhole"].contains($0["protocol"] as? String ?? "") }),
              candidates.filter({ $0["protocol"] as? String == "vless" }).count == 1,
              let node = candidates.first(where: { $0["protocol"] as? String == "vless" }),
              let settings = node["settings"] as? [String: Any],
              let peers = settings["vnext"] as? [[String: Any]], peers.count == 1,
              let peer = peers.first, let address = peer["address"] as? String, validHost(address),
              let port = peer["port"] as? Int, (1...65535).contains(port),
              let users = peer["users"] as? [[String: Any]], users.count == 1,
              let user = users.first, let id = user["id"] as? String, UUID(uuidString: id) != nil,
              user["encryption"] == nil || user["encryption"] as? String == "none",
              let stream = node["streamSettings"] as? [String: Any],
              let network = stream["network"] as? String, ["tcp", "xhttp"].contains(network),
              let security = stream["security"] as? String, ["tls", "reality"].contains(security) else {
            throw PhoneVPNError.invalidConfiguration
        }
        var runtimeUser: [String: Any] = ["id": id, "encryption": "none"]
        if let flow = user["flow"] as? String, !flow.isEmpty {
            guard network == "tcp", flow == "xtls-rprx-vision" else { throw PhoneVPNError.invalidConfiguration }
            runtimeUser["flow"] = flow
        }
        let key = security == "tls" ? "tlsSettings" : "realitySettings"
        guard tlsLocalPort == nil || (tlsLocalPort != 0 && gost == nil && network == "tcp" && security == "tls" && (user["flow"] as? String ?? "").isEmpty) else { throw PhoneVPNError.invalidConfiguration }
        guard let secure = stream[key] as? [String: Any],
              secure["allowInsecure"] == nil || secure["allowInsecure"] as? Bool == false,
              secure["allowInsecureIfPinnedPeerCertificate"] == nil || secure["allowInsecureIfPinnedPeerCertificate"] as? Bool == false,
              let serverName = secure["serverName"] as? String, validHost(serverName) else {
            throw PhoneVPNError.invalidConfiguration
        }
        var safeSecurity: [String: Any] = ["serverName": serverName]
        if let fingerprint = secure["fingerprint"] as? String {
            guard ["chrome", "firefox", "safari", "ios", "android", "edge", "random", "randomized"].contains(fingerprint) else { throw PhoneVPNError.invalidConfiguration }
            safeSecurity["fingerprint"] = fingerprint
        }
        if security == "reality" {
            guard let publicKey = secure["publicKey"] as? String,
                  publicKey.range(of: "^[A-Za-z0-9_-]{43}$", options: .regularExpression) != nil,
                  let shortID = secure["shortId"] as? String,
                  shortID.range(of: "^([a-fA-F0-9]{2}){0,8}$", options: .regularExpression) != nil else { throw PhoneVPNError.invalidConfiguration }
            safeSecurity["publicKey"] = publicKey; safeSecurity["shortId"] = shortID
        } else {
            let allowed: Set<String> = ["serverName", "fingerprint", "alpn", "allowInsecure", "allowInsecureIfPinnedPeerCertificate"]
            guard Set(secure.keys).isSubset(of: allowed) else { throw PhoneVPNError.invalidConfiguration }
            if let alpn = secure["alpn"] as? [String] {
                guard !alpn.isEmpty, alpn.allSatisfy({ ["h2", "http/1.1", "h3"].contains($0) }) else { throw PhoneVPNError.invalidConfiguration }
                safeSecurity["alpn"] = alpn
            }
        }
        var safeStream: [String: Any] = ["network": network, "security": security, key: safeSecurity]
        if network == "xhttp" {
            guard let http = stream["xhttpSettings"] as? [String: Any],
                  let host = http["host"] as? String, validHost(host),
                  let path = http["path"] as? String, path.hasPrefix("/"), path.utf8.count <= 2048,
                  !path.unicodeScalars.contains(where: { CharacterSet.controlCharacters.contains($0) }),
                  let mode = http["mode"] as? String, ["auto", "packet-up", "stream-up", "stream-one"].contains(mode) else { throw PhoneVPNError.invalidConfiguration }
            var safeHTTP: [String: Any] = ["host": host, "path": path, "mode": mode]
            if let extra = http["extra"] as? [String: Any] {
                let allowed: Set<String> = ["xPaddingBytes", "noGRPCHeader", "noSSEHeader", "scMaxEachPostBytes", "scMinPostsIntervalMs", "scMaxBufferedPosts", "scStreamUpServerSecs", "xmux"]
                guard Set(extra.keys).isSubset(of: allowed), isScalarTree(extra, depth: 0) else { throw PhoneVPNError.invalidConfiguration }
                if let xmux = extra["xmux"] as? [String: Any], !Set(xmux.keys).isSubset(of: ["maxConcurrency", "maxConnections", "cMaxReuseTimes", "hMaxRequestTimes", "hMaxReusableSecs", "hKeepAlivePeriod"]) { throw PhoneVPNError.invalidConfiguration }
                safeHTTP["extra"] = extra
            }
            safeStream["xhttpSettings"] = safeHTTP
        }
        if tlsLocalPort != nil { safeStream = ["network": "tcp", "security": "none"] }
        var outbound: [String: Any] = ["tag": "tea-proxy", "protocol": "vless",
            "settings": ["vnext": [["address": gost == nil && tlsLocalPort == nil ? address : "127.0.0.1",
                                    "port": tlsLocalPort.map(Int.init) ?? gostLocalPort.map(Int.init) ?? port, "users": [runtimeUser]]]], "streamSettings": safeStream]
        if tlsLocalPort != nil {
            outbound["mux"] = ["enabled": true, "concurrency": 8, "xudpConcurrency": 8, "xudpProxyUDP443": "allow"]
        }
        let runtime: [String: Any] = ["log": ["loglevel": "none", "access": "none", "error": "none"],
            "env": ["xray.tun.fd": String(tunFD)],
            "inbounds": [["tag": "tea-tun", "protocol": "tun", "settings": ["name": "teavpn", "mtu": mtu]]],
            "outbounds": [outbound], "routing": ["domainStrategy": "AsIs", "rules": []]]
        return String(decoding: try JSONSerialization.data(withJSONObject: runtime, options: [.sortedKeys]), as: UTF8.self)
    }
    static func validHost(_ text: String) -> Bool {
        !text.isEmpty && text.utf8.count <= 253 && text.unicodeScalars.allSatisfy {
            CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-:").contains($0)
        } && !text.hasPrefix(".") && !text.contains("..")
    }
    private static func isScalarTree(_ value: Any, depth: Int) -> Bool {
        guard depth <= 3 else { return false }
        if let dict = value as? [String: Any] { return dict.values.allSatisfy { isScalarTree($0, depth: depth + 1) } }
        if let text = value as? String { return text.utf8.count <= 128 && !text.contains("/") }
        return value is NSNumber
    }
}

final class PhoneVPNLeaseClient: NSObject, URLSessionTaskDelegate {
    private let configuration: URLSessionConfiguration
    init(configuration: URLSessionConfiguration = .ephemeral) {
        self.configuration = configuration.copy() as! URLSessionConfiguration
        super.init()
    }
    private lazy var session: URLSession = {
        let config = configuration
        config.urlCache = nil; config.httpCookieStorage = nil; config.httpShouldSetCookies = false
        config.timeoutIntervalForRequest = 15; config.timeoutIntervalForResource = 20
        return URLSession(configuration: config, delegate: self, delegateQueue: nil)
    }()
    func close() { session.invalidateAndCancel() }
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) { completionHandler(nil) }
    func lease(token: String, country: String, free: Bool = false) async throws -> PhoneVPNLease {
        guard token.utf8.count >= 16, token.utf8.count < 16384,
              !token.unicodeScalars.contains(where: { CharacterSet.whitespacesAndNewlines.contains($0) || CharacterSet.controlCharacters.contains($0) }),
              country.range(of: "^[A-Z]{2}$", options: .regularExpression) != nil else { throw PhoneVPNError.unauthorized }
        guard !free || country == "KG" else { throw PhoneVPNError.unsupportedPolicy }
        let url = URL(string: free ? "https://teavpn.cc/api/tea-brew/v1/vpn/config" : "https://teavpn.cc/api/mobile/v1/vpn/config")!
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue("no-store", forHTTPHeaderField: "Cache-Control")
        // Do not advertise Android-only strict/resilience implementations.
        request.httpBody = try JSONSerialization.data(withJSONObject: ["country": country, "client_version": 1,
            "capabilities": GostTLSBridge.available ? ["gost-tls-v1", "gost-tls-443-v1"] : []])
        var (data, response) = try await session.data(for: request)
        if free {
            for _ in 0..<7 {
                guard (response as? HTTPURLResponse)?.statusCode == 202 else { break }
                try await Task.sleep(nanoseconds: 2_000_000_000)
                (data, response) = try await session.data(for: request)
            }
        }
        try Task.checkCancellation()
        guard let http = response as? HTTPURLResponse, http.url == url else { throw PhoneVPNError.service }
        if [401, 403].contains(http.statusCode) { throw PhoneVPNError.unauthorized }
        if http.statusCode == 426 { throw PhoneVPNError.unsupportedPolicy }
        guard http.statusCode == 200 else { throw PhoneVPNError.service }
        return try PhoneVPNLease.parse(data, country: country)
    }
    func stopFree(token: String) async {
        var request = URLRequest(url:URL(string:"https://teavpn.cc/api/tea-brew/v1/vpn/disconnect")!)
        request.httpMethod="POST"; request.timeoutInterval=3
        request.setValue("Bearer "+token,forHTTPHeaderField:"Authorization")
        request.setValue("application/json",forHTTPHeaderField:"Content-Type")
        request.httpBody=Data("{}".utf8)
        _ = try? await session.data(for:request)
    }
}
