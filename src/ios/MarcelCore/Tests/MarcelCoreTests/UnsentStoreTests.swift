import Foundation
import XCTest

@testable import MarcelCore

/// A message Marcel did not answer is kept on the phone, across launches, until it is sent again or dismissed.
final class UnsentStoreTests: XCTestCase {
    private var defaults: UserDefaults!
    private var suite: String!

    override func setUp() {
        suite = "marcel.tests.\(UUID().uuidString)"
        defaults = UserDefaults(suiteName: suite)
    }

    override func tearDown() {
        defaults.removePersistentDomain(forName: suite)
    }

    func testNothingIsKeptAtFirst() {
        XCTAssertEqual(UserDefaultsUnsentStore(defaults: defaults).load(), [])
    }

    func testKeptMessagesAreThereAfterARelaunch() {
        let messages = [
            UnsentMessage(id: "1", text: "Book the dentist", reason: "Marcel is out of reach."),
            UnsentMessage(id: "2", text: "And the vet", reason: "Marcel could not answer."),
        ]
        UserDefaultsUnsentStore(defaults: defaults).save(messages)

        let relaunched = UserDefaultsUnsentStore(defaults: defaults)

        XCTAssertEqual(relaunched.load(), messages)
    }

    func testTheBackendsCodeIsKeptAndAMessageKeptWithoutOneStillReads() {
        let store = UserDefaultsUnsentStore(defaults: defaults)
        store.save([UnsentMessage(id: "1", text: "a", reason: "Today's limit.", code: "daily_limit")])
        XCTAssertEqual(store.load().first?.code, "daily_limit")

        defaults.set(Data(#"[{"id": "2", "text": "b", "reason": "r"}]"#.utf8), forKey: UserDefaultsUnsentStore.key)
        XCTAssertEqual(store.load(), [UnsentMessage(id: "2", text: "b", reason: "r", code: nil)])
    }

    func testTheIdsOfEarlierTriesAreKept() {
        let store = UserDefaultsUnsentStore(defaults: defaults)
        store.save([UnsentMessage(id: "3", text: "a", reason: "r", earlier: ["1", "2"])])
        XCTAssertEqual(store.load().map(\.ids), [["1", "2", "3"]])
        XCTAssertEqual(UnsentMessage(id: "1", text: "a", reason: "r").ids, ["1"])
    }

    func testOnlyADailyLimitCannotBeTriedAgain() {
        XCTAssertFalse(UnsentMessage(text: "a", reason: "r", code: "daily_limit").canTryAgain)
        XCTAssertTrue(UnsentMessage(text: "a", reason: "r", code: "failed").canTryAgain)
        XCTAssertTrue(UnsentMessage(text: "a", reason: "r", code: "took_too_long").canTryAgain)
        XCTAssertTrue(UnsentMessage(text: "a", reason: "r").canTryAgain, "the connection, not the backend")
    }

    func testSavingFewerForgetsTheRest() {
        let store = UserDefaultsUnsentStore(defaults: defaults)
        store.save([UnsentMessage(text: "a", reason: "r"), UnsentMessage(text: "b", reason: "r")])

        store.save([])

        XCTAssertEqual(store.load(), [])
    }

    func testSomethingElseUnderTheKeyReadsAsNothing() {
        defaults.set(Data("not json".utf8), forKey: UserDefaultsUnsentStore.key)
        XCTAssertEqual(UserDefaultsUnsentStore(defaults: defaults).load(), [])
    }
}
