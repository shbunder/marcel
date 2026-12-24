import Foundation
import XCTest

@testable import MarcelCore

/// What the home-screen widget reads (APP-WIDGET): the assistant's name and avatar, in the App Group's UserDefaults.
/// The app writes it when it pairs, when the name or the avatar changes, and when it is disconnected; the widget only
/// reads it.
final class WidgetCardTests: XCTestCase {
    private var defaults: UserDefaults!
    private var suite: String!
    private var shelf: UserDefaultsWidgetShelf!
    private var reloads = Reloads()

    override func setUp() {
        suite = "marcel.tests.\(UUID().uuidString)"
        defaults = UserDefaults(suiteName: suite)
        reloads = Reloads()
        shelf = UserDefaultsWidgetShelf(defaults: defaults, changed: { [reloads] in reloads.count += 1 })
    }

    override func tearDown() {
        defaults.removePersistentDomain(forName: suite)
    }

    private func pairing(_ service: FakePairingService) -> Pairing {
        Pairing(service: service, tokens: MemoryTokens(),
                backends: UserDefaultsPairedBackendStore(defaults: defaults), widget: shelf)
    }

    func testAPhoneNeverPairedHasNoCard() {
        XCTAssertNil(shelf.load())
    }

    func testPairingPutsTheAssistantsNameAndAvatarOnTheCard() async throws {
        let service = FakePairingService(token: "t", assistant: Assistant(name: "Juno", avatar: "frog"))
        try await pairing(service).pair("https://marcel.example.org/pair#c")

        XCTAssertEqual(shelf.load(), WidgetCard(name: "Juno", avatar: "frog"))
        XCTAssertEqual(reloads.count, 1, "the widget is told to draw again")
    }

    func testAnOlderBackendThatNamesNoAssistantGivesMarcelAndTheStandIn() async throws {
        try await pairing(FakePairingService(token: "t")).pair("https://marcel.example.org/pair#c")

        XCTAssertEqual(shelf.load(), WidgetCard(name: "Marcel", avatar: nil))
    }

    func testTheWidgetFollowsARenameAndANewLook() async throws {
        let service = FakePairingService(token: "t", assistant: Assistant(name: "Juno", avatar: "frog"))
        let pairing = pairing(service)
        try await pairing.pair("https://marcel.example.org/pair#c")

        pairing.remember(Assistant(name: "Pip", avatar: "frog"))
        XCTAssertEqual(shelf.load(), WidgetCard(name: "Pip", avatar: "frog"))

        pairing.remember(Assistant(name: "Pip", avatar: "owl"))
        XCTAssertEqual(shelf.load(), WidgetCard(name: "Pip", avatar: "owl"))
        XCTAssertEqual(reloads.count, 3)
    }

    func testTheSameAssistantAgainDoesNotRedrawTheWidget() async throws {
        let service = FakePairingService(token: "t", assistant: Assistant(name: "Juno", avatar: "frog"))
        let pairing = pairing(service)
        try await pairing.pair("https://marcel.example.org/pair#c")

        // A new tone changes nothing the widget shows.
        pairing.remember(Assistant(name: "Juno", tone: "warm", avatar: "frog"))
        pairing.remember(Assistant(name: "Juno", tone: "warm", avatar: "frog"))
        XCTAssertEqual(reloads.count, 1)
    }

    func testDisconnectingTakesTheCardAway() async throws {
        let service = FakePairingService(token: "t", assistant: Assistant(name: "Juno", avatar: "frog"))
        let pairing = pairing(service)
        try await pairing.pair("https://marcel.example.org/pair#c")

        pairing.forget()
        XCTAssertNil(shelf.load())
        XCTAssertEqual(reloads.count, 2)
    }

    func testAPhonePairedBeforeTheWidgetExistedGetsItsCardOnStart() async throws {
        // Paired by a version without the widget: the pairing is kept, the card is not.
        let backends = UserDefaultsPairedBackendStore(defaults: defaults)
        let tokens = MemoryTokens()
        try await Pairing(service: FakePairingService(token: "t", assistant: Assistant(name: "Juno", avatar: "frog")),
                          tokens: tokens, backends: backends).pair("https://marcel.example.org/pair#c")
        XCTAssertNil(shelf.load())

        Pairing(service: FakePairingService(), tokens: tokens, backends: backends, widget: shelf).shareWithWidget()
        XCTAssertEqual(shelf.load(), WidgetCard(name: "Juno", avatar: "frog"))
    }

    func testAnUnpairedPhoneClearsALeftoverCardOnStart() {
        shelf.save(WidgetCard(name: "Juno", avatar: "frog"))
        pairing(FakePairingService()).shareWithWidget()
        XCTAssertNil(shelf.load())
    }

    func testACardThatCannotBeReadIsNone() {
        defaults.set(Data("not json".utf8), forKey: UserDefaultsWidgetShelf.key)
        XCTAssertNil(shelf.load())
    }

    func testTheCardHoldsNoAddressAndNoToken() async throws {
        let service = FakePairingService(token: "app_secret_token", assistant: Assistant(name: "Juno", avatar: "frog"))
        try await pairing(service).pair("https://marcel.example.org/pair#c")

        let card = String(decoding: try XCTUnwrap(defaults.data(forKey: UserDefaultsWidgetShelf.key)), as: UTF8.self)
        XCTAssertFalse(card.contains("app_secret_token"))
        XCTAssertFalse(card.contains("marcel.example.org"))
    }

    func testTheAppGroupIsTheOneBothTargetsCarry() {
        XCTAssertEqual(UserDefaultsWidgetShelf.appGroup, "group.com.shbunder.marcel")
    }
}

private final class Reloads: @unchecked Sendable {
    var count = 0
}
