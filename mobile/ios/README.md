# TEA VPN — native iOS app

SwiftUI iPhone/iPad project with a real **Router** section and the existing local phone-VPN demo.

**Start here: [README_RU.md](README_RU.md).** Open `TeaVPN.xcodeproj`, choose **TeaVPN Demo**,
select an iPhone simulator and Run. No external Swift packages, CocoaPods or XcodeGen are required.

From Welcome choose **Manage my router**, or use the fifth **Router** tab in the demo.
Sign in with the real TeaVPN email/password of the account linked to your router.
The section uses `https://vpntea.store` to list actual routers, remotely enable/disable their VPN,
and add/remove direct-connection domain exclusions. Domains include their subdomains.
It controls the router even while the phone uses cellular data; it does not start a phone VPN.
Tokens and unresolved command keys/receipts use device-only Keychain storage. Passwords are never saved.

The home-screen phone VPN, social login and subscription screens remain an explicit local demo.
A signed IPA is not included and nothing has been submitted to TestFlight/App Store.

On macOS with Command Line Tools, run `bash Scripts/test-router-offline.sh`,
`bash Scripts/test-core-offline.sh` and `bash Scripts/test-model-offline.sh`.
`swift test` additionally needs the XCTest SDK shipped with full Xcode; native compilation,
screenshot verification and XCUITest need Xcode/iOS SDK and remain separate checks.
