# TEA VPN — native iOS demo

SwiftUI iPhone/iPad project based on the existing TEA VPN Figma design and Android demo.

**Start here: [README_RU.md](README_RU.md).**

Open `TeaVPN.xcodeproj`, choose **TeaVPN Demo**, select an iPhone simulator and Run.
No external Swift packages, CocoaPods or XcodeGen are required.

This is a local UI demo, not a working VPN. Authentication, subscription verification,
notifications, support address and the VPN engine are intentionally unconfigured.
The UI explicitly states that traffic is not protected. A signed IPA is not included.

`swift test` runs the cross-platform domain tests. Native compilation, screenshot verification
and XCUITest require a Mac with Xcode and remain separate checks.
