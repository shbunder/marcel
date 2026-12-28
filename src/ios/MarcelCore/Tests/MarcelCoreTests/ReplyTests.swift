import Foundation
import XCTest

@testable import MarcelCore

/// Reading a reply from marcel-agent's event stream. The fixtures are streams recorded from a real marcel-agent with
/// a stand-in model (see Fixtures/).
final class ReplyTests: XCTestCase {
    static let fixtures = URL(fileURLWithPath: #filePath).deletingLastPathComponent().appending(path: "Fixtures")

    static func lines(_ name: String) throws -> [String] {
        let text = try String(contentsOf: fixtures.appending(path: name), encoding: .utf8)
        return text.components(separatedBy: "\n")
    }

    // MARK: What the turn answers (MAR-103)

    private func started(_ messages: String) -> Reply {
        Reply.reading([#"data: {"type":"RUN_STARTED","runId":"r","input":{"runId":"r","messages":"# + messages + "}}"])
    }

    func testTheFirstEventSaysWhatTheMemberAsked() {
        let reply = started(#"[{"id":"q","role":"user","content":"Count slowly"}]"#)

        XCTAssertEqual(reply.asked, ChatMessage(id: "q", author: .member, text: "Count slowly"))
        XCTAssertFalse(reply.hasContent)
    }

    func testATurnThatCarriesThePhonesAnswerAsksNothingNew() {
        let question = #"{"id":"q","role":"user","content":"Where am I?"}"#
        let answer = #"{"id":"a","role":"tool","toolCallId":"t","content":"{}"}"#

        XCTAssertNil(started("[\(answer)]").asked)
        XCTAssertNil(started("[\(question),\(answer)]").asked, "in the conversation already")
        XCTAssertNil(started("[]").asked)
    }

    func testAnOlderBackendDoesNotSayWhatWasAsked() throws {
        XCTAssertNil(Reply.reading(try Self.lines("plain-reply.sse")).asked)
    }

    func testANormalReplyAddsUpToItsTextAndFinishes() throws {
        let reply = Reply.reading(try Self.lines("plain-reply.sse"))

        XCTAssertEqual(reply.text, "One, two, three, four, five, done.")
        XCTAssertEqual(reply.outcome, .finished)
        XCTAssertEqual(reply.runId, "run-1")
        XCTAssertTrue(reply.steps.isEmpty)
        XCTAssertEqual(reply.shownText, reply.text)
    }

    func testAReplyWithAToolStepCountsTheStepAndKeepsOnlyTheWords() throws {
        let reply = Reply.reading(try Self.lines("tool-step.sse"))

        XCTAssertEqual(reply.text, "It is sunny in Ghent, 12 degrees.", "no blank paragraph from the empty message")
        XCTAssertEqual(reply.steps, [Reply.Step(id: "call_weather_1", name: "weather", done: true,
                                                arguments: #"{"city": "Ghent"}"#)])
        XCTAssertEqual(reply.outcome, .finished)
        XCTAssertFalse(reply.isUsingATool)
    }

    func testAJobAddedOrCancelledIsShownInTheServersOwnWords() throws {
        let reply = Reply.reading(try Self.lines("job-added.sse"))

        XCTAssertEqual(reply.jobLines, [
            "Job added: every Monday at 08:00, first on Monday 21 December 2026. Remind Ann to put the bins out.",
        ])
        XCTAssertEqual(reply.steps.map(\.name), ["schedule_job"])
        XCTAssertEqual(reply.outcome, .finished)
    }

    func testEachJobChangeOfATurnIsALineOfItsOwnInOrder() {
        let reply = Reply.reading([
            #"data: {"type":"ACTIVITY_SNAPSHOT","activityType":"job_change","content":{"text":"Job added: A."}}"#,
            #"data: {"type":"ACTIVITY_SNAPSHOT","activityType":"job_change","content":{"text":"Job cancelled: B."}}"#,
        ])

        XCTAssertEqual(reply.jobLines, ["Job added: A.", "Job cancelled: B."])
    }

    func testAnotherActivityIsNotAJobLine() {
        let reply = Reply.reading([
            #"data: {"type":"ACTIVITY_SNAPSHOT","messageId":"m","activityType":"something_new","content":{"text":"x"}}"#,
            #"data: {"type":"ACTIVITY_SNAPSHOT","messageId":"m","activityType":"job_change","content":{}}"#,
        ])

        XCTAssertEqual(reply.jobLines, [])
        XCTAssertFalse(reply.hasContent)
    }

    func testWhileAToolRunsMarcelIsWorking() throws {
        let lines = try Self.lines("tool-step.sse")
        let upToTheCall = lines.prefix { !$0.contains("TOOL_CALL_RESULT") }

        let reply = Reply.reading(upToTheCall)

        XCTAssertTrue(reply.isUsingATool)
        XCTAssertEqual(reply.steps.map(\.done), [false])
        XCTAssertTrue(reply.hasContent, "a running step is something to show")
        XCTAssertNil(reply.outcome)
    }

    func testAnApprovalIsRecognisedAndSaysApprovalsComeLater() throws {
        let reply = Reply.reading(try Self.lines("approval.sse"))

        XCTAssertEqual(reply.outcome, .needsApproval)
        XCTAssertEqual(reply.text, "")
        XCTAssertEqual(reply.shownText, "Marcel wants to do something; approvals come later.")
        XCTAssertEqual(reply.steps.map(\.name), ["send_mail"])
    }

    func testAnApprovalAfterSomeWordsComesAsAParagraphOfItsOwn() {
        var reply = Reply()
        reply.apply(.text(messageId: "m", delta: "Shall I?"))
        reply.apply(.runFinished(interrupts: ["Approve send_mail?"]))

        XCTAssertEqual(reply.shownText, "Shall I?\n\nMarcel wants to do something; approvals come later.")
    }

    func testAFailedTurnKeepsTheBackendsWords() throws {
        let reply = Reply.reading(try Self.lines("run-error.sse"))

        XCTAssertEqual(reply.outcome, .failed(message: "Something went wrong on Marcel's side, so this message was not answered. Try again in a moment.", code: "failed"))
        XCTAssertEqual(reply.text, "Let me ")
    }

    func testAFailedTurnsCodeIsReadAndAnErrorWithoutOneHasNone() {
        let limit = #"data: {"type":"RUN_ERROR","message":"You have reached today's spending limit.","code":"daily_limit"}"#
        XCTAssertEqual(AGUIEvent(line: limit),
                       .runError(message: "You have reached today's spending limit.", code: "daily_limit"))
        XCTAssertEqual(AGUIEvent(line: #"data: {"type":"RUN_ERROR","message":"Oops."}"#),
                       .runError(message: "Oops.", code: nil))
    }

    /// MAR-259: recorded from a real marcel-agent, stopped after its first words.
    func testAStoppedTurnEndsAsStoppedWithWhatWasWritten() throws {
        let reply = Reply.reading(try Self.lines("stopped.sse"))

        XCTAssertEqual(reply.outcome, .stopped)
        XCTAssertEqual(reply.text, "Heard 1. ")
        XCTAssertFalse(reply.isUsingATool)
    }

    /// A stopped turn with a question for the phone open asks the phone nothing: the question was stopped too.
    func testAStoppedTurnAsksThePhoneNothing() {
        var reply = Reply()
        reply.apply(.toolStarted(id: "t1", name: "phone_location"))
        reply.apply(.runStopped)

        XCTAssertEqual(reply.questionsForThePhone, [])
        XCTAssertEqual(reply.shownText, "")
    }

    func testAStreamCutInTheMiddleHasNoOutcome() throws {
        let reply = Reply.reading(try Self.lines("cut-mid-reply.sse"))

        XCTAssertEqual(reply.text, "One, two, three, ")
        XCTAssertNil(reply.outcome, "not finished: the app must reconnect")
    }

    func testTheReplayOfACutTurnIsTheWholeTurnFromItsFirstEvent() throws {
        let cut = Reply.reading(try Self.lines("cut-mid-reply.sse"))
        let replay = Reply.reading(try Self.lines("replay.sse"))

        XCTAssertEqual(replay.runId, cut.runId)
        XCTAssertEqual(replay.text, "One, two, three, four, five, done.")
        XCTAssertEqual(replay.outcome, .finished)
    }

    func testTwoTextMessagesAroundAStepBecomeTwoParagraphs() {
        var reply = Reply()
        reply.apply(.text(messageId: "a", delta: "Let me look."))
        reply.apply(.toolStarted(id: "t", name: "weather"))
        reply.apply(.toolResult(id: "t"))
        reply.apply(.text(messageId: "b", delta: "Sunny"))
        reply.apply(.text(messageId: "b", delta: "."))

        XCTAssertEqual(reply.text, "Let me look.\n\nSunny.")
    }

    func testUnknownEventsAndOtherLinesChangeNothing() {
        let lines = [
            ": a comment", "", "event: message", "id: 4", "data: not json", "data: {\"no\":\"type\"}",
            "data: {\"type\":\"STATE_SNAPSHOT\",\"snapshot\":{}}",
            "data: {\"type\":\"CUSTOM\",\"name\":\"pydantic_ai_conversation_saved\",\"value\":{}}",
            "data: {\"type\":\"TEXT_MESSAGE_CONTENT\",\"messageId\":\"m\",\"delta\":\"Hi\"}",
        ]

        let reply = Reply.reading(lines)

        XCTAssertEqual(reply.text, "Hi")
        XCTAssertNil(reply.outcome)
        XCTAssertEqual(AGUIEvent(line: "data: {\"type\":\"STATE_SNAPSHOT\"}"), .other(type: "STATE_SNAPSHOT"))
    }

    func testADataLineWithoutASpaceIsReadToo() {
        XCTAssertEqual(AGUIEvent(line: "data:{\"type\":\"RUN_STARTED\",\"runId\":\"r\"}"), .runStarted(runId: "r"))
    }

    func testNothingAfterTheEndOfTheTurnCounts() {
        var reply = Reply()
        reply.apply(.text(messageId: "m", delta: "Done."))
        reply.apply(.runFinished(interrupts: []))
        reply.apply(.text(messageId: "m", delta: " More"))
        reply.apply(.runError(message: "late", code: nil))

        XCTAssertEqual(reply.text, "Done.")
        XCTAssertEqual(reply.outcome, .finished)
    }

    // MARK: The work line

    func testTheWorkLineShowsOnlyWhenAToolWasUsed() {
        let start = Date(timeIntervalSince1970: 1000)
        XCTAssertNil(Work(steps: [], started: start, finished: start).line(now: start))
        XCTAssertEqual(Work(steps: ["weather", "calendar"], started: start, finished: start + 6.7).line(now: start),
                       "Worked 6 s · 2 steps")
        XCTAssertEqual(Work(steps: ["weather"], started: start).line(now: start + 5), "Working · 5 s · 1 step")
        XCTAssertEqual(Work(steps: ["a", "b"]).line(now: start), "Working · 2 steps")
        XCTAssertEqual(Work(steps: ["a"], finished: start).line(now: start), "Worked · 1 step")
    }

    func testLongWorkIsGivenInMinutes() {
        let start = Date(timeIntervalSince1970: 1000)
        XCTAssertEqual(Work.duration(from: start, to: start + 59), "59 s")
        XCTAssertEqual(Work.duration(from: start, to: start + 80), "1 min 20 s")
        XCTAssertEqual(Work.duration(from: start, to: start + 120), "2 min")
        XCTAssertEqual(Work.duration(from: start, to: start - 5), "0 s", "a clock that went back")
    }
}
