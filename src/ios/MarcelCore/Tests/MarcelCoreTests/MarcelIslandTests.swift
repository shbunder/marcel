import Foundation
import XCTest

@testable import MarcelCore

/// MAR-372: Marcel in the Dynamic Island and on the lock screen. What it shows is what marcel-agent sends by push while
/// the app is closed, so the state reads marcel-agent's keys, and the phone gives the server the activity's tokens.
final class MarcelIslandTests: XCTestCase {
    func testTheStateReadsWhatMarcelAgentSends() throws {
        let sent = #"{"name": "Juno", "avatar": "frog", "doing": "needs"}"#

        let state = try JSONDecoder().decode(MarcelIsland.ContentState.self, from: Data(sent.utf8))

        XCTAssertEqual(state, MarcelIsland.ContentState(name: "Juno", avatar: "frog", doing: .needs))
    }

    func testAnAvatarNotPickedYetAndAWordThisVersionDoesNotKnowShowTheStandInFree() throws {
        let sent = #"{"name": "Marcel", "avatar": null, "doing": "dancing"}"#

        let state = try JSONDecoder().decode(MarcelIsland.ContentState.self, from: Data(sent.utf8))

        XCTAssertNil(state.avatar)
        XCTAssertEqual(state.doing, .free)
    }

    func testTheStateIsSentBackWithTheSameKeys() throws {
        let state = MarcelIsland.ContentState(name: "Juno", avatar: nil, doing: .working)

        let object = try JSONSerialization.jsonObject(with: JSONEncoder().encode(state)) as? [String: Any]

        XCTAssertEqual(Set(object?.keys.map { $0 } ?? []), ["name", "doing"], "a nil avatar is left out")
        XCTAssertEqual(object?["doing"] as? String, "working")
    }

    func testWhatTheAppSeesItselfIsWorkWhileAnsweringThenTheSignOrFree() {
        XCTAssertEqual(MarcelIsland.Doing.seen(answering: true, waitsForAnAnswer: true), .working)
        XCTAssertEqual(MarcelIsland.Doing.seen(answering: false, waitsForAnAnswer: true), .needs)
        XCTAssertEqual(MarcelIsland.Doing.seen(answering: false, waitsForAnAnswer: false), .free)
    }

    func testOneSignAtATime() {
        XCTAssertEqual(MarcelIsland.Doing.asks.sign, "?")
        XCTAssertEqual(MarcelIsland.Doing.needs.sign, "!")
        XCTAssertNil(MarcelIsland.Doing.free.sign)
        XCTAssertNil(MarcelIsland.Doing.working.sign)
    }

    func testATapOpensMarcelReadyToTypeWhenNothingGoesOnElseAtTheConversation() {
        XCTAssertEqual(MarcelIsland.link(.free, edition: .family), URL(string: "marcel://ask"))
        XCTAssertEqual(MarcelIsland.link(.working, edition: .family), URL(string: "marcel://conversation"))
        XCTAssertEqual(MarcelIsland.link(.asks, edition: .family), URL(string: "marcel://conversation"))
        XCTAssertEqual(MarcelIsland.link(.needs, edition: .family), URL(string: "marcel://conversation"))
        let test = AppEdition(appGroup: "group.t", keychainService: "t", urlScheme: "marcel-test")
        XCTAssertEqual(MarcelIsland.link(.free, edition: test), URL(string: "marcel-test://ask"),
                       "Marcel Test's island opens Marcel Test")
    }
}

/// The phone gives the server its island tokens, and takes them back when the switch goes off.
final class BackendIslandTests: XCTestCase {
    private var server: StubServer!
    private var tokens: MemoryTokens!
    private var island: BackendIsland!

    override func setUp() {
        server = StubServer()
        tokens = MemoryTokens()
        try? tokens.save("the-app-token")
        island = BackendIsland(address: URL(string: "https://marcel.example.org")!, tokens: tokens,
                               session: server.session)
    }

    func testTheTokensAreSentAsLowercaseHex() async throws {
        server.on("PUT /island", .status(204))

        try await island.give(update: Data([0x0A, 0xFF]), start: Data([0x10, 0x00]), sandbox: true)

        let sent = try XCTUnwrap(server.requests.first)
        XCTAssertEqual(sent.headers["Authorization"], "Bearer the-app-token")
        XCTAssertEqual(sent.headers["Accept-Language"], "en", "a start by push is said in the phone's language")
        XCTAssertEqual(sent.json?["update"] as? String, "0aff")
        XCTAssertEqual(sent.json?["start"] as? String, "1000")
        XCTAssertEqual(sent.json?["sandbox"] as? Bool, true)
    }

    func testATokenLeftOutIsNotSent() async throws {
        server.on("PUT /island", .status(204))

        try await island.give(start: Data([0x01]), sandbox: false)

        let sent = try XCTUnwrap(server.requests.first)
        XCTAssertNil(sent.json?["update"])
        XCTAssertEqual(sent.json?["sandbox"] as? Bool, false)
    }

    func testTheSwitchOffTakesTheTokensAway() async throws {
        server.on("DELETE /island", .status(204))

        try await island.forget()

        XCTAssertEqual(server.requests.count, 1)
        XCTAssertEqual(server.requests.first?.headers["Authorization"], "Bearer the-app-token")
    }

    func testARefusalAndAnUnpairedPhoneAreErrors() async {
        server.on("PUT /island", .status(401))
        do {
            try await island.give(update: Data([0x01]), sandbox: true)
            XCTFail("a refusal must not pass as given")
        } catch {
            XCTAssertEqual(error as? BackendIsland.Refused, .status(401))
        }

        try? tokens.delete()
        do {
            try await island.forget()
            XCTFail("an unpaired phone has nothing to take back")
        } catch {
            XCTAssertEqual(error as? BackendIsland.Refused, .signedOut)
        }
    }
}
