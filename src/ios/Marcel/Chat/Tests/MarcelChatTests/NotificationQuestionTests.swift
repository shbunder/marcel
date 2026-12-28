import MarcelCore
import XCTest

@testable import MarcelChat

/// MAR-208: iOS's question about notifications comes after the first message Marcel answered, never on opening, and
/// never holds up the conversation.
@MainActor
final class NotificationQuestionTests: XCTestCase {
    /// iOS's question, by hand: whether it was answered before, how often it was asked, and whether asking hangs (a
    /// member who leaves the question on screen).
    private final class HandQuestion: NotificationQuestion {
        var before: Bool
        var hangs: Bool
        private(set) var asked = 0
        private var waiting: [CheckedContinuation<Void, Never>] = []

        init(answeredBefore: Bool = false, hangs: Bool = false) {
            (before, self.hangs) = (answeredBefore, hangs)
        }

        func answeredBefore() async -> Bool {
            if hangs { await withCheckedContinuation { waiting.append($0) } }
            return before
        }

        func ask() async {
            asked += 1
            if hangs { await withCheckedContinuation { waiting.append($0) } }
        }

        func release() {
            let all = waiting
            waiting = []
            all.forEach { $0.resume() }
        }
    }

    private var transport: HandTransport!
    private var model: ChatModel!

    override func setUp() async throws {
        transport = HandTransport()
        model = ChatModel(transport: transport)
    }

    private func until(_ what: String, _ condition: () -> Bool, file: StaticString = #filePath,
                       line: UInt = #line) async {
        for _ in 0..<2000 {
            if condition() { return }
            try? await Task.sleep(for: .milliseconds(1))
        }
        XCTFail("never happened: \(what)", file: file, line: line)
    }

    /// Lets the tasks the model started run.
    private func settle() async {
        for _ in 0..<50 { await Task.yield() }
    }

    private func answered(_ text: String) async {
        model.draft = text
        let turn = model.send()
        await until("\(text) was sent") { transport.sent.last == text }
        transport.say("Sure.")
        transport.finish()
        await turn?.value
    }

    private let history = [ChatMessage(id: "1", author: .member, text: "Hello", time: Date(timeIntervalSince1970: 0)),
                           ChatMessage(id: "2", author: .marcel, text: "Hi!", time: Date(timeIntervalSince1970: 1))]

    func testOpeningTheConversationDoesNotAsk() async {
        let question = HandQuestion()
        transport.conversationIs(history)
        model.ask(question)
        await model.reload()
        await settle()

        XCTAssertEqual(model.messages.map(\.text), ["Hello", "Hi!"], "the conversation loaded")
        XCTAssertEqual(question.asked, 0, "an earlier conversation is not an answer in this app")
    }

    func testItAsksOnceAfterTheFirstMessageMarcelAnswered() async {
        let question = HandQuestion()
        model.ask(question)
        await settle()

        await answered("What is for dinner?")
        await until("asked") { question.asked == 1 }

        await answered("And tomorrow?")
        await settle()
        XCTAssertEqual(question.asked, 1, "asked once")
    }

    func testAMessageMarcelDidNotAnswerDoesNotAsk() async {
        let question = HandQuestion()
        model.ask(question)
        await settle()

        model.draft = "Hello?"
        let turn = model.send()
        await until("sent") { transport.sent == ["Hello?"] }
        transport.breakOff(TransportError.unreachable)
        await turn?.value
        await settle()

        XCTAssertEqual(question.asked, 0)
    }

    func testAMessageAnsweredBeforeTheQuestionIsReadyStillAsks() async {
        await answered("Hello")
        let question = HandQuestion()
        model.ask(question)
        await until("asked") { question.asked == 1 }
    }

    func testWhenTheMemberAnsweredBeforeItGoesOnAtOnceWithoutAMessage() async {
        // iOS shows nothing then; this only gives marcel-agent the phone's address again, which can change.
        let question = HandQuestion(answeredBefore: true)
        model.ask(question)
        await until("asked") { question.asked == 1 }
    }

    func testAQuestionLeftOnScreenNeverHoldsUpTheConversation() async {
        let question = HandQuestion(hangs: true)
        transport.conversationIs(history)
        model.ask(question)
        // iOS is slow to say whether it asked before: the conversation loads and a message is answered meanwhile.
        await model.reload()
        XCTAssertEqual(model.messages.map(\.text), ["Hello", "Hi!"])
        await answered("One")

        question.release()
        await until("asked") { question.asked == 1 }
        // iOS's question stays on screen, unanswered: the conversation goes on.
        await answered("Two")
        XCTAssertEqual(model.messages.map(\.author), [.member, .marcel, .member, .marcel, .member, .marcel])
        question.release()
    }
}
