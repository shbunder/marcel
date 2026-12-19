import Foundation
import XCTest

@testable import MarcelCore

/// LOC-1: Marcel asks the phone where it is; the app answers in the same turn. The streams are recorded from a real
/// marcel-agent (Fixtures/phone-question.sse, phone-answered.sse).
final class PhoneQuestionsTests: XCTestCase {
    private let asked = "pyd_ai_tool_call_id__phone_location"

    func testAQuestionForThePhoneIsWaitingWhenTheTurnEnds() throws {
        let reply = Reply.reading(try ReplyTests.lines("phone-question.sse"))

        XCTAssertEqual(reply.outcome, .finished)
        XCTAssertEqual(reply.questionsForThePhone, [Reply.Step(id: asked, name: "phone_location", done: false)])
    }

    func testAnAnsweredReplyHasNoQuestionsForThePhone() throws {
        XCTAssertEqual(Reply.reading(try ReplyTests.lines("tool-step.sse")).questionsForThePhone, [])
        XCTAssertEqual(Reply.reading(try ReplyTests.lines("phone-answered.sse")).questionsForThePhone, [])
    }

    func testAToolThePhoneDoesNotKnowIsNotAQuestionForIt() throws {
        let lines = try ReplyTests.lines("phone-question.sse").map {
            $0.replacingOccurrences(of: "\"toolCallName\":\"phone_location\"", with: "\"toolCallName\":\"weather\"")
        }

        XCTAssertEqual(Reply.reading(lines).questionsForThePhone, [])
    }

    func testWhileTheTurnRunsThereIsNoQuestionYet() throws {
        let lines = try ReplyTests.lines("phone-question.sse").prefix { !$0.contains("RUN_FINISHED") }

        XCTAssertEqual(Reply.reading(lines).questionsForThePhone, [])
    }

    // MARK: The answer, as marcel-agent's model reads it

    func testWhereThePhoneIsIsRoundedToAboutAKilometre() {
        let answer = PhoneAnswer.located(place: "Gent, Belgium", latitude: 51.054_34, longitude: 3.717_42,
                                         timeZone: "Europe/Brussels")

        XCTAssertEqual(answer.json,
                       #"{"latitude":51.05,"longitude":3.72,"place":"Gent, Belgium","time_zone":"Europe/Brussels"}"#)
    }

    func testANegativePositionRoundsTheSameWay() {
        let answer = PhoneAnswer.located(place: "Buenos Aires, Argentina", latitude: -34.603_72, longitude: -58.381_59,
                                         timeZone: "America/Argentina/Buenos_Aires")

        XCTAssertEqual(answer.json, #"{"latitude":-34.6,"longitude":-58.38,"place":"Buenos Aires, Argentina","#
                       + #""time_zone":"America/Argentina/Buenos_Aires"}"#)
    }

    func testWithoutPermissionTheAnswerSaysSo() {
        XCTAssertEqual(PhoneAnswer.notAllowed(to: "where this phone is").json,
                       #"{"error":"The member has not allowed Marcel to see where this phone is."}"#)
    }

    func testAPhoneThatCannotTellSaysSo() {
        XCTAssertEqual(PhoneAnswer.unknown.json, #"{"error":"This phone could not tell where it is just now."}"#)
    }
}

/// A phone that answers every question it is asked with the same answer, and remembers what it was asked.
final class FakePhone: PhoneAnswering, @unchecked Sendable {
    private let lock = NSLock()
    private var asked: [Reply.Step] = []
    let answer: PhoneAnswer

    init(answer: PhoneAnswer) { self.answer = answer }

    var questions: [String] { lock.withLock { asked.map(\.name) } }
    /// What each question asked, as JSON.
    var arguments: [String] { lock.withLock { asked.map(\.arguments) } }

    func answer(_ question: Reply.Step) async -> PhoneAnswer {
        lock.withLock { asked.append(question) }
        return answer
    }
}

/// A phone that takes as long to answer as the test says, also when nobody waits for it any more.
final class SlowPhone: PhoneAnswering, @unchecked Sendable {
    private let (asked, ask) = AsyncStream<Void>.makeStream()
    private let lock = NSLock()
    private var waiting: CheckedContinuation<Void, Never>?

    func isAsked() async { for await _ in asked { return } }
    func answers() { lock.withLock { waiting }?.resume() }

    func answer(_ question: Reply.Step) async -> PhoneAnswer {
        await withCheckedContinuation { one in
            lock.withLock { waiting = one }
            ask.yield()
        }
        return .unknown
    }
}
