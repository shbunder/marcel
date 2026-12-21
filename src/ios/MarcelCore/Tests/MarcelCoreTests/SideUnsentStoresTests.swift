import Foundation
import XCTest

@testable import MarcelCore

/// Each side chat keeps its own unsent messages on the phone, as the conversation does (ADR-025). Disconnecting removes
/// them all.
final class SideUnsentStoresTests: XCTestCase {
    private var defaults: UserDefaults!
    private var suite: String!

    override func setUp() {
        suite = "marcel.tests.\(UUID().uuidString)"
        defaults = UserDefaults(suiteName: suite)
    }

    override func tearDown() {
        defaults.removePersistentDomain(forName: suite)
    }

    func testEachSideChatKeepsItsOwnUnsentMessages() {
        let stores = UserDefaultsSideUnsentStores(defaults: defaults)
        let first = UnsentMessage(id: "1", text: "For the first", reason: "r")

        stores.store(for: "side-a").save([first])

        XCTAssertEqual(stores.store(for: "side-a").load(), [first])
        XCTAssertEqual(stores.store(for: "side-b").load(), [])
    }

    func testWhatIsKeptIsThereAfterARelaunch() {
        let first = UnsentMessage(id: "1", text: "Kept", reason: "r")
        UserDefaultsSideUnsentStores(defaults: defaults).store(for: "side-a").save([first])

        let relaunched = UserDefaultsSideUnsentStores(defaults: defaults)

        XCTAssertEqual(relaunched.store(for: "side-a").load(), [first])
    }

    func testSavingNothingForgetsThatSideChatOnly() {
        let stores = UserDefaultsSideUnsentStores(defaults: defaults)
        stores.store(for: "side-a").save([UnsentMessage(text: "a", reason: "r")])
        stores.store(for: "side-b").save([UnsentMessage(text: "b", reason: "r")])

        stores.store(for: "side-a").save([])

        XCTAssertEqual(stores.store(for: "side-a").load(), [])
        XCTAssertEqual(stores.store(for: "side-b").load().map(\.text), ["b"])
    }

    func testForgettingAllRemovesEverySideChatsUnsentMessages() {
        let stores = UserDefaultsSideUnsentStores(defaults: defaults)
        stores.store(for: "side-a").save([UnsentMessage(text: "a", reason: "r")])
        stores.store(for: "side-b").save([UnsentMessage(text: "b", reason: "r")])

        stores.forgetAll()

        XCTAssertEqual(UserDefaultsSideUnsentStores(defaults: defaults).store(for: "side-a").load(), [])
        XCTAssertEqual(UserDefaultsSideUnsentStores(defaults: defaults).store(for: "side-b").load(), [])
    }

    func testMemoryStoresGiveEachSideChatItsOwnAndForgetAll() {
        let stores = MemorySideUnsentStores()
        stores.store(for: "side-a").save([UnsentMessage(text: "a", reason: "r")])

        XCTAssertEqual(stores.store(for: "side-b").load(), [])
        stores.forgetAll()
        XCTAssertEqual(stores.store(for: "side-a").load(), [])
    }
}
