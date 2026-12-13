import AvatarKit
import MarcelCore
import XCTest

@testable import MarcelChat

/// The conversation as the screen shows it: your message at once, Marcel's reply growing as it arrives, one reply at
/// a time.
@MainActor
final class ChatModelTests: XCTestCase {
    private var transport: HandTransport!
    private var model: ChatModel!

    override func setUp() async throws {
        transport = HandTransport()
        model = ChatModel(transport: transport)
    }

    /// Waits until the model has caught up with what the transport said.
    private func until(_ what: String, _ condition: () -> Bool, file: StaticString = #filePath,
                       line: UInt = #line) async {
        for _ in 0..<2000 {
            if condition() { return }
            try? await Task.sleep(for: .milliseconds(1))
        }
        XCTFail("never happened: \(what)", file: file, line: line)
    }

    private func texts() -> [String] { model.messages.map(\.text) }

    // MARK: Sending

    func testSendingShowsYourMessageAtOnceAndEmptiesTheField() {
        model.draft = "What is for dinner?"

        model.send()

        // Before anything came back, and before this test gave anything else a turn to run.
        XCTAssertEqual(model.messages.map(\.author), [.member])
        XCTAssertEqual(texts(), ["What is for dinner?"])
        XCTAssertEqual(model.messages.first?.isArriving, false)
        XCTAssertEqual(model.draft, "")
    }

    func testTheMessageGoesToTheTransportWithoutSpaceAroundIt() async {
        model.draft = "  Hi Marcel \n"

        model.send()

        XCTAssertEqual(texts(), ["Hi Marcel"])
        await until("the text was sent") { transport.sent == ["Hi Marcel"] }
    }

    func testAnEmptyMessageIsNotSent() async {
        for nothing in ["", "   ", " \n\t "] {
            model.draft = nothing
            XCTAssertFalse(model.canSend)
            XCTAssertNil(model.send())
        }
        try? await Task.sleep(for: .milliseconds(20))
        XCTAssertTrue(model.messages.isEmpty)
        XCTAssertTrue(transport.sent.isEmpty)
        XCTAssertEqual(model.activity, .idle)
    }

    // MARK: The reply

    func testUntilTheFirstPieceMarcelIsThinkingAndNoEmptyReplyShows() async {
        model.draft = "Hi"
        model.send()

        XCTAssertEqual(model.activity, .thinking)
        await until("the text was sent") { transport.sent == ["Hi"] }
        XCTAssertEqual(model.activity, .thinking)
        XCTAssertEqual(model.messages.count, 1, "only your message: no empty reply")
    }

    func testTheReplyGrowsAsPiecesArrive() async {
        model.draft = "Hi"
        let reply = model.send()
        await until("the text was sent") { transport.sent == ["Hi"] }

        transport.say("Hello")
        await until("the first piece shows") { texts() == ["Hi", "Hello"] }
        XCTAssertEqual(model.messages.last?.author, .marcel)
        XCTAssertEqual(model.messages.last?.isArriving, true)
        XCTAssertEqual(model.activity, .talking)

        transport.say(", Emma")
        await until("the second piece is added to the same reply") { texts() == ["Hi", "Hello, Emma"] }
        XCTAssertEqual(model.messages.last?.isArriving, true)

        transport.say("!")
        transport.finish()
        await reply?.value
        XCTAssertEqual(texts(), ["Hi", "Hello, Emma!"])
        XCTAssertEqual(model.messages.last?.isArriving, false, "the reply is complete")
        XCTAssertEqual(model.activity, .idle)
        XCTAssertNil(model.problem)
    }

    func testAReplyKeepsItsIdWhileItGrows() async {
        // The list scrolls and animates by id: a reply that changed id with every piece would flicker.
        model.draft = "Hi"
        let reply = model.send()
        await until("the text was sent") { transport.sent == ["Hi"] }
        transport.say("One")
        await until("the first piece shows") { model.messages.count == 2 }
        let id = model.messages[1].id
        transport.say(" two")
        transport.finish()
        await reply?.value
        XCTAssertEqual(model.messages[1].id, id)
        XCTAssertNotEqual(model.messages[0].id, id)
    }

