// swift-tools-version: 5.9
import PackageDescription
let package = Package(
    name: "TeaVPNCore",
    platforms: [.iOS(.v17), .macOS(.v13)],
    products: [.library(name: "TeaCore", targets: ["TeaCore"])],
    targets: [
        .target(name: "PhoneVPNCore", path: "VPNShared"),
        .testTarget(name: "PhoneVPNCoreTests", dependencies: ["PhoneVPNCore"], path: "Tests/PhoneVPNCoreTests"),
        .target(name: "TeaCore", path: "TeaVPN/Core"),
        .testTarget(name: "TeaCoreTests", dependencies: ["TeaCore"], path: "Tests/TeaCoreTests")
    ],
    swiftLanguageVersions: [.v5]
)
