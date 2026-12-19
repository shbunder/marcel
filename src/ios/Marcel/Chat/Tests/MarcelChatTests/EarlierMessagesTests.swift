import MarcelCore
import XCTest

@testable import MarcelChat

/// Scrolling up past the messages shown loads the older ones, a page at a time, to the very first one (MAR-107).
@MainActor
final class EarlierMessagesTests: XCTestCase {
    private var transport: HandTransport!
    private var model: ChatModel!
    private let newest = [ChatMessage(id: "n1", author: .member, text: "Newest")]
    private let middle = ChatMessage(id: "o2", author: .member, text: "Middle")
    private let oldest = ChatMessage(id: "o1", author: .member, text: "Oldest")

    override func setUp() async throws {
        transport = HandTransport()
        model = ChatModel(transport: transport, assistant: Assistant(name: "Marcel"))
        transport.conversationIs(newest, older: "c2")
        await model.reload()
    }

    func testScrollingUpLoadsTheOlderPagesOneAfterTheOtherUntilTheFirstMessage() async {
        transport.earlierPagesAre([([middle], "c1"), ([oldest], nil)])

        await model.showEarlier()

        XCTAssertEqual(model.messages.map(\.id), ["o2", "n1"])
        XCTAssertEqual(model.olderCursor, "c1")
        await model.showEarlier()
        XCTAssertEqual(model.messages.map(\.id), ["o1", "o2", "n1"])
        XCTAssertNil(model.olderCursor, "the very first message is shown")
        XCTAssertEqual(transport.earlierCursors, ["c2", "c1"])

        await model.showEarlier()
        XCTAssertEqual(transport.earlierCursors, ["c2", "c1"], "nothing older is asked for")
    }

    func testAMessageThatIsAlreadyShownIsNotShownTwice() async {
        transport.earlierPagesAre([([middle, newest[0]], nil)])

        await model.showEarlier()

        XCTAssertEqual(model.messages.map(\.id), ["o2", "n1"])
    }

    func testAFailedLoadOfOlderMessagesIsSaidAndTryingAgainLoadsThem() async {
        transport.earlierFails(TransportError.unreachable)

        await model.showEarlier()

        XCTAssertEqual(model.messages.map(\.id), ["n1"], "nothing is lost or shown twice")
        XCTAssertTrue(model.earlierFailed)
        XCTAssertEqual(model.olderCursor, "c2", "the same page can be asked again")

        transport.earlierPagesAre([([middle], nil)])
        await model.showEarlier()

        XCTAssertEqual(model.messages.map(\.id), ["o2", "n1"])
        XCTAssertFalse(model.earlierFailed)
        XCTAssertEqual(transport.earlierCursors, ["c2", "c2"])
    }

    func testAReloadKeepsTheOlderMessagesAlreadyLoaded() async {
        transport.earlierPagesAre([([middle], "c1"), ([oldest], nil)])
        await model.showEarlier()
        await model.showEarlier()

        transport.conversationIs(newest, older: "c2")
        await model.reload()

        XCTAssertEqual(model.messages.map(\.id), ["o1", "o2", "n1"], "the place does not jump, nothing shows twice")
        XCTAssertNil(model.olderCursor, "the very first message is still shown")
        XCTAssertEqual(transport.earlierCursors, ["c2", "c1"], "the kept pages are not asked for again")
    }

    func testAReloadAfterOnePageKeepsItAndTheCursorOfTheOldestKeptPage() async {
        transport.earlierPagesAre([([middle], "c1")])
        await model.showEarlier()

        transport.conversationIs(newest, older: "c2")
        await model.reload()

        XCTAssertEqual(model.messages.map(\.id), ["o2", "n1"])
        XCTAssertEqual(model.olderCursor, "c1", "older messages are still asked for from the oldest one shown")
    }

    func testAReloadWithANewMessageAtTheEndShowsItOnceAndKeepsThePlace() async {
        transport.earlierPagesAre([([middle], "c1")])
        await model.showEarlier()

        let new = ChatMessage(id: "n2", author: .member, text: "Newer")
        transport.conversationIs([middle, newest[0], new], older: "c1")
        await model.reload()

        XCTAssertEqual(model.messages.map(\.id), ["o2", "n1", "n2"])
        XCTAssertEqual(model.olderCursor, "c1")
    }

    func testAReloadThatDoesNotJoinUpWithTheKeptMessagesDropsThemRatherThanLeavingAGap() async {
        transport.earlierPagesAre([([middle], "c1")])
        await model.showEarlier()

        // More new messages than one load brings: the newest 50 do not include the kept ones.
        let fresh = (1...3).map { ChatMessage(id: "f\($0)", author: .member, text: "Fresh \($0)") }
        transport.conversationIs(fresh, older: "c9")
        await model.reload()

        XCTAssertEqual(model.messages.map(\.id), ["f1", "f2", "f3"], "no silent gap: only what joins up is shown")
        XCTAssertEqual(model.olderCursor, "c9", "older messages are asked for from the oldest one now shown")
    }
}