    // MARK: One reply at a time

    func testASecondMessageCannotBeSentWhileAReplyIsArriving() async {
        model.draft = "One"
        let first = model.send()
        await until("the text was sent") { transport.sent == ["One"] }

        // You can type the next message already...
        model.draft = "Two"
        // ...but not send it: neither while Marcel thinks,
        XCTAssertFalse(model.canSend)
        XCTAssertNil(model.send())
        // nor while the reply is being written.
        transport.say("Reply to one")
        await until("the reply shows") { model.messages.count == 2 }
        XCTAssertFalse(model.canSend)
        XCTAssertNil(model.send())

        XCTAssertEqual(transport.sent, ["One"])
        XCTAssertEqual(texts(), ["One", "Reply to one"])
        XCTAssertEqual(model.draft, "Two", "what you typed is kept for when the reply is done")

        transport.finish()
        await first?.value
        XCTAssertTrue(model.canSend)
        XCTAssertNotNil(model.send())
        await until("the second text was sent") { transport.sent == ["One", "Two"] }
        XCTAssertEqual(texts(), ["One", "Reply to one", "Two"])
    }

    // MARK: When it goes wrong

    func testAReplyThatBreaksOffKeepsWhatArrivedAndSaysSo() async {
        model.draft = "Hi"
        let reply = model.send()
        await until("the text was sent") { transport.sent == ["Hi"] }
        transport.say("Half an ans")
        await until("the piece shows") { model.messages.count == 2 }

        transport.breakOff()
        await reply?.value

        XCTAssertEqual(texts(), ["Hi", "Half an ans"])
        XCTAssertEqual(model.messages.last?.isArriving, false)
        XCTAssertEqual(model.activity, .idle)
        XCTAssertEqual(model.problem, "Marcel could not finish the reply. Send your message again.")
    }

    func testAReplyThatNeverStartsSaysSoAndTheNextSendClearsIt() async {
        model.draft = "Hi"
        let reply = model.send()
        await until("the text was sent") { transport.sent == ["Hi"] }
        transport.breakOff()
        await reply?.value

        XCTAssertEqual(texts(), ["Hi"], "no reply row for a reply that never came")
        XCTAssertEqual(model.activity, .idle)
        XCTAssertNotNil(model.problem)

        model.draft = "Hi again"
        model.send()
        XCTAssertNil(model.problem)
    }

    // MARK: What the avatar and the top bar show

    func testTheAvatarFollowsWhatMarcelIsDoing() {
        XCTAssertEqual(ChatModel.Activity.idle.avatar, .idle)
        XCTAssertEqual(ChatModel.Activity.thinking.avatar, .thinking)
        // The giraffe's sheet has no talking loop; it types on its laptop while the reply is written.
        XCTAssertEqual(ChatModel.Activity.talking.avatar, .working(1))
        for activity in [ChatModel.Activity.idle, .thinking, .talking] {
            XCTAssertNotNil(SpriteSheet.giraffe.loops[activity.avatar.loopName], "\(activity) has a loop to play")
        }
    }

    func testTheTopBarSaysWhatMarcelIsDoingInPlainWords() {
        XCTAssertNil(ChatModel.Activity.idle.caption)
        XCTAssertEqual(ChatModel.Activity.thinking.caption, "Thinking…")
        XCTAssertEqual(ChatModel.Activity.talking.caption, "Writing…")
        XCTAssertEqual(ChatModel.Activity.idle.spoken(name: "Marcel"), "Marcel")
        XCTAssertEqual(ChatModel.Activity.thinking.spoken(name: "Marcel"), "Marcel is thinking")
        XCTAssertEqual(ChatModel.Activity.talking.spoken(name: "Marcel"), "Marcel is writing")
    }
}
