import XCTest
@testable import MarcelCore

/// Which Marcel the app is, the family's or Marcel Test (MAR-356), read from its Info.plist.
final class AppEditionTests: XCTestCase {
    func testAnInfoPlistWithoutTheKeysIsTheFamilysMarcel() {
        XCTAssertEqual(AppEdition(info: nil), .family)
        XCTAssertEqual(AppEdition(info: [:]), .family)
        XCTAssertEqual(AppEdition.family.appGroup, "group.com.shbunder.marcel")
        XCTAssertEqual(AppEdition.family.keychainService, "com.shbunder.marcel.app-token")
        XCTAssertEqual(AppEdition.family.urlScheme, "marcel")
    }

    func testTheNamesComeFromTheInfoPlist() {
        let test = AppEdition(info: ["MarcelAppGroup": "group.com.shbunder.marceltest",
                                     "MarcelKeychainService": "com.shbunder.marceltest.app-token",
                                     "MarcelURLScheme": "marcel-test"])
        XCTAssertEqual(test.appGroup, "group.com.shbunder.marceltest")
        XCTAssertEqual(test.keychainService, "com.shbunder.marceltest.app-token")
        XCTAssertEqual(test.urlScheme, "marcel-test")
        XCTAssertEqual(test.link("conversation"), URL(string: "marcel-test://conversation"))
    }

    /// An extension carries no Keychain service: it keeps the family's default for that one and its own for the rest.
    /// An empty or unexpanded value counts as missing.
    func testAMissingOrEmptyKeyFallsBackOnlyForThatName() {
        let edition = AppEdition(info: ["MarcelAppGroup": "group.x", "MarcelURLScheme": "", "MarcelKeychainService": 3])
        XCTAssertEqual(edition.appGroup, "group.x")
        XCTAssertEqual(edition.urlScheme, "marcel")
        XCTAssertEqual(edition.keychainService, "com.shbunder.marcel.app-token")
    }

    /// The package's own tests run without the app's Info.plist: they are the family's Marcel.
    func testTheTestsRunAsTheFamilysMarcel() {
        XCTAssertEqual(AppEdition.current, .family)
        XCTAssertEqual(KeychainTokenStore.defaultService, AppEdition.family.keychainService)
        XCTAssertEqual(ShareTray.opensApp, URL(string: "marcel://share"))
    }
}
