import Foundation
import Security
import XCTest

@testable import MarcelCore

/// The app token is a password: it must land in the Keychain.
final class KeychainTokenTests: XCTestCase {
    /// Reads the token straight from the Keychain, bypassing MarcelCore.
    private func keychainItem(service: String) -> String? {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: "device",
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne,
        ]
        var item: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &item) == errSecSuccess, let data = item as? Data else {
            return nil
        }
        return String(decoding: data, as: UTF8.self)
    }

    func testTheKeychainStoreRoundTripsReplacesAndDeletes() throws {
        let store = KeychainTokenStore(service: "com.shbunder.marcel.tests.\(UUID().uuidString)")
        defer { try? store.delete() }

        XCTAssertNil(try store.token())
        try store.save("first")
        try store.save("second")
        XCTAssertEqual(try store.token(), "second")
        XCTAssertEqual(keychainItem(service: store.service), "second")
        try store.delete()
        XCTAssertNil(try store.token())
        XCTAssertNil(keychainItem(service: store.service))
    }
}
