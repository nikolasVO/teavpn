import Foundation

public enum FormIssue: String, Equatable, Sendable { case email, password, passwordMismatch }
public enum Validation {
    public static func normalizedEmail(_ value: String) -> String {
        value.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
    }
    public static func email(_ value: String) -> Bool {
        let clean = normalizedEmail(value)
        return clean.count <= 254 && clean.range(of: #"^[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9](?:[A-Z0-9-]*[A-Z0-9])?(?:\.[A-Z0-9](?:[A-Z0-9-]*[A-Z0-9])?)+$"#, options: [.regularExpression, .caseInsensitive]) != nil
    }
    public static func form(email: String, password: String, confirmation: String? = nil) -> FormIssue? {
        guard self.email(email) else { return .email }
        guard password.count >= 8 && password.count <= 128 else { return .password }
        if let confirmation, password != confirmation { return .passwordMismatch }
        return nil
    }
    /// HTTPS only, no credentials, whitespace, control characters or opaque relative URLs.
    public static func httpsURL(_ value: String) -> URL? {
        guard value == value.trimmingCharacters(in: .whitespacesAndNewlines),
              !value.unicodeScalars.contains(where: { CharacterSet.whitespacesAndNewlines.union(.controlCharacters).contains($0) }),
              let components = URLComponents(string: value),
              components.scheme?.lowercased() == "https", let host = components.host, !host.isEmpty,
              components.user == nil, components.password == nil,
              components.port == nil || (1...65535).contains(components.port!),
              let url = components.url else { return nil }
        return url
    }
    /// Accept only a username, not a guessed or arbitrary Telegram URL.
    public static func telegramURL(username: String) -> URL? {
        var clean = username.trimmingCharacters(in: .whitespacesAndNewlines)
        if clean.hasPrefix("@") { clean.removeFirst() }
        guard clean.range(of: #"^[A-Za-z][A-Za-z0-9_]{4,31}$"#, options: .regularExpression) != nil else { return nil }
        return URL(string: "https://t.me/" + clean)
    }
}
