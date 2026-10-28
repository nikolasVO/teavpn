import Foundation

enum AppConfiguration {
    static let current: IntegrationConfiguration = {
        let values = Bundle.main.object(forInfoDictionaryKey: "TEAConfiguration") as? [String: Any] ?? [:]
        func text(_ key: String) -> String { values[key] as? String ?? "" }
        #if APP_STORE_PREVIEW
        let channel: DistributionChannel = .storePreview
        #elseif DEBUG
        let channel: DistributionChannel = .development
        #else
        let channel: DistributionChannel = .appStore
        #endif
        return .init(websiteURL: text("WebsiteURL"), apiBaseURL: text("APIBaseURL"),
                     checkoutURL: text("CheckoutURL"), supportUsername: text("SupportUsername"),
                     privacyURL: text("PrivacyURL"), termsURL: text("TermsURL"), channel: channel,
                     allowDevelopmentWebsiteLink: values["AllowDevelopmentWebsiteLink"] as? Bool ?? false)
    }()
}
