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
}
