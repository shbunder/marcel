import MarcelCore
import XCTest

@testable import MarcelChat

/// The app opens on the copy of the conversation on this phone, also while the home server is out of reach (MAR-141).
@MainActor
final class OpeningOnTheCopyTests: XCTestCase {
    private let one = ChatMessage(id: "1", author: .member, text: "One")
    private let two = ChatMessage(id: "2", author: .marcel, text: "Two")
    private let three = ChatMessage(id: "3", author: .member, text: "Three")

    private func transport(holding messages: [ChatMessage], older: String? = nil) -> HandTransport {
        let transport = HandTransport()
        transport.copy = Conversation(messages: messages, running: false, older: older)
        return transport
    }

    private func model(_ transport: HandTransport, unsent: any UnsentStore = MemoryUnsentStore()) -> ChatModel {
        // A failed load is not tried again by itself here.
        ChatModel(transport: transport, unsent: unsent, pause: { _ in try await Task.sleep(for: .seconds(3600)) })
    }

    func testTheConversationIsThereBeforeAnythingIsLoaded() {
        let model = model(transport(holding: [one, two], older: "1"))
        XCTAssertEqual(model.messages, [one, two])
        XCTAssertEqual(model.olderCursor, "1", "scrolling up goes on from there")
    }

    func testOutOfReachItStaysWithTheSign() async {
        let transport = transport(holding: [one, two])
        transport.conversationFails(TransportError.unreachable)
        let model = model(transport)

        await model.reload()

        XCTAssertEqual(model.messages, [one, two])
        XCTAssertEqual(model.status, .outOfReach)
        XCTAssertEqual(model.outOfReachLine, "Can't reach Marcel at home. Your messages are safe. Trying again.",
                       "in plain words, so the copy does not look like all there is (MAR-208)")
    }

    func testWhatIsNewIsAddedBelowOnce() async {
        let transport = transport(holding: [one, two], older: "1")
        transport.conversationIs([two, three], older: "2")
        let model = model(transport)

        await model.reload()

        XCTAssertEqual(model.messages, [one, two, three])
        XCTAssertEqual(model.olderCursor, "1", "the messages above stay, so the place does not jump")
    }

    func testAMessageTheCopyHoldsIsNotShownAsUnsentToo() {
        let kept = MemoryUnsentStore([UnsentMessage(id: "1", text: "One", reason: "r"),
                                      UnsentMessage(id: "9", text: "Nine", reason: "r")])
        let model = model(transport(holding: [one, two]), unsent: kept)

        XCTAssertEqual(model.unsent.map(\.id), ["9"])
        XCTAssertEqual(kept.load().map(\.id), ["9"], "the home server has it: the phone lets go of it")
    }

    func testWithoutACopyItOpensEmpty() {
        XCTAssertEqual(model(HandTransport()).messages, [])
    }

    func testDisconnectingThrowsTheCopyAwayAtOnce() {
        let transport = transport(holding: [one])
        let model = model(transport)
        XCTAssertFalse(transport.copyIsForgotten)
        model.forgetEverything()
        XCTAssertTrue(transport.copyIsForgotten)
    }
}
