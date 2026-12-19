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
}
