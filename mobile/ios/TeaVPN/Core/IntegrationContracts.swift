import Foundation

public enum IdentityProvider: String, CaseIterable, Sendable { case apple, google, telegram, email }
public enum IntegrationResult: Equatable, Sendable { case notConfigured }

/// No token or successful login can be produced by the shipped placeholder.
public protocol AuthenticationGateway: Sendable {
    func signIn(using provider: IdentityProvider) async -> IntegrationResult
    func requestPasswordReset(email: String) async -> IntegrationResult
}
public struct NotConfiguredAuthentication: AuthenticationGateway {
    public init() {}
    public func signIn(using provider: IdentityProvider) async -> IntegrationResult { .notConfigured }
    public func requestPasswordReset(email: String) async -> IntegrationResult { .notConfigured }
}

public enum DistributionChannel: String, Sendable { case development, storePreview, appStore }
public struct IntegrationConfiguration: Sendable {
    public let websiteURL: String
    public let apiBaseURL: String
    public let checkoutURL: String
    public let supportUsername: String
    public let privacyURL: String
    public let termsURL: String
    public let channel: DistributionChannel
    public let allowDevelopmentWebsiteLink: Bool
    public let demoMode = true
    public init(websiteURL: String = "https://vpn-vip-hub.emergent.host",
                apiBaseURL: String = "", checkoutURL: String = "", supportUsername: String = "",
                privacyURL: String = "", termsURL: String = "", channel: DistributionChannel = .development,
                allowDevelopmentWebsiteLink: Bool = true) {
        self.websiteURL = websiteURL; self.apiBaseURL = apiBaseURL; self.checkoutURL = checkoutURL
        self.supportUsername = supportUsername; self.privacyURL = privacyURL; self.termsURL = termsURL
        self.channel = channel; self.allowDevelopmentWebsiteLink = allowDevelopmentWebsiteLink
    }
    /// Fail closed: an App Store build cannot expose a purchase CTA through a config toggle.
    public var purchaseURL: URL? {
        guard channel == .development, allowDevelopmentWebsiteLink else { return nil }
        return Validation.httpsURL(checkoutURL.isEmpty ? websiteURL : checkoutURL)
    }
    public var supportURL: URL? { Validation.telegramURL(username: supportUsername) }
}
