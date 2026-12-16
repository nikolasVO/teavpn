import Foundation
import Security

enum PhoneVPNKeychain {
    private static var query: [String: Any] {
        [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: "app.teavpn.phone.vpn",
         kSecAttrAccount as String: "current", kSecAttrSynchronizable as String: false,
         kSecAttrAccessGroup as String: Bundle.main.object(forInfoDictionaryKey: "VPNKeychainGroup") as? String ?? ""]
    }
    static func save(_ token: String) throws -> Data {
        let values: [String: Any] = [kSecValueData as String: Data(token.utf8),
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly]
        let status = SecItemUpdate(query as CFDictionary, values as CFDictionary)
        if status == errSecItemNotFound {
            guard SecItemAdd(query.merging(values) { _, new in new } as CFDictionary, nil) == errSecSuccess else { throw PhoneVPNError.keychain }
        } else if status != errSecSuccess { throw PhoneVPNError.keychain }
        var lookup = query
        lookup[kSecReturnPersistentRef as String] = true
        var result: CFTypeRef?
        guard SecItemCopyMatching(lookup as CFDictionary, &result) == errSecSuccess, let ref = result as? Data else { throw PhoneVPNError.keychain }
        return ref
    }
    static func load(_ reference: Data) throws -> String {
        let lookup: [String: Any] = [kSecClass as String: kSecClassGenericPassword,
            kSecValuePersistentRef as String: reference, kSecReturnData as String: true]
        var result: CFTypeRef?
        guard SecItemCopyMatching(lookup as CFDictionary, &result) == errSecSuccess,
              let data = result as? Data, let token = String(data: data, encoding: .utf8) else { throw PhoneVPNError.keychain }
        return token
    }
    static func clear() throws {
        let status = SecItemDelete(query as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else { throw PhoneVPNError.keychain }
    }
    #if DEBUG
    private static var qaQuery: [String: Any] {
        var value = query; value[kSecAttrService as String] = "app.teavpn.phone.qa-phase"
        value[kSecAttrAccount as String] = "phase"; return value
    }
    static func qaPhase(_ value: Int) {
        let fields: [String: Any] = [kSecValueData as String: Data(String(value).utf8),
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly]
        if SecItemUpdate(qaQuery as CFDictionary, fields as CFDictionary) == errSecItemNotFound {
            _ = SecItemAdd(qaQuery.merging(fields) { _, value in value } as CFDictionary, nil)
        }
    }
    static func qaPhase() -> Int {
        var value = qaQuery; value[kSecReturnData as String] = true
        var result: CFTypeRef?
        guard SecItemCopyMatching(value as CFDictionary, &result) == errSecSuccess,
              let data = result as? Data, let text = String(data: data, encoding: .utf8) else { return -1 }
        return Int(text) ?? -1
    }
    static func clearQAPhase() {
        _ = SecItemDelete(qaQuery as CFDictionary)
        var q = qaQuery; q[kSecAttrAccount as String] = "stats"
        _ = SecItemDelete(q as CFDictionary)
    }
    static func qaSnapshot(_ snapshot: [String: Int]) {
        guard let data = try? JSONSerialization.data(withJSONObject: snapshot) else { return }
        var q = qaQuery; q[kSecAttrAccount as String] = "stats"
        let fields: [String: Any] = [kSecValueData as String: data, kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly]
        if SecItemUpdate(q as CFDictionary, fields as CFDictionary) == errSecItemNotFound {
            _ = SecItemAdd(q.merging(fields) { _, value in value } as CFDictionary, nil)
        }
    }
    static func qaSnapshot() -> [String: Int] {
        var q = qaQuery; q[kSecAttrAccount as String] = "stats"; q[kSecReturnData as String] = true
        var result: CFTypeRef?
        guard SecItemCopyMatching(q as CFDictionary, &result) == errSecSuccess, let data = result as? Data else { return [:] }
        return (try? JSONSerialization.jsonObject(with: data) as? [String: Int]) ?? [:]
    }
    #endif
}
