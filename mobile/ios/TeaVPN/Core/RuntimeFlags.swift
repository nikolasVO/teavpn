import Foundation

/// Test launch arguments must not change networking or credential storage in a Release app.
enum RuntimeFlags {
    static var uiTesting: Bool {
        #if DEBUG
        ProcessInfo.processInfo.arguments.contains("-ui-testing")
        #else
        false
        #endif
    }
    static var uiTestingGuest: Bool {
        #if DEBUG
        uiTesting && ProcessInfo.processInfo.arguments.contains("-ui-testing-guest")
        #else
        false
        #endif
    }
}
